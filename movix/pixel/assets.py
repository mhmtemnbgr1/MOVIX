"""Prosedürel piksel eşya (asset) üretici.

Her eşya türü bir çizim işlevidir: (çizici, rng, seçenekler) alır, tuvale çizer. Aynı tür, farklı tohum (seed)
ve seçeneklerle sonsuz çeşitlilikte üretilebilir. Silahlar karakterin eline de takılabilir: çizim işlevi tutma
noktasına (grip) göre çizer, iskelet bu noktayı elin kemiğine bağlar.

    from movix.pixel import assets
    img = assets.make("sword", seed=3, blade="#d4af37")
"""
from __future__ import annotations

import random
from pathlib import Path

from PIL import Image

from .canvas import Canvas, Painter, on_bg, ramp, shade

METALS = ["#c9d1d9", "#d4af37", "#b87333", "#8a93a6", "#e5e4e2", "#6fa8dc"]
WOODS = ["#8b5a2b", "#6f4428", "#a0703c", "#5c3b24"]
LEATHER = ["#5b3a24", "#7a2e2e", "#3d3d5c", "#2f4f3f"]
GEMS = ["#e63946", "#4cc9f0", "#80ed99", "#c77dff", "#ffd166", "#ff8fab"]
LIQUIDS = ["#e63946", "#4361ee", "#52b788", "#9d4edd", "#ffb703", "#f72585"]
LEAVES = ["#4f9d4f", "#3e7d3e", "#6aa84f", "#c27c3a", "#d1495b", "#2d6a4f"]
STONES = ["#8d8d96", "#7a7266", "#9aa0a6", "#6b705c"]
CAPS = ["#d62828", "#e76f51", "#8d5524", "#9d4edd", "#4361ee"]


def _pick(rng, opts, key, choices):
    return opts.get(key) or rng.choice(choices)


# --- Silahlar (tutma noktası gx, gy; çizim sağ yukarı doğru) ----------------------------------------

def sword(p: Painter, gx: int, gy: int, rng, **o) -> None:
    blade = p.part(_pick(rng, o, "blade", METALS[:1] + METALS[3:]))
    hilt = p.part(_pick(rng, o, "hilt", METALS[1:3]))
    grip = p.part(_pick(rng, o, "grip", LEATHER))
    n = o.get("length") or rng.randint(7, 10)
    for i in range(2, n + 2):
        p.put(gx + i, gy - i, blade)
        if i < n + 1:
            p.put(gx + i + 1, gy - i, blade)
    for k in range(-2, 3):
        p.put(gx + 1 + k, gy - 1 + k, hilt)
    p.put(gx, gy, grip)
    p.put(gx - 1, gy + 1, grip)
    p.put(gx - 2, gy + 2, hilt)


def axe(p: Painter, gx: int, gy: int, rng, **o) -> None:
    wood = p.part(_pick(rng, o, "handle", WOODS))
    head = p.part(_pick(rng, o, "head", [METALS[0], METALS[3], METALS[4]]))
    n = o.get("length") or rng.randint(8, 10)
    for i in range(-2, n):
        p.put(gx + i, gy - i, wood)
    tx, ty = gx + n - 1, gy - n + 1
    big = o.get("double", rng.random() < 0.35)
    p.poly([(tx - 1, ty - 1), (tx + 4, ty - 2), (tx + 5, ty + 2), (tx + 1, ty + 3)], head)
    if big:
        p.poly([(tx - 4, ty - 5), (tx - 1, ty - 2), (tx - 2, ty + 1), (tx - 5, ty - 1)], head)


def staff(p: Painter, gx: int, gy: int, rng, **o) -> None:
    wood = p.part(_pick(rng, o, "handle", WOODS))
    gem = p.part(_pick(rng, o, "gem", GEMS))
    n = o.get("length") or rng.randint(11, 13)
    p.line(gx + 1, gy + 3, gx + 3, gy - n, wood, 1)
    p.ellipse(gx + 3, gy - n - 2, 2, 2, gem)
    claw = p.part(_pick(rng, o, "claw", METALS[1:3]))
    p.put(gx + 1, gy - n, claw)
    p.put(gx + 5, gy - n, claw)


def spear(p: Painter, gx: int, gy: int, rng, **o) -> None:
    wood = p.part(_pick(rng, o, "handle", WOODS))
    tip = p.part(_pick(rng, o, "tip", [METALS[0], METALS[3]]))
    n = o.get("length") or rng.randint(11, 13)
    for i in range(-3, n):
        p.put(gx + i, gy - i, wood)
    tx, ty = gx + n, gy - n
    p.poly([(tx - 1, ty + 1), (tx + 3, ty - 3), (tx + 1, ty + 2)], tip)
    p.put(tx + 1, ty - 1, tip)
    p.put(tx + 2, ty - 2, tip)


def bow(p: Painter, gx: int, gy: int, rng, **o) -> None:
    wood = p.part(_pick(rng, o, "wood", WOODS))
    string = p.part("#e8e0d0", flat=True)
    r = o.get("size") or rng.randint(6, 7)
    pts = [(gx + 2 + round(2.6 * (1 - (k / r) ** 2)), gy + k) for k in range(-r, r + 1)]
    for x, y in pts:
        p.put(x, y, wood)
        p.put(x + 1, y, wood)
    for k in range(-r + 1, r):
        p.put(gx + 1, gy + k, string)


WEAPONS = {"sword": sword, "axe": axe, "staff": staff, "spear": spear, "bow": bow}


# --- Eşyalar (16x16) ---------------------------------------------------------------------------

def shield(p, rng, **o):
    body = p.part(_pick(rng, o, "color", ["#8b2e2e", "#2d4f9e", "#3e7d3e", "#6f4428"]))
    rim = p.part(_pick(rng, o, "rim", METALS[:4]))
    p.poly([(2, 2), (14, 2), (14, 9), (8, 15), (2, 9)], rim)
    p.poly([(3, 3), (13, 3), (13, 9), (8, 14), (3, 9)], body)
    emb = p.part(_pick(rng, o, "emblem", METALS[1:2] + ["#e8e0d0"]))
    if rng.random() < 0.5:
        p.rect(7, 4, 8, 11, emb)
        p.rect(5, 6, 10, 7, emb)
    else:
        p.ellipse(8, 7, 2, 2, emb)


def potion(p, rng, **o):
    glass = p.part("#cfe8f3")
    liquid = p.part(_pick(rng, o, "liquid", LIQUIDS))
    cork = p.part(_pick(rng, o, "cork", WOODS))
    shape = o.get("shape") or rng.choice(["round", "tall", "flask"])
    if shape == "round":
        p.ellipse(8, 10, 4, 4, glass)
        p.ellipse(8, 11, 3, 3, liquid)
        p.rect(7, 3, 8, 6, glass)
    elif shape == "tall":
        p.round_rect(5, 5, 10, 14, glass)
        p.rect(6, 8, 9, 13, liquid)
        p.rect(7, 3, 8, 4, glass)
    else:
        p.poly([(6, 6), (9, 6), (13, 14), (2, 14)], glass)
        p.poly([(5, 10), (10, 10), (12, 13), (3, 13)], liquid)
        p.rect(6, 3, 9, 5, glass)
    p.rect(7, 2, 8, 2, cork)
    p.put(6, 9, p.part("#ffffff", flat=True))


def chest(p, rng, **o):
    wood = p.part(_pick(rng, o, "wood", WOODS))
    lid = p.part(_pick(rng, o, "wood", WOODS))
    band = p.part(_pick(rng, o, "band", METALS[1:4]))
    p.rect(1, 7, 14, 14, wood)
    p.round_rect(1, 3, 14, 7, lid)
    for x in (3, 12):
        p.rect(x, 3, x, 14, band)
    p.rect(7, 6, 8, 9, p.part("#f2c230"))


def coin(p, rng, **o):
    gold = p.part(_pick(rng, o, "metal", ["#f2c230", "#c9d1d9", "#b87333"]))
    p.ellipse(8, 8, 5, 5, gold)
    mark = p.part(_pick(rng, o, "metal", ["#f2c230", "#c9d1d9"]), darker=True)
    p.rect(7, 5, 8, 11, mark)


def gem(p, rng, **o):
    g = p.part(_pick(rng, o, "color", GEMS))
    p.poly([(3, 6), (6, 3), (10, 3), (13, 6), (8, 14)], g)
    p.rect(5, 6, 11, 6, p.part(_pick(rng, o, "color", GEMS), darker=True))
    p.put(6, 4, p.part("#ffffff", flat=True))


def key(p, rng, **o):
    m = p.part(_pick(rng, o, "metal", ["#f2c230", "#c9d1d9", "#b87333"]))
    p.ellipse(4, 8, 3, 3, m)
    p.clear(4, 8)
    p.rect(7, 7, 14, 8, m)
    for x in range(10, 15, 2 if rng.random() < 0.5 else 3):
        p.rect(x, 9, x, 10, m)


def meat(p, rng, **o):
    m = p.part("#b5523b")
    bone_ = p.part("#efe6cf")
    p.ellipse(7, 7, 5, 4, m)
    p.line(11, 10, 14, 13, bone_, 2)
    p.put(14, 14, bone_)


def scroll(p, rng, **o):
    paper = p.part("#efe0b8")
    p.rect(3, 4, 12, 11, paper)
    roll = p.part("#d9c48f")
    p.rect(2, 3, 13, 4, roll)
    p.rect(2, 11, 13, 12, roll)
    seal = p.part(_pick(rng, o, "seal", ["#c0392b", "#2d4f9e", "#3e7d3e"]))
    p.ellipse(8, 9, 1, 1, seal)
    ink = p.part("#5c4a3a", flat=True)
    for y in (6, 8):
        p.rect(5, y, 10 - rng.randint(0, 2), y, ink)


ITEMS16 = {"shield": shield, "potion": potion, "chest": chest, "coin": coin, "gem": gem, "key": key,
           "meat": meat, "scroll": scroll}


# --- Doğa ve dekor (32x32) ------------------------------------------------------------------------

def tree(p, rng, **o):
    trunk = p.part(_pick(rng, o, "trunk", WOODS))
    leaf = o.get("leaves") or rng.choice(LEAVES)
    kind = o.get("kind") or rng.choice(["round", "pine"])
    p.rect(14, 18, 17, 30, trunk)
    p.put(13, 30, trunk)
    p.put(18, 30, trunk)
    if kind == "pine":
        lp = p.part(leaf)
        for i, (y, w) in enumerate(((3, 2), (8, 5), (13, 8), (18, 10))):
            p.poly([(16 - w, y + 6), (16, y - 2 + (i == 0)), (16 + w, y + 6)], lp)
    else:
        a, b = p.part(leaf), p.part(leaf, darker=True)
        p.ellipse(16, 19, 9, 4, b)
        for _ in range(5):
            p.ellipse(16 + rng.randint(-6, 6), 11 + rng.randint(-5, 4), rng.randint(4, 6), rng.randint(3, 5), a)
        if rng.random() < 0.4:
            fruit = p.part(rng.choice(["#e63946", "#ffb703", "#ff8fab"]), flat=True)
            for _ in range(5):
                p.put(16 + rng.randint(-7, 7), 12 + rng.randint(-5, 5), fruit)


def rock(p, rng, **o):
    st = o.get("color") or rng.choice(STONES)
    a, b = p.part(st), p.part(st, darker=True)
    p.ellipse(16, 25, rng.randint(8, 11), rng.randint(4, 6), b)
    for _ in range(3):
        p.ellipse(16 + rng.randint(-5, 5), 23 + rng.randint(-3, 1), rng.randint(3, 6), rng.randint(2, 4), a)
    if rng.random() < 0.5:
        moss = p.part("#6aa84f")
        p.rect(12 + rng.randint(0, 4), 19 + rng.randint(0, 2), 15 + rng.randint(0, 5), 20 + rng.randint(0, 2), moss)


def bush(p, rng, **o):
    leaf = o.get("leaves") or rng.choice(LEAVES[:3] + LEAVES[5:])
    a, b = p.part(leaf), p.part(leaf, darker=True)
    p.ellipse(16, 26, 10, 4, b)
    for _ in range(4):
        p.ellipse(16 + rng.randint(-7, 7), 23 + rng.randint(-2, 2), rng.randint(3, 5), rng.randint(3, 4), a)
    if rng.random() < 0.5:
        berry = p.part(rng.choice(["#e63946", "#4361ee", "#ffb703"]), flat=True)
        for _ in range(6):
            p.put(16 + rng.randint(-8, 8), 23 + rng.randint(-3, 3), berry)


def mushroom(p, rng, **o):
    stem = p.part("#efe6cf")
    cap = p.part(_pick(rng, o, "cap", CAPS))
    p.rect(14, 20, 17, 29, stem)
    r = rng.randint(6, 8)
    for y in range(13, 21):
        for x in range(16 - r, 16 + r):
            if ((x + 0.5 - 16) / r) ** 2 + ((y - 20.5) / 7.5) ** 2 <= 1:
                p.put(x, y, cap)
    if rng.random() < 0.7:
        dot = p.part("#ffffff", flat=True)
        for _ in range(5):
            p.put(16 + rng.randint(-r + 2, r - 3), 15 + rng.randint(0, 4), dot)


def crate(p, rng, **o):
    wood = p.part(_pick(rng, o, "wood", WOODS))
    frame = p.part(_pick(rng, o, "wood", WOODS), darker=True)
    p.rect(6, 12, 25, 30, wood)
    for x0, y0, x1, y1 in ((6, 12, 25, 13), (6, 29, 25, 30), (6, 12, 7, 30), (24, 12, 25, 30)):
        p.rect(x0, y0, x1, y1, frame)
    p.line(8, 28, 23, 14, frame, 2)


def torch(p, rng, **o):
    wood = p.part(_pick(rng, o, "handle", WOODS))
    p.rect(15, 16, 16, 30, wood)
    p.rect(14, 15, 17, 16, p.part("#6b705c"))
    flame = p.part("#ff8c1a")
    core = p.part("#ffe066")
    p.poly([(12, 14), (20, 14), (16, 3 + rng.randint(0, 3))], flame)
    p.poly([(14, 14), (18, 14), (16, 8 + rng.randint(0, 2))], core)


# --- Çevre: dekor (çizgili, gölgeli) ------------------------------------------------------------------

ROOFS = ["#b5402c", "#3d5a80", "#6b4f2a", "#4f7d3e", "#7d3c98"]
WALLS = ["#e8dcc0", "#d9c7a3", "#c9b28a", "#efe6cf", "#b9a07a"]
STONE_WALLS = ["#9aa0a6", "#8d8d96", "#a89f91"]
FLOWERS = ["#e63946", "#ffd166", "#ff8fab", "#c77dff", "#4cc9f0", "#ffffff"]


def _bricks(p, x0, y0, x1, y1, mortar, bw=6, bh=3) -> None:
    """Dikdörtgene tuğla derzi çizer (yatay sıralar, her sırada yarım kaydırma)."""
    for y in range(y0, y1 + 1):
        row = (y - y0) // bh
        if (y - y0) % bh == bh - 1:
            p.rect(x0, y, x1, y, mortar)
            continue
        off = (bw // 2) * (row % 2)
        for x in range(x0, x1 + 1):
            if (x - x0 + off) % bw == bw - 1:
                p.put(x, y, mortar)


def house(p, rng, **o):
    """48x48 ev: duvar, çatı, kapı, pencereler, isteğe bağlı baca."""
    wall_c = _pick(rng, o, "wall", WALLS)
    roof_c = _pick(rng, o, "roof", ROOFS)
    material = o.get("material") or rng.choice(["plaster", "plaster", "wood", "stone"])
    wall = p.part(wall_c if material != "stone" else rng.choice(STONE_WALLS))
    p.rect(7, 22, 40, 45, wall)
    if material == "wood":
        seam = p.part(wall_c, darker=True)
        for y in range(25, 45, 3):
            p.rect(7, y, 40, y, seam)
    elif material == "stone":
        _bricks(p, 7, 22, 40, 45, p.part("#5c5c66", flat=True), 6, 4)
    else:  # sıva + ahşap kirişler
        beam = p.part(_pick(rng, o, "beam", WOODS))
        for x in (7, 23, 24, 40):
            p.rect(x, 22, x, 45, beam)
        p.rect(7, 33, 40, 33, beam)
    roof = p.part(roof_c)
    p.poly([(3, 24), (24, 4), (45, 24)], roof)
    eave = p.part(roof_c, darker=True)
    p.rect(3, 23, 44, 24, eave)
    if o.get("chimney", rng.random() < 0.6):
        ch = p.part("#8d6e63")
        p.rect(33, 6, 36, 14, ch)
        p.rect(32, 5, 37, 6, p.part("#6d4c41"))
    door = p.part(_pick(rng, o, "door", WOODS))
    p.round_rect(21, 34, 27, 45, door)
    p.put(26, 40, p.part("#f2c230", flat=True))
    glass = p.part(_pick(rng, o, "glass", ["#9bd5ff", "#ffe08a"]))
    frame = p.part(_pick(rng, o, "frame", WOODS), darker=True)
    for wx in (10, 31):
        p.rect(wx, 26, wx + 6, 31, frame)
        p.rect(wx + 1, 27, wx + 5, 30, glass)
        p.rect(wx + 3, 27, wx + 3, 30, frame)
    if rng.random() < 0.5:
        p.ellipse(24, 15, 2, 2, frame)
        p.ellipse(24, 15, 1, 1, glass)


def wall(p, rng, **o):
    """32x32 duvar parçası (yan yana dizilebilir): tuğla, taş ya da ahşap çit-duvar."""
    material = o.get("material") or rng.choice(["brick", "stone", "wood"])
    if material == "brick":
        body = p.part(_pick(rng, o, "color", ["#b5523b", "#a0442f", "#c0643f"]))
        mortar = p.part("#d9c7a3", flat=True)
    elif material == "stone":
        body = p.part(_pick(rng, o, "color", STONE_WALLS))
        mortar = p.part("#4a4a52", flat=True)
    else:
        body = p.part(_pick(rng, o, "color", WOODS))
        mortar = p.part("#3a2a20", flat=True)
    p.rect(0, 8, 31, 31, body)
    if material == "wood":
        for x in range(0, 32, 4):
            p.rect(x + 3, 8, x + 3, 31, mortar)
        p.rect(0, 14, 31, 14, mortar)
        p.rect(0, 25, 31, 25, mortar)
    else:
        _bricks(p, 0, 11, 31, 31, mortar, 8 if material == "brick" else 10, 4 if material == "brick" else 5)
    cap = p.part(_pick(rng, o, "cap", ["#c9c9d1", "#8d8d96", "#a89f91"]) if material != "wood" else _pick(rng, o, "color", WOODS))
    p.rect(0, 7, 31, 10, cap)
    if material != "wood" and rng.random() < 0.4:
        moss = p.part("#6aa84f")
        x = rng.randint(2, 22)
        p.rect(x, 11, x + rng.randint(3, 7), 12, moss)


def fence(p, rng, **o):
    """32x32 ahşap çit (alt yarıda, yan yana dizilebilir)."""
    wood = p.part(_pick(rng, o, "color", WOODS + ["#e8e0d0"]))
    rail = p.part(_pick(rng, o, "color", WOODS + ["#e8e0d0"]), darker=True)
    p.rect(0, 20, 31, 21, rail)
    p.rect(0, 26, 31, 27, rail)
    for x in (2, 13, 24):
        p.rect(x, 15, x + 4, 31, wood)
        p.clear(x, 15)
        p.clear(x + 4, 15)


def well(p, rng, **o):
    stone = p.part(_pick(rng, o, "stone", STONE_WALLS))
    p.ellipse(16, 25, 11, 5, stone)
    _bricks(p, 5, 24, 27, 30, p.part("#4a4a52", flat=True), 6, 3)
    p.ellipse(16, 22, 9, 2, p.part("#1d3557"))
    wood = p.part(_pick(rng, o, "wood", WOODS))
    p.rect(6, 8, 7, 23, wood)
    p.rect(25, 8, 26, 23, wood)
    roof = p.part(_pick(rng, o, "roof", ROOFS))
    p.poly([(2, 10), (16, 2), (30, 10)], roof)
    p.rect(15, 10, 16, 16, p.part("#c9b28a", flat=True))
    p.rect(14, 16, 17, 19, p.part(_pick(rng, o, "wood", WOODS)))


def barrel(p, rng, **o):
    wood = p.part(_pick(rng, o, "wood", WOODS))
    band = p.part(_pick(rng, o, "band", ["#6b705c", "#8a93a6", "#b87333"]))
    p.round_rect(3, 2, 12, 15, wood)
    p.rect(2, 5, 13, 12, wood)
    for y in (4, 12):
        p.rect(2, y, 13, y, band)
    p.rect(4, 1, 11, 2, p.part(_pick(rng, o, "wood", WOODS), darker=True))


def flowers(p, rng, **o):
    stem = p.part("#3e7d3e")
    cols = [o["color"]] if o.get("color") else FLOWERS
    for _ in range(o.get("count") or rng.randint(3, 5)):
        x, top = rng.randint(2, 13), rng.randint(4, 9)
        p.rect(x, top + 1, x, 15, stem)
        petal = p.part(rng.choice(cols))
        for dx, dy in ((0, -1), (-1, 0), (1, 0), (0, 1)):
            p.put(x + dx, top + dy, petal)
        p.put(x, top, p.part("#ffd166", flat=True))
    leaf = p.part("#4f9d4f")
    p.rect(1, 14, 14, 15, leaf)


def sign(p, rng, **o):
    wood = p.part(_pick(rng, o, "wood", WOODS))
    p.rect(7, 8, 8, 15, wood)
    board = p.part(_pick(rng, o, "board", ["#c9b28a", "#a0703c", "#d9c7a3"]))
    p.round_rect(1, 2, 14, 8, board)
    ink = p.part("#3a2a20", flat=True)
    p.rect(3, 4, 3 + rng.randint(5, 9), 4, ink)
    p.rect(3, 6, 3 + rng.randint(3, 8), 6, ink)


def lamp(p, rng, **o):
    metal = p.part(_pick(rng, o, "metal", ["#3a3a46", "#2f3b48", "#4a3b2a"]))
    p.rect(15, 10, 16, 30, metal)
    p.rect(12, 29, 19, 31, metal)
    p.rect(12, 3, 19, 4, metal)
    glow = p.part(_pick(rng, o, "light", ["#ffe066", "#ffb703", "#9bd5ff"]))
    p.rect(13, 5, 18, 9, glow)
    p.rect(12, 9, 19, 10, metal)
    p.rect(15, 1, 16, 2, metal)


def tent(p, rng, **o):
    cloth = p.part(_pick(rng, o, "color", ["#c0392b", "#e8dcc0", "#3d5a80", "#4f7d3e"]))
    p.poly([(2, 30), (16, 6), (30, 30)], cloth)
    p.poly([(12, 30), (16, 16), (20, 30)], p.part("#2b2118"))
    stripe = p.part(_pick(rng, o, "stripe", ["#efe6cf", "#d4af37", "#23232b"]))
    p.line(16, 6, 9, 30, stripe, 1)
    p.line(16, 6, 23, 30, stripe, 1)
    p.rect(15, 3, 16, 6, p.part("#6f4428"))


PROPS32 = {"tree": tree, "rock": rock, "bush": bush, "mushroom": mushroom, "crate": crate, "torch": torch,
           "wall": wall, "fence": fence, "well": well, "lamp": lamp, "tent": tent}
ITEMS16.update({"barrel": barrel, "flowers": flowers, "sign": sign})
PROPS48 = {"house": house}


# --- Çevre: zemin ve duvar karoları (16x16, kenarları birbirine dikişsiz uyar) ---------------------------

class TileCanvas(Canvas):
    """Kenarları saran tuval: sağdan taşan piksel soldan girer, böylece karo döşenince dikiş görünmez."""

    def put(self, x, y, p) -> None:
        self.px[(x % self.w, y % self.h)] = p


def _flat(p, color, darker=False):
    shadow, base, light = ramp(color, darker)
    return [p.part("#%02x%02x%02x" % c[:3], flat=True) for c in (shadow, base, light)]


def t_grass(p, rng, **o):
    dark, base, light = _flat(p, _pick(rng, o, "color", ["#5a9e4b", "#4f8f3f", "#6aa84f"]))
    p.rect(0, 0, 15, 15, base)
    for _ in range(14):
        x, y = rng.randrange(16), rng.randrange(16)
        p.put(x, y, dark)
        p.put(x, y - 1, dark)
    for _ in range(10):
        p.put(rng.randrange(16), rng.randrange(16), light)
    if o.get("flowers", rng.random() < 0.3):
        fl = p.part(rng.choice(FLOWERS), flat=True)
        for _ in range(2):
            p.put(rng.randrange(16), rng.randrange(16), fl)


def t_dirt(p, rng, **o):
    dark, base, light = _flat(p, _pick(rng, o, "color", ["#8b6b4a", "#7a5c3e", "#9c7a55"]))
    p.rect(0, 0, 15, 15, base)
    for _ in range(18):
        p.put(rng.randrange(16), rng.randrange(16), dark)
    for _ in range(8):
        x, y = rng.randrange(16), rng.randrange(16)
        p.put(x, y, light)
        p.put(x + 1, y, light)


def t_sand(p, rng, **o):
    dark, base, light = _flat(p, _pick(rng, o, "color", ["#e2c98f", "#d9bf82", "#ead49f"]))
    p.rect(0, 0, 15, 15, base)
    for _ in range(14):
        p.put(rng.randrange(16), rng.randrange(16), dark)
    for _ in range(12):
        p.put(rng.randrange(16), rng.randrange(16), light)


def t_water(p, rng, **o):
    dark, base, light = _flat(p, _pick(rng, o, "color", ["#3a7bd5", "#2f6fb0", "#3f8fbf"]))
    p.rect(0, 0, 15, 15, base)
    for _ in range(5):
        x, y = rng.randrange(16), rng.randrange(16)
        p.rect(x, y, x + 2, y, light)
        p.rect(x - 1, y + 1, x, y + 1, dark)


def t_stone_floor(p, rng, **o):
    color = _pick(rng, o, "color", ["#9aa0a6", "#8d8d96", "#a89f91"])
    dark, base, light = _flat(p, color)
    mortar = p.part("#4a4a52", flat=True)
    p.rect(0, 0, 15, 15, base)
    for bx, by in ((0, 0), (8, 0), (4, 8), (12, 8)):
        shade = rng.choice([dark, base, base, light])
        p.rect(bx, by, bx + 7, by + 7, shade)
        p.rect(bx, by, bx + 6, by, light)
        p.rect(bx + 7, by, bx + 7, by + 7, mortar)
        p.rect(bx, by + 7, bx + 7, by + 7, mortar)


def t_wood_floor(p, rng, **o):
    dark, base, light = _flat(p, _pick(rng, o, "color", ["#a0703c", "#8b5a2b", "#b5834f"]))
    seam = p.part("#3a2a20", flat=True)
    p.rect(0, 0, 15, 15, base)
    for row in range(4):
        y = row * 4
        p.rect(0, y + 3, 15, y + 3, seam)
        j = (row * 7 + rng.randrange(3)) % 16
        p.rect(j, y, j, y + 2, seam)
        p.rect(j + 1, y, j + 4, y, light)
        p.put(rng.randrange(16), y + 1, dark)


def t_brick_wall(p, rng, **o):
    dark, base, light = _flat(p, _pick(rng, o, "color", ["#b5523b", "#a0442f", "#c0643f"]))
    mortar = p.part(o.get("mortar") or "#d9c7a3", flat=True)
    p.rect(0, 0, 15, 15, base)
    for row in range(4):
        y = row * 4
        p.rect(0, y + 3, 15, y + 3, mortar)
        off = 4 * (row % 2)
        for x in (off + 7, off + 15):
            p.rect(x, y, x, y + 2, mortar)
        p.rect(off, y, off + 5, y, light)
        p.put(rng.randrange(16), y + 2, dark)


def t_stone_wall(p, rng, **o):
    dark, base, light = _flat(p, _pick(rng, o, "color", ["#8d8d96", "#9aa0a6", "#7a7266"]))
    mortar = p.part("#3a3a42", flat=True)
    p.rect(0, 0, 15, 15, base)
    for row in range(3):
        y = row * 5 + (row > 0)
        h = 5 if row < 2 else 4
        off = (row * 5) % 16
        p.rect(0, y + h - 1, 15, y + h - 1, mortar)
        for x in (off, off + 7 + rng.randrange(2)):
            p.rect(x, y, x, y + h - 2, mortar)
        p.rect(off + 1, y, off + 5, y, light)
        p.put(rng.randrange(16), y + 2, dark)


TILES = {"grass": t_grass, "dirt": t_dirt, "sand": t_sand, "water": t_water, "stone_floor": t_stone_floor,
         "wood_floor": t_wood_floor, "brick_wall": t_brick_wall, "stone_wall": t_stone_wall}

KINDS = sorted(list(WEAPONS) + list(ITEMS16) + list(PROPS32) + list(PROPS48) + list(TILES))
ENVIRONMENT = sorted(["house", "wall", "fence", "well", "lamp", "tent", "barrel", "flowers", "sign", "tree", "rock", "bush",
                      "mushroom", "crate", "torch"] + list(TILES))


def make(asset: str, seed: int = 0, /, **opts) -> Image.Image:
    """Tek bir eşyanın resmini üretir. Boyutlar: silah 20x20, eşya 16x16, dekor 32x32, ev 48x48, karo 16x16 (dikişsiz).
    (asset ve seed yalnız sırayla verilir; böylece ağacın kind=pine gibi seçenekleri adla çakışmaz.)"""
    kind = asset
    rng = random.Random("%s-%s" % (kind, seed))
    if kind in WEAPONS:
        c = Canvas(20, 20)
        grip = {"bow": (5, 10), "staff": (6, 18)}.get(kind, (5, 15))
        WEAPONS[kind](c, grip[0], grip[1], rng, **opts)
    elif kind in ITEMS16:
        c = Canvas(16, 16)
        ITEMS16[kind](c, rng, **opts)
    elif kind in PROPS32:
        c = Canvas(32, 32)
        PROPS32[kind](c, rng, **opts)
    elif kind in PROPS48:
        c = Canvas(48, 48)
        PROPS48[kind](c, rng, **opts)
    elif kind in TILES:
        c = TileCanvas(16, 16)
        TILES[kind](c, rng, **opts)
        return shade(c.px, c.parts, 16, 16, outline=False)
    else:
        raise ValueError("Bilinmeyen eşya türü: %s (seçenekler: %s)" % (kind, ", ".join(KINDS)))
    return c.image()


def export_set(folder: Path, kinds=None, variants: int = 6, scale: int = 4) -> Path:
    """Her türden birkaç çeşit üretip tek tek ve bir galeri resmi olarak kaydeder. Karolar 3x3 döşenmiş gösterilir."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    kinds = kinds or KINDS
    cell = 48
    sheet = Image.new("RGBA", (variants * (cell + 4), len(kinds) * (cell + 4)), (0, 0, 0, 0))
    for row, kind in enumerate(kinds):
        for seed in range(variants):
            img = make(kind, seed)
            img.save(folder / ("%s_%02d.png" % (kind, seed)))
            show = tile_preview(img, 3) if kind in TILES else img
            sheet.alpha_composite(show, (seed * (cell + 4) + (cell - show.width) // 2, row * (cell + 4) + (cell - show.height)))
    out = folder / "_galeri.png"
    on_bg(sheet).resize((sheet.width * scale, sheet.height * scale), Image.NEAREST).save(out)
    return out


def tile_preview(tile: Image.Image, n: int = 3) -> Image.Image:
    """Karoyu n x n döşer (dikişsiz olduğunu görmek için)."""
    out = Image.new("RGBA", (tile.width * n, tile.height * n))
    for y in range(n):
        for x in range(n):
            out.paste(tile, (x * tile.width, y * tile.height))
    return out


# --- Arayüz için: adlar, gruplar ve kısa açıklamadan seçenek okuma -------------------------------------

KIND_NAMES = {
    "house": ("Ev", "House"), "wall": ("Duvar", "Wall"), "fence": ("Çit", "Fence"), "well": ("Kuyu", "Well"),
    "tent": ("Çadır", "Tent"), "lamp": ("Sokak lambası", "Street lamp"), "tree": ("Ağaç", "Tree"), "rock": ("Kaya", "Rock"),
    "bush": ("Çalı", "Bush"), "mushroom": ("Mantar", "Mushroom"), "crate": ("Kasa", "Crate"), "torch": ("Meşale", "Torch"),
    "barrel": ("Fıçı", "Barrel"), "flowers": ("Çiçekler", "Flowers"), "sign": ("Tabela", "Sign"),
    "grass": ("Çimen", "Grass"), "dirt": ("Toprak", "Dirt"), "sand": ("Kum", "Sand"), "water": ("Su", "Water"),
    "stone_floor": ("Taş zemin", "Stone floor"), "wood_floor": ("Ahşap zemin", "Wood floor"),
    "brick_wall": ("Tuğla duvar", "Brick wall"), "stone_wall": ("Taş duvar", "Stone wall"),
    "shield": ("Kalkan", "Shield"), "potion": ("İksir", "Potion"), "chest": ("Sandık", "Chest"), "coin": ("Para", "Coin"),
    "gem": ("Mücevher", "Gem"), "key": ("Anahtar", "Key"), "meat": ("Et", "Meat"), "scroll": ("Parşömen", "Scroll"),
    "sword": ("Kılıç", "Sword"), "axe": ("Balta", "Axe"), "staff": ("Asa", "Staff"), "spear": ("Mızrak", "Spear"), "bow": ("Yay", "Bow"),
}
GROUPS = [  # (grup adı TR, EN, türler)
    ("Çevre", "Environment", ["house", "wall", "fence", "well", "tent", "lamp", "tree", "rock", "bush", "mushroom", "crate",
                              "torch", "barrel", "flowers", "sign"]),
    ("Karo", "Tile", list(TILES)),
    ("Eşya", "Item", ["shield", "potion", "chest", "coin", "gem", "key", "meat", "scroll"]),
    ("Silah", "Weapon", list(WEAPONS)),
]

# Açıklamadaki rengin gideceği ana seçenek, ve "X'in rengi" için alt parçalar
PRIMARY = {"sword": "blade", "axe": "head", "staff": "gem", "spear": "tip", "bow": "wood", "shield": "color", "potion": "liquid",
           "chest": "wood", "coin": "metal", "gem": "color", "key": "metal", "scroll": "seal", "barrel": "wood", "flowers": "color",
           "sign": "board", "tree": "leaves", "rock": "color", "bush": "leaves", "mushroom": "cap", "crate": "wood",
           "torch": "handle", "wall": "color", "fence": "color", "well": "roof", "lamp": "light", "tent": "color", "house": "roof"}
SUBPARTS = {  # tür -> {seçenek: anahtar kelime kökleri}
    "house": {"roof": ("çatı", "roof"), "wall": ("duvar", "wall", "sıva"), "door": ("kapı", "door"), "glass": ("pencere", "cam", "window")},
    "sword": {"hilt": ("kabza", "hilt", "siper", "guard"), "grip": ("sap", "grip"), "blade": ("bıçak", "namlu", "blade")},
    "axe": {"handle": ("sap", "handle"), "head": ("ağız", "head")},
    "staff": {"handle": ("sap", "gövde", "handle"), "gem": ("taş", "kristal", "gem", "orb")},
    "spear": {"handle": ("sap", "handle"), "tip": ("uç", "tip")},
    "tree": {"trunk": ("gövde", "trunk"), "leaves": ("yaprak", "leaves", "leaf")},
    "well": {"roof": ("çatı", "roof"), "stone": ("taş", "stone")},
    "tent": {"stripe": ("şerit", "çizgi", "stripe")},
    "shield": {"rim": ("kenar", "çerçeve", "rim"), "emblem": ("arma", "amblem", "emblem")},
    "chest": {"band": ("kuşak", "demir", "band")},
    "barrel": {"band": ("kuşak", "çember", "band")},
    "lamp": {"metal": ("direk", "metal", "post"), "light": ("ışık", "light")},
    "brick_wall": {"mortar": ("derz", "harç", "mortar")},
}
WORD_OPTIONS = [  # (kelime kökleri, türler, seçenek, değer)
    (("taş", "stone"), ("house", "wall"), "material", "stone"), (("ahşap", "tahta", "wood"), ("house", "wall"), "material", "wood"),
    (("tuğla", "brick"), ("wall",), "material", "brick"), (("sıva", "plaster", "kiriş"), ("house",), "material", "plaster"),
    (("bacalı", "chimney"), ("house",), "chimney", True), (("bacasız", "no chimney"), ("house",), "chimney", False),
    (("çam", "pine", "köknar"), ("tree",), "kind", "pine"), (("yuvarlak", "round", "meşe", "oak"), ("tree",), "kind", "round"),
    (("çift", "double"), ("axe",), "double", True), (("uzun", "tall"), ("potion",), "shape", "tall"),
    (("yuvarlak", "round"), ("potion",), "shape", "round"), (("şişe", "flask", "üçgen"), ("potion",), "shape", "flask"),
    (("çiçekli", "flowers"), ("grass",), "flowers", True), (("çiçeksiz", "plain"), ("grass",), "flowers", False),
]


def options_from_text(kind: str, text: str) -> dict:
    """'kırmızı çatılı taş ev' -> {'roof': '#c0392b', 'material': 'stone'}. Bilinmeyen kelimeler yok sayılır."""
    from .designer import DARK, LIGHT, _color_of, _lower, _shade, _words
    opts: dict = {}
    if not text.strip():
        return opts
    low = " " + _lower(text) + " "
    for stems, kinds, key, value in WORD_OPTIONS:
        if kind in kinds and any((" " + s) in low for s in stems):
            opts[key] = value
    subs = SUBPARTS.get(kind, {})
    primary = PRIMARY.get(kind) or ("color" if kind in TILES else None)
    pending = None
    leftovers = []
    tone = None
    for tok in _words(text):
        if tok in LIGHT or tok in DARK:
            tone = "light" if tok in LIGHT else "dark"
            continue
        part = next((k for k, stems in subs.items() if any(tok.startswith(s) for s in stems)), None)
        col = None if part else _color_of(tok)
        if col:
            col, tone = _shade(col, tone), None
            if pending:
                leftovers.append(pending)
            pending = col
        elif part:
            if pending:
                opts[part] = pending
                pending = None
    if pending:
        leftovers.append(pending)
    if leftovers and primary and primary not in opts:
        opts[primary] = leftovers[0]
    return opts
