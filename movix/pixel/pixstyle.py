"""Piksel tarz modu: 16x16 hücre asset'lerini bir tarz profiline göre çizer, denetler ve sayfa olarak dışa aktarır.

Yerleşik profil "db16": DawnBringer 16 paleti, 16x16 hücre, üstten 3/4 bakış.
- Dekor, eşya ve zemin 16x16 hücredir; oyun motoru onları büyütür, gölgeyi kendisi ekler, rastgele yatay çevirebilir.
- Yalnız paletteki renkler, saydamlık ya hep ya hiç, siluetin kenarı koyu (#140c1c ya da koyu rampa tonu).
- Nesne hücreyi doldurur, tabanı hücrenin altına oturur (motorun gölgesi oraya düşer).

Tarifte "style": "db16" (ya da styles.measure ile ölçülmüş başka bir profil) yazınca blueprint motoru boyutu hücreye
sabitler, rengi palete kilitler, gölge/ışık tonunu rampadan alır, dış çizgiyi hücrenin içine çizer.

Karşılaştırma görselleri için profil isteğe bağlı referans içerebilir (yerel profil dosyasında, repoda değil):
  "reference_dir": dekor PNG'lerinin klasörü, "reference_cells": [[dosya, sütun, satır], ...],
  "reference_effect": bir efekt sayfasının .json yolu (yanında aynı adlı .png).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from PIL import Image, ImageDraw

from ..blender3d import DB16, OUTLINE, RAMPS, _rgb, quantize

STYLE = "db16"
THEME = "db16"
CELL = 16
ERROR, WARN, NOTE = "HATA", "UYARI", "NOT"
# İnceleme zeminleri: koyu yeşil ve koyu mavi; asset ikisinde de okunmalı
GROUNDS = {"Koyu Yesil Zemin": (0.10, 0.15, 0.09), "Koyu Mavi Zemin": (0.085, 0.09, 0.12)}   # etiket ASCII: varsayılan yazı tipinde ı yok

# --- Tarz profili ---------------------------------------------------------------------------------------------------
# Bir oyunun görsel kuralları: palet, dış çizgi, hücre boyu, gölge/ışık rampaları ve kontrol eşikleri. Yerleşik db16
# eşikleri açık kaynak 16x16 DB16 dekor hücrelerinden ölçüldü (doluluk %14-86, taban 12-16, renk 5-11, tek piksel 0-75,
# açık kenar 0-0.59, parlaklık 0.40-0.78, koyu oranı en fazla 0.88); eşikler bu aralığın biraz dışında. Başka oyunlar
# için styles.measure() aynı ölçümü o oyunun asset'lerinde yapar.
BUILTIN = {
    "name": "db16", "title": "DB16 16px (DawnBringer 16)", "cell": CELL, "theme": THEME,
    "palette": list(DB16), "outline": OUTLINE, "darks": ["#140c1c", "#442434", "#30346d", "#4e4a4e"],
    "ramps": {k: list(v) for k, v in RAMPS.items()},
    "thresholds": {"fill_min": 0.12, "bottom_min": 12, "colors_max": 12, "noise_max": 80, "light_rim_max": 0.65,
                   "lum_min": 0.30, "dark_max": 0.90},
    "grounds": {k: list(v) for k, v in GROUNDS.items()},
}
FILL_MIN, BOTTOM_MIN, COLORS_MAX, NOISE_MAX, LIGHT_RIM_MAX, LUM_MIN = 0.12, 12, 12, 80, 0.65, 0.30
DARK_MAX = 0.90


def profile(name_or_pf=None) -> dict:
    """Ad, profil sözlüğü ya da None (yerleşik db16)."""
    if isinstance(name_or_pf, dict):
        return name_or_pf
    if not name_or_pf or str(name_or_pf).lower() == STYLE:
        return BUILTIN
    from . import styles
    return styles.get(str(name_or_pf)) or BUILTIN


def _pal(pf) -> list:
    return [_rgb(c) for c in pf["palette"]]


def is_builtin(bp: dict) -> bool:
    return str(bp.get("style") or "").lower() == STYLE


def snap(hexc: str, pf=None) -> str:
    """Profil paletindeki en yakın renk."""
    r, g, b = _rgb(hexc)
    best = min(_pal(profile(pf)), key=lambda p: 2 * (p[0] - r) ** 2 + 4 * (p[1] - g) ** 2 + 3 * (p[2] - b) ** 2)
    return "#%02x%02x%02x" % best


def ramp(hexc: str, darker: bool = False, pf=None) -> tuple:
    """(gölge, ana, ışık) profilin rampasından; 'darker' bir basamak koyu başlar."""
    pf = profile(pf)
    base = snap(hexc, pf)
    ramps = pf["ramps"]
    if darker and ramps[base][0] != pf["outline"]:
        base = ramps[base][0]
    sh, li = ramps[base]
    return tuple(_rgb(c) + (255,) for c in (sh, base, li))


def finish(img: Image.Image, pf=None) -> Image.Image:
    """Son güvence: her opak piksel profilin paletine, saydamlık ya hep ya hiç."""
    return quantize(img, profile(pf)["palette"])


# --- Kalite kontrolü ----------------------------------------------------------------------------------------------

def _near_pal(p, pal) -> bool:
    return min(abs(p[0] - q[0]) + abs(p[1] - q[1]) + abs(p[2] - q[2]) for q in pal) <= 6


def _near_db16(p) -> bool:
    return _near_pal(p, _pal(BUILTIN))


def _lum(p) -> float:
    return (0.299 * p[0] + 0.587 * p[1] + 0.114 * p[2]) / 255


def metrics(im: Image.Image, pf=None) -> dict | None:
    """Bir hücrenin ölçüleri (profil ölçümü ve kontrol aynı ölçüyü kullanır). Boş hücrede None."""
    pf = profile(pf)
    im = im.convert("RGBA")
    w, h = im.size
    px = im.load()
    opaque = [(x, y) for y in range(h) for x in range(w) if px[x, y][3]]
    if not opaque:
        return None
    dark = {_rgb(c) for c in pf["darks"]}
    snapped = {(x, y): _rgb(snap("#%02x%02x%02x" % px[x, y][:3], pf)) for x, y in opaque}

    def edge(x, y):
        return any(not (0 <= x + dx < w and 0 <= y + dy < h) or not px[x + dx, y + dy][3]
                   for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
    rim = [(x, y) for x, y in opaque if edge(x, y)]
    noise = 0
    for x, y in opaque:
        c = snapped[(x, y)]
        nb = [snapped.get((x + dx, y + dy)) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)) if (x + dx, y + dy) in snapped]
        if len(nb) == 4 and c not in nb and c not in dark:
            noise += 1
    body = [px[p] for p in opaque if snapped[p] not in dark]
    b = im.getbbox()
    return {
        "fill": len(opaque) / (w * h), "bottom": b[3], "top": b[1], "bbox": b,
        "colors": len(set(snapped.values())), "bright_colors": len(set(snapped.values()) - dark), "noise": noise,
        "light_rim": (sum(1 for p in rim if snapped[p] not in dark and _lum(px[p]) > 0.3) / len(rim)) if rim else 0.0,
        "lum": (sum(_lum(p) for p in body) / len(body)) if body else 0.0,
        "dark": sum(1 for p in opaque if snapped[p] in dark) / len(opaque),
        "rim": [px[p][:3] for p in rim], "semi": sum(1 for y in range(h) for x in range(w) if 0 < px[x, y][3] < 255),
        "off": sum(1 for p in opaque if not _near_pal(px[p], _pal(pf))), "count": len(opaque),
    }


def check_cell(im: Image.Image, tile: bool = False, pf=None, icon: bool = False) -> list[tuple[str, str]]:
    """Tek hücrenin denetimi: [(seviye, mesaj)]. icon: eşya/arayüz ikonu (ortalı olmalı, tabana oturma kuralı yok)."""
    pf = profile(pf)
    cell = pf["cell"]
    t = pf["thresholds"]
    out: list[tuple[str, str]] = []
    im = im.convert("RGBA")
    if im.size != (cell, cell):
        return [(ERROR, "boyut %dx%d; oyunun hücresi %dx%d" % (im.size + (cell, cell)))]
    m = metrics(im, pf)
    if m is None:
        return [(ERROR, "boş hücre")]
    if m["semi"]:
        out.append((ERROR, "%d piksel yarı saydam" % m["semi"]))
    if m["off"]:
        out.append((ERROR, "%d piksel %s paletinin dışında" % (m["off"], pf["name"])))
    if tile:
        if m["count"] < cell * cell:
            out.append((ERROR, "zemin karosunda boşluk var (%d piksel saydam)" % (cell * cell - m["count"])))
        return out + _tile_checks(im)
    if m["light_rim"] > t["light_rim_max"]:
        out.append((WARN, "siluet kenarının %%%d'i açık renk: koyu zeminde nesne dağılır, dış çizgi ekle (outline true)"
                    % (100 * m["light_rim"])))
    if m["fill"] < t["fill_min"]:
        out.append((WARN, "hücrenin sadece %%%d'i dolu: oyunda küçük ve boş görünür" % (m["fill"] * 100)))
    if icon:
        x0, y0, x1, y1 = m["bbox"]
        off_x, off_y = abs((x0 + x1) / 2 - cell / 2), abs((y0 + y1) / 2 - cell / 2)
        if max(off_x, off_y) > cell * 0.15:
            out.append((WARN, "ikon ortada değil (merkezden %.0f, %.0f px kaymış): menüde yamuk durur" % (off_x, off_y)))
        if (x1 - x0) < cell * 0.5 and (y1 - y0) < cell * 0.5:
            out.append((WARN, "ikon küçük (%dx%d): hücrenin en az yarısını kaplasın" % (x1 - x0, y1 - y0)))
        touch = (x0 == 0) + (y0 == 0) + (x1 == cell) + (y1 == cell)
        if touch >= 3:
            out.append((WARN, "ikon hücrenin %d kenarına değiyor: menü çerçevesine yapışır, 1 px pay bırak" % touch))
        tl = _light_side(im, m["bbox"], pf)
        if tl is not None and tl < -0.06:
            out.append((WARN, "ışık sağ alttan geliyor gibi (sol üst yarı %.2f daha koyu): oyunun ikonları sol üstten "
                              "aydınlanır" % -tl))
    elif m["bottom"] < t["bottom_min"]:
        out.append((WARN, "nesne havada: tabanı %d. satırda, oyunun gölgesi hücrenin altına düşer (alt satırlara indir)"
                    % m["bottom"]))
    if m["colors"] > t["colors_max"]:
        out.append((WARN, "%d renk: bu boyutta bulanık, oyunun asset'leri en fazla %d kullanıyor" % (m["colors"], t["colors_max"] - 1)))
    if m["bright_colors"] < 2:
        out.append((WARN, "neredeyse tek renk: gölge/ışık tonu yok, düz görünür"))
    if m["noise"] > t["noise_max"]:
        out.append((WARN, "%d tek başına piksel: büyütünce kumlu görünür, tonları kümele" % m["noise"]))
    if m["dark"] > t["dark_max"]:
        out.append((WARN, "piksellerin %%%d'i koyu ton: koyu zeminde siluet karalamaya döner, ana rengi aç" % (m["dark"] * 100)))
    if m["lum"] < t["lum_min"]:
        out.append((WARN, "çok koyu (ortalama parlaklık %.2f): oyunun zemininde kaybolur" % m["lum"]))
    return out


def _light_side(im: Image.Image, bbox, pf) -> float | None:
    """Nesnenin sol üst yarısı ile sağ alt yarısının ortalama parlaklık farkı (dış çizgi hariç). + = ışık sol üstten."""
    x0, y0, x1, y1 = bbox
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    ol = _rgb(pf["outline"])
    a, b = [], []
    px = im.load()
    for y in range(y0, y1):
        for x in range(x0, x1):
            p = px[x, y]
            if p[3] < 128 or p[:3] == ol:
                continue
            (a if (x - cx) + (y - cy) < 0 else b).append(_lum(p))
    if len(a) < 6 or len(b) < 6:
        return None
    return sum(a) / len(a) - sum(b) / len(b)


ICON_EYE_CHECKS = [
    "Tanınma: menüde 1x boyutta (16 px) neyin ikonu olduğu ilk bakışta anlaşılıyor mu? (iksir şişesi, kılıç, kalkan...)",
    "Siluet: içi tek renge boyansa da şekli tanınır mı? Tanınmıyorsa şekli abart (daha büyük baş, daha belirgin uç).",
    "Set: aynı menüdeki diğer ikonlarla aynı boy, aynı ışık (sol üst), aynı çizgi kalınlığı, aynı açı (çapraz eşyalar 45°)?",
    "Durum: seçili / kilitli / boş hali gerekiyorsa ayrı çizildi mi (kilitli = koyu ve gri, seçili = çerçeve oyunda)?",
]


def _tile_checks(im: Image.Image) -> list[tuple[str, str]]:
    px = im.load()
    w = im.width
    out = []
    jump = 0
    for i in range(w):
        for a, b in ((px[0, i], px[w - 1, i]), (px[i, 0], px[i, w - 1])):
            if abs(_lum(a) - _lum(b)) > 0.35:
                jump += 1
    if jump > w // 2:
        out.append((WARN, "karo kenarları uyuşmuyor (%d sert geçiş): döşenince dikiş görünür" % jump))
    return out


def check_variants(frames_by_seed: list[Image.Image], tile: bool = False, pf=None, icon: bool = False) -> list[tuple[str, str, str]]:
    """Bir tarifin çeşitlerini denetler: [(seviye, yer, mesaj)]."""
    issues: list[tuple[str, str, str]] = []
    seen: dict = {}
    for s, im in enumerate(frames_by_seed):
        for lvl, msg in check_cell(im, tile, pf, icon):
            seen.setdefault((lvl, re.sub(r"[\d.]+", "#", msg)), []).append((s, msg))
    for (lvl, _k), items in seen.items():
        where = "çeşit " + ",".join(str(s) for s, _m in items)
        issues.append((lvl, where, items[0][1]))
    if icon and len(frames_by_seed) > 1:
        areas = []
        for im in frames_by_seed:
            bb = im.getbbox()
            if bb:
                areas.append((bb[2] - bb[0]) * (bb[3] - bb[1]))
        if areas and max(areas) > 2.2 * max(1, min(areas)):
            issues.append((WARN, "çeşitler", "ikon boyları çok farklı (alan %d-%d px): bir menüde yan yana dengesiz "
                                             "durur, hepsi benzer boyda olsun" % (min(areas), max(areas))))
    data = {im.convert("RGBA").tobytes() for im in frames_by_seed}
    if len(frames_by_seed) > 1 and len(data) == 1:
        issues.append((WARN, "çeşitler", "bütün tohumlar aynı resmi veriyor: vars'ta rand/choice kullan, oyun her yere aynısını koyar"))
    elif len(frames_by_seed) > 2 and len(data) < len(frames_by_seed) // 2:
        issues.append((NOTE, "çeşitler", "%d tohumdan sadece %d farklı resim çıktı" % (len(frames_by_seed), len(data))))
    return issues


EYE_CHECKS = [
    "Tanınma: 16 px'te ve 3 kat büyükken ne olduğu ilk bakışta anlaşılıyor mu?",
    "Zemin: iki inceleme zemininde de (koyu yeşil, koyu mavi) okunuyor mu, kaybolmuyor mu?",
    "Komşular: referans dekorlar varsa onlarla aynı oyundan gibi mi (bakış açısı, ışık sol üstten, çizgi kalınlığı)?",
    "Çevirme: oyun rastgele aynalıyor; aynalanınca da doğru görünüyor mu (yazı, tek yönlü ışık yok)?",
    "Çeşitler: tohumlar yan yana gelince doğal mı, biri bozuk ya da tuhaf mı?",
]


def report_text(issues: list, name: str, icon: bool = False) -> str:
    errs = [i for i in issues if i[0] == ERROR]
    warns = [i for i in issues if i[0] == WARN]
    notes = [i for i in issues if i[0] == NOTE]
    lines = ["STİL KALİTE KONTROLÜ (%s): %d hata, %d uyarı, %d not" % (name, len(errs), len(warns), len(notes))]
    for lvl, where, msg in errs + warns + notes:
        lines.append("- [%s] %s: %s" % (lvl, where, msg))
    if not errs and not warns:
        lines.append("Ölçülen kontrollerin hepsi geçti.")
    lines.append("GÖZ KONTROLÜ (inceleme görseline bak, her birine evet/hayır de; hayır olanı düzeltip aynı adla tekrar çiz):")
    lines += ["  %d. %s" % (i + 1, q) for i, q in enumerate(ICON_EYE_CHECKS if icon else EYE_CHECKS)]
    return "\n".join(lines)


def is_clean(issues: list) -> bool:
    return not any(i[0] in (ERROR, WARN) for i in issues)


def reference_dir(pf=None) -> Path | None:
    """Profilin referans klasörü (yerel profil dosyasında) ya da MOVIX_REFERENCE_DIR; yoksa None."""
    raw = profile(pf).get("reference_dir") or os.environ.get("MOVIX_REFERENCE_DIR")
    p = Path(raw) if raw else None
    return p if p is not None and p.is_dir() else None


def neighbours(n: int = 3, pf=None) -> list[Image.Image]:
    """Karşılaştırma için referans dekor hücreleri; referans yoksa boş."""
    pf = profile(pf)
    root = reference_dir(pf)
    if root is None:
        return []
    cell = pf["cell"]
    out = []
    for sheet, c, r in (pf.get("reference_cells") or [])[:n]:
        f = root / sheet
        if f.exists():
            with Image.open(f) as im:
                out.append(im.convert("RGBA").crop((c * cell, r * cell, (c + 1) * cell, (r + 1) * cell)))
    if not out:
        from . import styles
        out = styles._cells(root, cell)[:n]
    return out


def review_image(variants: list[Image.Image], tile: bool = False, pf=None) -> Image.Image:
    """Her inceleme zemini için bir satır: oyun boyutlarında (2x, 3x, 4x) çeşitler + varsa referans komşuları."""
    gap = 6
    rows = []
    for gname, rgb in GROUNDS.items():
        bg = tuple(int(c * 255) for c in rgb) + (255,)
        items = []
        if tile:
            t = Image.new("RGBA", (CELL * 3, CELL * 3))
            for yy in range(3):
                for xx in range(3):
                    t.alpha_composite(variants[(xx + yy) % len(variants)].convert("RGBA"), (xx * CELL, yy * CELL))
            items.append(t.resize((t.width * 2, t.height * 2), Image.NEAREST))
        else:
            first = variants[0].convert("RGBA")
            items.append(first.resize((CELL * 2, CELL * 2), Image.NEAREST))               # serpinti boyu
            items += [v.convert("RGBA").resize((CELL * 3, CELL * 3), Image.NEAREST) for v in variants[:6]]   # dekor boyu
            items.append(first.transpose(Image.FLIP_LEFT_RIGHT).resize((CELL * 3, CELL * 3), Image.NEAREST))  # aynalı
            items.append(first.resize((CELL * 4, CELL * 4), Image.NEAREST))               # ağaç boyu
            items += [n.resize((CELL * 3, CELL * 3), Image.NEAREST) for n in neighbours(3, pf)]  # referans komşular
        W = sum(i.width for i in items) + gap * (len(items) + 1)
        H = max(i.height for i in items) + 2 * gap + 10
        row = Image.new("RGBA", (W, H), bg)
        ImageDraw.Draw(row).text((gap, 1), gname, fill=(200, 200, 200, 255))
        x = gap
        for i in items:
            row.alpha_composite(i, (x, H - gap - i.height))
            x += i.width + gap
        rows.append(row)
    W = max(r.width for r in rows)
    out = Image.new("RGBA", (W, sum(r.height for r in rows)), (20, 12, 28, 255))
    y = 0
    for r in rows:
        out.alpha_composite(r, (0, y))
        y += r.height
    return out.resize((out.width * 2, out.height * 2), Image.NEAREST)


# --- Sayfa olarak dışa aktarma -------------------------------------------------------------------------------------

def export_root() -> Path:
    from .. import config
    p = config.documents_dir() / "Movix" / "Export"
    p.mkdir(parents=True, exist_ok=True)
    return p


def export_sheet(name: str, rows: list[tuple[str, list[Image.Image]]], dest: Path | None = None) -> dict:
    """Hücre sayfası: her satır bir tür, her sütun bir çeşit, hücre 16x16. Oyun motoru hücreyi (sayfa, sütun, satır)
    ile seçer; manifest her hücrenin türünü ve yerini listeler."""
    from .. import config
    slug = config.slug(name).replace("-", "_") or "movix"
    dest = dest or export_root()
    cols = max(len(v) for _n, v in rows)
    sheet = Image.new("RGBA", (cols * CELL, len(rows) * CELL), (0, 0, 0, 0))
    cells = []
    for r, (kind, imgs) in enumerate(rows):
        for c, im in enumerate(imgs):
            sheet.alpha_composite(im.convert("RGBA"), (c * CELL, r * CELL))
            cells.append({"kind": kind, "col": c, "row": r})
    png = dest / (slug + ".png")
    sheet.save(png)
    manifest = {"format": "movix.cells/1", "sheet": slug, "cell": CELL, "cells": cells}
    (dest / (slug + ".json")).write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    listing = ["%s: " % kind + ", ".join("(%d, %d)" % (c["col"], c["row"]) for c in cells if c["kind"] == kind)
               for kind, _imgs in rows]
    return {"png": str(png), "json": str(dest / (slug + ".json")), "manifest": manifest, "cells": "\n".join(listing),
            "sheet": sheet}


# --- Animasyonlu efektler (patlama, şimşek, mermi...) ---------------------------------------------------------------
# İyi bir darbe efektinin eğrisi (26x26, 7 kare, 15 fps örnek patlamadan): ilk kare tepe noktasının %4'ü, tepe 3. karede
# (%67 doluluk), son kare tepenin %29'u. Mermilerde motor yalnız sağa bakan satırı kullanır ve döndürür.
FX_START_MAX = 0.6       # tek seferlik efekt küçük başlamalı (ilk kare / tepe)
FX_END_MAX = 0.45        # ve sönerek bitmeli (son kare / tepe)
FX_SEAM = 2.5            # döngüde son->ilk farkı ortalama kare farkının bu katını aşmasın
FX_DURATION = (0.15, 1.2)


def _diff(a: Image.Image, b: Image.Image) -> float:
    pa, pb = a.convert("RGBA").load(), b.convert("RGBA").load()
    w, h = a.size
    return sum(1 for y in range(h) for x in range(w) if pa[x, y] != pb[x, y]) / (w * h)


def check_animation(frames: list[Image.Image], loop: bool, durations: list[float]) -> list[tuple[str, str, str]]:
    """Efekt animasyonu denetimi: [(seviye, yer, mesaj)]."""
    issues: list[tuple[str, str, str]] = []
    n = len(frames)
    counts = []
    for i, f in enumerate(frames):
        f = f.convert("RGBA")
        px = list(f.get_flattened_data())
        op = [p for p in px if p[3]]
        counts.append(len(op))
        where = "kare %d" % (i + 1)
        if any(0 < p[3] < 255 for p in px):
            issues.append((ERROR, where, "yarı saydam piksel var"))
        off = sum(1 for p in op if not _near_db16(p))
        if off:
            issues.append((ERROR, where, "%d piksel DB16 dışında" % off))
        if not op and (loop or 0 < i < n - 1):
            issues.append((ERROR, where, "boş kare animasyonun ortasında: efekt yanıp söner"))
    if n < 3:
        issues.append((WARN, "animasyon", "%d kare: efekt için en az 4-8 kare gerekir (iyi bir patlama ~7 kare)" % n))
        return issues
    peak = max(counts) or 1
    pk = counts.index(peak)
    if not loop:
        if counts[0] / peak > FX_START_MAX:
            issues.append((WARN, "kare 1", "efekt büyük başlıyor (tepenin %%%d'i): küçük bir çekirdekten büyüsün, darbe hissi "
                           "hazırlıktan gelir" % (100 * counts[0] / peak)))
        if counts[-1] / peak > FX_END_MAX:
            issues.append((WARN, "kare %d" % n, "efekt sönmeden bitiyor (son kare tepenin %%%d'i): son karelerde dağılıp "
                           "küçülsün, yoksa aniden kaybolur" % (100 * counts[-1] / peak)))
        if pk > n * 0.6:
            issues.append((NOTE, "zamanlama", "tepe noktası geç (kare %d/%d): darbe efektlerinde tepe ilk üçte birde olur" % (pk + 1, n)))
    steps = [_diff(frames[i], frames[i + 1]) for i in range(n - 1)]
    mean = sum(steps) / len(steps)
    same = [i + 2 for i, d in enumerate(steps) if d == 0]
    if same:
        issues.append((NOTE, "kare " + ",".join(map(str, same)), "bir önceki kareyle aynı: süreyi uzatmak için durations kullan"))
    if loop and mean:
        seam = _diff(frames[-1], frames[0])
        if seam > mean * FX_SEAM:
            issues.append((WARN, "döngü", "son kareden ilke geçiş sert (fark %.0f%%, ortalama %.0f%%): döngü takılır gibi görünür"
                           % (seam * 100, mean * 100)))
    if not loop:
        flips = sum(1 for i in range(1, n - 1) if (counts[i] - counts[i - 1]) * (counts[i + 1] - counts[i]) < 0
                    and min(abs(counts[i] - counts[i - 1]), abs(counts[i + 1] - counts[i])) > peak * 0.25)
        if flips >= 2:
            issues.append((WARN, "animasyon", "boyut %d kez büyüyüp küçülüyor: titrek görünür, tek bir büyüme-sönme eğrisi kullan" % flips))
    total = sum(durations)
    if not loop and not FX_DURATION[0] <= total <= FX_DURATION[1]:
        issues.append((NOTE, "zamanlama", "toplam %.2f sn; darbe efektleri genelde 0.3-0.6 sn" % total))
    f = frames[pk].convert("RGBA")
    body = [p for p in f.get_flattened_data() if p[3] and _rgb(snap("#%02x%02x%02x" % p[:3])) not in {_rgb(c) for c in BUILTIN['darks']}]
    if not body or sum(_lum(p) for p in body) / len(body) < LUM_MIN:
        issues.append((WARN, "kare %d" % (pk + 1), "tepe karesi çok koyu: koyu zeminde efekt görünmez"))
    return issues


FX_EYE_CHECKS = [
    "Tanınma: oyun hızında (GIF) ne olduğu hemen anlaşılıyor mu (patlama, şimşek, iyileşme...)?",
    "Zamanlama: hazırlık - tepe - sönme hissi var mı; tepe karesi yeterince güçlü mü?",
    "Zemin: iki inceleme zemininde de parlıyor mu, karakterlerin üstünde okunur mu?",
    "Uyum: referans efekt varsa onunla aynı oyundan gibi mi (renk, çizgi, piksel boyu)?",
    "Kare kare: tek tek karelerde kopuk, gürültülü ya da tuhaf bir kare var mı?",
]


def fx_report_text(issues: list, name: str) -> str:
    text = report_text(issues, name)
    head, _sep, _rest = text.partition("GÖZ KONTROLÜ")
    lines = [head.rstrip().replace("STİL KALİTE KONTROLÜ", "STİL EFEKT KONTROLÜ"),
             "GÖZ KONTROLÜ (inceleme görseline ve GIF'e bak, her birine evet/hayır de; hayır olanı düzeltip aynı adla tekrar çiz):"]
    lines += ["  %d. %s" % (i + 1, q) for i, q in enumerate(FX_EYE_CHECKS)]
    return "\n".join(lines)


def reference_effect(pf=None) -> list[Image.Image]:
    """Profilde referans efekt sayfası varsa kareleri (karşılaştırma için); yoksa boş."""
    raw = profile(pf).get("reference_effect")
    js = Path(raw) if raw else None
    if js is None or not js.exists():
        return []
    info = json.loads(js.read_text(encoding="utf-8"))
    fw, fh = info["frame_size"]
    with Image.open(js.with_suffix(".png")) as im:
        im = im.convert("RGBA")
        return [im.crop((i * fw, 0, (i + 1) * fw, fh)) for i in range(info["frames"])]


def fx_review_image(frames: list[Image.Image], scale: int = 3, pf=None) -> Image.Image:
    """Her inceleme zemininde karelerin şeridi; varsa altında referans efekt aynı ölçekte."""
    gap = 4
    strips = [("Movix", frames)]
    ref = reference_effect(pf)
    if ref:
        strips.append(("referans", ref))
    rows = []
    for gname, rgb in GROUNDS.items():
        bg = tuple(int(c * 255) for c in rgb) + (255,)
        for label, fr in strips:
            fw = max(f.width for f in fr)
            fh = max(f.height for f in fr)
            W = len(fr) * (fw * scale + gap) + gap
            row = Image.new("RGBA", (W, fh * scale + 14 + gap), bg)
            ImageDraw.Draw(row).text((gap, 1), "%s - %s" % (gname, label), fill=(200, 200, 200, 255))
            for i, f in enumerate(fr):
                big = f.convert("RGBA").resize((f.width * scale, f.height * scale), Image.NEAREST)
                row.alpha_composite(big, (gap + i * (fw * scale + gap), 12))
            rows.append(row)
    W = max(r.width for r in rows)
    out = Image.new("RGBA", (W, sum(r.height for r in rows)), (20, 12, 28, 255))
    y = 0
    for r in rows:
        out.alpha_composite(r, (0, y))
        y += r.height
    return out


def bp_durations(bp: dict) -> list[float]:
    n = bp.get("frames", 1)
    d = list(bp.get("durations") or [])
    if not d:
        d = [bp.get("frame_ms", 120) / 1000.0] * n
    return (d + [d[-1]] * n)[:n]


def export_effect(name: str, bp: dict, frames: list[Image.Image], dest: Path | None = None) -> dict:
    """Efekt sayfası (kind effect): tek satır kare, mermiler sağa bakar (motor döndürür) + JSON."""
    from .. import config
    from ..blender3d import sheet_format
    slug = config.slug(name).replace("-", "_") or "efekt"
    dest = dest or (export_root() / "effects")
    dest.mkdir(parents=True, exist_ok=True)
    fw = max(f.width for f in frames)
    fh = max(f.height for f in frames)
    res = max(fw, fh)
    stem = "%s_%d_three_quarter" % (slug, res)
    sheet = Image.new("RGBA", (fw * len(frames), fh), (0, 0, 0, 0))
    for i, f in enumerate(frames):
        sheet.alpha_composite(f.convert("RGBA"), (i * fw, 0))
    sheet.save(dest / (stem + ".png"))
    durs = [round(d, 4) for d in bp_durations(bp)]
    loop = bool(bp.get("loop"))
    pivot = bp.get("pivot") or [fw // 2, fh // 2]
    direction = "right" if loop else "front"
    info = {"format": sheet_format(), "kind": "effect", "effect": slug, "animation": slug, "source": "movix",
            "generator": "movix.pixstyle", "view": "three_quarter", "pitch": 30.0, "resolution": res,
            "fps": round(len(frames) / sum(durs), 3), "frames": len(frames), "durations": durs, "loop": loop,
            "directions": [direction], "frame_size": [fw, fh], "pivot": list(pivot), "ground_speed": 0.0,
            "velocity_px": {direction: [0.0, 0.0]}, "palette": "db16"}
    (dest / (stem + ".json")).write_text(json.dumps(info, indent=1), encoding="utf-8")
    return {"png": str(dest / (stem + ".png")), "json": str(dest / (stem + ".json")), "info": info, "sheet": sheet}
