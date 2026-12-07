"""Blender hattının kalite kontrolü: üretilen sheet'leri ölçer, kusurları bulur, Claude'a bakması için büyük bir inceleme
görseli hazırlar.

Üç katman:
1. Teknik (HATA): palet dışı renk, yarı saydam piksel, kopuk dış çizgi, boş kare, JSON ile PNG boyu uyuşmazlığı.
2. Ölçülen (UYARI): bir pozda renklerin kayması (gövde rengi kaybolup başka ton basıyor), kopuk piksel adaları,
   karelerde ani boy sıçraması, döngü dikişi, karakter boyu, spec'te eksikler (saldırı var ama elde silah yok).
3. Göz kontrolü (LİSTE): ölçülemeyenler; Claude inceleme görseline bakıp tek tek onaylar.
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw

from . import ANIMS, DB16, DIRS, OUTLINE, RAMPS, _rgb, boss_size
from .skeleton import PRESET_JOINTS

ERROR, WARN, NOTE = "HATA", "UYARI", "NOT"
_PAL = {_rgb(c) for c in DB16}
_OUT = _rgb(OUTLINE)
_HAND_JOINTS = {"elbow.R", "elbow.L"}

# Eşikler: 32 px 3/4 bakış oyun karakterlerinde (şövalye, nekromant) ölçüldü; onlar bunları geçiyor
COLOR_LOST = 0.35        # ana renk payı referansın bu oranının altına düşerse
COLOR_MIN_SHARE = 0.10   # sadece referansta en az bu payı olan renkler "ana renk" sayılır
SWAP_SHARE = 0.6         # kaybın en az bu kadarı rengin kendi gölge/ışık tonuna geçtiyse "ton kayması"
SWAP_FRAMES = 5          # bir animasyonda bu kadar karede ton kayması varsa uyarı, azsa not
STRAY_MAX = 6            # bundan küçük kopuk ada başıboş piksel sayılır (büyükleri mermi, efekt olabilir)
POP = 0.40               # döngüde ardışık iki karenin piksel sayısı farkı
HEIGHT_RANGE = (24, 46)  # dinlenme pozunda önden boy (px)
HEIGHT_BY_BODY = {"humanoid": HEIGHT_RANGE, "big": (38, 72), "quadruped": (16, 40), "flyer": (16, 48),
                  "custom": (12, 72)}


def _hex(c) -> str:
    return "#%02x%02x%02x" % tuple(c[:3])


def _frames(png: Path, info: dict) -> list[list[Image.Image]]:
    with Image.open(png) as src:
        im = src.convert("RGBA")
    fw, fh = info["frame_size"]
    n, d = info["frames"], len(info.get("directions") or DIRS)
    return [[im.crop((c * fw, r * fh, (c + 1) * fw, (r + 1) * fh)) for c in range(n)] for r in range(d)]


def _hist(f: Image.Image) -> tuple[dict, int]:
    """Dış çizgi hariç renk payları ve opak piksel sayısı."""
    counts: dict = {}
    total = 0
    for p in f.getdata():
        if not p[3]:
            continue
        total += 1
        if p[:3] == _OUT:
            continue
        counts[p[:3]] = counts.get(p[:3], 0) + 1
    body = sum(counts.values()) or 1
    return {k: v / body for k, v in counts.items()}, total


def _islands(f: Image.Image) -> list[int]:
    """Opak piksellerin bağlı parça boyları (8 komşu), büyükten küçüğe."""
    w, h = f.size
    px = f.load()
    seen = set()
    sizes = []
    for y in range(h):
        for x in range(w):
            if not px[x, y][3] or (x, y) in seen:
                continue
            stack, n = [(x, y)], 0
            seen.add((x, y))
            while stack:
                cx, cy = stack.pop()
                n += 1
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        nx, ny = cx + dx, cy + dy
                        if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in seen and px[nx, ny][3]:
                            seen.add((nx, ny))
                            stack.append((nx, ny))
            sizes.append(n)
    return sorted(sizes, reverse=True)


def _technical(f: Image.Image) -> list[str]:
    bad_col = bad_alpha = broken = 0
    w, h = f.size
    px = f.load()
    for y in range(h):
        for x in range(w):
            p = px[x, y]
            if p[3] not in (0, 255):
                bad_alpha += 1
            if not p[3]:
                continue
            if p[:3] not in _PAL:
                bad_col += 1
            # siluet kenarındaki her piksel dış çizgi rengi olmalı
            edge = any(not (0 <= x + dx < w and 0 <= y + dy < h) or not px[x + dx, y + dy][3]
                       for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
            if edge and p[:3] != _OUT:
                broken += 1
    out = []
    if bad_col:
        out.append("%d piksel paletin dışında" % bad_col)
    if bad_alpha:
        out.append("%d piksel yarı saydam" % bad_alpha)
    if broken:
        out.append("dış çizgide %d boşluk" % broken)
    return out


def _bbox_h(f: Image.Image) -> int:
    b = f.getbbox()
    return (b[3] - b[1]) if b else 0


def lint_spec(spec: dict | None, anims: list[str]) -> list[tuple[str, str, str]]:
    """Render'dan önce de çalışabilen spec kontrolleri: (seviye, yer, mesaj)."""
    out: list[tuple[str, str, str]] = []
    if not spec:
        return out
    parts = spec.get("parts") or []
    bt = str(spec.get("body_type") or "humanoid")
    if bt not in HEIGHT_BY_BODY:
        out.append((WARN, "spec", "bilinmeyen body_type %r: humanoid kullanıldı (%s)" % (bt, ", ".join(HEIGHT_BY_BODY))))
    if bt != "custom":
        lost = sorted({str(p.get("joint")) for p in parts if p.get("joint", "chest") not in PRESET_JOINTS.get(bt, PRESET_JOINTS["humanoid"])})
        if lost:
            out.append((WARN, "spec", "olmayan ekleme takılan parçalar çizilmedi: %s. Yeni eklem gerekiyorsa body_type custom kullan"
                        % ", ".join(lost)))
    if bt in ("humanoid", "big") and any(a in anims for a in ("heavy", "Heavy_Attack")) and             not any(p.get("joint") in _HAND_JOINTS for p in parts):
        out.append((WARN, "spec", "ağır vuruş var ama elde silah yok: elbow.R'ye balta/çekiç ekle (sap box [0.07,0.07,0.8] "
                                  "offset [0,-0.1,-0.5] rot [-25,0,0] + baş)"))
    if bt in ("humanoid", "big") and any(a in anims for a in ("shoot", "Bow_Shoot")) and             not any(p.get("joint") == "elbow.L" for p in parts):
        out.append((WARN, "spec", "yay atışı var ama sol elde yay yok: elbow.L'ye yay ekle (ör. box [0.05,0.06,0.7] "
                                  "offset [0,-0.06,-0.2])"))
    if bt in ("humanoid", "big") and any(a in anims for a in ("attack", "Sword_Attack")) and not any(p.get("joint") in _HAND_JOINTS for p in parts):
        out.append((WARN, "spec", "saldırı animasyonu var ama elde silah yok: elbow.R'ye bir silah parçası ekle "
                                  "(ör. kılıç box [0.07,0.07,0.62] offset [0,-0.13,-0.47] rot [-25,0,0])"))
    for p in parts:
        size = p.get("size") or []
        if size and min(float(v) for v in size) * max(float(v) for v in size) < 0.0025 and max(float(v) for v in size) < 0.12:
            out.append((WARN, "spec", "'%s' parçası 32 px'te görünmez kadar küçük" % p.get("name", "?")))
    colors = list((spec.get("colors") or {}).values()) + [p.get("color") for p in parts if p.get("color")]
    off = sorted({str(c).lower() for c in colors if str(c).lower() not in DB16})
    if off:
        out.append((WARN, "spec", "DB16 dışı renkler en yakına yuvarlanır: " + ", ".join(off)))
    if str((spec.get("colors") or {}).get("hair", "")).lower() == OUTLINE:
        out.append((WARN, "spec", "saç rengi dış çizgiyle aynı (#140c1c): saç siluetle birleşir"))
    return out


def check_folder(folder: Path, spec: dict | None = None) -> dict:
    """Bir karakter klasöründeki tüm *_three_quarter sheet'lerini denetler."""
    folder = Path(folder)
    if spec is None and (folder / "spec.json").exists():
        spec = json.loads((folder / "spec.json").read_text(encoding="utf-8"))
    sheets = []
    for js in sorted(folder.glob("*_three_quarter.json")):
        info = json.loads(js.read_text(encoding="utf-8"))
        png = js.with_suffix(".png")
        if png.exists():
            sheets.append((info, png))
    issues: list[tuple[str, str, str]] = []
    if not sheets:
        return {"folder": str(folder), "issues": [(ERROR, "klasör", "sheet bulunamadı")], "sheets": [], "stats": {}}

    names = {s[0]["animation"] for s in sheets}
    by_game = {v[0]: k for k, v in ANIMS.items()}
    issues += lint_spec(spec, [by_game.get(n, n) for n in names])

    loaded = {}
    for info, png in sheets:
        anim = info["animation"]
        with Image.open(png) as im:
            size = im.size
        fw, fh = info["frame_size"]
        n, d = info["frames"], len(info.get("directions") or DIRS)
        if size != (fw * n, fh * d):
            issues.append((ERROR, anim, "PNG boyu %s, JSON'a göre %s olmalı" % (size, (fw * n, fh * d))))
            continue
        px, py = info.get("pivot", [0, 0])
        if not 0 <= px <= fw or py < 0:     # aşağı taşması olağan: uçan yaratıkların pivotu yerdedir
            issues.append((ERROR, anim, "pivot %s karenin dışında" % [px, py]))
        if len(info.get("durations") or []) != n:
            issues.append((ERROR, anim, "süre sayısı kare sayısıyla uyuşmuyor"))
        loaded[anim] = (info, _frames(png, info))

    # referans: dinlenme pozunun ilk karesi (her yön için ayrı)
    ref_anim = "Idle_Loop" if "Idle_Loop" in loaded else next(iter(loaded), None)
    refs = {}
    if ref_anim:
        for r, row in enumerate(loaded[ref_anim][1]):
            refs[r] = _hist(row[0])

    stats = {}
    for anim, (info, rows) in loaded.items():
        dirs = info.get("directions") or DIRS
        tech: dict[str, list] = {}
        drift = []
        islands = []
        for r, row in enumerate(rows):
            for c, f in enumerate(row):
                where = "%s %s #%d" % (anim, dirs[r], c + 1)
                if not f.getbbox():
                    fade_out = not info.get("loop") and c == len(row) - 1
                    issues.append((NOTE if fade_out else ERROR, where, "boş kare" + (" (kaybolma sonu)" if fade_out else "")))
                    continue
                for msg in _technical(f):
                    tech.setdefault(msg.split(" ", 1)[1], []).append(where)
                hist, _total = _hist(f)
                ref_hist, _rt = refs.get(r, ({}, 0))
                for col, share in ref_hist.items():
                    now = hist.get(col, 0.0)
                    if share < COLOR_MIN_SHARE or now >= share * COLOR_LOST:
                        continue
                    # renk sadece kapanmışsa (arkadan, yerde yatarken) sorun yok; kendi tonuna dönmüşse ton kayması
                    tones = [_rgb(t) for t in RAMPS.get(_hex(col), ()) if _rgb(t) != col]
                    gains = {t: hist.get(t, 0.0) - ref_hist.get(t, 0.0) for t in tones}
                    t_best = max(gains, key=gains.get) if gains else None
                    if t_best is not None and gains[t_best] >= (share - now) * SWAP_SHARE:
                        drift.append((r, c, "%s yerine tonu %s basıyor (%d%% -> %d%%)"
                                      % (_hex(col), _hex(t_best), share * 100, now * 100)))
                isl = [n for n in _islands(f)[1:] if n < STRAY_MAX]
                if isl:
                    islands.append((where, len(isl), sum(isl)))
        for msg, wh in tech.items():
            issues.append((ERROR, anim, "%s: %s%s" % (msg, ", ".join(wh[:4]), " ..." if len(wh) > 4 else "")))
        if drift:
            frames = sorted({(r, c) for r, c, _m in drift})
            msgs = sorted({m for _r, _c, m in drift})
            issues.append((WARN if len(frames) >= SWAP_FRAMES else NOTE, anim, "ton kayması %d karede (%s): %s. Bu pozda ışık/gölge tonu ana rengi yutuyor"
                           % (len(frames), _where_list(frames, dirs), "; ".join(msgs[:4]))))
        if islands:
            issues.append((WARN, anim, "başıboş piksel %d karede (ör. %s: %d ada, %d px)"
                           % (len(islands), islands[0][0], islands[0][1], islands[0][2])))
        if info.get("loop"):
            pops = []
            for r, row in enumerate(rows):
                counts = [_hist(f)[1] for f in row]
                for c in range(len(counts)):
                    a, b = counts[c], counts[(c + 1) % len(counts)]
                    if max(a, b) and abs(a - b) / max(a, b) > POP:
                        pops.append("%s #%d->#%d" % (dirs[r], c + 1, (c + 1) % len(counts) + 1))
            if pops:
                issues.append((WARN, anim, "karede ani boy sıçraması: " + ", ".join(pops[:4])))
        stats[anim] = {"frames": info["frames"], "frame_size": info["frame_size"]}

    if ref_anim and spec is not None:     # boy kuralı bizim insansı gövdemiz için
        front = DIRS.index("front")
        h = _bbox_h(loaded[ref_anim][1][front][0])
        stats["height_px"] = h
        bt = str(spec.get("body_type") or "humanoid")
        stats["custom"] = bt == "custom"
        lo, hi = HEIGHT_BY_BODY.get(bt, HEIGHT_RANGE)
        boss = boss_size(spec)
        if boss:
            stats["boss"] = boss
            lo, hi = round(boss * 0.85), round(boss * 1.1)
            bt = "%d px boss" % boss
            if stats["custom"]:         # yayvan yaratıkta ölçü genişlikten gelir
                box = loaded[ref_anim][1][front][0].getbbox() or (0, 0, 0, 0)
                h = max(h, round((box[2] - box[0]) / 1.5))
        if not lo <= h <= hi:
            issues.append((WARN, ref_anim, "önden boy %d px; %s gövde için %d-%d px olmalı" % (h, bt, lo, hi)))
    if "Death01" in loaded:
        info, rows = loaded["Death01"]
        side = rows[DIRS.index("right")][-1].getbbox()
        if side and (side[3] - side[1]) > (side[2] - side[0]):
            issues.append((WARN, "Death01", "son karede yandan bakınca hâlâ ayakta duruyor; ölüm yerde yatarak bitmeli"))

    return {"folder": str(folder), "issues": issues, "sheets": [str(p) for _i, p in sheets], "stats": stats,
            "anims": sorted(loaded)}


def _where_list(frames, dirs) -> str:
    by_dir: dict = {}
    for r, c in frames:
        by_dir.setdefault(dirs[r], []).append(c + 1)
    return ", ".join("%s %s" % (d, "/".join("#%d" % c for c in cs)) for d, cs in list(by_dir.items())[:4]) + \
        (" ..." if len(by_dir) > 4 else "")


EYE_CHECKS = [
    "Silüet: karakter 32 px'te tanınıyor mu, 1-2 güçlü özelliği (şapka, boynuz, pelerin, büyük silah) her yönde görünüyor mu?",
    "Parçalar: her parça her yönde doğru yerde mi (arkadan bakınca pelerin, yandan bakınca silah)?",
    "Saldırı: silah elde ve vuruş karesinde açıkça görünüyor mu?",
    "Saç ve yüz: saç kafaya oturuyor mu (şapka gibi durmamalı), gözler önden görünüyor mu?",
    "Hareket: yürüyüşte bacaklar ve kollar zıt sallanıyor mu, hasar ve ölüm pozları doğal mı?",
    "Renk: gövde, bacak ve kafa birbirinden ayrılıyor mu, oyunun koyu zemininde okunuyor mu?",
]

BOSS_CHECKS = [
    "Boss boyu: büyük düz alanlar detayla bölünmüş mü (çatlak, zırh plakası, kemer, pençe), yüz okunuyor mu?",
    "Boss hareketleri: Roar, Enrage ve Ground_Slam pozları birbirinden ayırt ediliyor mu, yere çakmadan önceki uyarı belli mi?",
]

CUSTOM_CHECKS = [
    "Serbest iskelet: hiçbir parça gövdeden kopuk değil mi, sağ/sol eşler doğru yerde mi?",
    "Bacaklar: ayaklar yere basıyor, dizler doğru yöne bükülüyor mu; bacaksızsa kıvrılma akıcı mı?",
]


def eye_checks(stats: dict) -> list[str]:
    out = list(EYE_CHECKS)
    if stats.get("boss"):
        out[0] = out[0].replace("32 px'te ", "")
        out += BOSS_CHECKS
    if stats.get("custom"):
        out = [q for q in out if not q.startswith(("Saç", "Hareket"))] + CUSTOM_CHECKS
    return out


def report_text(rep: dict) -> str:
    errs = [i for i in rep["issues"] if i[0] == ERROR]
    warns = [i for i in rep["issues"] if i[0] == WARN]
    notes = [i for i in rep["issues"] if i[0] == NOTE]
    lines = ["KALİTE KONTROLÜ: %d hata, %d uyarı, %d not (%s)" % (len(errs), len(warns), len(notes), rep["folder"])]
    if rep.get("stats", {}).get("height_px"):
        lines.append("Önden boy: %d px" % rep["stats"]["height_px"])
    for lvl, where, msg in errs + warns + notes:
        lines.append("- [%s] %s: %s" % (lvl, where, msg))
    if not errs and not warns:
        lines.append("Ölçülen kontrollerin hepsi geçti." + (" Notlar küçük; istersen düzelt." if notes else ""))
    lines.append("GÖZ KONTROLÜ (inceleme görseline bakıp her birine evet/hayır de; hayır olanı düzeltip tekrar üret):")
    lines += ["  %d. %s" % (i + 1, q) for i, q in enumerate(eye_checks(rep.get("stats", {})))]
    return "\n".join(lines)


def is_clean(rep: dict) -> bool:
    """Hata ve uyarı yoksa temiz (notlar engel değil)."""
    return not any(i[0] in (ERROR, WARN) for i in rep["issues"])


def _anim_of(p: Path) -> str:
    """Heavy_Attack_96_three_quarter.json -> Heavy_Attack"""
    return p.name.split("_three_quarter")[0].rsplit("_", 1)[0]


def review_image(folder: Path, scale: int = 3, dirs=("front", "front_right", "right", "back")) -> Image.Image:
    """Tüm animasyonlar; her biri için önden, çapraz, yandan ve arkadan satırlar; etiketli, büyütülmüş."""
    folder = Path(folder)
    order = [v[0] for v in ANIMS.values()]
    blocks = []
    for js in sorted(folder.glob("*_three_quarter.json"),
                     key=lambda p: order.index(_anim_of(p)) if _anim_of(p) in order else 99):
        info = json.loads(js.read_text(encoding="utf-8"))
        rows = _frames(js.with_suffix(".png"), info)
        names = info.get("directions") or DIRS
        blocks.append((info["animation"], [rows[names.index(d)] for d in dirs if d in names], info["frame_size"]))
    if not blocks:
        return Image.new("RGBA", (8, 8), (40, 44, 52, 255))
    gap = 2
    W = max(len(r[0]) * (fs[0] + gap) for _n, r, fs in blocks) + 4
    H = sum(12 + len(r) * (fs[1] + gap) + 4 for _n, r, fs in blocks)
    if max(fs[1] for _n, _r, fs in blocks) > 110:      # boss sheet'leri zaten büyük
        scale = 1
    c = Image.new("RGBA", (W, H), (40, 44, 52, 255))
    d = ImageDraw.Draw(c)
    y = 0
    for name, rows, (fw, fh) in blocks:
        d.text((3, y + 1), name, fill=(220, 220, 220, 255))
        y += 12
        for row in rows:
            for i, f in enumerate(row):
                c.alpha_composite(f, (2 + i * (fw + gap), y))
            y += fh + gap
        y += 4
    return c.resize((W * scale, H * scale), Image.NEAREST)
