"""Varyant aileleri: aynı asset'in renk ailesi değişir, çizim aynı kalır (ateş/buz/zehir oku, elit/boss düşman...).

Her hazır ayar bir ya da birkaç kuraldır: hangi renkler değişir ("accent" = doygun renkler, ten hariç; "metal" = gri/beyaz
tonlar; "all" = dış çizgi hariç hepsi) ve yerlerine gelen koyu->açık rampa. Bir renk rampadaki yerini kendi parlaklığından
alır: rampada parlaklığı en yakın ton, kurala göre bir basamak koyu/açık (kareden kareye aynı sonuç). Tarz profili varsa rampa renkleri o paletteki en yakın renge oturur,
böylece db16 varyantları da DB16 içinde kalır. Dış çizgi hiç değişmez.
"""
from __future__ import annotations

import colorsys

from PIL import Image

GREYS = ["#140c1c", "#442434", "#4e4a4e", "#757161", "#8595a1", "#deeed6"]
PRESETS: dict[str, dict] = {
    "fire":   {"title": "Ateş",   "rules": [["accent", ["#442434", "#854c30", "#d04648", "#d27d2c", "#dad45e"]]]},
    "ice":    {"title": "Buz",    "rules": [["accent", ["#30346d", "#597dce", "#6dc2ca", "#deeed6"]]]},
    "poison": {"title": "Zehir",  "rules": [["accent", ["#442434", "#346524", "#6daa2c", "#dad45e"]]]},
    "holy":   {"title": "Kutsal", "rules": [["accent", ["#854c30", "#d27d2c", "#dad45e", "#deeed6"]]]},
    "shadow": {"title": "Gölge",  "rules": [["accent", ["#442434", "#30346d", "#4e4a4e", "#757161", "#8595a1"]],
                                            ["metal", ["#442434", "#30346d", "#4e4a4e", "#757161", "#8595a1"]]]},
    "elite":  {"title": "Elit",   "rules": [["metal", ["#442434", "#854c30", "#d27d2c", "#dad45e", "#deeed6"]]]},
    "boss":   {"title": "Boss",   "rules": [["accent", ["#442434", "#d04648", "#d27d2c", "#dad45e"]],
                                            ["metal", GREYS, -1]]},
}
TARGETS = ("accent", "metal", "all")



def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _lum(c) -> float:
    return (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) / 255


def normalize(spec, warn: list | None = None) -> dict | None:
    """Tarifteki "recolor": "fire" ya da {"preset": "fire"} ya da {"rules": [["accent", ["#..", ...]]]} -> kural listesi."""
    warn = warn if warn is not None else []
    if not spec:
        return None
    if isinstance(spec, dict) and spec.get("normalized"):
        return spec
    if isinstance(spec, str):
        spec = {"preset": spec}
    if not isinstance(spec, dict):
        warn.append("recolor must be a preset name or an object, ignored")
        return None
    rules = []
    if spec.get("preset"):
        p = PRESETS.get(str(spec["preset"]).lower())
        if p is None:
            warn.append("unknown recolor preset %r (%s), ignored" % (spec["preset"], ", ".join(PRESETS)))
            return None
        rules = [list(r) + [0] * (3 - len(r)) for r in p["rules"]]
        if spec.get("targets") in TARGETS and len(rules) == 1:
            rules[0][0] = spec["targets"]
    for r in spec.get("rules") or []:
        if (isinstance(r, (list, tuple)) and len(r) in (2, 3) and r[0] in TARGETS and isinstance(r[1], list)
                and 1 <= len(r[1]) <= 8 and all(isinstance(c, str) and c.startswith("#") and len(c) == 7 for c in r[1])):
            rules.append([r[0], list(r[1]), int(r[2]) if len(r) == 3 else 0])
        else:
            warn.append("recolor rule %r: needs [accent|metal|all, [\"#rrggbb\", ...], shift?], skipped" % (r,))
    if not rules:
        return None
    return {"preset": str(spec.get("preset") or "custom").lower(), "rules": rules, "normalized": True}


def classify(c, outline=None) -> str:
    """outline | skin | accent | metal"""
    if (outline is not None and tuple(c[:3]) == tuple(outline)) or _lum(c) < 0.08:
        return "outline"
    h, s, v = colorsys.rgb_to_hsv(c[0] / 255, c[1] / 255, c[2] / 255)
    if 0.02 <= h <= 0.11 and 0.15 <= s <= 0.40 and _lum(c) > 0.6:
        return "skin"
    return "accent" if s > 0.28 and v > 0.15 else "metal"


def mapping(colors, spec: dict, pf: dict | None = None, protect=()) -> dict:
    """Kaynak renk -> yeni renk (yalnız değişenler). protect: hiç değişmeyecek renkler (karakterin teni, gözleri)."""
    from . import pixstyle
    outline = _rgb(pf["outline"]) if pf else None
    keep = {_rgb(h) if isinstance(h, str) else tuple(h[:3]) for h in protect}
    out = {}
    for c in colors:
        kind = classify(c, outline)
        if kind == "outline" or tuple(c[:3]) in keep:
            continue
        for rule in spec["rules"]:
            target, ramp = rule[0], rule[1]
            shift = rule[2] if len(rule) > 2 else 0
            if target == kind or (target == "all" and kind in ("accent", "metal", "skin")):
                # parlaklık korunur (okunurluk değerden gelir): rampada parlaklığı en yakın ton, sonra kaydırma
                rp = sorted((_rgb(pixstyle.snap(h, pf) if pf else h) for h in ramp), key=_lum)
                i = min(range(len(rp)), key=lambda k: abs(_lum(rp[k]) - _lum(c)))
                out[tuple(c[:3])] = rp[max(0, min(len(rp) - 1, i + shift))]
                break
    return out


def apply(img: Image.Image, spec, pf: dict | None = None, protect=()) -> Image.Image:
    spec = normalize(spec)
    if not spec:
        return img
    im = img.convert("RGBA")
    cols = {p[:3] for p in im.get_flattened_data() if p[3] >= 128}
    m = mapping(cols, spec, pf, protect)
    if not m:
        return im
    out = im.copy()
    out.putdata([(m[p[:3]] + (p[3],)) if p[3] >= 128 and p[:3] in m else p for p in im.get_flattened_data()])
    return out


def apply_frames(frames, spec, pf: dict | None = None) -> list[Image.Image]:
    """Tüm karelerde aynı eşleme: önce bütün karelerin renkleri toplanır."""
    spec = normalize(spec)
    if not spec:
        return list(frames)
    frames = [f.convert("RGBA") for f in frames]
    cols = set()
    for f in frames:
        cols |= {p[:3] for p in f.get_flattened_data() if p[3] >= 128}
    m = mapping(cols, spec, pf)
    out = []
    for f in frames:
        g = f.copy()
        g.putdata([(m[p[:3]] + (p[3],)) if p[3] >= 128 and p[:3] in m else p for p in f.get_flattened_data()])
        out.append(g)
    return out


def changed_share(a: Image.Image, b: Image.Image) -> float:
    """Varyantta değişen opak piksel oranı: çok az değiştiyse varyant ayırt edilmez."""
    pa, pb = list(a.convert("RGBA").get_flattened_data()), list(b.convert("RGBA").get_flattened_data())
    op = [i for i, p in enumerate(pa) if p[3] >= 128]
    return sum(1 for i in op if pa[i][:3] != pb[i][:3]) / max(1, len(op))


def presets_text() -> str:
    def rule(r):
        return "%s -> %s%s" % (r[0], " ".join(r[1]), (" (one step darker)" if r[2] < 0 else " (one step lighter)")
                               if len(r) > 2 and r[2] else "")
    return "\n".join("%s (%s): %s" % (k, v["title"], "; ".join(rule(r) for r in v["rules"])) for k, v in PRESETS.items())
