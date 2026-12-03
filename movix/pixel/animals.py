"""Hayvan vücut şablonları: dört ayaklı, kuş ve slime. Her biri kendi iskeletiyle 3 görünümde (yan, ön, arka) çizilir.

Tarifte "animal" anahtarıyla seçilir:

    {"animal": {"type": "quadruped", "species": "wolf", "color": "#8d8d96", "belly": "#d9d9e0", ...}}

"species" hazır bir türün varsayılanlarını getirir; diğer alanlar onların üstüne yazar. Yan görünüm sağa bakar.
"""
from __future__ import annotations

import random

from .rig import Rig

GROUND = 29
SIZES = {"small": 0, "medium": 1, "large": 2}
DARK = "#1d1a26"

TYPES = ["quadruped", "bird", "slime"]

# --- Seçenekler ve hazır türler -------------------------------------------------------------------

QUAD_OPTIONS = {"size": list(SIZES), "legs": ["short", "normal", "long"], "snout": ["short", "normal", "long"],
                "ears": ["pointy", "floppy", "round", "long", "none"], "tail": ["short", "long", "bushy", "thin", "curly", "none"],
                "pattern": ["none", "spots", "stripes"]}
BIRD_OPTIONS = {"size": list(SIZES), "legs": ["short", "normal", "long"], "beak_shape": ["short", "long", "hooked", "flat"],
                "tail": ["short", "long", "fan"]}
SLIME_OPTIONS = {"size": list(SIZES), "shape": ["round", "tall", "drop"], "mouth": ["smile", "open", "none"]}
OPTIONS = {"quadruped": QUAD_OPTIONS, "bird": BIRD_OPTIONS, "slime": SLIME_OPTIONS}
COLOR_KEYS = {"quadruped": ["color", "belly", "eyes", "pattern_color", "horns", "mane", "nose"],
              "bird": ["color", "belly", "wing", "head", "beak", "legs_color", "crest", "eyes"],
              "slime": ["color", "core", "eyes"]}

SPECIES = {
    # dört ayaklılar
    "dog": {"type": "quadruped", "color": "#a0703c", "belly": "#efe0c0", "ears": "floppy", "tail": "long"},
    "wolf": {"type": "quadruped", "color": "#8d8d96", "belly": "#d9d9e0", "ears": "pointy", "tail": "bushy", "snout": "long",
             "legs": "long"},
    "fox": {"type": "quadruped", "color": "#e67e22", "belly": "#f5f0e6", "ears": "pointy", "tail": "bushy", "snout": "long",
            "size": "small"},
    "cat": {"type": "quadruped", "color": "#e0a060", "belly": "#f5e6d0", "ears": "pointy", "tail": "thin", "snout": "short",
            "size": "small", "pattern": "stripes", "pattern_color": "#b5651d"},
    "horse": {"type": "quadruped", "color": "#7a4b2a", "belly": "#7a4b2a", "ears": "pointy", "tail": "bushy", "snout": "long",
              "legs": "long", "size": "large", "mane": "#2b2118"},
    "bear": {"type": "quadruped", "color": "#5c3b24", "belly": "#7a5232", "ears": "round", "tail": "short", "size": "large",
             "legs": "short"},
    "deer": {"type": "quadruped", "color": "#b5834f", "belly": "#f0e0c8", "ears": "pointy", "tail": "short", "legs": "long",
             "horns": "#6f4428", "pattern": "spots", "pattern_color": "#f5f0e6"},
    "pig": {"type": "quadruped", "color": "#f2a6b4", "belly": "#f7c6cf", "ears": "floppy", "tail": "curly", "snout": "short",
            "legs": "short", "nose": "#d9768a"},
    "cow": {"type": "quadruped", "color": "#f2f2f2", "belly": "#f2f2f2", "ears": "floppy", "tail": "thin", "size": "large",
            "horns": "#efe6cf", "pattern": "spots", "pattern_color": "#23232b", "nose": "#e8a0a8"},
    "rabbit": {"type": "quadruped", "color": "#c9c3bb", "belly": "#f5f0e6", "ears": "long", "tail": "short", "snout": "short",
               "size": "small", "legs": "short", "nose": "#e8a0a8"},
    "lion": {"type": "quadruped", "color": "#d9a45b", "belly": "#efd9a8", "ears": "round", "tail": "long", "size": "large",
             "mane": "#9c5a1c"},
    "tiger": {"type": "quadruped", "color": "#e67e22", "belly": "#f5f0e6", "ears": "round", "tail": "long", "size": "large",
              "pattern": "stripes", "pattern_color": "#23232b"},
    "sheep": {"type": "quadruped", "color": "#efe9dc", "belly": "#efe9dc", "ears": "floppy", "tail": "short", "snout": "short",
              "legs": "short", "nose": "#3a3a46"},
    "lizard": {"type": "quadruped", "color": "#4f9d4f", "belly": "#b5d98a", "ears": "none", "tail": "long", "snout": "long",
               "legs": "short", "size": "small", "pattern": "spots", "pattern_color": "#2d6a4f"},
    # kuşlar
    "chicken": {"type": "bird", "color": "#f5f0e6", "belly": "#ffffff", "wing": "#e0d8c8", "beak": "#f2c230", "crest": "#d62828",
                "tail": "fan", "legs_color": "#f2c230"},
    "duck": {"type": "bird", "color": "#f5f0e6", "belly": "#ffffff", "wing": "#d9d2c3", "beak": "#ff8c1a", "beak_shape": "flat",
             "legs_color": "#ff8c1a", "legs": "short"},
    "owl": {"type": "bird", "color": "#8b5a2b", "belly": "#d9c7a3", "wing": "#6f4428", "beak": "#e0b24a", "beak_shape": "hooked",
            "eyes": "#f2c230", "tail": "short", "legs": "short", "size": "medium"},
    "eagle": {"type": "bird", "color": "#5c3b24", "belly": "#5c3b24", "wing": "#4a2f1e", "head": "#f5f0e6", "beak": "#f2c230",
              "beak_shape": "hooked", "tail": "long", "size": "large", "legs_color": "#f2c230"},
    "crow": {"type": "bird", "color": "#23232b", "belly": "#2f2f3a", "wing": "#1a1a22", "beak": "#3a3a46", "beak_shape": "long",
             "size": "small"},
    "parrot": {"type": "bird", "color": "#2e9e4f", "belly": "#f2c230", "wing": "#2f6fcf", "head": "#d62828", "beak": "#e8e0d0",
               "beak_shape": "hooked", "tail": "long"},
    "penguin": {"type": "bird", "color": "#23232b", "belly": "#f5f5f5", "wing": "#23232b", "beak": "#ff8c1a", "legs": "short",
                "legs_color": "#ff8c1a", "tail": "short"},
    "pigeon": {"type": "bird", "color": "#8d8d96", "belly": "#b9b9c4", "wing": "#6b6b7e", "beak": "#3a3a46", "size": "small",
               "legs_color": "#d9768a"},
    # slimelar
    "slime": {"type": "slime", "color": "#52b788"},
    "jelly": {"type": "slime", "color": "#e86fa3", "shape": "tall"},
    "blob": {"type": "slime", "color": "#4cc9f0", "shape": "drop", "core": "#ffffff"},
}
SPECIES_NAMES = {  # tür -> (TR, EN)
    "dog": ("köpek", "dog"), "wolf": ("kurt", "wolf"), "fox": ("tilki", "fox"), "cat": ("kedi", "cat"), "horse": ("at", "horse"),
    "bear": ("ayı", "bear"), "deer": ("geyik", "deer"), "pig": ("domuz", "pig"), "cow": ("inek", "cow"), "rabbit": ("tavşan", "rabbit"),
    "lion": ("aslan", "lion"), "tiger": ("kaplan", "tiger"), "sheep": ("koyun", "sheep"), "lizard": ("kertenkele", "lizard"),
    "chicken": ("tavuk", "chicken"), "duck": ("ördek", "duck"), "owl": ("baykuş", "owl"), "eagle": ("kartal", "eagle"),
    "crow": ("karga", "crow"), "parrot": ("papağan", "parrot"), "penguin": ("penguen", "penguin"), "pigeon": ("güvercin", "pigeon"),
    "slime": ("slime", "slime"), "jelly": ("jöle", "jelly"), "blob": ("balçık", "blob"),
}
DEFAULTS = {
    "quadruped": {"size": "medium", "legs": "normal", "snout": "normal", "ears": "pointy", "tail": "long", "pattern": "none",
                  "color": "#a0703c", "belly": None, "eyes": DARK, "pattern_color": "#23232b", "horns": None, "mane": None, "nose": DARK},
    "bird": {"size": "medium", "legs": "normal", "beak_shape": "short", "tail": "short", "color": "#8d8d96", "belly": None,
             "wing": None, "head": None, "beak": "#f2c230", "legs_color": "#e0a030", "crest": None, "eyes": DARK},
    "slime": {"size": "medium", "shape": "round", "mouth": "smile", "color": "#52b788", "core": None, "eyes": DARK, "shine": True},
}


def normalize(raw: dict, color_fn, warn: list) -> dict | None:
    """Tarifteki "animal" alanını doğrular (spec.validate kullanır). color_fn(değer, varsayılan) -> hex|None."""
    if not isinstance(raw, dict):
        return None
    species = raw.get("species")
    base = dict(SPECIES.get(species, {}))
    if species and species not in SPECIES:
        warn.append("animal.species: unknown %r (known: %s)" % (species, ", ".join(SPECIES)))
    t = raw.get("type") or base.get("type")
    if t not in TYPES:
        warn.append("animal.type: must be one of %s" % ", ".join(TYPES))
        return None
    if base.get("type") not in (None, t):
        base = {}
    out = {**DEFAULTS[t], **base, "type": t}
    if species in SPECIES and SPECIES[species]["type"] == t:
        out["species"] = species
    for k, opts in OPTIONS[t].items():
        if k in raw:
            if raw[k] in opts:
                out[k] = raw[k]
            else:
                warn.append("animal.%s: unknown option %r (%s)" % (k, raw[k], ", ".join(opts)))
    for k in COLOR_KEYS[t]:
        if k in raw:
            if raw[k] in (None, False):
                out[k] = None
            else:
                c = color_fn(raw[k], None)
                if c is None:
                    warn.append("animal.%s: invalid colour %r" % (k, raw[k]))
                else:
                    out[k] = c
    if t == "slime" and "shine" in raw:
        out["shine"] = bool(raw["shine"])
    for k in ("color", "eyes"):
        out[k] = out.get(k) or DEFAULTS[t][k]
    return out


# --- Ortak yardımcılar ----------------------------------------------------------------------------

def _anchors(head, face, chest, back, hand, hip, z_front=8.5, z_behind=-1):
    """Özel parça bağlanma noktaları: ad -> (kemik, (x, y), ön z, arka z, varsayılan katman)."""
    return {"head": (head[0], head[1], 7.5, 1.5, "front"), "face": (face[0], face[1], 7.6, 1.5, "front"),
            "chest": (chest[0], chest[1], 5.5, 1.5, "front"), "back": (back[0], back[1], 5.5, z_behind, "behind"),
            "hand": (hand[0], hand[1], z_front, 1.4, "front"), "offhand": (hand[0], hand[1], z_front, 1.4, "front"),
            "hip": (hip[0], hip[1], 5.5, z_behind, "behind")}


def build(a: dict, view: str) -> tuple[Rig, dict]:
    return {"quadruped": _quad, "bird": _bird, "slime": _slime}[a["type"]](a, view)


# --- Dört ayaklı ------------------------------------------------------------------------------------

def _quad(a: dict, view: str) -> tuple[Rig, dict]:
    r = Rig()
    k = SIZES[a["size"]]
    bw, bh = (10, 14, 18)[k], (5, 6, 8)[k]
    leg = {"short": 3, "normal": 5, "long": 7}[a["legs"]] + k
    hw, hh = (6, 7, 8)[k], (5, 6, 7)[k]
    fur = a["color"]
    belly = a.get("belly") or fur
    by1 = GROUND - leg          # gövdenin alt satırı
    by0 = by1 - bh + 1
    knee = by1 + (GROUND - by1) // 2
    rng = random.Random("%s%s" % (fur, a.get("pattern")))

    def pattern(x0, y0, x1, y1):
        if a["pattern"] == "spots":
            pc = r.part(a["pattern_color"])
            for _ in range(max(3, (x1 - x0) * (y1 - y0) // 12)):
                x, y = rng.randint(x0 + 1, x1 - 2), rng.randint(y0, y1 - 2)
                r.rect(x, y, x + 1, y + (rng.random() < 0.5), pc)
        elif a["pattern"] == "stripes":
            pc = r.part(a["pattern_color"])
            for x in range(x0 + 2, x1 - 1, 3):
                r.rect(x, y0, x, y0 + max(1, (y1 - y0) // 2), pc)

    if view == "side":
        bx0 = 15 - bw // 2
        bx1 = bx0 + bw - 1
        hx0 = bx1 - 2
        hx1 = hx0 + hw - 1
        hy1 = by0 + 2
        hy0 = hy1 - hh + 1
        r.bone("root", None, (15.5, by1 + 0.5))
        r.bone("body", "root", (15.5, (by0 + by1) / 2 + 0.5))
        r.bone("head", "body", (hx0 + 1.5, hy1 + 0.5))
        r.bone("tail", "body", (bx0 + 0.5, by0 + 1.5))
        legs = (("b_far", bx0 + 3, True, 1), ("f_far", bx1 - 2, True, 1), ("b_near", bx0 + 1, False, 3), ("f_near", bx1 - 3, False, 3))
        for name, x, darker, z in legs:
            r.bone(name, "root", (x + 1.0, by1 + 0.5))
            r.bone(name + "_low", name, (x + 1.0, knee + 0.5))
            r.layer(name, name, z)
            r.rect(x, by1 - 1, x + 1, knee, r.part(fur, darker))
            r.layer(name + "_low", name + "_low", z)
            r.rect(x, knee + 1, x + 1, GROUND, r.part(fur, darker))
            r.rect(x, GROUND, x + 2, GROUND, r.part(fur, True))
        # kuyruk
        r.layer("tail", "tail", 0)
        tp = r.part(fur)
        tail = a["tail"]
        if tail == "short":
            r.rect(bx0 - 2, by0, bx0, by0 + 1, tp)
        elif tail == "long":
            r.line(bx0, by0 + 1, bx0 - 4, by0 - 3, tp, 2)
        elif tail == "bushy":
            r.line(bx0, by0 + 1, bx0 - 3, by0, tp, 2)
            r.ellipse(bx0 - 5, by0 - 1, 3, 2, tp)
            r.rect(bx0 - 8, by0 - 1, bx0 - 7, by0, r.part(belly))
        elif tail == "thin":
            r.line(bx0, by0 + 1, bx0 - 5, by0 - 3, tp, 1)
            r.line(bx0 - 5, by0 - 3, bx0 - 6, by0 - 5, tp, 1)
        elif tail == "curly":
            r.line(bx0, by0 + 1, bx0 - 2, by0 - 1, tp, 1)
            r.rect(bx0 - 3, by0 - 2, bx0 - 2, by0 - 2, tp)
            r.put(bx0 - 3, by0 - 1, tp)
        # gövde
        r.layer("body", "body", 2)
        r.round_rect(bx0, by0, bx1, by1, r.part(fur))
        if belly != fur:
            r.rect(bx0 + 2, by1 - (k > 0), bx1 - 2, by1, r.part(belly))
        pattern(bx0 + 1, by0 + 1, bx1 - 2, by1 - 1)
        if a.get("mane"):
            r.rect(bx1 - 5, by0 - 1, bx1 - 1, by0, r.part(a["mane"]))
        # kafa
        r.layer("head", "head", 4)
        hp = r.part(fur)
        r.round_rect(hx0, hy0, hx1, hy1, hp)
        sl = {"short": 1, "normal": 2, "long": 4}[a["snout"]]
        r.rect(hx1, hy1 - 2, hx1 + sl, hy1, r.part(belly))
        r.put(hx1 + sl, hy1 - 2, r.part(a.get("nose") or DARK, flat=True))
        ep = r.part(a["eyes"], flat=True)
        r.rect(hx1 - 2, hy0 + 2, hx1 - 2, hy0 + 2 + (k > 0), ep)
        ears = a["ears"]
        if ears == "pointy":
            r.poly([(hx0 + 1, hy0), (hx0 + 4, hy0), (hx0 + 1, hy0 - 3)], r.part(fur))
        elif ears == "floppy":
            r.rect(hx0 + 1, hy0 + 1, hx0 + 2, hy0 + 4, r.part(fur, True))
        elif ears == "round":
            r.round_rect(hx0, hy0 - 2, hx0 + 2, hy0, r.part(fur))
        elif ears == "long":
            r.rect(hx0 + 1, hy0 - 5, hx0 + 2, hy0, r.part(fur))
            r.rect(hx0 + 2, hy0 - 4, hx0 + 2, hy0 - 1, r.part(belly))
        if a.get("horns"):
            hn = r.part(a["horns"])
            r.line(hx0 + 3, hy0, hx0 + 1, hy0 - 3, hn, 1)
            r.line(hx0 + 2, hy0 - 2, hx0 + 4, hy0 - 4, hn, 1)
        if a.get("mane"):
            r.rect(hx0 - 1, hy0 + 1, hx0 + 1, hy1 + 1, r.part(a["mane"]))
        anchors = _anchors(("head", (hx0 + 3, hy0)), ("head", (hx1, hy0 + 2)), ("body", (bx1, by0 + 2)),
                           ("body", ((bx0 + bx1) // 2, by0)), ("head", (hx1 + sl, hy1)), ("tail", (bx0, by0 + 1)))
        return r, anchors

    # ön / arka
    back = view == "back"
    bw2 = (4, 5, 6)[k]
    hw2 = (3, 4, 4)[k]
    hy1 = by0 + 3
    hy0 = hy1 - hh + 1
    hx0, hx1 = 16 - hw2, 15 + hw2
    r.bone("root", None, (16.0, by1 + 0.5))
    r.bone("body", "root", (16.0, (by0 + by1) / 2 + 0.5))
    r.bone("head", "body", (16.0, hy1 + 0.5))
    r.bone("tail", "body", (16.0, by0 + 0.5))
    near = ((16 - bw2 + 1, "l"), (14 + bw2 - 1, "r"))        # yakın çift (önde ön bacaklar, arkada arka bacaklar)
    far = ((16 - bw2 + 3, "l"), (12 + bw2 - 1, "r"))
    for pair, (x, side), darker, z, short in [("f" if not back else "b", n, False, 3, 0) for n in near] + \
                                              [("b" if not back else "f", f, True, 1, 1) for f in far]:
        name = "%s_%s" % (pair, side)
        r.bone(name, "root", (x + 1.0, by1 + 0.5))
        r.bone(name + "_low", name, (x + 1.0, knee + 0.5))
        r.layer(name, name, z)
        r.rect(x, by1 - 1, x + 1, knee, r.part(fur, darker))
        r.layer(name + "_low", name + "_low", z)
        r.rect(x, knee + 1, x + 1, GROUND - short, r.part(fur, darker))
    r.layer("body", "body", 2)
    r.round_rect(16 - bw2, by0, 15 + bw2, by1, r.part(fur))
    if not back and belly != fur:
        r.rect(14, by0 + 2, 17, by1, r.part(belly))
    if back:
        pattern(16 - bw2, by0, 15 + bw2, by1 - 1)
    if a.get("mane") and not back:
        r.layer("mane", "head", 3.5)
        r.round_rect(hx0 - 1, hy0 + 1, hx1 + 1, hy1 + 1, r.part(a["mane"]))
    # kafa: önden gövdenin önünde, arkadan gövdenin arkasında (yalnız üstü görünür)
    r.layer("head", "head", 1.5 if back else 4)
    hp = r.part(fur)
    r.round_rect(hx0, hy0, hx1, hy1, hp)
    if back and a.get("mane"):
        r.round_rect(hx0 - 1, hy0 + 1, hx1 + 1, hy1 + 1, r.part(a["mane"]))
    if not back:
        long_snout = a["snout"] == "long"
        r.rect(14, hy1 - 2 - long_snout, 17, hy1, r.part(belly))
        r.rect(15, hy1 - 2 - long_snout, 16, hy1 - 2 - long_snout, r.part(a.get("nose") or DARK, flat=True))
        ep = r.part(a["eyes"], flat=True)
        for x in (hx0 + 1, hx1 - 1):
            r.rect(x, hy0 + 2, x, hy0 + 2 + (k > 0), ep)
    ears = a["ears"]
    for sgn, ex in ((-1, hx0), (1, hx1)):
        if ears == "pointy":
            if sgn < 0:
                r.poly([(hx0, hy0), (hx0 + 3, hy0), (hx0, hy0 - 3)], r.part(fur))
            else:
                r.poly([(hx1 - 2, hy0), (hx1 + 1, hy0), (hx1 + 1, hy0 - 3)], r.part(fur))
        elif ears == "floppy":
            r.rect(ex + sgn, hy0 + 1, ex + sgn * 2, hy0 + 4, r.part(fur, True))
        elif ears == "round":
            r.round_rect(min(ex, ex + sgn * 2), hy0 - 2, max(ex, ex + sgn * 2), hy0, r.part(fur))
        elif ears == "long":
            r.rect(min(ex, ex - sgn), hy0 - 5, max(ex, ex - sgn), hy0, r.part(fur))
    if a.get("horns"):
        hn = r.part(a["horns"])
        r.line(hx0 + 1, hy0, hx0 - 1, hy0 - 3, hn, 1)
        r.line(hx1 - 1, hy0, hx1 + 1, hy0 - 3, hn, 1)
    # kuyruk
    tail = a["tail"]
    if tail != "none":
        r.layer("tail", "tail", 5 if back else 0)
        tp = r.part(fur)
        if back:
            if tail == "short":
                r.rect(15, by0, 16, by0 + 1, tp)
            elif tail in ("long", "thin"):
                r.line(16, by0 + 1, 16 + (tail == "thin"), by0 - 4, tp, 2 if tail == "long" else 1)
            elif tail == "bushy":
                r.ellipse(16, by0 - 2, 2, 3, tp)
            elif tail == "curly":
                r.rect(15, by0 - 1, 17, by0 - 1, tp)
                r.put(17, by0 - 2, tp)
        elif tail in ("long", "bushy", "thin"):
            r.line(17, by0, 19, by0 - 4, tp, 2 if tail != "thin" else 1)
    anchors = _anchors(("head", (16, hy0)), ("head", (16, hy0 + 2)), ("body", (16, by0 + 2)), ("body", (16, by0)),
                       ("head", (16, hy1)), ("tail", (16, by0)))
    return r, anchors


# --- Kuş ------------------------------------------------------------------------------------------

def _bird(a: dict, view: str) -> tuple[Rig, dict]:
    r = Rig()
    k = SIZES[a["size"]]
    rx, ry, hr = (4, 5, 6)[k], (3, 4, 5)[k], (2, 3, 3)[k]
    leg = {"short": 2, "normal": 3, "long": 5}[a["legs"]] + k
    body = a["color"]
    belly = a.get("belly") or body
    wing = a.get("wing") or body
    head = a.get("head") or body
    cy = GROUND - leg - ry
    if view == "side":
        cx = 15
        hcx, hcy = cx + rx - 2, cy - ry - hr + 3
        r.bone("root", None, (cx + 0.5, GROUND + 0.5))
        r.bone("body", "root", (cx + 0.5, cy + 0.5))
        r.bone("head", "body", (hcx - 0.5, hcy + hr + 0.5))
        r.bone("tail", "body", (cx - rx + 0.5, cy + 0.5))
        r.bone("wing_n", "body", (cx + 1.5, cy - ry + 1.5))
        r.bone("wing_f", "body", (cx + 0.5, cy - ry + 1.5))
        for name, x, darker, z in (("leg_f", cx, True, 1), ("leg_n", cx - 2, False, 3)):
            r.bone(name, "root", (x + 0.5, cy + ry + 0.5))
            r.layer(name, name, z)
            lp = r.part(a["legs_color"], darker)
            r.rect(x, cy + ry, x, GROUND, lp)
            r.rect(x, GROUND, x + 2, GROUND, lp)
        r.layer("wing_f", "wing_f", 0.5)
        r.ellipse(cx - 1, cy, rx - 1, ry - 1, r.part(wing, True))
        r.layer("tail", "tail", 1.5)
        tp = r.part(wing)
        if a["tail"] == "short":
            r.rect(cx - rx - 2, cy - 1, cx - rx, cy, tp)
        elif a["tail"] == "long":
            r.poly([(cx - rx + 1, cy - 1), (cx - rx - 6, cy - 3), (cx - rx - 6, cy), (cx - rx + 1, cy + 2)], tp)
        else:   # fan
            r.poly([(cx - rx + 1, cy), (cx - rx - 3, cy - 6), (cx - rx - 5, cy - 3), (cx - rx - 4, cy + 1), (cx - rx + 1, cy + 2)], tp)
        r.layer("body", "body", 2)
        r.ellipse(cx, cy, rx, ry, r.part(body))
        if belly != body:
            r.ellipse(cx + 1, cy + 1, rx - 2, ry - 2, r.part(belly))
        r.layer("wing_n", "wing_n", 3.5)
        r.ellipse(cx - 1, cy, rx - 1, ry - 1, r.part(wing))
        r.layer("head", "head", 4)
        r.ellipse(hcx, hcy, hr, hr, r.part(head))
        hx = hcx + hr
        bp = r.part(a["beak"])
        shape = a["beak_shape"]
        if shape == "short":
            r.rect(hx + 1, hcy, hx + 2, hcy, bp)
            r.put(hx + 1, hcy + 1, bp)
        elif shape == "long":
            r.rect(hx + 1, hcy, hx + 4, hcy, bp)
            r.rect(hx + 1, hcy + 1, hx + 2, hcy + 1, bp)
        elif shape == "hooked":
            r.rect(hx + 1, hcy - 1, hx + 2, hcy, bp)
            r.put(hx + 2, hcy + 1, bp)
        else:   # flat (ördek)
            r.rect(hx + 1, hcy + 1, hx + 3, hcy + 2, bp)
        r.put(hcx + 1, hcy - 1, r.part(a["eyes"], flat=True))
        if a.get("crest"):
            cp = r.part(a["crest"])
            r.rect(hcx - 1, hcy - hr - 1, hcx + 1, hcy - hr, cp)
            r.put(hcx, hcy - hr - 2, cp)
        anchors = _anchors(("head", (hcx, hcy - hr)), ("head", (hcx + 1, hcy - 1)), ("body", (cx + rx, cy)),
                           ("body", (cx - 1, cy - ry)), ("head", (hx + 2, hcy + 1)), ("tail", (cx - rx, cy)))
        return r, anchors

    back = view == "back"
    cx = 16
    hcy = cy - ry - hr + 2
    r.bone("root", None, (16.0, GROUND + 0.5))
    r.bone("body", "root", (16.0, cy + 0.5))
    r.bone("head", "body", (16.0, hcy + hr + 0.5))
    r.bone("tail", "body", (16.0, cy + ry + 0.5))
    for name, x in (("leg_l", 14), ("leg_r", 17)):
        r.bone(name, "root", (x + 0.5, cy + ry + 0.5))
        r.layer(name, name, 1)
        lp = r.part(a["legs_color"])
        r.rect(x, cy + ry, x, GROUND, lp)
        r.rect(x - (name == "leg_l"), GROUND, x + (name == "leg_r"), GROUND, lp)
    for name, x, sgn in (("wing_l", cx - rx, -1), ("wing_r", cx + rx, 1)):
        r.bone(name, "body", (x + 0.5, cy - ry + 1.5))
        r.layer(name, name, 3)
        r.ellipse(x, cy, 1 + k // 2, ry - 1, r.part(wing))
    if back:
        r.layer("tail", "tail", 3.5)
        tp = r.part(wing)
        w = 1 if a["tail"] == "short" else 2
        r.rect(16 - w, cy + ry - 1, 15 + w, cy + ry + (1 if a["tail"] == "short" else 3), tp)
    r.layer("body", "body", 2)
    r.ellipse(cx, cy, rx, ry, r.part(body))
    if not back and belly != body:
        r.ellipse(cx, cy + 1, rx - 2, ry - 2, r.part(belly))
    r.layer("head", "head", 4)
    r.ellipse(cx, hcy, hr, hr, r.part(head))
    if a.get("crest"):
        cp = r.part(a["crest"])
        r.rect(15, hcy - hr - 2, 16, hcy - hr, cp)
    if not back:
        ep = r.part(a["eyes"], flat=True)
        r.put(cx - 2, hcy, ep)
        r.put(cx + 2, hcy, ep)
        bp = r.part(a["beak"])
        if a["beak_shape"] == "flat":
            r.rect(cx - 1, hcy + 1, cx + 1, hcy + 2, bp)
        else:
            r.rect(cx, hcy + 1, cx, hcy + 1 + (a["beak_shape"] in ("long", "hooked")), bp)
    anchors = _anchors(("head", (16, hcy - hr)), ("head", (16, hcy)), ("body", (16, cy)), ("body", (16, cy - ry)),
                       ("head", (16, hcy + 2)), ("tail", (16, cy + ry)))
    return r, anchors


# --- Slime ----------------------------------------------------------------------------------------

def _slime(a: dict, view: str) -> tuple[Rig, dict]:
    r = Rig()
    k = SIZES[a["size"]]
    rx, ry = (5, 7, 9)[k], (4, 5, 7)[k]
    if a["shape"] == "tall":
        ry += 2
        rx -= 1
    cx = 15 if view == "side" else 16
    cy = GROUND - ry
    r.bone("root", None, (cx + 0.5, GROUND + 0.5))
    r.bone("body", "root", (cx + 0.5, GROUND + 0.5))      # ölçek tabandan: ezilince yere basık kalır
    r.layer("body", "body", 2)
    bp = r.part(a["color"])
    r.ellipse(cx, cy, rx, ry, bp)
    r.rect(cx - rx + 1, cy, cx + rx - 1, GROUND, bp)
    for x in (cx - rx + 1, cx + rx - 1):          # alt köşeleri yuvarla
        r.clear(x, GROUND)
    if a["shape"] == "drop":
        r.poly([(cx - 2, cy - ry + 2), (cx + 3, cy - ry + 2), (cx + 1, cy - ry - 3)], bp)
    if a.get("core"):
        r.ellipse(cx, cy + 1, max(1, rx // 3), max(1, ry // 3), r.part(a["core"]))
    if a.get("shine", True):
        sh = r.part("#ffffff", flat=True)
        r.rect(cx - rx + 2, cy - ry + 2, cx - rx + 3, cy - ry + 2, sh)
        r.put(cx - rx + 2, cy - ry + 3, sh)
    face_x = cx + (2 if view == "side" else 0)
    ey = cy - 1
    if view != "back":
        ep = r.part(a["eyes"], flat=True)
        for x in ((face_x - 2, face_x + 2) if view == "front" else (face_x, face_x + 3)):
            r.rect(x, ey, x, ey + 1, ep)
        mouth = a["mouth"]
        if mouth != "none":
            mp = r.part("#1d1a26", flat=True)
            mx = face_x if view == "front" else face_x + 1
            if mouth == "smile":
                r.put(mx - 1, ey + 3, mp)
                r.put(mx + 1, ey + 3, mp)
                r.put(mx, ey + 4, mp)
            else:
                r.rect(mx - 1, ey + 3, mx + 1, ey + 4, mp)
    anchors = _anchors(("body", (cx, cy - ry)), ("body", (face_x, ey)), ("body", (cx + rx, cy)), ("body", (cx, cy - ry + 2)),
                       ("body", (cx + rx, cy + 2)), ("body", (cx - rx, GROUND - 2)))
    return r, anchors
