"""2B iskelet (rig): kemikler, kemiklere bağlı piksel katmanları ve pozdan kare üretimi.

Her katman bir kemiğe bağlıdır ve dinlenme pozunda çizilir. Bir poz her kemiğe (açı, dx, dy) verir; açı derece
cinsindendir ve pozitif açı ekranda saat yönünün TERSİNE döndürür (aşağı sarkan bir uzvun ucu ileri = sağa gider).
Kareler parça haritası düzeyinde (en yakın komşu) döndürülüp birleştirilir, gölge ve dış hat en sonda eklenir:
piksel görünüm bozulmaz, parçalar tek gövde gibi görünür.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from PIL import Image

from .canvas import Painter, shade

IDENT = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)  # x' = a x + b y + e ; y' = c x + d y + f


def mul(m, n):
    a, b, c, d, e, f = m
    a2, b2, c2, d2, e2, f2 = n
    return (a * a2 + b * c2, a * b2 + b * d2, c * a2 + d * c2, c * b2 + d * d2,
            a * e2 + b * f2 + e, c * e2 + d * f2 + f)


def inv(m):
    a, b, c, d, e, f = m
    det = a * d - b * c
    ia, ib, ic, id_ = d / det, -b / det, -c / det, a / det
    return (ia, ib, ic, id_, -(ia * e + ib * f), -(ic * e + id_ * f))


def apply(m, x, y):
    a, b, c, d, e, f = m
    return a * x + b * y + e, c * x + d * y + f


def local(pivot, rot=0.0, dx=0.0, dy=0.0, sx=1.0, sy=1.0):
    """Pivot etrafında ölçekle (sx, sy: ezilip uzama), döndür, sonra kaydır."""
    t = math.radians(rot)
    cs, sn = math.cos(t), math.sin(t)
    px, py = pivot
    r = (cs * sx, sn * sy, -sn * sx, cs * sy, 0.0, 0.0)
    m = mul(r, (1, 0, 0, 1, -px, -py))
    return mul((1, 0, 0, 1, px + dx, py + dy), m)


@dataclass
class Bone:
    name: str
    parent: str | None
    pivot: tuple


@dataclass
class Layer:
    name: str
    bone: str
    z: float
    px: dict = field(default_factory=dict)
    group: str | None = None   # kare kare çizimde: aynı gruptan her karede yalnız bir katman görünür
    key: int = 0


class Rig(Painter):
    def __init__(self) -> None:
        super().__init__()
        self.bones: dict[str, Bone] = {}
        self.layers: list[Layer] = []
        self._cur: Layer | None = None
        self.meta: dict = {}
        # Parçaların kendi hareketleri: (kemik, tür, miktar, yön, tur sayısı). Ana animasyonun üstüne eklenir.
        self.motions: list[tuple] = []
        # Kare kare çizimler: (grup, kare sayısı, tur sayısı). Animasyon karesine göre hangi çizimin görüneceğini seçer.
        self.switches: list[tuple] = []

    # Kurulum
    def bone(self, name: str, parent: str | None, pivot: tuple) -> None:
        self.bones[name] = Bone(name, parent, pivot)

    def layer(self, name: str, bone: str, z: float, group: str | None = None, key: int = 0) -> "Rig":
        self._cur = Layer(name, bone, z, group=group, key=key)
        self.layers.append(self._cur)
        return self

    def put(self, x, y, p) -> None:
        self._cur.px[(x, y)] = p

    def clear(self, x, y) -> None:
        self._cur.px.pop((x, y), None)

    def with_motion(self, pose: dict, i: int, n: int) -> dict:
        """Animasyonun i. karesine (toplam n) parça hareketlerini ekler. Her animasyonda tam tur atar, döngü kesintisizdir."""
        if not self.motions and not self.switches:
            return pose
        out = dict(pose)
        if self.switches:
            out["_show"] = {g: int(count * cycles * i / max(1, n)) % count for g, count, cycles in self.switches}
        for bone, kind, amount, sign, cycles in self.motions:
            # cos: az kareli döngülerde de (ör. 4 kare, 2 tur) tam yukarı/aşağı konumlara denk gelir
            wave = math.cos(2 * math.pi * cycles * i / max(1, n))
            if kind == "bob":
                out[bone] = (0, 0, round(amount * wave))
            else:   # flap / sway: pivot etrafında dönme
                out[bone] = (sign * amount * wave, 0, 0)
        return out

    # Poz
    def world(self, pose: dict) -> dict:
        out: dict[str, tuple] = {}

        def get(name):
            if name not in out:
                b = self.bones[name]
                m = local(b.pivot, *pose.get(name, (0, 0, 0)))   # (açı, dx, dy) ya da (açı, dx, dy, sx, sy)
                out[name] = mul(get(b.parent), m) if b.parent else m
            return out[name]

        for n in self.bones:
            get(n)
        return out

    def compose(self, pose: dict, ox: int = 0, oy: int = 0) -> dict:
        """Pozdaki tüm katmanları z sırasıyla birleştirip parça haritası döndürür."""
        world = self.world(pose)
        show = pose.get("_show") or {}
        out: dict[tuple, int] = {}
        for lay in sorted(self.layers, key=lambda l: l.z):
            if not lay.px:
                continue
            if lay.group is not None and show.get(lay.group, 0) != lay.key:
                continue
            m = world[lay.bone]
            im = inv(m)
            xs = [x for x, _ in lay.px]
            ys = [y for _, y in lay.px]
            corners = [apply(m, x, y) for x in (min(xs), max(xs) + 1) for y in (min(ys), max(ys) + 1)]
            x0 = math.floor(min(c[0] for c in corners)) - 1
            x1 = math.ceil(max(c[0] for c in corners)) + 1
            y0 = math.floor(min(c[1] for c in corners)) - 1
            y1 = math.ceil(max(c[1] for c in corners)) + 1
            for Y in range(y0, y1 + 1):
                for X in range(x0, x1 + 1):
                    sx, sy = apply(im, X + 0.5, Y + 0.5)
                    p = lay.px.get((math.floor(sx), math.floor(sy)))
                    if p is not None:
                        out[(X + ox, Y + oy)] = p
        return out

    def render(self, pose: dict, w: int, h: int, ox: int, oy: int) -> Image.Image:
        return shade(self.compose(pose, ox, oy), self.parts, w, h)

    def layer_image(self, lay: Layer) -> tuple[Image.Image, tuple]:
        """Tek katmanı kendi dış hattıyla, kırpılmış olarak verir; (resim, sol üst köşe) döner."""
        xs = [x for x, _ in lay.px]
        ys = [y for _, y in lay.px]
        x0, y0 = min(xs) - 1, min(ys) - 1
        px = {(x - x0, y - y0): p for (x, y), p in lay.px.items()}
        img = shade(px, self.parts, max(xs) - x0 + 2, max(ys) - y0 + 2)
        return img, (x0, y0)
