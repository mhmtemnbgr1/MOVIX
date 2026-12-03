"""Piksel çizim temeli: renk paletleri, çizim araçları, gölgelendirme ve dış hat.

Çizim sırasında piksellere renk değil "parça numarası" yazılır. Gölge/ışık ve dış hat en sonda, bitmiş resim
üzerinde hesaplanır. Böylece iskeletle döndürülen parçalar birleştirildikten sonra da tek parça gibi görünür.
"""
from __future__ import annotations

import colorsys

from PIL import Image

OUTLINE = (28, 20, 34, 255)


# --- Renk -------------------------------------------------------------------------------------

def hex2rgb(h: str) -> tuple:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _toward(h: float, target: float, amt: float) -> float:
    d = (target - h + 0.5) % 1.0 - 0.5
    return (h + max(-amt, min(amt, d))) % 1.0


def _hsv(h, s, v) -> tuple:
    r, g, b = colorsys.hsv_to_rgb(h, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return (round(r * 255), round(g * 255), round(b * 255), 255)


def ramp(color: str, darker: bool = False) -> tuple:
    """(gölge, ana, ışık). Gölge maviye/mora, ışık sarıya kayar (piksel sanatında 'hue shifting')."""
    r, g, b = [c / 255 for c in hex2rgb(color)]
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    if darker:
        h, s, v = _toward(h, 0.70, 0.02), s * 1.05 + 0.03, v * 0.78
    base = _hsv(h, s, v)
    shadow = _hsv(_toward(h, 0.70, 0.04), s * 1.08 + 0.06, v * 0.70)
    light = _hsv(_toward(h, 0.15, 0.03), s * 0.85, v * 1.18 + 0.06)
    return shadow, base, light


# --- Çizim ------------------------------------------------------------------------------------

class Painter:
    """Parça (renk) tanımlar ve şekil çizer. Pikseli nereye yazacağını alt sınıf belirler (put/clear)."""

    def __init__(self, parts: list | None = None) -> None:
        self.parts: list = parts if parts is not None else []

    def part(self, color: str, darker: bool = False, flat: bool = False) -> int:
        if flat:
            rgb = hex2rgb(color) + (255,)
            self.parts.append(((rgb, rgb, rgb), True))
        else:
            self.parts.append((ramp(color, darker), False))
        return len(self.parts) - 1

    def put(self, x: int, y: int, p: int) -> None:
        raise NotImplementedError

    def clear(self, x: int, y: int) -> None:
        raise NotImplementedError

    def rect(self, x0, y0, x1, y1, p) -> None:
        for y in range(min(y0, y1), max(y0, y1) + 1):
            for x in range(min(x0, x1), max(x0, x1) + 1):
                self.put(x, y, p)

    def round_rect(self, x0, y0, x1, y1, p) -> None:
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                if x in (x0, x1) and y in (y0, y1):
                    continue
                self.put(x, y, p)

    def ellipse(self, cx, cy, rx, ry, p) -> None:
        for y in range(cy - ry, cy + ry + 1):
            for x in range(cx - rx, cx + rx + 1):
                if ((x - cx) / (rx + 0.5)) ** 2 + ((y - cy) / (ry + 0.5)) ** 2 <= 1.0:
                    self.put(x, y, p)

    def line(self, x0, y0, x1, y1, p, w: int = 1) -> None:
        """Yatay fırçalı kalın çizgi."""
        n = max(abs(x1 - x0), abs(y1 - y0), 1)
        for i in range(n + 1):
            x = round(x0 + (x1 - x0) * i / n)
            y = round(y0 + (y1 - y0) * i / n)
            for dx in range(w):
                self.put(x - (w - 1) // 2 + dx, y, p)

    def poly(self, pts, p) -> None:
        xs = [q[0] for q in pts]
        ys = [q[1] for q in pts]
        for y in range(min(ys), max(ys) + 1):
            for x in range(min(xs), max(xs) + 1):
                if _inside(x + 0.5, y + 0.5, pts):
                    self.put(x, y, p)


def _inside(x, y, pts) -> bool:
    res = False
    j = len(pts) - 1
    for i in range(len(pts)):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            res = not res
        j = i
    return res


class Canvas(Painter):
    """Düz, tek katmanlı tuval (eşyalar ve tek parça çizimler için)."""

    def __init__(self, w: int, h: int, parts: list | None = None) -> None:
        super().__init__(parts)
        self.w, self.h = w, h
        self.px: dict[tuple, int] = {}

    def put(self, x, y, p) -> None:
        if 0 <= x < self.w and 0 <= y < self.h:
            self.px[(x, y)] = p

    def clear(self, x, y) -> None:
        self.px.pop((x, y), None)

    def image(self) -> Image.Image:
        return shade(self.px, self.parts, self.w, self.h)


# --- Gölgelendirme ----------------------------------------------------------------------------

def shade(px: dict, parts: list, w: int, h: int, outline: bool = True) -> Image.Image:
    """Parça haritasını resme çevirir: ışık sol üstten gelir, kenarlara gölge/ışık, dışa 1 px hat."""
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    put = img.putpixel
    get = px.get
    for (x, y), p in px.items():
        if not (0 <= x < w and 0 <= y < h):
            continue
        (shadow, base, light), flat = parts[p]
        if flat:
            put((x, y), base)
        elif get((x, y + 1)) != p or get((x + 1, y)) != p:
            put((x, y), shadow)
        elif get((x, y - 1)) != p or get((x - 1, y)) != p:
            put((x, y), light)
        else:
            put((x, y), base)
    if outline:
        for y in range(h):
            for x in range(w):
                if (x, y) not in px and any((x + dx, y + dy) in px
                                            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                    put((x, y), OUTLINE)
    return img


def on_bg(im: Image.Image, bg=(46, 52, 64)) -> Image.Image:
    base = Image.new("RGBA", im.size, bg + (255,))
    base.alpha_composite(im)
    return base.convert("RGB")
