"""Tariften (spec) iskeletli piksel karakter kurar.

Karakter 32x32'lik dinlenme pozunda, sağa bakarak çizilir. Her parça bir kemiğe bağlı ayrı katmandır:

    root ─┬─ torso ─┬─ head          (kafa, göz, saç, sakal, şapka)
          │         ├─ arm_f / arm_n (uzak / yakın kol)  ── weapon (eldeki silah)
          │         └─ cape
          ├─ thigh_f ── shin_f       (uzak bacak: uyluk, baldır + ayakkabı)
          └─ thigh_n ── shin_n       (yakın bacak)
"""
from __future__ import annotations

import random

from . import animals, assets, freedraw
from .canvas import Painter
from .rig import Rig

GROUND = 29  # dinlenme pozunda ayakkabının alt satırı

DEFAULT = {
    "skin": "#f1c27d", "eyes": "#1d1a26", "build": "normal", "height": "normal",
    "hair": {"style": "short", "color": "#5a3825"}, "beard": None,
    "top": {"style": "shirt", "color": "#3b6fb6"}, "belt": None,
    "legs": "#4a4e69", "shoes": "#3a2a20", "hat": None, "cape": None, "weapon": None,
    "pants": "long", "boots": False, "gloves": None, "offhand": None, "glasses": None, "eyepatch": False,
    "scarf": None, "mask": None, "ears": "normal", "horns": None, "backpack": None, "custom_parts": [], "animal": None,
}

OPTIONS = {
    "build": ["thin", "normal", "fat"],
    "height": ["short", "normal", "tall"],
    "hair": ["short", "long", "spiky", "ponytail", "bun", "mohawk", "afro", "braids", "bald"],
    "top": ["shirt", "vest", "armor", "robe", "tunic", "coat"],
    "hat": ["wizard", "hood", "helmet", "viking", "cap", "crown", "bandana", "tophat", "straw"],
    "weapon": sorted(assets.WEAPONS),
    "pants": ["long", "short"],
    "offhand": ["shield", "book", "lantern"],
    "ears": ["normal", "elf"],
}


def _custom_parts(r: Rig, parts: list, view: str, anchors: dict) -> None:
    """Claude'un çizdiği özel parçaları bağlanma noktalarına ve kemiklerine koyar.
    anchors: bağlanma -> (kemik, (x, y), ön z, arka z, varsayılan katman).
    Parçanın hareketi (flap/sway/bob) kendi kemiğiyle, kare kare çizimi ise katman grubuyla yapılır; ikisi birlikte de çalışır."""
    for i, part in enumerate(parts or []):
        frames = freedraw.view_drawings(part, view)
        if not frames:
            continue
        bone, (px, py), z_front, z_behind, default = anchors[part["attach"]]
        layer = part.get("layer") or default
        if view == "back" and part["attach"] in ("back", "hip") and "layer" in part:
            layer = "front" if part["layer"] == "behind" else "behind"   # arkadan bakınca sırt öne gelir
        z = (z_front if layer == "front" else z_behind) + i * 0.001
        motion = part.get("motion") or "none"
        amount = part.get("amount")
        cycles = part.get("speed") or 1
        base = "cp%d" % i
        pivot = (px + 0.5, py + 0.5)
        group = None
        if len(frames) > 1:
            group = "cpf%d" % i
            r.switches.append((group, len(frames), part.get("frame_speed") or 1))

        # Kemikler (kareler aynı kemikleri paylaşır)
        split = motion == "flap" and view != "side"
        if split:
            amt = 25 if amount is None else amount
            for side, sign in (("l", -1), ("r", 1), ("c", 0)):
                r.bone("%s_%s" % (base, side), bone, pivot)
                if sign:
                    r.motions.append(("%s_%s" % (base, side), "flap", amt, sign, cycles))
        elif motion != "none":
            r.bone(base, bone, pivot)
            dflt = {"flap": 20, "sway": 12, "bob": 1}[motion]
            r.motions.append((base, "bob" if motion == "bob" else "flap", dflt if amount is None else amount, 1, cycles))

        for k, (d, (ax, ay)) in enumerate(frames):
            ox, oy = px - ax, py - ay
            tag = "custom_%d_%s" % (i, part["name"]) + ("_f%d" % k if group else "")
            if split:
                # Önden/arkadan çırpma: çizim bağlanma noktasının solu ve sağı olarak ikiye bölünür, iki yarı ters yönde döner.
                halves = {"l": {q: c for q, c in d["px"].items() if ox + q[0] < px},
                          "r": {q: c for q, c in d["px"].items() if ox + q[0] > px},
                          "c": {q: c for q, c in d["px"].items() if ox + q[0] == px}}
                for side in ("l", "r", "c"):
                    if halves[side]:
                        r.layer("%s_%s" % (tag, side), "%s_%s" % (base, side), z, group, k)
                        freedraw.paint(r, {**d, "px": halves[side]}, ox, oy)
            else:
                r.layer(tag, base if motion != "none" else bone, z, group, k)
                freedraw.paint(r, d, ox, oy)


def _offhand(r: Painter, kind: str, color: str, cx: int, cy: int, view: str) -> None:
    """Boştaki elde tutulan eşya; (cx, cy) elin sol üst pikseli."""
    if kind == "shield":
        if view == "back":   # kalkanın arkası: ahşap
            r.round_rect(cx - 3, cy - 5, cx + 4, cy + 4, r.part("#6f4428"))
            return
        w = 2 if view == "side" else 3
        r.round_rect(cx - w + 1, cy - 5, cx + w, cy + 4, r.part("#9aa0a6"))
        r.round_rect(cx - w + 2, cy - 4, cx + w - 1, cy + 3, r.part(color))
        em = r.part("#e8c547", flat=True)
        r.rect(cx, cy - 3, cx, cy + 2, em) if w == 2 else r.rect(cx, cy - 3, cx + 1, cy + 2, em)
        r.rect(cx - w + 3, cy - 1, cx + w - 2, cy - 1, em)
    elif kind == "book":
        r.rect(cx - 1, cy - 1, cx + 2, cy + 3, r.part(color))
        r.rect(cx + 2, cy, cx + 2, cy + 2, r.part("#efe6cf", flat=True))
        r.put(cx, cy + 1, r.part("#e8c547", flat=True))
    elif kind == "lantern":
        metal = r.part("#3a3a46")
        r.put(cx, cy + 2, metal)
        r.rect(cx - 1, cy + 3, cx + 1, cy + 7, metal)
        r.rect(cx, cy + 4, cx, cy + 6, r.part(color or "#ffe066", flat=True))


def normalize(spec: dict) -> dict:
    s = dict(DEFAULT)
    s.update(spec)
    for key in ("hair", "top", "hat", "weapon"):
        if isinstance(s.get(key), str):
            s[key] = {"style" if key != "weapon" else "type": s[key], "color": "#888888"}
    return s


VIEWS = ("side", "front", "back")


def build(spec: dict, view: str = "side") -> Rig:
    """view: 'side' (sağa bakar), 'front' (kameraya / aşağı yürür), 'back' (kameradan uzağa / yukarı yürür)."""
    if isinstance(spec.get("animal"), dict):
        r, anchors = animals.build(spec["animal"], view)
        _custom_parts(r, spec.get("custom_parts") or [], view, anchors)
        r.meta = {"name": spec.get("name", ""), "animal": spec["animal"]["type"]}
        return r
    if view in ("front", "back"):
        return _build_frontback(spec, view == "back")
    s = normalize(spec)
    r = Rig()
    build_, height = s["build"], s["height"]
    top_style, top_color = s["top"]["style"], s["top"]["color"]

    leg_len = {"short": 4, "normal": 5, "tall": 6}[height]
    torso_len = {"short": 5, "normal": 6, "tall": 7}[height]
    leg_w = 2 if build_ == "thin" else 3
    cx = 15
    hipx = cx - 1
    hip = GROUND - 1 - leg_len
    ankle = GROUND - 2
    knee = (hip + ankle) // 2
    top = hip - torso_len
    tx0, tx1 = {"thin": (cx - 2, cx + 2), "normal": (cx - 3, cx + 2), "fat": (cx - 4, cx + 4)}[build_]
    hx0 = cx - 4
    hx1 = hx0 + (10 if build_ == "fat" else 9)
    hy1 = top + 1
    hy0 = hy1 - 8
    eye_y = hy0 + 5
    sx, sy = cx - 1, top + 2
    arm_len = torso_len - 1

    # Kemikler (pivotlar sürekli koordinatta: piksel merkezi x+0.5)
    r.bone("root", None, (hipx + 0.5, hip + 0.5))
    r.bone("torso", "root", (hipx + 0.5, hip + 0.5))
    r.bone("head", "torso", (cx + 0.5, hy1 + 0.5))
    r.bone("arm_f", "torso", (sx + 1.0, sy + 0.5))
    r.bone("arm_n", "torso", (sx + 1.0, sy + 0.5))
    r.bone("weapon", "arm_n", (sx, sy + arm_len + 1.0))
    r.bone("offhand", "arm_f", (sx, sy + arm_len + 1.0))
    r.bone("cape", "torso", (tx0 + 2.5, top + 1.5))
    for side in ("f", "n"):
        r.bone("thigh_" + side, "root", (hipx + 0.5, hip + 0.5))
        r.bone("shin_" + side, "thigh_" + side, (hipx + 0.5, knee + 1.0))

    # Pelerin
    if s["cape"]:
        r.layer("cape", "cape", 0)
        cp = r.part(s["cape"], True)
        bottom = (GROUND - 2) if top_style == "robe" else hip + 3
        r.poly([(tx0, top + 1), (tx0 + 4, top + 1), (tx0 + 2, bottom), (tx0 - 3, bottom)], cp)

    # Kollar
    def arm(side: str, z: int, darker: bool) -> None:
        r.layer("arm_" + side, "arm_" + side, z)
        r.line(sx, sy, sx, sy + arm_len - 1, r.part(top_color, darker), 2)
        r.rect(sx - 1, sy + arm_len, sx, sy + arm_len + 1, r.part(s["gloves"] or s["skin"], darker))

    arm("f", 1, True)

    # Bacaklar (şortta baldır ten rengi, uzun çizmede ayakkabı rengi)
    shin_color = s["shoes"] if s["boots"] else (s["skin"] if s["pants"] == "short" else s["legs"])
    for side, z, darker in (("f", 2, True), ("n", 3, False)):
        r.layer("thigh_" + side, "thigh_" + side, z)
        r.line(hipx, hip, hipx, knee, r.part(s["legs"], darker), leg_w)
        r.layer("shin_" + side, "shin_" + side, z)
        r.line(hipx, knee + 1, hipx, ankle, r.part(shin_color, darker), leg_w)
        r.rect(hipx - 1, GROUND - 1, hipx + 2, GROUND, r.part(s["shoes"], darker))

    # Gövde
    r.layer("torso", "torso", 4)
    tp = r.part(top_color)
    if top_style == "robe":
        r.poly([(tx0, top), (tx1 + 1, top), (tx1 + 3, GROUND - 1), (tx0 - 2, GROUND - 1)], tp)
    else:
        r.rect(tx0, top, tx1, hip, tp)
        if build_ == "fat":
            r.rect(tx1 + 1, top + 2, tx1 + 1, hip - 1, tp)
        if top_style == "armor":
            r.rect(tx0 + 1, top + 1, tx1 - 1, top + 3, r.part(top_color))
        if top_style in ("vest", "coat"):
            r.rect(tx1 - 1, top, tx1, hip - 1, r.part(s.get("vest_inner") or "#e8e0d0"))
        if top_style == "tunic":
            r.poly([(tx0, hip), (tx1 + 1, hip), (tx1 + 2, hip + 4), (tx0 - 1, hip + 4)], tp)
        if top_style == "coat":
            r.poly([(tx0, hip - 1), (tx0 + 3, hip - 1), (tx0 + 2, knee + 2), (tx0 - 2, knee + 2)], tp)
    if s["belt"]:
        by = hip - 1 if top_style != "robe" else hip - 2
        x0 = tx0 if top_style != "robe" else tx0 - 1
        r.rect(x0, by, tx1 + (1 if build_ == "fat" else 0), by, r.part(s["belt"]))
        r.put(tx1 - 1, by, r.part("#e8c547", flat=True))
    if s["backpack"]:
        r.layer("backpack", "torso", 5)
        bp = r.part(s["backpack"])
        r.round_rect(tx0 - 3, top + 1, tx0, hip - 1, bp)
        r.rect(tx0 - 3, top + 1, tx0, top + 2, r.part(s["backpack"], True))
        r.rect(tx0 + 1, top, tx0 + 1, top + 3, r.part("#3a2a20"))
    if s["scarf"]:
        r.layer("scarf", "torso", 8)
        sc = r.part(s["scarf"])
        r.rect(hx0 + 2, hy1, hx1 - 2, hy1 + 1, sc)
        r.line(hx0 + 2, hy1 + 1, hx0 - 1, hy1 + 4, sc, 2)

    # Kafa
    r.layer("head", "head", 7)
    hp = r.part(s["skin"])
    r.round_rect(hx0, hy0, hx1, hy1, hp)
    eye = r.part(s["eyes"], flat=True)
    r.put(hx1 - 2, eye_y, eye)
    r.put(hx1 - 2, eye_y + 1, eye)

    hair = s["hair"] or {"style": "bald"}
    style = hair["style"]
    if s["hat"] and s["hat"]["style"] in ("hood", "helmet") and style != "long":
        style = "bald"
    if style == "mohawk":
        hr = r.part(hair["color"])
        r.rect(hx0 + 1, hy0 - 3, hx1 - 2, hy0 - 1, hr)
        r.rect(hx0, hy0 - 1, hx0 + 1, hy0 + 3, hr)
        for x in range(hx0 + 2, hx1 - 2, 2):
            r.put(x, hy0 - 4, hr)
    elif style == "afro":
        hr = r.part(hair["color"])
        for y in range(hy0 - 4, hy0 + 6):
            for x in range(hx0 - 2, hx1):
                corner = (x in (hx0 - 2, hx1 - 1)) and y in (hy0 - 4, hy0 + 5)
                face = x >= hx1 - 4 and y >= hy0 + 3
                if not corner and not face:
                    r.put(x, y, hr)
    elif style != "bald":
        hr = r.part(hair["color"])
        r.round_rect(hx0, hy0 - 1, hx1, hy0 + 2, hr)
        r.rect(hx0, hy0, hx0 + 3, hy0 + 5, hr)
        r.put(hx1, hy0 + 3, hr)
        r.put(hx1 - 1, hy0 + 3, hr)
        if style == "braids":
            r.rect(hx0 + 1, hy0 + 5, hx0 + 2, hy1 + 5, hr)
            r.rect(hx0 + 1, hy1 + 6, hx0 + 2, hy1 + 6, r.part(hair["color"], True))
        if style == "long":
            r.rect(hx0 - 1, hy0 + 1, hx0 + 3, hy1 + 4, hr)
        elif style == "spiky":
            for i, x in enumerate(range(hx0, hx1, 3)):
                r.put(x + 1, hy0 - 2, hr)
                r.put(x, hy0 - 3 + (i % 2), hr)
            r.put(hx0 - 1, hy0 + 1, hr)
        elif style == "ponytail":
            r.line(hx0, hy0 + 2, hx0 - 3, hy0 + 8, hr, 2)
        elif style == "bun":
            r.ellipse(hx0, hy0, 2, 2, hr)
    if s["beard"]:
        bd = r.part(s["beard"])
        r.rect(hx1 - 5, hy1 - 2, hx1, hy1 + 1, bd)
        r.rect(hx1 - 4, hy1 + 2, hx1 - 1, hy1 + 2, bd)
        r.put(hx1 - 2, hy1 - 2, hp)
    if s["ears"] == "elf":
        for i in range(3):
            r.put(hx0 + 3 - i, eye_y - i, hp)
    if s["horns"]:
        r.line(hx1 - 3, hy0, hx1 - 1, hy0 - 3, r.part(s["horns"]), 2)
        r.line(hx0 + 3, hy0, hx0 + 1, hy0 - 3, r.part(s["horns"], True), 2)
    if s["mask"]:
        r.rect(hx1 - 5, eye_y + 2, hx1, hy1, r.part(s["mask"]))
        r.rect(hx0 + 2, eye_y + 2, hx1 - 5, eye_y + 2, r.part(s["mask"]))
    if s["glasses"]:
        g = r.part(s["glasses"], flat=True)
        for x, y in ((hx1 - 3, eye_y), (hx1 - 3, eye_y + 1), (hx1 - 1, eye_y), (hx1 - 1, eye_y + 1)):
            r.put(x, y, g)
        r.rect(hx0 + 4, eye_y - 1, hx1 - 1, eye_y - 1, g)
    if s["eyepatch"]:
        ep = r.part("#1d1a26", flat=True)
        r.rect(hx1 - 3, eye_y - 1, hx1 - 1, eye_y + 1, ep)
        r.line(hx0 + 1, eye_y - 3, hx1 - 3, eye_y - 1, ep, 1)

    hat = s["hat"]
    if hat:
        hs, col = hat["style"], hat["color"]
        ht = r.part(col)
        if hs == "tophat":
            r.rect(hx0 - 1, hy0, hx1 + 1, hy0, ht)
            r.rect(hx0 + 1, hy0 - 6, hx1 - 2, hy0 - 1, ht)
            r.rect(hx0 + 1, hy0 - 1, hx1 - 2, hy0 - 1, r.part(hat.get("band") or "#c0392b"))
        elif hs == "straw":
            r.rect(hx0 - 3, hy0 + 1, hx1 + 3, hy0 + 2, ht)
            r.round_rect(hx0 + 1, hy0 - 3, hx1 - 1, hy0 + 1, ht)
            if hat.get("band"):
                r.rect(hx0 + 1, hy0, hx1 - 1, hy0, r.part(hat["band"]))
        elif hs == "wizard":
            r.poly([(hx0 + 1, hy0 + 1), (hx1, hy0 + 1), (hx0 + 1, hy0 - 8)], ht)
            r.rect(hx0 - 2, hy0 + 1, hx1 + 2, hy0 + 2, r.part(col))
            if hat.get("band"):
                r.rect(hx0 + 1, hy0, hx1 - 1, hy0, r.part(hat["band"]))
        elif hs == "hood":
            for y in range(hy0 - 1, hy1 + 1):
                for x in range(hx0 - 1, hx1 + 2):
                    face = x >= hx1 - 4 and hy0 + 3 <= y <= hy1
                    corner = x in (hx0 - 1, hx1 + 1) and y == hy0 - 1
                    if not face and not corner:
                        r.put(x, y, ht)
            r.rect(hx0 - 1, hy1, hx0 + 4, hy1 + 3, ht)
        elif hs == "helmet":
            r.round_rect(hx0 - 1, hy0 - 1, hx1 + 1, hy1 - 1, ht)
            r.rect(hx1 - 4, eye_y, hx1 + 1, eye_y, r.part("#141018", flat=True))
            if hat.get("plume"):
                r.line(hx0 + 4, hy0 - 2, hx0, hy0 - 4, r.part(hat["plume"]), 2)
        elif hs == "viking":
            r.round_rect(hx0 - 1, hy0 - 1, hx1 + 1, hy0 + 3, ht)
            horn = r.part(hat.get("horn", "#efe6cf"))
            r.line(hx0, hy0 + 1, hx0 - 2, hy0 - 3, horn, 2)
            r.line(hx1, hy0 + 1, hx1 + 2, hy0 - 3, horn, 2)
        elif hs == "cap":
            r.round_rect(hx0, hy0 - 1, hx1, hy0 + 2, ht)
            r.rect(hx1 - 1, hy0 + 2, hx1 + 3, hy0 + 2, ht)
        elif hs == "crown":
            r.rect(hx0 + 1, hy0 - 2, hx1 - 1, hy0, ht)
            for x in (hx0 + 1, (hx0 + hx1) // 2, hx1 - 1):
                r.put(x, hy0 - 3, ht)
            r.put((hx0 + hx1) // 2, hy0 - 1, r.part("#d6304a", flat=True))
        elif hs == "bandana":
            r.rect(hx0, hy0 + 1, hx1, hy0 + 2, ht)
            r.line(hx0, hy0 + 2, hx0 - 3, hy0 + 4, ht, 2)

    # Eldeki silah (eşya üreticisinden), sonra yakın kol
    w = s["weapon"]
    if w:
        wtype = w["type"]
        r.layer("weapon", "weapon", 8)
        opts = {k: v for k, v in w.items() if k not in ("type", "seed", "color")}
        assets.WEAPONS[wtype](r, sx - 1, sy + arm_len + 1, random.Random("%s-%s" % (wtype, w.get("seed", 0))), **opts)
    arm("n", 9, False)
    if top_style == "armor":
        r.round_rect(cx - 3, top, cx + 1, top + 2, r.part(top_color))
    oh = s["offhand"]
    if oh:
        r.layer("offhand", "offhand", 5)
        _offhand(r, oh["type"], oh.get("color") or "#8b2e2e", sx - 1, sy + arm_len, "side")
    _custom_parts(r, s["custom_parts"], "side", {
        "head": ("head", (cx, hy0), 7.5, 6.5, "front"), "face": ("head", (hx1 - 1, eye_y), 7.6, 6.5, "front"),
        "chest": ("torso", (tx1, top + 2), 5.5, 3.9, "front"), "back": ("torso", (tx0, top + 2), 5.5, -1, "behind"),
        "hand": ("weapon", (sx - 1, sy + arm_len), 8.5, 7.9, "front"),
        "offhand": ("offhand", (sx - 1, sy + arm_len), 5.6, 0.9, "front"), "hip": ("torso", (tx0, hip - 1), 5.5, -1, "behind")})

    r.meta = {"name": spec.get("name", ""), "weapon": w["type"] if w else None}
    return r


# --- Önden / arkadan görünüm ---------------------------------------------------------------------
#
#   root ─┬─ torso ─┬─ head
#         │         ├─ arm_l / arm_r   (ekranın solundaki / sağındaki kol) ── weapon
#         │         └─ cape
#         ├─ thigh_l ── shin_l
#         └─ thigh_r ── shin_r
#
# Silah karakterin sağ elindedir: önden bakışta ekranın solunda, arkadan bakışta sağında.

class _Mirror(Painter):
    """Çizimi dikey bir eksen (x = ax) etrafında aynalayarak hedef çiziciye aktarır."""

    def __init__(self, target: Painter, ax: int) -> None:
        super().__init__(target.parts)
        self.t, self.ax = target, ax

    def put(self, x, y, p) -> None:
        self.t.put(2 * self.ax - x, y, p)

    def clear(self, x, y) -> None:
        self.t.clear(2 * self.ax - x, y)


def _build_frontback(spec: dict, back: bool) -> Rig:
    s = normalize(spec)
    r = Rig()
    build_, height = s["build"], s["height"]
    top_style, top_color = s["top"]["style"], s["top"]["color"]
    M = lambda x: 31 - x  # noqa: E731  (simetri ekseni 15.5)

    leg_len = {"short": 4, "normal": 5, "tall": 6}[height]
    torso_len = {"short": 5, "normal": 6, "tall": 7}[height]
    hip = GROUND - 1 - leg_len
    ankle = GROUND - 2
    knee = (hip + ankle) // 2
    top = hip - torso_len
    tx0 = {"thin": 13, "normal": 12, "fat": 11}[build_]
    tx1 = M(tx0)
    leg_w = 2 if build_ == "thin" else 3
    lx1 = 14 if build_ != "thin" else 14          # sol bacağın iç kenarı (arada 2 px boşluk)
    lx0 = lx1 - leg_w + 1
    hx0 = 10 if build_ == "fat" else 11
    hx1 = M(hx0)
    hy1 = top + 1
    hy0 = hy1 - 8
    eye_y = hy0 + 5
    sy = top + 1
    arm_len = torso_len - 1

    r.bone("root", None, (16.0, hip + 0.5))
    r.bone("torso", "root", (16.0, hip + 0.5))
    r.bone("head", "torso", (16.0, hy1 + 0.5))
    r.bone("cape", "torso", (16.0, top + 1.0))
    r.bone("arm_l", "torso", (tx0 - 1.0, sy))
    r.bone("arm_r", "torso", (tx1 + 2.0, sy))
    for side, cx in (("l", (lx0 + lx1 + 1) / 2), ("r", M(lx1) + leg_w / 2)):
        r.bone("thigh_" + side, "root", (cx, hip + 0.5))
        r.bone("shin_" + side, "thigh_" + side, (cx, knee + 1.0))
    wside = "r" if back else "l"
    hand_x = tx0 - 2 if wside == "l" else tx1 + 1
    r.bone("weapon", "arm_" + wside, (hand_x + 1.0, sy + arm_len + 1.0))
    oside = "l" if back else "r"                      # boştaki el (sol el)
    ohand_x = tx0 - 2 if oside == "l" else tx1 + 1
    r.bone("offhand", "arm_" + oside, (ohand_x + 1.0, sy + arm_len + 1.0))

    # Pelerin: önden bakışta gövdenin arkasında, arkadan bakışta sırtın üstünde
    if s["cape"]:
        r.layer("cape", "cape", 5 if back else 0)
        bottom = (GROUND - 2) if top_style == "robe" else hip + 3
        r.poly([(tx0, top + 1), (tx1 + 1, top + 1), (tx1 + 2, bottom + 1), (tx0 - 1, bottom + 1)], r.part(s["cape"], not back))

    # Bacaklar
    shin_color = s["shoes"] if s["boots"] else (s["skin"] if s["pants"] == "short" else s["legs"])
    for side, x0 in (("l", lx0), ("r", M(lx1))):
        r.layer("thigh_" + side, "thigh_" + side, 2)
        r.rect(x0, hip, x0 + leg_w - 1, knee, r.part(s["legs"]))
        r.layer("shin_" + side, "shin_" + side, 2)
        r.rect(x0, knee + 1, x0 + leg_w - 1, ankle, r.part(shin_color))
        r.rect(x0 - (side == "l"), GROUND - 1, x0 + leg_w - 1 + (side == "r"), GROUND, r.part(s["shoes"]))

    # Gövde
    r.layer("torso", "torso", 4)
    tp = r.part(top_color)
    if top_style == "robe":
        r.poly([(tx0, top), (tx1 + 1, top), (tx1 + 3, GROUND - 1), (tx0 - 2, GROUND - 1)], tp)
    else:
        r.rect(tx0, top, tx1, hip, tp)
        if not back and top_style == "armor":
            r.rect(tx0 + 1, top + 1, tx1 - 1, top + 3, r.part(top_color))
        if not back and top_style in ("vest", "coat"):
            r.rect(15 - (top_style == "coat"), top, 16 + (top_style == "coat"), hip - 1, r.part(s.get("vest_inner") or "#e8e0d0"))
        if top_style == "tunic":
            r.poly([(tx0, hip), (tx1 + 1, hip), (tx1 + 2, hip + 4), (tx0 - 1, hip + 4)], tp)
        if top_style == "coat":
            if back:
                r.rect(tx0, hip, tx1, knee + 1, tp)
            else:
                r.rect(tx0, hip, tx0 + 2, knee + 1, tp)
                r.rect(tx1 - 2, hip, tx1, knee + 1, tp)
    if s["belt"]:
        by = hip - 1 if top_style != "robe" else hip - 2
        ex = 1 if top_style == "robe" else 0
        r.rect(tx0 - ex, by, tx1 + ex, by, r.part(s["belt"]))
        if not back:
            r.rect(15, by, 16, by, r.part("#e8c547", flat=True))
    if s["backpack"]:
        r.layer("backpack", "torso", 5)
        if back:
            r.round_rect(tx0 + 1, top + 1, tx1 - 1, hip - 1, r.part(s["backpack"]))
            r.rect(tx0 + 1, top + 1, tx1 - 1, top + 2, r.part(s["backpack"], True))
            r.rect(15, top + 2, 16, top + 3, r.part("#e8c547", flat=True))
        else:
            strap = r.part("#3a2a20")
            r.rect(tx0 + 1, top, tx0 + 1, top + 4, strap)
            r.rect(tx1 - 1, top, tx1 - 1, top + 4, strap)
    if s["scarf"]:
        r.layer("scarf", "torso", 8)
        sc = r.part(s["scarf"])
        r.rect(hx0 + 2, hy1, hx1 - 2, hy1 + 1, sc)
        if back:
            r.rect(15, hy1 + 2, 16, hy1 + 4, sc)
        else:
            r.rect(17, hy1 + 2, 18, hy1 + 5, sc)

    # Kollar
    for side, x0 in (("l", tx0 - 2), ("r", tx1 + 1)):
        r.layer("arm_" + side, "arm_" + side, 6 if back else 9)
        r.rect(x0, sy, x0 + 1, sy + arm_len - 1, r.part(top_color))
        r.rect(x0, sy + arm_len, x0 + 1, sy + arm_len + 1, r.part(s["gloves"] or s["skin"]))
        if top_style == "armor":
            r.round_rect(x0 - (side == "l"), top, x0 + 1 + (side == "r"), top + 2, r.part(top_color))

    # Kafa
    r.layer("head", "head", 7)
    hp = r.part(s["skin"])
    r.round_rect(hx0, hy0, hx1, hy1, hp)
    if not back:
        eye = r.part(s["eyes"], flat=True)
        for x in (hx0 + 3, hx1 - 3):
            r.rect(x, eye_y, x, eye_y + 1, eye)

    hair = s["hair"] or {"style": "bald"}
    style = hair["style"]
    if s["hat"] and s["hat"]["style"] in ("hood", "helmet") and style != "long":
        style = "bald"
    if style == "mohawk":
        hr = r.part(hair["color"])
        r.rect(14, hy0 - 4, 17, hy0 if not back else hy1 - 2, hr)
    elif style == "afro":
        hr = r.part(hair["color"])
        for y in range(hy0 - 4, (hy1 + 1) if back else (hy0 + 6)):
            for x in range(hx0 - 2, hx1 + 3):
                corner = x in (hx0 - 2, hx1 + 2) and y in (hy0 - 4, hy0 + 5, hy1)
                face = (not back) and hx0 + 1 <= x <= hx1 - 1 and y >= hy0 + 3
                if not corner and not face:
                    r.put(x, y, hr)
    elif style != "bald":
        hr = r.part(hair["color"])
        if style == "braids":
            for x in ((hx0 - 1, hx1) if not back else (hx0 + 2, hx1 - 3)):
                r.rect(x, hy0 + 4, x + 1, hy1 + 5, hr)
                r.rect(x, hy1 + 6, x + 1, hy1 + 6, r.part(hair["color"], True))
        if back:
            r.round_rect(hx0, hy0 - 1, hx1, hy1 - 1, hr)
        else:
            r.round_rect(hx0, hy0 - 1, hx1, hy0 + 2, hr)
            r.rect(hx0, hy0, hx0, hy0 + 5, hr)
            r.rect(hx1, hy0, hx1, hy0 + 5, hr)
            for x in (hx0 + 1, hx0 + 2, hx1 - 1, 15):
                r.put(x, hy0 + 3, hr)
        if style == "long":
            if back:
                r.rect(hx0, hy1 - 1, hx1, hy1, hr)
                r.round_rect(hx0 + 2, hy1, hx1 - 2, hy1 + 3, hr)
            else:
                r.rect(hx0 - 1, hy0 + 1, hx0, hy1 + 4, hr)
                r.rect(hx1, hy0 + 1, hx1 + 1, hy1 + 4, hr)
        elif style == "spiky":
            for i, x in enumerate(range(hx0 + 1, hx1, 3)):
                r.put(x, hy0 - 2, hr)
                r.put(x + (i % 2), hy0 - 3, hr)
        elif style == "ponytail" and back:
            r.rect(15, hy0 + 3, 16, hy1 + 5, hr)
        elif style == "bun":
            r.round_rect(14, hy0 - 4, 17, hy0 - 1, hr)
    if s["beard"] and not back:
        bd = r.part(s["beard"])
        r.rect(hx0 + 2, hy1 - 2, hx1 - 2, hy1 + 1, bd)
        r.rect(hx0 + 3, hy1 + 2, hx1 - 3, hy1 + 2, bd)
        r.rect(15, hy1 - 2, 16, hy1 - 2, hp)
    if s["ears"] == "elf":
        for i in range(3):
            r.put(hx0 - 1 - i, eye_y - i, hp)
            r.put(hx1 + 1 + i, eye_y - i, hp)
    if s["horns"]:
        r.line(hx0 + 2, hy0, hx0, hy0 - 3, r.part(s["horns"]), 2)
        r.line(hx1 - 2, hy0, hx1, hy0 - 3, r.part(s["horns"]), 2)
    if s["mask"]:
        mk = r.part(s["mask"])
        if back:
            r.rect(hx0, eye_y + 2, hx1, eye_y + 2, mk)
            r.rect(15, eye_y + 3, 16, eye_y + 4, mk)
        else:
            r.rect(hx0 + 1, eye_y + 2, hx1 - 1, hy1, mk)
    if s["glasses"] and not back:
        g = r.part(s["glasses"], flat=True)
        for ex in (hx0 + 3, hx1 - 3):
            r.rect(ex - 1, eye_y, ex - 1, eye_y + 1, g)
            r.rect(ex + 1, eye_y, ex + 1, eye_y + 1, g)
            r.rect(ex - 1, eye_y - 1, ex + 1, eye_y - 1, g)
        r.rect(hx0 + 5, eye_y - 1, hx1 - 5, eye_y - 1, g)
    if s["eyepatch"]:
        ep = r.part("#1d1a26", flat=True)
        if back:
            r.rect(hx0, eye_y - 2, hx1, eye_y - 2, ep)
        else:
            r.rect(hx0 + 2, eye_y - 1, hx0 + 4, eye_y + 1, ep)
            r.line(hx0, eye_y - 3, hx1, eye_y - 1, ep, 1)

    hat = s["hat"]
    if hat:
        hs, col = hat["style"], hat["color"]
        ht = r.part(col)
        if hs == "tophat":
            r.rect(hx0 - 1, hy0, hx1 + 1, hy0, ht)
            r.rect(hx0 + 2, hy0 - 6, hx1 - 2, hy0 - 1, ht)
            r.rect(hx0 + 2, hy0 - 1, hx1 - 2, hy0 - 1, r.part(hat.get("band") or "#c0392b"))
        elif hs == "straw":
            r.rect(hx0 - 3, hy0 + 1, hx1 + 3, hy0 + 2, ht)
            r.round_rect(hx0 + 1, hy0 - 3, hx1 - 1, hy0 + 1, ht)
            if hat.get("band"):
                r.rect(hx0 + 1, hy0, hx1 - 1, hy0, r.part(hat["band"]))
        elif hs == "wizard":
            r.poly([(hx0 + 1, hy0 + 1), (hx1, hy0 + 1), (16, hy0 - 8)], ht)
            r.rect(hx0 - 2, hy0 + 1, hx1 + 2, hy0 + 2, r.part(col))
            if hat.get("band"):
                r.rect(hx0 + 1, hy0, hx1 - 1, hy0, r.part(hat["band"]))
        elif hs == "hood":
            for y in range(hy0 - 1, hy1 + 1):
                for x in range(hx0 - 1, hx1 + 2):
                    face = (not back) and hx0 + 2 <= x <= hx1 - 2 and hy0 + 3 <= y <= hy1
                    corner = x in (hx0 - 1, hx1 + 1) and y == hy0 - 1
                    if not face and not corner:
                        r.put(x, y, ht)
            if back:
                r.rect(hx0, hy1, hx1, hy1 + 3, ht)
        elif hs == "helmet":
            r.round_rect(hx0 - 1, hy0 - 1, hx1 + 1, hy1 - 1, ht)
            if not back:
                r.rect(hx0 + 1, eye_y, hx1 - 1, eye_y, r.part("#141018", flat=True))
                r.rect(15, eye_y + 1, 16, eye_y + 2, r.part(col))
            if hat.get("plume"):
                r.rect(15, hy0 - 4, 16, hy0 - 2, r.part(hat["plume"]))
        elif hs == "viking":
            r.round_rect(hx0 - 1, hy0 - 1, hx1 + 1, hy0 + 3, ht)
            horn = r.part(hat.get("horn", "#efe6cf"))
            r.line(hx0, hy0 + 1, hx0 - 3, hy0 - 3, horn, 2)
            r.line(hx1, hy0 + 1, hx1 + 3, hy0 - 3, horn, 2)
        elif hs == "cap":
            r.round_rect(hx0, hy0 - 1, hx1, hy0 + 2, ht)
            if not back:
                r.rect(hx0 - 1, hy0 + 2, hx1 + 1, hy0 + 3, r.part(col))
        elif hs == "crown":
            r.rect(hx0 + 1, hy0 - 2, hx1 - 1, hy0, ht)
            for x in (hx0 + 1, 15, 16, hx1 - 1):
                r.put(x, hy0 - 3, ht)
            if not back:
                r.rect(15, hy0 - 1, 16, hy0 - 1, r.part("#d6304a", flat=True))
        elif hs == "bandana":
            r.rect(hx0, hy0 + 1, hx1, hy0 + 2, ht)
            if back:
                r.line(15, hy0 + 2, 13, hy0 + 6, ht, 2)
                r.line(16, hy0 + 2, 18, hy0 + 6, ht, 2)

    # Silah: sağ el
    w = s["weapon"]
    if w:
        wtype = w["type"]
        r.layer("weapon", "weapon", 3 if back else 6)  # önden: gövdenin önünde, kafanın arkasında
        opts = {k: v for k, v in w.items() if k not in ("type", "seed", "color")}
        gx, gy = hand_x, sy + arm_len + 1
        painter = r if wside == "r" else _Mirror(r, gx)
        assets.WEAPONS[wtype](painter, gx, gy, random.Random("%s-%s" % (wtype, w.get("seed", 0))), **opts)

    oh = s["offhand"]
    if oh:
        r.layer("offhand", "offhand", 3 if back else 10)
        _offhand(r, oh["type"], oh.get("color") or "#8b2e2e", ohand_x, sy + arm_len, "back" if back else "front")
    if back:
        anchors = {"head": ("head", (15, hy0), 7.5, 6.5, "front"), "face": ("head", (15, eye_y), 6.5, 6.5, "behind"),
                   "chest": ("torso", (15, top + 2), 3.9, 3.9, "behind"), "back": ("torso", (15, top + 2), 5.5, 3.8, "front"),
                   "hand": ("weapon", (hand_x, sy + arm_len), 3.5, 2.9, "front"),
                   "offhand": ("offhand", (ohand_x, sy + arm_len), 3.6, 2.8, "front"), "hip": ("torso", (15, hip - 1), 5.6, 3.8, "front")}
    else:
        anchors = {"head": ("head", (15, hy0), 7.5, 6.5, "front"), "face": ("head", (15, eye_y), 7.6, 6.5, "front"),
                   "chest": ("torso", (15, top + 2), 5.5, 3.9, "front"), "back": ("torso", (15, top + 2), 5.5, -1, "behind"),
                   "hand": ("weapon", (hand_x, sy + arm_len), 6.6, 5.9, "front"),
                   "offhand": ("offhand", (ohand_x, sy + arm_len), 10.5, 8.9, "front"), "hip": ("torso", (15, hip - 1), 5.5, -1, "behind")}
    _custom_parts(r, s["custom_parts"], "back" if back else "front", anchors)

    r.meta = {"name": spec.get("name", ""), "view": "back" if back else "front"}
    return r
