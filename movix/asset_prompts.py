"""Asset üretimi için Claude yönergeleri: tek asset tarifi, tarif onarma ve tema paketi (araçsız, tek JSON cevap)."""
from __future__ import annotations

import json

from . import i18n
from .pixel import assets, blueprint, themes

STYLE = (
    "HOUSE STYLE: cute, chunky 16-bit pixel art. Light comes from the top-left. Use 2-5 materials; the renderer adds a "
    "shadow/base/light tone to every shaded material and a 1 px dark outline automatically, so draw solid shapes, not "
    "outlines. Keep details 1-2 px; avoid noise that reads as dirt. Leave a little empty space around props. "
    "Prefer theme roles (\"$wood\", \"$foliage\"...) for natural materials so the asset fits every theme; use fixed "
    "colours only for what must never change (gold coin, fire, skin).\n"
    "SIZES: icon/item 16x16, weapon 20x20 to 24x24, prop/plant/furniture 32x32, creature 32x32, building 48x48 to 64x64, "
    "tile 16x16 (tile: true, fills every pixel, edges wrap so it repeats seamlessly), effect 16x16 to 32x32 with frames.\n"
    "VARIETY: put the parts that should change between variants in 'vars' (rand/choice/chance) so every seed gives a "
    "different but recognisable version. Animated assets: set frames (2-8) and use f or wave(...) in expressions.\n"
)

FORMAT = (
    "BLUEPRINT FORMAT (JSON):\n"
    "{\"name\": \"2-4 words, English\", \"category\": one of {cats}, \"size\": [w, h], \"tags\": [\"english and {lang} words\"],\n"
    " \"tile\": false, \"shade\": true, \"outline\": true, \"frames\": 1, \"frame_ms\": 120,\n"
    " \"materials\": {\"name\": \"#rrggbb\" | \"$role\" | [\"#a\", \"$role\"] (seed picks one) | "
    "{\"color\": ..., \"darker\": true, \"flat\": true}},\n"
    " \"vars\": {\"name\": \"expression\"}, \"layers\": [ops...]}\n"
    "Coordinates: (0,0) is top-left, x right, y down; layers are drawn in order (later on top).\n"
    "Expressions: numbers or strings like \"16 - h/2\" using + - * / // % ** ( ) < > == and or not, names w h f n i and vars, "
    "functions rand(a,b) randf(a,b) choice(...) chance(p) min max abs round floor ceil sin cos sqrt clamp(v,a,b) "
    "wave(period, amplitude[, phase]).\n"
).replace("{cats}", ", ".join(blueprint.CATEGORIES))


def _intro() -> str:
    return ("You are the asset designer of Movix, a pixel-art game asset generator. You cannot output images; you write "
            "a drawing RECIPE (blueprint) that a renderer turns into pixels, and the same recipe gives endless variants "
            "with different seeds and themes.\n\n" + FORMAT.replace("{lang}", i18n.lang_name()) + blueprint.OP_DOC + "\n" + themes.describe_for_prompt()
            + "\n\n" + STYLE)


def blueprint_prompt(request: str, theme: str | None, similar: list[dict] | None = None) -> str:
    ex = json.dumps(blueprint.EXAMPLES[0], ensure_ascii=False)
    ex2 = json.dumps(blueprint.EXAMPLES[2], ensure_ascii=False)
    sim = ""
    if similar:
        sim = "Existing blueprints you may reuse ideas from:\n" + "\n".join(json.dumps(s, ensure_ascii=False)[:1500] for s in similar[:2]) + "\n\n"
    return (
        _intro()
        + "\nEXAMPLE (prop):\n" + ex + "\nEXAMPLE (animated effect):\n" + ex2 + "\n\n" + sim
        + "ASSET TO MAKE: %s\n" % request.strip()
        + ("Theme in use: %s (still use $roles; they will be filled with this theme)\n" % theme if theme else "")
        + "\nThink about the silhouette first (it must read at 1x), then 2-3 inner details. Build it with a few big shapes, "
        "then smaller ones; use 'pixels' stamps for small hand-placed details (faces, symbols, handles). "
        "Use 'mirror' for symmetric objects.\n"
        "Reply with ONLY a JSON object, no other text, no code fences:\n"
        "{\"blueprint\": {...}, \"summary\": \"ONE short sentence IN %s describing the asset\"}" % i18n.lang_name()
    )


def repair_prompt(request: str, bp: dict, problems: list[str]) -> str:
    return (
        _intro()
        + "\nYou wrote this blueprint for \"%s\":\n%s\n\n" % (request.strip(), json.dumps(bp, ensure_ascii=False))
        + "The renderer reported these problems:\n- " + "\n- ".join(problems[:20]) + "\n\n"
        "Fix them and keep the design. Reply with ONLY {\"blueprint\": {...}, \"summary\": \"...\"}."
    )


# --- Parça parça paket (texture pack) -------------------------------------------------------------

def plan_prompt(request: str, theme: str | None, count: int, kinds_hint: str = "") -> str:
    """Paket planı: yalnız parça listesi (çizim yok). Parçalar sonra tek tek, ayrı çağrılarla tarif edilir."""
    return (
        "You plan a pixel-art TEXTURE / ASSET PACK for a game, like the packs sold on asset stores: a consistent set of "
        "separate pieces sharing one style and palette. You do NOT draw now; you only list the pieces. Each piece will be "
        "designed later, one by one.\n\n"
        "PACK REQUEST: %s\n\n" % request.strip()
        + "Plan about %d pieces. Cover what a game needs for this pack: for a tileset, the base ground tiles first (several "
        "ground/floor/wall/path/water/liquid textures, 16x16, tile=true, 3-4 variants each so maps do not look repeated), "
        "then decoration tiles, then props/objects (32x32), then small items or icons (16x16), then effects if they fit. "
        "Each piece must be one clear object or texture (not a scene). Names unique, 1-3 words, English.\n" % count
        + "Every piece is designed NEW for this pack (there are no ready-made pieces): list exactly what this game "
        "needs, including the unusual, specific things the request implies.\n"
        + themes.describe_for_prompt() + "\n"
        + ("Use the built-in theme %r unless the request clearly needs other colours.\n" % theme if theme else
           "Pick the closest built-in theme, or define a custom one with all colour roles.\n")
        + "Reply with ONLY a JSON object, no other text, no code fences:\n"
        "{\"name\": \"pack name\", \"theme\": \"<theme key>\" or {\"name\": \"...\", \"feature\": \"%s\", \"<role>\": \"#rrggbb\", ...},\n"
        " \"style\": \"one sentence: shared look (materials, wear, mood, outline) every piece must follow\",\n"
        " \"pieces\": [{\"name\": \"...\", \"group\": \"terrain|walls|decor|props|items|effects|ui|...\", \"category\": one of %s,\n"
        "              \"size\": [w, h], \"variants\": 1-4, \"request\": \"what to draw, 1-2 sentences\"}],\n"
        " \"summary\": \"ONE sentence IN %s\"}" % ("|".join(themes.FEATURES), ", ".join(blueprint.CATEGORIES), i18n.lang_name())
    )


def piece_prompt(pack: dict, piece: dict, refs: list[dict]) -> str:
    """Tek parça tarifi: paketin stili, teması, boyutu ve önceki parçalardan örnekler (tutarlılık için)."""
    ref_txt = ""
    if refs:
        ref_txt = ("PIECES ALREADY IN THIS PACK (match their materials, proportions, detail level and shading):\n"
                   + "\n".join(json.dumps(r, ensure_ascii=False)[:1800] for r in refs) + "\n\n")
    others = ", ".join(p["name"] for p in pack.get("pieces", []) if p["id"] != piece["id"])[:600]
    return (
        _intro()
        + "\nEXAMPLE:\n" + json.dumps(blueprint.EXAMPLES[0], ensure_ascii=False) + "\n\n"
        + "You are designing ONE PIECE of the pack %r.\n" % pack.get("name")
        + "Pack style (all pieces share it): %s\n" % (pack.get("style") or "clean, cohesive")
        + "Other pieces in the pack: %s\n\n" % others
        + ref_txt
        + "PIECE: %s (group %s, category %s)\n" % (piece["name"], piece.get("group", ""), piece.get("category", "other"))
        + "What to draw: %s\n" % piece.get("request", piece["name"])
        + "Size MUST be exactly %s.%s\n" % (piece["size"], " It is a seamless tile: tile=true, fill every pixel." if piece.get("category") == "tile" else "")
        + "Use $roles for colours so it follows the pack theme. Put what should differ between variants in 'vars'.\n"
        "Reply with ONLY a JSON object, no other text, no code fences:\n"
        "{\"blueprint\": {...}, \"summary\": \"ONE short sentence IN %s\"}" % i18n.lang_name()
    )


# --- "Her şeyi çizebilirsin" yönergesi (MCP rehberinde kullanılır) -------------------------------------------------

DRAW_ANYTHING = (
    "YOU CAN DRAW ANYTHING. Nothing the user asks for is out of scope: creatures, machines, furniture, food, symbols, "
    "vehicles, plants, magic effects, UI frames, anything. Shapes (rect/ellipse/poly/line) are good for simple solid "
    "forms; for anything organic or detailed (faces, animals, curved tools, lettering, ornaments) hand-draw it with a "
    "'pixels' stamp: rows of characters, one per pixel, exactly like drawing on graph paper, keyed to materials. A "
    "32x32 object can be one or a few stamps. For variety with stamps, draw 2-3 alternative stamps and pick one with "
    "\"if\": \"v == 0\" / \"v == 1\" where vars has \"v\": \"rand(0, 2)\"; colours and small parts can vary with vars too.\n"
    "QUALITY BAR: it must be instantly recognisable at 1x as exactly what was asked, with a clean silhouette, 2-4 tones "
    "per material (the renderer adds shading if shade=true; for stamps you may set shade=false on a material and place "
    "dark/light tones yourself), no stray pixels, no muddy noise, and it must match the requested style and size.\n"
)
