"""Otomatik karo setleri (yol, su, toprak yaması, duvar): 16 karelik köşe tabanlı ("dual-grid") set.

Her karonun dört köşesi ya dolgu (yol/duvar) ya zemindir; index = TL*1 + TR*2 + BL*4 + BR*8. Bu 16 karo her şekli
(köşe, kıvrım, ada, koridor) dikişsiz kapatır. Oyunda karolar hücre köşelerine yarım hücre kaydırılmış ikinci bir
ızgaraya çizilir: her çizim karosu, altındaki 4 mantık hücresinin dolgu olup olmadığına bakarak indexini bulur.

mode "ground": dolgu düz zemin; kenarında dolgunun koyu tonuyla 1 px iç çizgi (yol kenarı, su kıyısı).
mode "wall":   dolgu duvarın üstü; açık kenar ışığı, güneye bakan kenarın altında tuğla çizgili ön yüz (3/4 bakış).
"""
from __future__ import annotations

import json
import random
from pathlib import Path

from PIL import Image

from . import pixstyle

BITS = {"TL": 1, "TR": 2, "BL": 4, "BR": 8}
MODES = ("ground", "wall")


def _rgb(h: str) -> tuple[int, int, int]:
    return pixstyle._rgb(h)


def _hex(c) -> str:
    return "#%02x%02x%02x" % tuple(int(v) for v in c[:3])


def _ramp(hexc: str, pf) -> tuple[str, str, str]:
    """(gölge, ana, ışık) hex; profil yoksa basit koyu/açık."""
    if pf:
        return tuple(_hex(c) for c in pixstyle.ramp(hexc, False, pf))
    r, g, b = _rgb(hexc)
    return _hex((r * 0.65, g * 0.65, b * 0.7)), hexc, _hex((min(255, r * 1.25 + 20), min(255, g * 1.25 + 20), min(255, b * 1.2 + 16)))


def _dist(a, b) -> float:
    return sum(abs(int(a[i]) - int(b[i])) for i in range(3))


def _hash(x: int, y: int, seed: int) -> float:
    n = (x * 374761393 + y * 668265263 + seed * 2147483647) & 0xFFFFFFFF
    n = (n ^ (n >> 13)) * 1274126177 & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFF) / 65535.0


def texture(hexc: str, size: int, seed: int = 0, pf=None, density: float = 0.14) -> Image.Image:
    """Bir renkten döşenebilir zemin dokusu: ana ton, seyrek koyu ve açık benekler (rampadan)."""
    sh, base, li = _ramp(hexc, pf)
    im = Image.new("RGBA", (size, size), _rgb(base) + (255,))
    px = im.load()
    rng = random.Random("tex-%s-%s" % (hexc, seed))
    for y in range(size):
        for x in range(size):
            r = rng.random()
            if r < density:
                px[x, y] = _rgb(sh) + (255,)
            elif r < density * 1.4:
                px[x, y] = _rgb(li) + (255,)
    return im


def main_color(im: Image.Image) -> str:
    counts: dict = {}
    for p in im.convert("RGBA").get_flattened_data():
        if p[3] >= 128:
            counts[p[:3]] = counts.get(p[:3], 0) + 1
    return _hex(max(counts.items(), key=lambda kv: kv[1])[0]) if counts else "#808080"


def _mask(idx: int, size: int, seed: int, rough: float) -> list[list[bool]]:
    tl, tr, bl, br = (idx >> 0) & 1, (idx >> 1) & 1, (idx >> 2) & 1, (idx >> 3) & 1
    out = []
    n = size - 1
    for y in range(size):
        v = y / n     # kenar sütun/satırı tam köşe değerinden: komşu karonun kenarıyla birebir aynı
        row = []
        for x in range(size):
            u = x / n
            val = tl * (1 - u) * (1 - v) + tr * u * (1 - v) + bl * (1 - u) * v + br * u * v
            # pürüz içeride; kenara yaklaştıkça söner (dikiş olmasın)
            fade = min(1.0, min(x, n - x, y, n - y) / 3)
            val += (_hash(x, y, seed) - 0.5) * rough * fade
            row.append(val >= 0.5)
        out.append(row)
    return out


def tile(idx: int, fill: Image.Image, base: Image.Image | None, mode: str = "ground", pf=None, seed: int = 0,
         rough: float = 0.16) -> Image.Image:
    size = fill.width
    m = _mask(idx, size, seed, rough)
    fc = main_color(fill)
    sh, _b, li = _ramp(fc, pf)
    out = (base.copy() if base is not None else Image.new("RGBA", (size, size), (0, 0, 0, 0))).convert("RGBA")
    po, pfill = out.load(), fill.convert("RGBA").load()

    def at(x, y):   # karo dışını en yakın kenar pikseliyle say: kenarda yapay çizgi çıkmasın
        return m[min(size - 1, max(0, y))][min(size - 1, max(0, x))]

    face_h = max(4, size * 5 // 16) if mode == "wall" else 0
    dark = _rgb(sh) + (255,)
    darker = _rgb(_ramp(sh, pf)[0]) + (255,)
    brick, mortar_base = dark, darker
    if mode == "wall" and base is not None and _dist(_rgb(main_color(base)), dark) < 40:
        # duvarın gölge tonu zeminle aynı: üst yüzey bir ton açılır, ön yüz duvarın kendi renginde tuğla olur
        # (açık üst > ön yüz > zemin; 3/4 bakışın klasik sıralaması)
        lift = {}
        for c in set(fill.convert("RGBA").get_flattened_data()):
            if c[3] >= 128:
                lift[c] = _rgb(_ramp(_hex(c), pf)[2]) + (255,)
        top = fill.convert("RGBA").copy()
        top.putdata([lift.get(c, c) for c in fill.convert("RGBA").get_flattened_data()])
        pfill = top.load()
        light = _rgb(_ramp(_hex(_rgb(_ramp(fc, pf)[2])), pf)[2]) + (255,)
        brick, mortar_base = _rgb(fc) + (255,), dark
    light = _rgb(li) + (255,)
    for y in range(size):
        for x in range(size):
            if m[y][x]:
                edge = any(not at(x + dx, y + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
                if edge and mode == "ground":
                    po[x, y] = dark
                elif edge and mode == "wall":
                    po[x, y] = light if not at(x, y - 1) or not at(x - 1, y) else dark
                else:
                    po[x, y] = pfill[x, y]
            elif face_h:
                d = next((k for k in range(1, face_h + 1) if y - k >= 0 and m[y - k][x]), 0)
                if d and all(not m[y - j][x] for j in range(1, d)):
                    # ön yüz: tuğla sıraları (2 px), sıra başına kaydırılmış derzler, en altta koyu taban
                    row = (d - 1) // 3
                    mortar = d % 3 == 0 or (x + row * 2) % 4 == 0
                    mortar_c = darker if d == face_h else mortar_base
                    po[x, y] = mortar_c if d == face_h or mortar else brick
    if pf:
        out = pixstyle.finish(out, pf)
    return out


def tileset(fill: Image.Image, base: Image.Image | None, mode: str = "ground", pf=None, seed: int = 0,
            rough: float = 0.16) -> list[Image.Image]:
    return [tile(i, fill, base, mode, pf, seed, rough) for i in range(16)]


def sheet(tiles: list[Image.Image], cols: int = 4) -> Image.Image:
    s = tiles[0].width
    im = Image.new("RGBA", (s * cols, s * ((len(tiles) + cols - 1) // cols)), (0, 0, 0, 0))
    for i, t in enumerate(tiles):
        im.alpha_composite(t, ((i % cols) * s, (i // cols) * s))
    return im


def demo_corners(w: int = 12, h: int = 8, seed: int = 0) -> list[list[int]]:
    """Örnek harita için köşe değerleri: büyük yumuşak lekeler + bir yatay koridor (her karo tipi çıksın)."""
    rng = random.Random("demo-%s" % seed)
    blobs = [(rng.uniform(1, w - 1), rng.uniform(1, h - 1), rng.uniform(1.6, 3.0)) for _ in range(3)]
    out = []
    for y in range(h + 1):
        row = []
        for x in range(w + 1):
            v = any((x - bx) ** 2 + (y - by) ** 2 < r * r for bx, by, r in blobs) or y == h // 2 and 1 <= x <= w - 2
            row.append(1 if v else 0)
        out.append(row)
    return out


def demo_map(tiles: list[Image.Image], base: Image.Image | None, corners: list[list[int]]) -> Image.Image:
    s = tiles[0].width
    h, w = len(corners) - 1, len(corners[0]) - 1
    im = Image.new("RGBA", (w * s, h * s), (20, 12, 28, 255))
    for y in range(h):
        for x in range(w):
            if base is not None:
                im.alpha_composite(base.convert("RGBA"), (x * s, y * s))
            idx = corners[y][x] * 1 + corners[y][x + 1] * 2 + corners[y + 1][x] * 4 + corners[y + 1][x + 1] * 8
            im.alpha_composite(tiles[idx], (x * s, y * s))
    return im


def check(tiles: list[Image.Image], fill: Image.Image, base: Image.Image | None, mode: str, pf=None) -> list[tuple[str, str, str]]:
    """Set denetimi: dolgu döşenebilir mi, dolgu zeminden ayrılıyor mu, karo kenarları komşusuyla uyuşuyor mu."""
    issues: list[tuple[str, str, str]] = []
    for lvl, msg in pixstyle._tile_checks(fill.convert("RGBA")):
        issues.append((lvl, "dolgu", msg))
    if base is not None:
        for lvl, msg in pixstyle._tile_checks(base.convert("RGBA")):
            issues.append((lvl, "zemin", msg))
        lf = pixstyle._lum(_rgb(main_color(fill)))
        lb = pixstyle._lum(_rgb(main_color(base)))
        if abs(lf - lb) < 0.06 and _dist(_rgb(main_color(fill)), _rgb(main_color(base))) < 90:
            issues.append((pixstyle.WARN, "kontrast", "dolgu ile zemin neredeyse aynı parlaklıkta (%.2f / %.2f): yol "
                                                     "zeminden ayrılmaz, birini aç ya da koyulaştır" % (lf, lb)))
    s = tiles[0].width
    bad = 0
    for i in range(16):   # yatay komşu: i'nin sağ köşeleri = j'nin sol köşeleri
        for j in range(16):
            if ((i >> 1) & 1) != (j & 1) or ((i >> 3) & 1) != ((j >> 2) & 1):
                continue
            a, b = tiles[i].load(), tiles[j].load()
            for y in range(s):
                if (a[s - 1, y][3] >= 128) != (b[0, y][3] >= 128):
                    bad += 1
                    break
    if bad:
        issues.append((pixstyle.WARN, "dikiş", "%d karo çiftinde kenar saydamlığı uyuşmuyor" % bad))
    if pf:
        for i, t in enumerate(tiles):
            m = pixstyle.metrics(t, pf)
            if m and (m["off"] or m["semi"]):
                issues.append((pixstyle.ERROR, "karo %d" % i, "palet dışı ya da yarı saydam piksel"))
    return issues


EYE_CHECKS = [
    "Örnek harita: yol/duvar şekilleri doğal mı, köşeler yuvarlak ve kenar çizgisi kesintisiz mi?",
    "Dikiş: karolar arasında çizgi, kayma ya da tekrar eden desen göze batıyor mu?",
    "Duvar: ön yüz hep güneyde mi, üst kenar ışığı sol üstten mi geliyor, duvar zeminden yükselmiş gibi mi?",
    "Oyun: bölümün zemin rengiyle (orman, mezarlık) uyumlu mu, karakterler üstünde okunuyor mu?",
]


def report_text(issues: list, name: str) -> str:
    errs = [i for i in issues if i[0] == pixstyle.ERROR]
    warns = [i for i in issues if i[0] == pixstyle.WARN]
    lines = ["AUTOTILE KONTROLÜ (%s): %d hata, %d uyarı" % (name, len(errs), len(warns))]
    lines += ["- [%s] %s: %s" % i for i in issues]
    if not errs and not warns:
        lines.append("Ölçülen kontrollerin hepsi geçti.")
    lines.append("GÖZ KONTROLÜ (örnek haritaya bak):")
    lines += ["  %d. %s" % (k + 1, q) for k, q in enumerate(EYE_CHECKS)]
    return "\n".join(lines)


def export(name: str, tiles: list[Image.Image], mode: str, cell: int, style: str | None) -> dict:
    from .. import config
    root = config.documents_dir() / "Movix" / "Autotiles"
    root.mkdir(parents=True, exist_ok=True)
    slug = config.slug(name).replace("-", "_")
    png = root / (slug + ".png")
    sheet(tiles).save(png)
    meta = {"format": "movix.autotile/1", "name": name, "mode": mode, "cell": cell, "style": style, "columns": 4,
            "tiles": 16, "layout": "dual-grid corners", "bits": BITS,
            "usage": "draw grid is offset by half a cell; for each draw tile read the 4 logic cells around its centre "
                     "(top-left, top-right, bottom-left, bottom-right), index = TL*1 + TR*2 + BL*4 + BR*8, "
                     "sheet column = index % 4, row = index // 4"}
    (root / (slug + ".json")).write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return {"png": str(png), "json": str(root / (slug + ".json"))}
