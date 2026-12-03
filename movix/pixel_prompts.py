"""Piksel karakter sistemi için Claude yönergeleri: fikir, tarif yazma ve tarif değiştirme (araçsız, tek cevap)."""
from __future__ import annotations

import json

from . import i18n
from .pixel.spec import SCHEMA

INTRO = (
    "You design small pixel-art game characters (32x32 px, cute chunky proportions, big head). The character is drawn "
    "procedurally from a JSON recipe and then animated with a 2D skeleton in 4 directions (idle, walk, run, jump, attack, hurt). "
    "You cannot draw pixels yourself: everything you control is in the recipe below.\n\n"
    "RECIPE FORMAT (every field optional; omitted fields get defaults):\n" + SCHEMA + "\n"
)

EXAMPLE = {
    "name": "Forest Ranger",
    "summary": "...",
    "spec": {
        "skin": "#e0ac69", "eyes": "#1d1a26", "build": "thin", "height": "tall",
        "hair": {"style": "ponytail", "color": "#6b3e26"},
        "top": {"style": "vest", "color": "#3e7d3e"}, "vest_inner": "#e8e0d0", "belt": "#5b3a24",
        "legs": "#4b5a3a", "shoes": "#3a2a20", "hat": {"style": "hood", "color": "#2d6a4f"},
        "cape": "#2c3a2b", "weapon": {"type": "bow", "seed": 3},
    },
}


def ideas_prompt(request: str) -> str:
    wish = request.strip() or "(no wish given: surprise me with three very different, charming game characters)"
    return (
        INTRO
        + "Suggest 3 characters that can be made with exactly these options.\nThe user's wish: %s\n\n" % wish
        + "Reply with ONLY a JSON object, no other text, no code fences:\n"
        '{"ideas": [{"title": "...", "description": "..."}, {"title": "...", "description": "..."}, {"title": "...", "description": "..."}]}\n'
        "Rules: exactly 3 ideas that follow the wish but differ clearly (body, outfit, hat, weapon, colours). "
        "Write title (2-4 words) and description IN %s. The description is 2-3 sentences naming concrete colours, "
        "hair, outfit, hat, cape and weapon. Keep characters friendly and suitable for all ages." % i18n.lang_name()
    )


def spec_prompt(concept: str) -> str:
    return (
        INTRO
        + "CHARACTER TO MAKE: %s\n\n" % concept.strip()
        + "Translate the request into the closest recipe. Choose colours that match the description exactly and read well at "
        "tiny size (2-4 main colours plus an accent, clear contrast). If the request asks for something the options cannot do, "
        "choose the nearest option.\n\n"
        "Reply with ONLY a JSON object, no other text, no code fences, in this shape:\n"
        + json.dumps(EXAMPLE, ensure_ascii=False) + "\n"
        "name: 2-4 words; summary: ONE short sentence IN %s describing the result." % i18n.lang_name()
    )


def refine_prompt(spec: dict, change: str) -> str:
    return (
        INTRO
        + "CURRENT RECIPE:\n%s\n\n" % json.dumps(spec, ensure_ascii=False)
        + "Apply exactly this change requested by the user and keep everything else the same: %s\n\n" % change.strip()
        + "Reply with ONLY a JSON object, no other text, no code fences, in this shape:\n"
        '{"name": "...", "summary": "...", "spec": {...the full updated recipe...}}\n'
        "summary: ONE short sentence IN %s saying what changed." % i18n.lang_name()
    )
