"""Tarz profilleri: bir oyunun görsel kurallarını o oyunun kendi asset'lerinden ölçer.

    styles.measure("benim_oyun", Path("oyun/assets/tiles"), cell=16)
    -> palet (asset'lerde gerçekten kullanılan renkler), dış çizgi rengi, koyu tonlar, her renk için gölge/ışık rampası
       ve kontrol eşikleri (doluluk, taban, renk sayısı, gürültü, açık kenar, parlaklık, koyu oranı).

Tarifte "style": "<profil adı>" yazınca blueprint motoru rengi o paletle kilitler, rampaları kullanır, hücreyi o boyda
çizer; kalite kontrolü de o oyunun ölçülmüş aralıklarıyla çalışır. Yerleşik profil db16'dır (pixstyle.BUILTIN).
"""
from __future__ import annotations

import colorsys
import json
from pathlib import Path

from PIL import Image

from . import pixstyle

MAX_COLORS = 32
MAX_CELLS = 3000


def _dir() -> Path:
    from .. import config
    p = config.documents_dir() / "Movix" / "Library" / "styles"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _key(name: str) -> str:
    from .. import config
    return config.slug(name).replace("-", "_")


def get(name: str) -> dict | None:
    if not name:
        return None
    if _key(name) == pixstyle.STYLE:
        return pixstyle.BUILTIN
    f = _dir() / (_key(name) + ".json")
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
    return None


def all_styles() -> dict[str, dict]:
    out = {pixstyle.STYLE: pixstyle.BUILTIN}
    for f in sorted(_dir().glob("*.json")):
        try:
            out[f.stem] = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return out


def _hex(c) -> str:
    return "#%02x%02x%02x" % tuple(c[:3])


def _cells(folder: Path, cell: int) -> list[Image.Image]:
    """Klasördeki PNG'leri hücrelere böler; boş hücreleri atar."""
    out: list[Image.Image] = []
    files = sorted(Path(folder).rglob("*.png")) if Path(folder).is_dir() else [Path(folder)]
    for f in files:
        try:
            with Image.open(f) as im:
                im = im.convert("RGBA")
        except OSError:
            continue
        for y in range(0, im.height - cell + 1, cell):
            for x in range(0, im.width - cell + 1, cell):
                c = im.crop((x, y, x + cell, y + cell))
                if c.getbbox():
                    out.append(c)
                    if len(out) >= MAX_CELLS:
                        return out
    return out


def _palette(cells: list[Image.Image]) -> list[str]:
    """Pikselin %99'unu kapsayan renkler; birbirine çok yakın olanlar birleşir."""
    counts: dict = {}
    for c in cells:
        for p in c.get_flattened_data():
            if p[3] >= 128:
                counts[p[:3]] = counts.get(p[:3], 0) + 1
    total = sum(counts.values()) or 1
    keep: list[tuple] = []
    acc = 0
    for col, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        if acc / total > 0.99 or len(keep) >= MAX_COLORS:
            break
        acc += n
        if all(sum(abs(col[i] - k[i]) for i in range(3)) > 12 for k in keep):
            keep.append(col)
    return [_hex(c) for c in keep]


def _ramps(palette: list[str], outline: str) -> dict[str, list[str]]:
    """Her renk için paletteki en uygun koyu (gölge) ve açık (ışık) komşu: ton yakın, parlaklık bir basamak öte."""
    info = {}
    for h in palette:
        r, g, b = pixstyle._rgb(h)
        hh, ss, vv = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        info[h] = (hh, ss, pixstyle._lum((r, g, b)))

    def pick(h, darker):
        hh, ss, ll = info[h]
        best, score = h, 1e9
        for o, (oh, os_, ol) in info.items():
            step = (ll - ol) if darker else (ol - ll)
            if o == h or step < 0.06:
                continue
            dh = min(abs(hh - oh), 1 - abs(hh - oh)) if ss > 0.15 and os_ > 0.15 else 0.0
            s = abs(step - 0.18) * 2 + dh * 1.5 + abs(ss - os_) * 0.5
            if s < score:
                best, score = o, s
        return best
    return {h: [pick(h, True), pick(h, False)] for h in palette}


def _rng(vals: list[float], lo_q: float = 0.0, hi_q: float = 1.0) -> tuple[float, float]:
    s = sorted(vals)
    return s[int(lo_q * (len(s) - 1))], s[int(hi_q * (len(s) - 1))]


def measure(name: str, folder: Path, cell: int = 16, title: str = "") -> dict:
    """Bir oyunun asset klasöründen tarz profili çıkarır ve kaydeder."""
    cells = _cells(Path(folder), cell)
    if len(cells) < 5:
        raise ValueError("%s içinde %dx%d boyunda en az 5 dolu hücre bulunamadı" % (folder, cell, cell))
    palette = _palette(cells)
    rim_counts: dict = {}
    for c in cells:
        px = c.load()
        for y in range(cell):
            for x in range(cell):
                if px[x, y][3] < 128:
                    continue
                if any(not (0 <= x + dx < cell and 0 <= y + dy < cell) or px[x + dx, y + dy][3] < 128
                       for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                    rim_counts[px[x, y][:3]] = rim_counts.get(px[x, y][:3], 0) + 1
    outline = _hex(max(rim_counts.items(), key=lambda kv: kv[1])[0]) if rim_counts else palette[0]
    pf = {"name": _key(name), "title": title or name, "cell": cell, "theme": None, "palette": palette,
          "outline": pixstyle.snap(outline, {"palette": palette}) if palette else outline,
          "darks": [h for h in palette if pixstyle._lum(pixstyle._rgb(h)) < 0.3] or [palette[0]],
          "source": str(folder), "cells": len(cells)}
    pf["ramps"] = _ramps(palette, pf["outline"])
    pf["thresholds"] = pixstyle.BUILTIN["thresholds"]     # ölçmeden önce geçici; metrics eşik kullanmaz
    ms = [m for m in (pixstyle.metrics(c, pf) for c in cells) if m]
    f = _rng([m["fill"] for m in ms], 0.02)
    bt = _rng([m["bottom"] for m in ms], 0.05)
    co = _rng([m["colors"] for m in ms], 0, 0.98)
    no = _rng([m["noise"] for m in ms], 0, 0.98)
    lr = _rng([m["light_rim"] for m in ms], 0, 0.95)
    lu = _rng([m["lum"] for m in ms if m["lum"] > 0], 0.03)
    dk = _rng([m["dark"] for m in ms], 0, 0.98)
    pf["thresholds"] = {"fill_min": round(max(0.04, f[0] * 0.85), 3), "bottom_min": int(bt[0]),
                        "colors_max": int(co[1]) + 1, "noise_max": int(no[1]) + 5,
                        "light_rim_max": round(min(1.0, lr[1] + 0.06), 3), "lum_min": round(lu[0] * 0.75, 3),
                        "dark_max": round(min(0.98, dk[1] + 0.02), 3)}
    pf["measured"] = {"fill": [round(f[0], 3), round(max(m["fill"] for m in ms), 3)], "bottom": list(bt),
                      "colors": list(co), "noise": list(no), "light_rim": [round(v, 3) for v in lr],
                      "lum": [round(v, 3) for v in lu], "dark": [round(v, 3) for v in dk]}
    (_dir() / (pf["name"] + ".json")).write_text(json.dumps(pf, ensure_ascii=False, indent=1), encoding="utf-8")
    return pf


def swatch(pf: dict, size: int = 18) -> Image.Image:
    """Palet ve rampa önizlemesi: her satır gölge - ana - ışık."""
    pal = pf["palette"]
    im = Image.new("RGBA", (size * 3 + 4, size * len(pal)), (20, 12, 28, 255))
    for i, h in enumerate(pal):
        sh, li = pf["ramps"].get(h, [h, h])
        for j, c in enumerate((sh, h, li)):
            im.paste(pixstyle._rgb(c) + (255,), (j * (size + 2), i * size, j * (size + 2) + size, (i + 1) * size - 1))
    return im


def summary(pf: dict) -> str:
    t = pf["thresholds"]
    lines = ["STYLE PROFILE %s (%s): cell %dx%d, %d colours, outline %s" % (pf["name"], pf.get("title", ""), pf["cell"],
                                                                         pf["cell"], len(pf["palette"]), pf["outline"]),
             "palette: " + " ".join(pf["palette"]),
             "thresholds: " + ", ".join("%s %s" % kv for kv in t.items())]
    if pf.get("measured"):
        lines.append("measured on %d cells of %s: " % (pf.get("cells", 0), pf.get("source", "")) +
                     ", ".join("%s %s-%s" % (k, v[0], v[1]) for k, v in pf["measured"].items()))
    return "\n".join(lines)
