"""Parallax arka plan üretici: temaya göre gökyüzü, gök cisimleri, bulut, uzak dağ, orta tepe, yakın silüet ve zemin.

Her katman ayrı şeffaf PNG'dir ve yatayda dikişsizdir (oyunda sonsuz kaydırılabilir). Uzak katmanlar yavaş,
yakınlar hızlı kaydırılır; önerilen hızlar background.json içine yazılır.

    layers = backgrounds.make("snow", seed=4, time="night")
    layers["_composite"].save("bg.png")
"""
from __future__ import annotations

import colorsys
import json
import math
import random
from pathlib import Path

from PIL import Image

from . import themes
from .canvas import hex2rgb

TIMES = ["day", "dusk", "night"]
# katman adı -> önerilen parallax hızı (1 = kamera ile aynı)
PARALLAX = {"sky": 0.0, "celestial": 0.05, "clouds": 0.15, "far": 0.25, "mid": 0.45, "near": 0.7, "ground": 1.0}
ORDER = list(PARALLAX)


def _rgb(h: str) -> tuple:
    return hex2rgb(h) + (255,)


def _mix(a: tuple, b: tuple, t: float) -> tuple:
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3)) + (255,)


def _adjust(c: tuple, v: float = 1.0, s: float = 1.0, hue_to: float | None = None, amt: float = 0.0) -> tuple:
    h, ss, vv = colorsys.rgb_to_hsv(*(x / 255 for x in c[:3]))
    if hue_to is not None:
        d = (hue_to - h + 0.5) % 1 - 0.5
        h = (h + max(-amt, min(amt, d))) % 1
    r, g, b = colorsys.hsv_to_rgb(h, max(0, min(1, ss * s)), max(0, min(1, vv * v)))
    return (round(r * 255), round(g * 255), round(b * 255), 255)


def _time_tint(c: tuple, time: str) -> tuple:
    if time == "dusk":
        return _adjust(c, 0.85, 1.1, 0.05, 0.06)
    if time == "night":
        return _adjust(c, 0.45, 0.8, 0.67, 0.12)
    return c


class _Periodic:
    """Yatayda periyodik (dikişsiz) 1B gürültü: tam sayı frekanslı sinüslerin toplamı."""

    def __init__(self, rng: random.Random, width: int, octaves: int = 5, base: int = 2) -> None:
        self.w = width
        self.waves = [(base * (2 ** k) + rng.randint(0, base), rng.uniform(0, 2 * math.pi), 0.55 ** k) for k in range(octaves)]
        self.norm = sum(a for _f, _p, a in self.waves)

    def __call__(self, x: float) -> float:
        return sum(a * math.sin(2 * math.pi * f * x / self.w + p) for f, p, a in self.waves) / self.norm  # -1..1


def _ridge(img: Image.Image, color: tuple, base_y: float, amp: float, rng, octaves=5, base=2, rim: tuple | None = None,
           sharp: bool = False) -> list[int]:
    W, H = img.size
    n = _Periodic(rng, W, octaves, base)
    tops = []
    for x in range(W):
        v = n(x)
        if sharp:
            v = 1 - 2 * abs(v)
        top = int(base_y - amp * v)
        tops.append(top)
        for y in range(max(0, top), H):
            img.putpixel((x, y), color)
        if rim and 0 <= top < H:
            img.putpixel((x, top), rim)
    return tops


def make(theme=None, seed: int = 0, time: str = "day", width: int = 320, height: int = 180,
         feature: str | None = None) -> dict[str, Image.Image]:
    """Katmanları üretir: {'sky': ..., 'celestial': ..., ..., '_composite': hepsi üst üste}."""
    th = themes.get(theme)
    time = time if time in TIMES else "day"
    feature = feature if feature in themes.FEATURES else th.get("feature", "round")
    W, H = max(64, min(1024, int(width))), max(48, min(512, int(height)))
    rng = random.Random("bg-%s-%s-%s" % (th.get("name"), seed, time))
    tint = lambda h: _time_tint(_rgb(h), time)  # noqa: E731
    L: dict[str, Image.Image] = {k: Image.new("RGBA", (W, H), (0, 0, 0, 0)) for k in ORDER}
    underground = feature in ("crystal", "pillar")

    # Gökyüzü: dithered bant gradyanı
    top, bot = _rgb(th["sky_top"]), _rgb(th["sky_bottom"])
    if time == "dusk":
        top, bot = _adjust(top, 0.7, 1.0, 0.75, 0.1), _mix(bot, (255, 150, 90), 0.55)
    elif time == "night":
        top, bot = _adjust(top, 0.25, 0.9, 0.67, 0.2), _adjust(bot, 0.35, 0.9, 0.67, 0.2)
    steps = 7
    bands = [_mix(top, bot, s / (steps - 1)) for s in range(steps)]
    horizon = int(H * 0.72)
    for y in range(H):
        t = min(1.0, y / horizon) * (steps - 1)
        lo = int(t)
        for x in range(W):
            k = lo + (1 if t - lo > (0.25 if (x + y) % 2 else 0.75) else 0)
            L["sky"].putpixel((x, y), bands[min(steps - 1, k)])

    # Gök cisimleri
    cel = L["celestial"]
    if not underground:
        if time == "night":
            for _ in range(W * H // 180):
                x, y = rng.randrange(W), rng.randrange(int(H * 0.6))
                c = (255, 255, 255, 255) if rng.random() < 0.3 else (200, 210, 255, 200)
                cel.putpixel((x, y), c)
            _disc(cel, rng.randint(W // 6, W - W // 6), rng.randint(H // 8, H // 4), max(5, H // 22), (240, 240, 220, 255),
                  crescent=rng.random() < 0.5)
        else:
            sun = (255, 236, 160, 255) if time == "day" else (255, 170, 90, 255)
            _disc(cel, rng.randint(W // 6, W - W // 6), int(H * (0.18 if time == "day" else 0.5)), max(6, H // 16), sun)
    else:   # mağara: tavandan sarkıtlar
        _ceiling(cel, _time_tint(_adjust(_rgb(th["far"]), 0.7), "day"), rng)

    # Bulutlar (yatayda sarar)
    if not underground:
        cc = tint(th["cloud"])
        shadow = _adjust(cc, 0.85, 1.1, 0.67, 0.05)
        for _ in range(rng.randint(3, 6)):
            cx, cy = rng.randrange(W), rng.randint(H // 12, H // 3)
            for _b in range(rng.randint(3, 6)):
                bx, by = cx + rng.randint(-18, 18), cy + rng.randint(-3, 3)
                rx, ry = rng.randint(6, 14), rng.randint(3, 6)
                _blob(L["clouds"], bx, by, rx, ry, cc, shadow)

    # Dağ ve tepeler
    far_c = _mix(tint(th["far"]), bands[-1], 0.35)
    mid_c = tint(th["mid"])
    _ridge(L["far"], far_c, H * 0.55, H * 0.16, rng, 5, 2, _adjust(far_c, 1.12), sharp=feature in ("pine", "spike", "dead", "crystal"))
    mid_tops = _ridge(L["mid"], mid_c, H * 0.68, H * 0.08, rng, 4, 1, _adjust(mid_c, 1.15))

    # Yakın silüetler (ağaçlar, kaktüsler, mezar taşları, binalar...)
    near_c = tint(th["near"])
    near = L["near"]
    base_y = int(H * 0.82)
    if feature != "none":
        x = rng.randint(0, 10)
        while x < W:
            hgt = rng.randint(H // 10, H // 5)
            _silhouette(near, feature, x, base_y + rng.randint(-2, 3), hgt, near_c, rng)
            x += rng.randint(8, 22) if feature not in ("building", "tomb", "pillar") else rng.randint(14, 30)
    for x in range(W):
        for y in range(base_y, min(H, base_y + 6)):
            near.putpixel((x, y), near_c)

    # Zemin
    g1, g2 = tint(th["ground"]), tint(th["grass"] if not underground else th["ground2"])
    gn = _Periodic(rng, W, 3, 3)
    gy = int(H * 0.86)
    for x in range(W):
        top_y = gy + int(2 * gn(x))
        for y in range(top_y, H):
            c = g2 if y < top_y + 3 else g1
            if y >= top_y + 3 and (x * 7 + y * 13 + seed) % 23 == 0:
                c = _adjust(g1, 0.85)
            L["ground"].putpixel((x, y), c)
        L["ground"].putpixel((x, top_y), _adjust(g2, 1.15))

    comp = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    for k in ORDER:
        comp.alpha_composite(L[k])
    L["_composite"] = comp
    _ = mid_tops
    return L


def _disc(img, cx, cy, r, c, crescent=False) -> None:
    W, H = img.size
    for y in range(cy - r, cy + r + 1):
        for x in range(cx - r, cx + r + 1):
            if (x - cx) ** 2 + (y - cy) ** 2 <= r * r and 0 <= y < H:
                if crescent and (x - cx - r // 2) ** 2 + (y - cy + r // 3) ** 2 <= r * r:
                    continue
                img.putpixel((x % W, y), c)


def _blob(img, cx, cy, rx, ry, c, shadow) -> None:
    W, H = img.size
    for y in range(cy - ry, cy + ry + 1):
        for x in range(cx - rx, cx + rx + 1):
            if ((x - cx) / (rx + 0.5)) ** 2 + ((y - cy) / (ry + 0.5)) ** 2 <= 1 and 0 <= y < H:
                img.putpixel((x % W, y), shadow if y > cy + ry // 2 else c)


def _ceiling(img, c, rng) -> None:
    W, H = img.size
    n = _Periodic(rng, W, 4, 3)
    for x in range(W):
        depth = int(H * 0.08 + H * 0.05 * n(x))
        for y in range(0, max(0, depth)):
            img.putpixel((x, y), c)
    x = 0
    while x < W:
        length = rng.randint(H // 12, H // 4)
        w = rng.randint(2, 4)
        for k in range(length):
            half = max(0, int(w * (1 - k / length)))
            for dx in range(-half, half + 1):
                img.putpixel(((x + dx) % W, min(H - 1, int(H * 0.06) + k)), c)
        x += rng.randint(10, 30)


def _silhouette(img, kind, x, base, hgt, c, rng) -> None:
    W, H = img.size

    def put(px, py):
        if 0 <= py < H:
            img.putpixel((px % W, py), c)

    def tri(cx, top, bottom, half):
        for y in range(top, bottom + 1):
            hw = int(half * (y - top) / max(1, bottom - top))
            for dx in range(-hw, hw + 1):
                put(cx + dx, y)

    def ell(cx, cy, rx, ry):
        for y in range(cy - ry, cy + ry + 1):
            for xx in range(cx - rx, cx + rx + 1):
                if ((xx - cx) / (rx + 0.5)) ** 2 + ((y - cy) / (ry + 0.5)) ** 2 <= 1:
                    put(xx, y)

    def rect(x0, y0, x1, y1):
        for y in range(y0, y1 + 1):
            for xx in range(x0, x1 + 1):
                put(xx, y)

    top = base - hgt
    if kind == "pine":
        rect(x, base - 3, x, base)
        for k in range(3):
            tri(x, top + k * hgt // 4, top + hgt // 2 + k * hgt // 5, hgt // 5 + k * 2)
    elif kind == "round":
        rect(x - 1, base - hgt // 2, x, base)
        ell(x, top + hgt // 3, hgt // 3, hgt // 3)
        ell(x + hgt // 5, top + hgt // 2, hgt // 4, hgt // 4)
    elif kind == "cactus":
        rect(x - 1, top, x + 1, base)
        if rng.random() < 0.8:
            rect(x - 4, top + hgt // 3, x - 3, top + hgt // 2 + 2)
            rect(x - 3, top + hgt // 2 + 1, x - 1, top + hgt // 2 + 2)
        if rng.random() < 0.8:
            rect(x + 3, top + hgt // 4, x + 4, top + hgt // 2)
            rect(x + 1, top + hgt // 2 - 1, x + 3, top + hgt // 2)
    elif kind == "palm":
        lean = rng.choice((-1, 1))
        for k in range(hgt):
            put(x + lean * (k * k) // (hgt * 3), base - k)
            put(x + 1 + lean * (k * k) // (hgt * 3), base - k)
        tx = x + lean * (hgt - 1) ** 2 // (hgt * 3)
        ln = max(4, hgt // 3)
        for d, lift in ((-1, 2), (1, 2), (-1, 0), (1, 0), (0, 3)):   # sarkan yapraklar: tepeden dışa ve aşağı
            for r in range(ln if d else 3):
                yy = top - lift + (r * r) // max(1, ln) - (r // 3 if lift else 0)
                put(tx + d * r, yy)
                put(tx + d * r, yy + 1)
        ell(tx, top, 1, 1)
    elif kind == "dead":
        rect(x, top + hgt // 4, x + 1, base)
        for k in range(rng.randint(2, 4)):
            yy = top + hgt // 4 + k * hgt // 6
            d = rng.choice((-1, 1))
            for s in range(hgt // 4):
                put(x + d * s, yy - s // 2)
    elif kind == "tomb":
        h2 = max(4, hgt // 2)
        rect(x - 2, base - h2, x + 2, base)
        ell(x, base - h2, 2, 2)
        if rng.random() < 0.4:
            rect(x - 1, base - h2 - 6, x + 1, base - h2 - 4)
            rect(x, base - h2 - 8, x, base - h2 - 2)
    elif kind == "pillar":
        rect(x - 2, top, x + 2, base)
        rect(x - 3, top, x + 3, top + 1)
        rect(x - 3, base - 1, x + 3, base)
    elif kind == "crystal":
        for k in range(rng.randint(1, 3)):
            cx = x + rng.randint(-3, 3)
            tri(cx, top + rng.randint(0, hgt // 2), base, rng.randint(2, 3))
    elif kind == "spike":
        tri(x, top, base, rng.randint(3, 6))
    elif kind == "lollipop":
        rect(x, top + hgt // 3, x, base)
        ell(x, top + hgt // 4, hgt // 4, hgt // 4)
    elif kind == "building":
        bw = rng.randint(6, 12)
        rect(x, top - hgt // 2, x + bw, base)
        if rng.random() < 0.4:
            rect(x + bw // 2, top - hgt // 2 - 4, x + bw // 2, top - hgt // 2)
    elif kind == "coral":
        rect(x, top + hgt // 3, x + 1, base)
        for k in range(3):
            d = (k - 1) * 3
            rect(x + d, top + k * 2, x + d + 1, top + hgt // 3 + 1)


def export(folder: Path, theme=None, seed: int = 0, time: str = "day", width: int = 320, height: int = 180,
           feature: str | None = None, scale: int = 3) -> dict:
    """Katmanları ve birleşik resmi klasöre kaydeder, background.json ile parallax hızlarını yazar."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    L = make(theme, seed, time, width, height, feature)
    files = {}
    for k, name in enumerate(ORDER):
        p = folder / ("%d_%s.png" % (k, name))
        L[name].save(p)
        files[name] = p.name
    comp = L["_composite"]
    comp.save(folder / "composite.png")
    comp.resize((comp.width * scale, comp.height * scale), Image.NEAREST).save(folder / ("composite_x%d.png" % scale))
    meta = {"theme": theme if isinstance(theme, str) else "custom", "seed": seed, "time": time, "size": [comp.width, comp.height],
            "layers": [{"name": n, "file": files[n], "parallax": PARALLAX[n]} for n in ORDER],
            "note": "Each layer tiles horizontally. Scroll layer x by camera_x * parallax."}
    (folder / "background.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return {"folder": str(folder), "composite": str(folder / "composite.png"), "meta": meta}
