"""Karakter tarifinin (spec) biçimi ve doğrulaması.

Claude'un yazdığı tarif olduğu gibi çizilmez: önce burada temizlenir. Bilinmeyen seçenek, bozuk renk ya da aralık
dışı sayı varsayılanla değiştirilir ve bir uyarı olarak bildirilir; böylece kötü bir cevap uygulamayı çökertmez.
"""
from __future__ import annotations

import re

from .character import DEFAULT, OPTIONS

HEX = re.compile(r"^#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})$")

# silah türü -> {seçenek: tür}; "color" renk, (a, b) tam sayı aralığı, bool evet/hayır
WEAPON_OPTS = {
    "sword": {"blade": "color", "hilt": "color", "grip": "color", "length": (5, 11)},
    "axe": {"handle": "color", "head": "color", "length": (6, 11), "double": bool},
    "staff": {"handle": "color", "gem": "color", "claw": "color", "length": (9, 14)},
    "spear": {"handle": "color", "tip": "color", "length": (8, 14)},
    "bow": {"wood": "color", "size": (5, 8)},
}
HAT_EXTRAS = {"wizard": ["band"], "helmet": ["plume"], "viking": ["horn"], "tophat": ["band"], "straw": ["band"]}

SCHEMA = """\
{
  "skin": "#rrggbb",                      skin tone
  "eyes": "#rrggbb",                      eye colour (dark reads best at this size)
  "build": "thin" | "normal" | "fat",
  "height": "short" | "normal" | "tall",
  "hair": {"style": "short" | "long" | "spiky" | "ponytail" | "bun" | "mohawk" | "afro" | "braids" | "bald", "color": "#rrggbb"},
  "beard": "#rrggbb" or null,
  "top": {"style": "shirt" | "vest" | "armor" | "robe" | "tunic" | "coat", "color": "#rrggbb"},
                                          tunic = shirt with a short skirt; coat = long open coat with tails
  "vest_inner": "#rrggbb",                for "vest" and "coat": the shirt showing under it
  "belt": "#rrggbb" or null,
  "legs": "#rrggbb",                      trousers (hidden under a robe)
  "pants": "long" | "short",              short = shorts, bare shins
  "shoes": "#rrggbb",
  "boots": true | false,                  tall boots in the shoe colour
  "gloves": "#rrggbb" or null,
  "hat": null or {"style": "wizard" | "hood" | "helmet" | "viking" | "cap" | "crown" | "bandana" | "tophat" | "straw",
                  "color": "#rrggbb", optional: "band" (wizard/tophat/straw band), "plume" (helmet plume), "horn" (viking horns)},
  "cape": "#rrggbb" or null,
  "backpack": "#rrggbb" or null,
  "scarf": "#rrggbb" or null,
  "mask": "#rrggbb" or null,              cloth over the lower face (ninja, bandit)
  "glasses": "#rrggbb" or null,           frame colour
  "eyepatch": true | false,
  "ears": "normal" | "elf",               elf = long pointed ears
  "horns": "#rrggbb" or null,             small horns on the head (demon, faun)
  "offhand": null or {"type": "shield" | "book" | "lantern", "color": "#rrggbb"},   held in the other hand
  "custom_parts": [ ... ]                 parts you draw yourself (wings, tail, special hat...), see add_character_part
  "animal": null or {...}                 NON-HUMAN BODY. When set, every humanoid field above is ignored (custom_parts still work):
     {"type": "quadruped", "species": dog|wolf|fox|cat|horse|bear|deer|pig|cow|rabbit|lion|tiger|sheep|lizard,
      "size": small|medium|large, "legs": short|normal|long, "snout": short|normal|long,
      "ears": pointy|floppy|round|long|none, "tail": short|long|bushy|thin|curly|none, "pattern": none|spots|stripes,
      colours: "color" (fur), "belly", "eyes", "pattern_color", "nose", "horns" or null, "mane" or null}
     {"type": "bird", "species": chicken|duck|owl|eagle|crow|parrot|penguin|pigeon, "size", "legs",
      "beak_shape": short|long|hooked|flat, "tail": short|long|fan,
      colours: "color", "belly", "wing", "head", "beak", "legs_color", "crest" or null, "eyes"}
     {"type": "slime", "species": slime|jelly|blob, "size", "shape": round|tall|drop, "mouth": smile|open|none,
      colours: "color", "core" or null, "eyes", "shine": true|false}
     "species" fills in sensible defaults; any field you give overrides it.
  "weapon": null or {"type": "sword" | "axe" | "staff" | "spear" | "bow", "seed": 0-99, optional colours/sizes:
                     sword: blade, hilt, grip, length 5-11 | axe: handle, head, length 6-11, double true/false |
                     staff: handle, gem, claw, length 9-14 | spear: handle, tip, length 8-14 | bow: wood, size 5-8}
}
Notes: "hood" and "helmet" hide the hair (except long hair). A robe hides the legs. The character is 32x32 pixels,
so pick strong, readable colours with clear contrast between skin, hair, clothes and hat."""


def color(value, fallback: str | None) -> str | None:
    if isinstance(value, str):
        m = HEX.match(value.strip())
        if m:
            h = m.group(1)
            if len(h) == 3:
                h = "".join(c * 2 for c in h)
            return "#" + h.lower()
    return fallback


def validate(raw: dict) -> tuple[dict, list[str]]:
    """Tarifi temizler. Döner: (çizilmeye hazır tarif, uyarılar)."""
    warn: list[str] = []
    raw = raw if isinstance(raw, dict) else {}
    s: dict = {}

    def col(key, optional=False):
        v = raw.get(key)
        if v is None and optional:
            return None
        c = color(v, None)
        if c is None:
            if v is not None:
                warn.append("%s: geçersiz renk %r, varsayılan kullanıldı" % (key, v))
            return None if optional else DEFAULT[key]
        return c

    def choice(key, value, options, fallback):
        if value in options:
            return value
        if value is not None:
            warn.append("%s: bilinmeyen seçenek %r, %r kullanıldı" % (key, value, fallback))
        return fallback

    def styled(key, options, fallback_style, fallback_color):
        v = raw.get(key)
        if isinstance(v, str):
            v = {"style": v}
        if not isinstance(v, dict):
            return None
        style = choice(key + ".style", v.get("style"), options, fallback_style)
        if style is None:
            return None
        return {"style": style, "color": color(v.get("color"), None) or fallback_color, **{
            k: c for k, c in ((k, color(v.get(k), None)) for k in HAT_EXTRAS.get(style, [])) if c}}

    for key in ("skin", "eyes", "legs", "shoes"):
        s[key] = col(key)
    for key in ("beard", "belt", "cape"):
        s[key] = col(key, optional=True)
    s["build"] = choice("build", raw.get("build"), OPTIONS["build"], "normal")
    s["height"] = choice("height", raw.get("height"), OPTIONS["height"], "normal")
    s["hair"] = styled("hair", OPTIONS["hair"], "short", "#5a3825") or {"style": "bald", "color": "#5a3825"}
    s["top"] = styled("top", OPTIONS["top"], "shirt", "#3b6fb6") or dict(DEFAULT["top"])
    if s["top"]["style"] == "vest":
        s["vest_inner"] = color(raw.get("vest_inner"), "#e8e0d0")
    s["hat"] = styled("hat", OPTIONS["hat"], None, "#888888") if raw.get("hat") else None

    s["pants"] = choice("pants", raw.get("pants"), OPTIONS["pants"], "long")
    s["ears"] = choice("ears", raw.get("ears"), OPTIONS["ears"], "normal")
    s["boots"] = bool(raw.get("boots"))
    s["eyepatch"] = bool(raw.get("eyepatch"))
    for key in ("gloves", "backpack", "scarf", "mask", "glasses", "horns"):
        v = raw.get(key)
        s[key] = color(v, None) if v not in (None, False) else None
        if v not in (None, False) and s[key] is None:
            s[key] = {"glasses": "#2b2b2b", "horns": "#efe6cf"}.get(key) if v is True else None
            if s[key] is None:
                warn.append("%s: geçersiz renk %r, atlandı" % (key, v))
    if s["top"]["style"] == "coat":
        s["vest_inner"] = color(raw.get("vest_inner"), "#e8e0d0")
    oh = raw.get("offhand")
    if isinstance(oh, str):
        oh = {"type": oh}
    if isinstance(oh, dict) and oh.get("type") in OPTIONS["offhand"]:
        s["offhand"] = {"type": oh["type"], "color": color(oh.get("color"), None) or
                        {"shield": "#8b2e2e", "book": "#5c3b24", "lantern": "#ffe066"}[oh["type"]]}
    else:
        if oh:
            warn.append("offhand: bilinmeyen eşya %r, atlandı" % (oh,))
        s["offhand"] = None

    s["custom_parts"] = []
    from .freedraw import validate_part
    for part in (raw.get("custom_parts") or [])[:8] if isinstance(raw.get("custom_parts"), list) else []:
        clean, w2 = validate_part(part)
        warn += w2
        if clean:
            s["custom_parts"].append(clean)

    s["animal"] = None
    if raw.get("animal"):
        from .animals import normalize as animal_normalize
        s["animal"] = animal_normalize(raw["animal"], color, warn)

    w = raw.get("weapon")
    if isinstance(w, str):
        w = {"type": w}
    if isinstance(w, dict) and w.get("type") in WEAPON_OPTS:
        clean = {"type": w["type"]}
        try:
            clean["seed"] = max(0, min(999, int(w.get("seed", 0))))
        except (TypeError, ValueError):
            clean["seed"] = 0
        for k, kind in WEAPON_OPTS[w["type"]].items():
            if k not in w:
                continue
            if kind == "color":
                c = color(w[k], None)
                if c:
                    clean[k] = c
            elif kind is bool:
                clean[k] = bool(w[k])
            else:
                try:
                    clean[k] = max(kind[0], min(kind[1], int(w[k])))
                except (TypeError, ValueError):
                    warn.append("weapon.%s: sayı değil, atlandı" % k)
        s["weapon"] = clean
    else:
        if w:
            warn.append("weapon: bilinmeyen silah %r, silahsız çizildi" % (w,))
        s["weapon"] = None
    if raw.get("name"):
        s["name"] = str(raw["name"])[:60]
    return s, warn
