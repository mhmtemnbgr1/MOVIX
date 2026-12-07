"""Movix piksel karakter sistemini MCP araçları olarak sunan HTTP sunucusu (MCP "streamable HTTP", JSON cevaplı).

Claude (Claude Code, Claude masaüstü ya da başka bir MCP istemcisi) bağlanır, karakter tarifini kendisi yazar ve
araçları çağırır; çizim, iskelet ve animasyon bu bilgisayarda yapılır. Claude'a ayrıca giriş yapmak gerekmez.

Çalıştırma:  python -m movix.pixel_mcp            (uygulama açıkken sunucu zaten uygulamanın içinde çalışır)
Adres:       http://127.0.0.1:7842/mcp   (MOVIX_MCP_PORT ile değişir)
Güvenlik:    yalnızca 127.0.0.1 dinlenir; "Authorization: Bearer <token>" zorunludur. Token sırasıyla MOVIX_MCP_TOKEN
             ortam değişkeninden, ayarlar dosyasındaki "mcp_token"dan alınır; yoksa üretilip kaydedilir.
"""
from __future__ import annotations

import base64
import hmac
import io
import json
import os
import secrets
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable

from PIL import Image

from . import asset_pipeline, asset_prompts, config, pixel_pipeline, sound_mcp
from .pixel import assets, backgrounds, blueprint, freedraw, library, themes
from .pixel.canvas import on_bg
from .pixel.spec import SCHEMA, validate

HOST = "127.0.0.1"
DEFAULT_PORT = 7842
PROTOCOL = "2025-06-18"
VERSION = "4.7"
INSTRUCTIONS = (
    "Movix turns your drawing recipes into pixel-art game assets; the user watches the results live in the Movix window. "
    "Whenever the user asks for anything pixel-art with Movix (an asset, item, prop, tile, effect, building, creature, "
    "background, theme or a whole texture/asset pack), YOU design it: nothing has to exist already. "
    "Before the first drawing in a conversation call asset_guide once (recipe format and workflow); for 8-direction game "
    "characters (Blender, own skeleton and animations, 32 px three-quarter view) call character3d_guide, then "
    "create_character3d (it runs a quality check: fix every HATA/UYARI it reports and answer its eye checklist by looking "
    "at the review image, then call again with the same key until clean; check_character3d re-checks any saved or game "
    "character folder; any creature works, bosses up to 128 px too: body_type custom lets you write its skeleton and "
    "animations); for simple 4-direction characters call pixel_guide, then create_character. "
    "The user can like an asset or write a fix note in the Movix window: call get_feedback at the start and whenever "
    "the user mentions their notes; fix each pending note (the entry says how to redo it), then resolve_feedback with a "
    "short reply in the user's language. Liked assets are good style references. "
    "Assets for a 16x16 pixel game (environment, decor, items, tiles, effects): use the STYLE MODE described in "
    "asset_guide (\"style\": \"db16\" or a profile measured from the user's own game with measure_style; animated "
    "effects: category effect), fix what its quality check reports, then export_cell_sheet / export_effect_sheet. "
    "Single asset: create_blueprint, then LOOK at the returned preview critically and redraw with the same name until it is "
    "instantly recognisable and every variant is good. Packs: pack_create with the full piece list, then pack_status and "
    "pack_set_piece for each piece (one at a time, check each preview), then pack_export. To continue or change an existing "
    "pack, pack_status (no args) lists them. "
    "Game SOUND EFFECTS and MUSIC (shots, hits, explosions, pickups, UI sounds, menu/battle/boss themes, jingles): call "
    "sound_guide once, then create_sound / create_music; you cannot hear them, so judge each by its quality report and the "
    "waveform/spectrogram image, fix every HATA/UYARI, and ask the user to listen in Movix and leave a note. "
    "Reply to the user briefly in their language; they see the images in Movix.")
ICON_CATEGORIES = ("icon", "item", "weapon", "ui")
ANIM_KEYS = ["%s_%s" % (a, d) for a in pixel_pipeline.ANIMS for d in pixel_pipeline.DIRS]

GUIDE = (
    "Movix draws small pixel-art game characters (32x32 px body, 48x48 frames, cute chunky proportions) from a JSON "
    "recipe, rigs them with a 2D skeleton and renders 24 animations: idle, walk, run, jump, attack, hurt, each in 4 "
    "directions (down = towards the camera, up = away, left, right). You write the recipe; you cannot draw pixels.\n\n"
    "RECIPE FORMAT (every field optional, omitted fields get defaults; invalid values are replaced and reported):\n"
    + SCHEMA +
    "\n\nANIMALS: set \"animal\" in the recipe for a non-human body: quadruped (dog, wolf, fox, cat, horse, bear, deer, pig, "
    "cow, rabbit, lion, tiger, sheep, lizard), bird (chicken, duck, owl, eagle, crow, parrot, penguin, pigeon) or slime "
    "(slime, jelly, blob). Start from a species and override colours, size, ears, tail, pattern... They get the same 24 "
    "animations (birds flap when jumping, slimes squash and stretch) and accept custom parts (e.g. dragon wings on a lizard)."
    "\n\nFREE DRAWING (for anything the options cannot make):\n"
    "- draw_asset: draw any asset yourself as a palette + pixel rows and/or shapes (house parts, bridge, furniture, "
    "monster sprite, icon, tile...). Keep the house style: chunky shapes, 2-4 tones per material (dark/base/light, light "
    "from the top-left), a 1 px dark outline is added automatically.\n"
    "- add_character_part: draw a part (wings, tail, special hat, cape shape, mask, aura...) and attach it to a character "
    "at head, face, chest, back, hand, offhand or hip. It follows that bone in every animation. Draw a 'side' view (character "
    "faces RIGHT: the back is on the LEFT) and a 'front' view; 'back' is optional (mirrored front). 'anchor' is the pixel of "
    "your drawing that sits on the attach point. back/hip parts are behind the body except in the back view. "
    "Give a part its own looping motion with motion=flap (wings), sway (tail) or bob (halo); for flap draw both wings in ONE "
    "front drawing with the anchor between them. For a real shape change (wings folding, flame flickering, eye blinking) "
    "give a view 'frames': a list of drawings shown in turn; frames and motion can be combined. draw_asset also takes "
    "'frames' for animated assets (torch, water, coin spin).\n"
    "Attach points (character is 32x32, head ~10x9 px, torso ~6 px wide): head = top-centre of the head, face = eye height, "
    "chest/back = upper torso front/back, hand/offhand = the hand, hip = lower back (tail root)."
    "\n\nWORKFLOW: create_character with a full recipe -> look at the returned preview -> fix details with "
    "update_character (send only the fields to change in 'changes') -> preview_animation to check a motion. "
    "Use 2-4 main colours plus an accent with clear contrast; dark eyes read best."
)


def _asset_guide() -> str:
    from .pixel import blueprint as _bp
    return (asset_prompts._intro() + "\n" + asset_prompts.DRAW_ANYTHING
            + "\nEXAMPLES:\n" + "\n".join(json.dumps(e, ensure_ascii=False) for e in _bp.EXAMPLES)
            + "\n\nWORKFLOW FOR ONE ASSET: list_library first only to reuse something that is EXACTLY what was asked; "
            "otherwise design it new: write a blueprint and call create_blueprint. The result shows several seed variants: "
            "LOOK at it critically like a pixel-art lead (instantly recognisable? clean silhouette? right proportions? every "
            "variant good?). Fix what is wrong and call create_blueprint again with the SAME name (it replaces the old one). "
            "Usually 2-4 rounds. The Movix window shows each result live.\n"
            "WORKFLOW FOR A PACK (texture / asset pack): decide the pieces the game needs (ground and wall tiles with 3-4 "
            "variants, decoration, props, items, effects, a background) and call pack_create with the full list and a one-line "
            "style. Then for each piece: pack_status(pack, piece) for its brief and reference blueprints of finished pieces, "
            "pack_set_piece with your blueprint, look at the variants, fix until good. Background pieces: pack_build_piece. "
            "Finish with pack_export (atlas + zip).\n"
            "make_background for parallax backgrounds; create_theme for a custom colour world. draw_asset is only for one-off "
            "static pictures; blueprints are preferred because they give endless variants.\n\n" + STYLE_GUIDE)


STYLE_GUIDE = (
    "STYLE MODE (16x16 pixel games; use it whenever an asset is for a game with a fixed pixel style): add "
    "\"style\": \"db16\" (built-in: DawnBringer 16, 16x16 cells, three-quarter top-down) or the name of a profile "
    "measured with measure_style. Rules: \"size\": [16, 16] exactly (engines usually scale one 16x16 cell 2x for "
    "scatter, 3x for decor, 4x for trees and add their own ground shadow, so draw NO shadow); colours are locked to "
    "the palette with fixed shadow/light ramps (use theme roles like $stone $wood $foliage $grass $metal $accent $glow, "
    "the db16 theme maps them to DB16); the outline is drawn INSIDE the cell in #140c1c, so keep the shape 1 px away "
    "from the cell edge where you want an outline; stand the object on the bottom rows (base at row 14-15); fill "
    "30-70% of the cell; light from the top-left; decor may be mirrored at random, so no text or one-sided details; "
    "frames 1 or 2. Use vars (rand/choice) so every seed is a different variant. Ground tiles: category tile, tile "
    "true, no outline, fill all 256 pixels. create_blueprint then runs the STYLE QUALITY CHECK on the variants and "
    "returns its report (HATA error, UYARI warning, NOT note, plus an eye checklist) and a review image: the variants "
    "at game size on two dark grounds (next to reference decor if the profile has some). Fix every HATA/UYARI and "
    "answer each eye check by looking; redraw with the same name until clean. check_asset re-checks a saved kind. "
    "When the assets are done, export_cell_sheet(name, kinds) writes a cell sheet (row = kind, column = variant) + "
    "a JSON manifest.\n"
    "STYLE EFFECTS (explosion, lightning, hit spark, heal aura, projectile...): \"style\": \"db16\", \"category\": "
    "\"effect\", size 8..64 px per side (a good explosion is about 26x26, 7 frames at 15 fps), \"frames\" 4-12, "
    "\"frame_ms\" or \"durations\" [seconds per frame] (short hit frames, longer fade), \"loop\": false for one-shot "
    "effects (explosion, strike) and true for projectiles, optional \"pivot\" [x, y] (default centre). Animate with "
    "f (frame index) and n (frame count) in expressions, e.g. radius \"2 + f * 3\", \"if\": \"f < 3\", wave(). A good "
    "one-shot effect starts from a small core, peaks in the first third, then breaks up and fades over the last frames. "
    "Projectiles face RIGHT; the engine rotates them. Outline is on by default. create_blueprint then runs the STYLE "
    "EFFECT CHECK (palette, empty or flickering frames, small start, fade-out, loop seam, timing, brightness on dark "
    "ground) and shows the frames on two dark grounds (next to a reference effect if the profile has one); fix and "
    "redraw until clean. export_effect_sheet(kind, name) writes the effect sheet (.png + .json with frame size, pivot, "
    "durations, loop).\n"
    "ICONS (category icon, item, weapon or ui): centred, filling at least half the cell with 1 px free at the edges, "
    "lit from the top-left, one strong silhouette, diagonal items at 45 deg; every icon of one menu the same size and "
    "light. The check measures centring, size, edge contact, light side and size balance across variants.\n"
    "VARIANT FAMILIES: make_variants(kind, presets) turns one finished blueprint into a family (fire/ice/poison/holy/"
    "shadow arrows or spells, elite/boss enemies) with the same drawing; recolor_character3d does the same for an "
    "8-direction character (skin is kept). A blueprint can also carry \"recolor\": \"fire\" itself.\n"
    "AUTOTILES: make_autotile(name, fill, base, mode) builds a 16-tile corner set for paths, water, dirt patches "
    "(mode ground) or walls (mode wall: lit top, brick face on the south side) that joins in any shape; fill/base are "
    "a colour or a saved tile blueprint. Check the demo map it returns.\n"
    "OTHER GAMES: measure_style(name, folder, cell) measures any game's own assets (palette, outline, ramps, checks); "
    "then \"style\": \"<name>\" works like db16.")


ASSET_GUIDE = _asset_guide()

DRAWING_SCHEMA = {"type": "object", "properties": {
    "palette": {"type": "object", "description": "single-character key -> '#rrggbb'. '.' and space mean transparent"},
    "pixels": {"type": "array", "items": {"type": "string"}, "description": "rows of palette keys, top to bottom"},
    "shapes": {"type": "array", "items": {"type": "object"}, "description":
               "optional, drawn before pixels: {shape: rect,x,y,w,h | ellipse,cx,cy,rx,ry | line,x0,y0,x1,y1,width | "
               "poly,points:[[x,y],...] | pixel,x,y, color: palette key}"},
    "width": {"type": "integer"}, "height": {"type": "integer"},
    "shade": {"type": "boolean", "description": "auto shading per colour (default false: colours used as given)"},
    "outline": {"type": "boolean", "description": "1 px dark outline (default true)"},
    "frames": {"type": "array", "items": {"type": "object"}, "description":
               "frame-by-frame animation: a list of {pixels and/or shapes} frames sharing the palette (max 16). "
               "Saved as a horizontal sprite strip + GIF preview"}}}
VIEW_SCHEMA = {"type": "object", "properties": {
    "pixels": {"type": "array", "items": {"type": "string"}}, "shapes": {"type": "array", "items": {"type": "object"}},
    "frames": {"type": "array", "items": {"type": "object"}, "description":
               "frame-by-frame: list of {pixels/shapes, optional anchor} drawn in turn during every animation (max 8)"},
    "width": {"type": "integer"}, "height": {"type": "integer"},
    "anchor": {"type": "array", "items": {"type": "integer"}, "description": "[x, y] pixel placed on the attach point"}}}

TOOLS = [
    {
        "name": "pixel_guide",
        "description": "Explains the Movix pixel character recipe format, every option and the recommended workflow. Call it first if unsure.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "create_character",
        "description": "Creates a NEW pixel character from a recipe: draws it, rigs it and renders all 24 animations (6 motions x 4 directions), "
                       "saves frames, sprite sheet, GIFs and rig files, and returns a preview image (front, back, left, right). Recipe format:\n" + SCHEMA,
        "inputSchema": {"type": "object", "properties": {
            "name": {"type": "string", "description": "Character name, 2-4 words"},
            "spec": {"type": "object", "description": "The recipe (see format above)"},
            "description": {"type": "string", "description": "Optional: the original request, stored with the character"},
            "summary": {"type": "string", "description": "Optional: one short sentence describing the result"},
        }, "required": ["name", "spec"]},
    },
    {
        "name": "update_character",
        "description": "Changes an existing character and re-renders everything in the same folder. Give 'changes' with only the fields to change "
                       "(they are merged into the current recipe; set a field to null to remove it, e.g. {\"cape\": null}) or 'spec' to replace the whole recipe.",
        "inputSchema": {"type": "object", "properties": {
            "character": {"type": "string", "description": "Character name or folder name (see list_characters)"},
            "changes": {"type": "object"},
            "spec": {"type": "object"},
            "note": {"type": "string", "description": "Optional: what was changed, stored in the history"},
        }, "required": ["character"]},
    },
    {
        "name": "get_character",
        "description": "Returns a saved character's recipe, folder and preview image.",
        "inputSchema": {"type": "object", "properties": {"character": {"type": "string"}}, "required": ["character"]},
    },
    {
        "name": "list_characters",
        "description": "Lists saved pixel characters (newest first) with their name, folder and last update.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "preview_animation",
        "description": "Returns all frames of one animation of a character side by side, enlarged, so you can check the motion.",
        "inputSchema": {"type": "object", "properties": {
            "character": {"type": "string"},
            "animation": {"type": "string", "enum": pixel_pipeline.ANIMS},
            "direction": {"type": "string", "enum": pixel_pipeline.DIRS},
        }, "required": ["character", "animation", "direction"]},
    },
    {
        "name": "draw_asset",
        "description": "Draws ANY asset yourself, pixel by pixel, and saves it as PNG (max 64x64). Use it when make_asset has no "
                       "suitable kind. Give a palette (one character per colour) and pixel rows and/or simple shapes. "
                       "Example: palette {\"A\": \"#6b4f2a\", \"B\": \"#a0703c\"}, pixels [\"..AA..\", \".ABBA.\"]. "
                       "tile=true makes a seamless tile (edges wrap, no outline). Same name overwrites, so you can refine it. "
                       "Returns an enlarged preview.",
        "inputSchema": {"type": "object", "properties": {
            "name": {"type": "string"}, "drawing": DRAWING_SCHEMA, "tile": {"type": "boolean"},
            "frame_ms": {"type": "integer", "description": "frame duration for animated drawings (default 120)"},
        }, "required": ["name", "drawing"]},
    },
    {
        "name": "get_drawing",
        "description": "Returns a drawing saved with draw_asset (its palette/pixels/shapes JSON and preview) so you can edit it.",
        "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
    },
    {
        "name": "add_character_part",
        "description": "Draws a custom part yourself (wings, tail, special hat, horns, aura, cape shape...) and attaches it to a "
                       "character's bone so it moves in every animation and direction. A part with the same name is replaced. "
                       "attach: head | face | chest | back | hand | offhand | hip. Give 'side' (character faces right) and "
                       "'front' drawings (max 32x32 each); 'back' is optional. layer: front | behind (default: back and hip "
                       "parts behind the body, others in front). Returns a preview from all directions.",
        "inputSchema": {"type": "object", "properties": {
            "character": {"type": "string"},
            "part": {"type": "object", "properties": {
                "name": {"type": "string"}, "attach": {"type": "string", "enum": freedraw.ATTACH},
                "layer": {"type": "string", "enum": ["front", "behind"]},
                "motion": {"type": "string", "enum": freedraw.MOTIONS, "description":
                           "the part's own looping motion on top of every animation: flap = wing beat (front/back: left and "
                           "right of the anchor beat in opposite directions), sway = swing (tail, flag), bob = float up/down"},
                "amount": {"type": "number", "description": "degrees for flap/sway (default 25/12), pixels for bob (default 1)"},
                "speed": {"type": "integer", "minimum": 1, "maximum": 4, "description": "cycles per animation loop (default 1)"},
                "frame_speed": {"type": "integer", "minimum": 1, "maximum": 4,
                                "description": "for frame-by-frame views: how many times the frames cycle per animation loop (default 1)"},
                "palette": {"type": "object"}, "shade": {"type": "boolean"},
                "side": VIEW_SCHEMA, "front": VIEW_SCHEMA, "back": VIEW_SCHEMA},
                "required": ["name", "attach", "palette"]},
        }, "required": ["character", "part"]},
    },
    {
        "name": "animate_character_part",
        "description": "Sets or changes the looping motion of a custom part without redrawing it: flap (wings), sway (tail, flag), "
                       "bob (halo, aura) or none. Returns the character preview.",
        "inputSchema": {"type": "object", "properties": {
            "character": {"type": "string"}, "name": {"type": "string", "description": "part name"},
            "motion": {"type": "string", "enum": freedraw.MOTIONS},
            "amount": {"type": "number"}, "speed": {"type": "integer", "minimum": 1, "maximum": 4},
        }, "required": ["character", "name", "motion"]},
    },
    {
        "name": "remove_character_part",
        "description": "Removes a custom part (added with add_character_part) from a character by name.",
        "inputSchema": {"type": "object", "properties": {"character": {"type": "string"}, "name": {"type": "string"}},
                        "required": ["character", "name"]},
    },
    {
        "name": "make_asset",
        "description": "Generates a pixel-art asset and saves it as PNG. Weapons 20x20: sword, axe, staff, spear, bow. Items 16x16: "
                       "shield, potion, chest, coin, gem, key, meat, scroll, barrel, flowers, sign. Environment props 32x32: tree, rock, bush, "
                       "mushroom, crate, torch, wall, fence, well, lamp, tent; house 48x48. Seamless 16x16 tiles (tile them for maps): grass, "
                       "dirt, sand, water, stone_floor, wood_floor, brick_wall, stone_wall. 'seed' picks a variation; 'options' (hex '#rrggbb' "
                       "colours unless noted): weapons blade/hilt/grip/handle/head/gem/tip/wood; tiles color (+ mortar for brick_wall, "
                       "flowers true/false for grass); house wall/roof/door/glass, material plaster|wood|stone, chimney true/false; "
                       "wall material brick|stone|wood, color; fence/barrel/sign wood; well roof/stone; tent color/stripe; lamp light; "
                       "tree leaves/trunk, kind round|pine; potion liquid, shape round|tall|flask.",
        "inputSchema": {"type": "object", "properties": {
            "kind": {"type": "string", "enum": assets.KINDS},
            "seed": {"type": "integer", "minimum": 0, "maximum": 9999},
            "options": {"type": "object"},
            "name": {"type": "string", "description": "Optional file name"},
            "theme": {"type": "string", "description": "optional theme key (forest, snow, desert...): fills colours not given in options"},
        }, "required": ["kind"]},
    },    {
        "name": "asset_guide",
        "description": "Read FIRST before making assets other than characters. Explains the blueprint format (a JSON drawing "
                       "recipe that gives endless variants per seed and fits every theme), theme roles, built-in themes and examples.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "create_blueprint",
        "description": "Read asset_guide first (once). Saves a blueprint to the asset library as a NEW reusable kind and renders it. Returns a "
                       "preview sheet of several seed variants so you can check it; fix problems by calling again with the same name.",
        "inputSchema": {"type": "object", "properties": {
            "blueprint": {"type": "object"}, "theme": {"type": "string", "description": "theme key for the preview, e.g. forest"},
            "request": {"type": "string", "description": "the user's wording, stored for search"},
            "variants": {"type": "integer", "minimum": 1, "maximum": 12}}, "required": ["blueprint"]},
    },
    {
        "name": "render_asset",
        "description": "Renders any library kind (built-in like 'builtin:tree' or a saved blueprint like 'bp:mossy-stump', see "
                       "list_library) with a seed and theme, saves PNG (+GIF for animated) and returns a preview.",
        "inputSchema": {"type": "object", "properties": {
            "kind": {"type": "string"}, "seed": {"type": "integer"}, "theme": {"type": "string"},
            "description": {"type": "string", "description": "built-in kinds read colours/material from it"}}, "required": ["kind"]},
    },
    {
        "name": "check_asset",
        "description": "Style quality check of a saved blueprint kind (e.g. 'bp:gravestone'): renders its seed variants "
                       "and checks them against its style profile (cell size, palette, outline, fill, base row, readability "
                       "on dark grounds, variety). Returns the report and the review image.",
        "inputSchema": {"type": "object", "properties": {
            "kind": {"type": "string"}, "variants": {"type": "integer", "minimum": 1, "maximum": 12}}, "required": ["kind"]},
    },
    {
        "name": "export_cell_sheet",
        "description": "Exports finished styled blueprints as one cell sheet: row = kind, column = seed variant, 16x16 "
                       "cells. Writes <name>.png + a JSON manifest (kind, column, row of every cell) to Documents/Movix/Export "
                       "and lists the cells per kind. Kinds with quality errors are refused.",
        "inputSchema": {"type": "object", "properties": {
            "name": {"type": "string", "description": "sheet name, e.g. 'graveyard'"},
            "kinds": {"type": "array", "items": {"type": "string"}},
            "variants": {"type": "integer", "minimum": 1, "maximum": 16, "description": "columns per kind, default 4"}},
            "required": ["name", "kinds"]},
    },
    {
        "name": "export_effect_sheet",
        "description": "Exports a finished styled effect blueprint (category effect) as an effect sheet: one row of frames, "
                       ".png + .json (frame size, pivot, durations, loop) to Documents/Movix/Export/effects. Refused if the "
                       "effect check has errors.",
        "inputSchema": {"type": "object", "properties": {
            "kind": {"type": "string"}, "name": {"type": "string", "description": "file name, e.g. 'bomb_blast'"}},
            "required": ["kind"]},
    },
    {
        "name": "make_variants",
        "description": "Variant family of a saved blueprint: same drawing, new colour family (fire/ice/poison/holy/shadow "
                       "arrows or spells, elite/boss enemies). Saves each as a new kind '<name>_<preset>' (in the style's "
                       "palette if it has one) and returns base + variants side by side. Presets: fire, ice, poison, holy, "
                       "shadow, elite (grey metal -> gold), boss (darker, crimson). Custom: rules [[accent|metal|all, "
                       "[dark..light hex]]]. A blueprint can also carry \"recolor\": \"fire\" itself.",
        "inputSchema": {"type": "object", "properties": {
            "kind": {"type": "string"}, "presets": {"type": "array", "items": {"type": "string"}},
            "targets": {"type": "string", "enum": ["accent", "metal", "all"],
                        "description": "which colours change (default per preset)"},
            "rules": {"type": "array", "description": "custom family instead of presets"}}, "required": ["kind"]},
    },
    {
        "name": "recolor_character3d",
        "description": "Variant of a finished 8-direction character (e.g. an elite or boss version): copies every sheet "
                       "of Characters3D/<key> to <new_key> with a colour preset (same presets as make_variants), stays in "
                       "DawnBringer 16, then runs the character quality check. Returns a summary line per sheet.",
        "inputSchema": {"type": "object", "properties": {
            "key": {"type": "string"}, "preset": {"type": "string"}, "new_key": {"type": "string"},
            "targets": {"type": "string", "enum": ["accent", "metal", "all"]}}, "required": ["key", "preset"]},
    },
    {
        "name": "make_autotile",
        "description": "Autotile set for paths, water, dirt patches or walls: 16 corner tiles (dual grid, index = "
                       "TL*1+TR*2+BL*4+BR*8) that join seamlessly in any shape. fill/base are a colour ('#854c30') or a "
                       "saved tile blueprint ('bp:...'); base 'none' makes an overlay set. mode ground = inner edge line, "
                       "wall = lit top edge + brick front face on the south side. Returns the 4x4 sheet, a demo map "
                       "using every tile and a quality report; writes PNG + JSON to Documents/Movix/Autotiles.",
        "inputSchema": {"type": "object", "properties": {
            "name": {"type": "string"}, "fill": {"type": "string"}, "base": {"type": "string"},
            "mode": {"type": "string", "enum": ["ground", "wall"]},
            "style": {"type": "string", "description": "style profile (default db16; '' = free colours)"},
            "size": {"type": "integer", "minimum": 8, "maximum": 64, "description": "default: the style's cell"},
            "seed": {"type": "integer"}, "rough": {"type": "number", "description": "edge roughness 0-0.4 (default 0.16)"}},
            "required": ["name", "fill"]},
    },
    {
        "name": "get_feedback",
        "description": "The user's notes from the Movix window: 'fix' notes on an asset/character/effect (pending until you "
                       "resolve them) and 'ok' likes. Each entry names the target and how to redo it.",
        "inputSchema": {"type": "object", "properties": {
            "all": {"type": "boolean", "description": "true: also done notes and likes (default: pending only)"}}},
    },
    {
        "name": "resolve_feedback",
        "description": "Closes a fix note after you redrew the target; the reply is shown to the user in Movix.",
        "inputSchema": {"type": "object", "properties": {
            "id": {"type": "string"}, "reply": {"type": "string"},
            "done": {"type": "boolean", "description": "false keeps it open (e.g. you need the user's answer)"}},
            "required": ["id", "reply"]},
    },
    {
        "name": "measure_style",
        "description": "Measures a game's visual rules from its own asset folder (PNG sheets cut into cells): palette, outline "
                       "colour, dark tones, shadow/light ramp of every colour and the quality-check ranges (fill, base row, "
                       "colour count, noise, light rim, brightness, dark share). Saves it as a style profile; then "
                       "\"style\": \"<name>\" in a blueprint draws and checks in that game's style, like db16. Optional reference "
                       "images for the review (reference_dir, reference_cells, reference_effect) can be added to the saved "
                       "profile file by hand.",
        "inputSchema": {"type": "object", "properties": {
            "name": {"type": "string"}, "folder": {"type": "string"},
            "cell": {"type": "integer", "minimum": 8, "maximum": 64, "description": "cell size in px, default 16"},
            "title": {"type": "string"}}, "required": ["name", "folder"]},
    },
    {
        "name": "list_styles",
        "description": "Lists style profiles (built-in db16 and measured ones) with their palette and thresholds.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_library",
        "description": "Lists asset kinds (built-in and saved blueprints, optionally filtered by text) and themes.",
        "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}},
    },
    {
        "name": "get_blueprint",
        "description": "Returns a saved blueprint's JSON (to edit it and save again with create_blueprint).",
        "inputSchema": {"type": "object", "properties": {"kind": {"type": "string"}}, "required": ["kind"]},
    },
    {
        "name": "make_background",
        "description": "Generates a horizontally seamless parallax background (sky, sun/moon/stars, clouds, far mountains, hills, "
                       "near silhouettes, ground) as separate layer PNGs + composite + background.json with parallax speeds.",
        "inputSchema": {"type": "object", "properties": {
            "theme": {"type": "string"}, "time": {"type": "string", "enum": ["day", "dusk", "night"]}, "seed": {"type": "integer"},
            "width": {"type": "integer", "minimum": 64, "maximum": 1024}, "height": {"type": "integer", "minimum": 48, "maximum": 512},
            "feature": {"type": "string", "description": "near silhouettes: round, pine, cactus, palm, dead, tomb, pillar, crystal, "
                                                         "spike, lollipop, building, coral, none"}}},
    },
    {
        "name": "create_theme",
        "description": "Saves a custom theme (colour roles, see asset_guide). Missing roles come from 'base'. Then pass its name as "
                       "'theme' to render_asset / make_background / create_blueprint.",
        "inputSchema": {"type": "object", "properties": {
            "name": {"type": "string"}, "base": {"type": "string"}, "roles": {"type": "object"},
            "feature": {"type": "string"}, "words": {"type": "array", "items": {"type": "string"}}}, "required": ["name", "roles"]},
    },
    {
        "name": "pack_create",
        "description": "Starts a TEXTURE / ASSET PACK built piece by piece. Give the full piece list (you plan it: whatever the "
                       "game needs, nothing is ready-made). Pieces start as pending; then design each one with pack_set_piece "
                       "(your blueprint) or pack_build_piece (built-in kinds and backgrounds need no blueprint). Finish with pack_export.",
        "inputSchema": {"type": "object", "properties": {
            "name": {"type": "string"}, "request": {"type": "string"}, "theme": {"type": "string"},
            "style": {"type": "string", "description": "shared look every piece follows"},
            "pieces": {"type": "array", "items": {"type": "object", "properties": {
                "name": {"type": "string"}, "group": {"type": "string"}, "category": {"type": "string"},
                "size": {"type": "array", "items": {"type": "integer"}}, "variants": {"type": "integer"},
                "request": {"type": "string"}, "builtin": {"type": "string"}}}}}},
    },
    {
        "name": "pack_status",
        "description": "Shows a pack's pieces and their state, plus a preview of the finished ones. With 'piece': that piece's "
                       "brief (size, style, blueprints of finished pieces to stay consistent with). Without 'pack': lists packs.",
        "inputSchema": {"type": "object", "properties": {"pack": {"type": "string"}, "piece": {"type": "string"}}},
    },
    {
        "name": "pack_set_piece",
        "description": "Designs one pack piece with YOUR blueprint (see asset_guide; size must match the piece). Renders all its "
                       "variants and returns them so you can check; call again to fix.",
        "inputSchema": {"type": "object", "properties": {"pack": {"type": "string"}, "piece": {"type": "string"},
                                                         "blueprint": {"type": "object"}}, "required": ["pack", "piece", "blueprint"]},
    },
    {
        "name": "pack_build_piece",
        "description": "Builds a piece that needs no new blueprint (built-in kind, background, or an already designed piece), "
                       "new_seed=true for fresh variants.",
        "inputSchema": {"type": "object", "properties": {"pack": {"type": "string"}, "piece": {"type": "string"},
                                                         "new_seed": {"type": "boolean"}}, "required": ["pack", "piece"]},
    },
    {
        "name": "pack_add_piece",
        "description": "Adds a pending piece to a pack.",
        "inputSchema": {"type": "object", "properties": {
            "pack": {"type": "string"}, "name": {"type": "string"}, "request": {"type": "string"}, "group": {"type": "string"},
            "category": {"type": "string"}, "size": {"type": "array", "items": {"type": "integer"}}, "variants": {"type": "integer"},
            "builtin": {"type": "string"}}, "required": ["pack", "name"]},
    },
    {
        "name": "pack_remove_piece",
        "description": "Removes a piece (and its files) from a pack.",
        "inputSchema": {"type": "object", "properties": {"pack": {"type": "string"}, "piece": {"type": "string"}},
                        "required": ["pack", "piece"]},
    },
    {
        "name": "pack_export",
        "description": "Exports the finished pieces: pieces/<group>/*.png, atlas.png + atlas.json (TexturePacker hash), "
                       "manifest.json, preview.png and a .zip.",
        "inputSchema": {"type": "object", "properties": {"pack": {"type": "string"}}, "required": ["pack"]},
    },
]

# --- 8 yönlü 3D karakterler (Movix'in kendi Blender hattı: kendi gövde, iskelet ve animasyonları) ---------------------
TOOLS += [
    {
        "name": "character3d_guide",
        "description": "Read this before create_character3d: the character spec format (body proportions, colours, add-on "
                       "parts on joints), the animation list and how to get a good 32 px result.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "create_character3d",
        "description": "Builds a character in Blender from a spec (our own body, skeleton and animations), renders it from 8 "
                       "directions in the game's style (three-quarter view, 32 px, DawnBringer 16, dark outline) and saves "
                       "game-ready sprite sheets + JSON. Then runs the automatic quality check and returns its report (HATA = error, "
                       "UYARI = warning, NOT = minor note, plus an eye checklist) and a review image (front, front-right, "
                       "right and back rows of every animation). Fix every HATA/UYARI in the spec and call again with the "
                       "same key until the check is clean and every eye-check answer is yes.",
        "inputSchema": {"type": "object", "properties": {
            "key": {"type": "string", "description": "Path-like name, e.g. 'enemies/skeleton_knight' or 'heroes/hunter'"},
            "spec": {"type": "object", "description": "Character spec, see character3d_guide"},
            "anims": {"type": "array", "items": {"type": "string"},
                      "description": "idle, walk, attack, cast, hurt, death, shoot, bite, heavy, summon, roar, enrage, slam; with "
                                     "body_type custom also your own spec.animations names. Default by body_type: humanoid idle, walk, attack, hurt, death; big uses heavy, "
                                     "quadruped bite instead of attack; bosses (spec.boss) add slam, roar, enrage; custom adds your own"},
        }, "required": ["key", "spec"]},
    },
    {
        "name": "check_character3d",
        "description": "Quality check of an 8-direction character: palette, outline, empty frames, sheet/JSON sizes, colour "
                       "tone drift between poses, stray pixels, size pops in loops, height, missing weapon, death pose. "
                       "Returns the report and the review image. Give 'key' for a character made with create_character3d, "
                       "or 'folder' for any folder of *_three_quarter sheets (e.g. a game's own character folder).",
        "inputSchema": {"type": "object", "properties": {
            "key": {"type": "string"}, "folder": {"type": "string"}}},
    },
]
TOOLS += sound_mcp.TOOLS   # oyun sesleri ve müzik (movix/sound_mcp.py)



# --- Yardımcılar ------------------------------------------------------------------------------------


def _key3d(raw) -> str:
    """Klasör adı biçimi: küçük harf, Türkçe harfler sadeleşir, ayraç alt çizgi (ates_iblisi)."""
    parts = []
    for x in str(raw or "").replace("\\", "/").split("/"):
        x = config.slug(x).replace("-", "_")
        if x:
            parts.append(x)
    return "/".join(parts)


CUSTOM_GUIDE = '''CUSTOM SKELETONS ("body_type": "custom"): for ANY creature the ready bodies can't do (spider, dragon, snake, hydra, crab, centipede, tentacle horror, four-armed demon, walking tree). You write the skeleton as data:
"skeleton": {"joints": [{"name", "parent" (default root), "at": [x,y,z] from the parent}], "chains": [...], "body": main joint (default: first one under root; put it at body height), "flies": bool}.
Chain = a row of joints with ready segments (leg, tail, neck, tentacle, wing arm, snake body): {"name": "tail", "parent", "at", EITHER "points": [[x,y,z], ...] one vector per segment OR "step": [x,y,z] + "count", "thick": [start, end] (0 = invisible, add your own parts), "color" or "colors": [alternating], "shape" (default cylinder), "pointed": true (last segment is a cone)}. Its joints are tail_1, tail_2 ... (for leg.L: leg_1.L, leg_2.L), usable for parts and poses.
LEGS: give the chain "foot": true, 2-3 segments, bent in the rest pose (a straight leg can't bend), ending at height 0. Feet stay planted on the ground by inverse kinematics in every animation: move the body and the legs follow.
MIRROR: every joint or chain named *.L gets its *.R twin automatically, with its parts, poses and motions. Write only the left side.
PARTS: as above, on any joint; also limbs between two points: {"joint", "shape", "from": [..], "to": [..], "thick"}; and thin skin (wing membrane, fin, ear, web): {"joint", "shape": "skin", "points": [[x,y,z], 3-12 corners in order], "color"}. Wings: one skin per wing joint, corners along the bone and down to a scalloped trailing edge.
"animations": all optional; good defaults exist for every standard name (idle, walk with the right gait, attack, hurt, death, slam, roar, enrage ...), so FIRST render with none. Override or add your own names (e.g. "web_shot"): {"frames": 2-16, "durations": [...], "loop", "keys": [[time 0-1, pose], ...], "motions": [...], "free_feet": true (legs not planted: leaps, flight, death), "settle": true (lowest point always rests on the ground: death)}.
Pose = {"joint or chain": [rx,ry,rz] degrees, or {"rot", "move": [x,y,z], "foot": [x,y,z] (lift/reach a leg chain's foot)}}. On a chain the rotation goes to every joint, so it curls. Joints not named are at rest. +rx: a hanging limb swings back, an upright body leans forward; a part pointing forward (-Y) tips down. +ry: a part pointing to +X (left wing) goes down, so a wing up is -ry.
Motions, added on top: {"type": "wave", "joints": "tail" or [..], "axis", "amp": deg, "cycles", "lag": delay per joint, "alternate": right side opposite}, {"type": "walk", "stride", "lift"}, {"type": "bob", "amp": metres, "axis"}, {"type": "shake", "joints", "axis", "amp"}; each takes "during": [t0, t1]. Loops need whole "cycles".
Mini spider: {"body_type": "custom", "skeleton": {"joints": [{"name": "body", "at": [0,0,0.45]}], "chains": [{"name": "leg1.L", "parent": "body", "at": [0.15,-0.15,0], "points": [[0.3,-0.2,0.25],[0.3,-0.2,-0.7]], "thick": [0.1,0.06], "color": "#442434", "foot": true}, ... leg2-4.L]}, "parts": [{"joint": "body", "shape": "sphere", "size": [0.5,0.6,0.4], "color": "#442434"}]}.
Wrong names, loops and bad values come back as a list of errors. Works with "boss" too (wide creatures are fitted by width, up to 1.5x the size). Start with anims ["idle", "walk"], fix the shape, then render all.
'''


def _character3d_guide() -> str:
    from . import blender3d as b3
    return (
        "MOVIX 3D CHARACTERS (8 directions, 32 px pixel-art game style). Movix builds the character in Blender from simple "
        "parts on its own skeleton, animates it with its own animation library and renders it pixel-perfect: "
        "three-quarter view, 30 deg pitch, about 32 px tall, chibi proportions (big head, short legs), only the 16 "
        "DawnBringer colours (" + ", ".join(b3.DB16) + "; any colour you give is snapped to the nearest), 3 tones per "
        "colour from fixed ramps, 1 px #140c1c outline.\n"
        "SPEC (all optional):\n"
        "{\"name\": \"...\",\n"
        " \"body\": {\"height\": 1.0, \"head\": 1.0, \"shoulders\": 1.0, \"belly\": 1.0, \"arms\": 1.0, \"legs\": 1.0},  "
        "multipliers, 0.7-1.5 (ogre: shoulders 1.4, belly 1.3, head 0.9; ghost: legs 0.7)\n"
        " \"colors\": {\"skin\", \"hair\", \"torso\", \"arms\", \"hands\", \"legs\", \"boots\", \"belt\", \"eyes\"},\n"
        " \"hair\": \"short\" | \"long\" | \"slick\" (combed back, widow's peak) | \"none\",\n"
        " \"parts\": [{\"name\", \"joint\", \"shape\": box|sphere|cylinder|cone, \"size\": [x, y, z], \"offset\": [x, y, z], "
        "\"rot\": [deg x, y, z], \"color\", \"segments\", \"taper\": box top width ratio (cape 0.6), \"sway\": degrees "
        "(cape, tail, skirt: hangs from its top edge and swings with every motion, e.g. 22)}],\n"
        " \"anim_params\": {\"walk\": {\"stride\": 32, \"bounce\": 0.035, \"lean\": 4, \"arm\": 26}, \"idle\": {\"breath\": 1}}}\n"
        "Units: metres, the character is about 1.65 tall; the head is a sphere of diameter 0.6 whose centre is 0.29 above "
        "the 'head' joint. Axes: -Y is the character's FRONT (face), +Y its back, +X its left side, +Z up. A part moves "
        "and turns with its joint. Joints: root, hips, spine, chest, neck, head, shoulder.L/R, elbow.L/R (hand is at "
        "about -0.19 below the elbow), thigh.L/R, knee.L/R, ankle.L/R.\n"
        "Examples: hat brim on head: cylinder size [0.86,0.86,0.05] offset [0,0,0.5]; cape on chest: box [0.66,0.05,0.86] "
        "offset [0,0.19,-0.24] taper 0.62 sway 22; sword in right hand pointing down-forward: box [0.07,0.07,0.62] on "
        "elbow.R offset [0,-0.13,-0.47] rot [-25,0,0] (+ guard box [0.2,0.06,0.06] offset [0,-0.03,-0.22]); "
        "horns: cones on head offset [+-0.18,0,0.5] rot [0,+-25,0]; wings: thin boxes on chest at y 0.2.\n"
        "32 PX RULES: only big shapes read. Give every character 1-2 strong silhouette features (hat, horns, hood, big "
        "weapon, cape, wings) and 2-3 main colours with contrast between torso, legs and head. Parts thinner than 0.05 "
        "vanish. Use dark #140c1c sparingly (it is the outline colour).\n"
        "ANIMATIONS: " + ", ".join("%s -> %s" % (k, v[0]) for k, v in b3.ANIMS.items()) + " (sheet "
        "names). attack is a right-arm swing with windup and short strike frames; cast raises both arms; hurt knocks "
        "back; death falls on the back and ends lying.\n"
        "BODY TYPES (\"body_type\"): humanoid (default); big (giant, ogre, golem: humanoid with heavy proportions, "
        "about 1.45x tall, use heavy for a two-hand overhead slam); quadruped (wolf, dog, bear, boar, horse: body along "
        "-Y, body {height, head, length, belly, legs, neck}, colors {fur, belly, legs, paws, ears, eyes, nose, tail, mane}, "
        "\"tail_length\" (0 = none); joints root, hips, spine, chest, neck, head, shoulder.L/R + elbow.L/R = front legs, "
        "thigh.L/R + knee.L/R = back legs, tail; head sphere ~0.4, snout points -Y); flyer (bat, bird, flying eye: "
        "hovers above its ground pivot, body {height, head, body, wings, hover, legs}, colors {body, belly, head, wings, "
        "membrane, eyes, legs, beak (adds a beak), ears}, \"ears\": false to drop ears; joints wing.L/R, wing_tip.L/R, "
        "chest, head, thigh.L/R). Every body type plays every animation name (quadruped: attack/bite/heavy = lunge bite, "
        "cast/summon/shoot = howl; flyer: attack/bite/heavy = dive, cast/summon/shoot = wings up), so sheets keep the "
        "same names.\n"
        "MORE ANIMATIONS: shoot (bow: left arm holds the bow forward, right hand draws to the chin and releases; put a "
        "bow on elbow.L), bite (lunge with the head and grabbing arms: ghouls, zombies), heavy (two-hand overhead slam "
        "with a crouch; axe or hammer on elbow.R), summon (arms rise wide, then hands hit the ground).\n"
        "BOSSES: add \"boss\": 64 | 96 | 128 to the spec (any body_type; usually big). The front idle silhouette, horns "
        "and weapon included, is rendered at that many pixels with the same geometry, so parts keep their metre sizes but show "
        "far more detail; the canvas grows so nothing is cut off. Boxes get rounded edges. The 32 PX RULES change: break up "
        "every large flat area with armour plates, cracks, straps, claws, brow, jaw, teeth and glowing eyes (parts down to "
        "about 0.03 read at 96 px); use 15-40 parts. Note that body joints scale with body.height (big = 1.45) but your parts "
        "do not: a big head is a 0.74 sphere centred 0.36 above the head joint. Extra animations, added by default: roar "
        "(entrance), enrage (kneels trembling, bursts open: phase 2; pair it with recolor_character3d), slam (long crouch as "
        "a warning, leap, ground smash). Sheets are named <Anim>_96_three_quarter. A full boss takes about a minute; "
        "try anims [\"idle\"] first.\n"
        + CUSTOM_GUIDE +
        "WORKFLOW: create_character3d(key, spec) -> read the QUALITY CHECK report: fix every HATA and UYARI (each says "
        "what is wrong and where) -> look at the review image like a pixel-art lead and answer each eye-check question; "
        "any 'no' is a fix -> call again with the same key -> repeat until the report is clean (NOT notes are optional) "
        "and all eye checks are yes. Only then show the result to the user. Output: Documents/Movix/Characters3D/<key>/<Anim>_32_three_quarter.png + .json "
        "(rows = 8 directions, columns = frames; JSON has frame size, pivot, durations, loop).")

def _text(s: str, error: bool = False) -> dict:
    return {"content": [{"type": "text", "text": s}], "isError": error}


def _png(img: Image.Image) -> dict:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return {"type": "image", "data": base64.b64encode(buf.getvalue()).decode("ascii"), "mimeType": "image/png"}


def _strip(paths: list[Path], scale: int) -> Image.Image:
    imgs = [Image.open(p).convert("RGBA") for p in paths]
    w, h = imgs[0].size
    strip = Image.new("RGBA", (w * len(imgs), h), (0, 0, 0, 0))
    for i, im in enumerate(imgs):
        strip.alpha_composite(im, (i * w, 0))
    return on_bg(strip).resize((strip.width * scale, h * scale), Image.NEAREST)


def preview_image(folder: Path, scale: int = 4) -> Image.Image | None:
    """Dinlenme pozu: öne, arkaya, sola, sağa."""
    files, _ms = pixel_pipeline.load_frames(folder)
    paths = [files["idle_%s" % d][0] for d in pixel_pipeline.DIRS if "idle_%s" % d in files]
    return _strip(paths, scale) if paths else None


def _result(meta: dict, warnings: list[str], head: str) -> dict:
    lines = [head, "Folder: %s" % meta["folder"], "Animations: %d (6 motions x 4 directions)" % meta.get("animations", 0),
             "Recipe: %s" % json.dumps(meta["spec"], ensure_ascii=False)]
    if warnings:
        lines.append("Corrected: " + "; ".join(warnings))
    lines.append("Preview: idle pose facing down, up, left, right.")
    content = [{"type": "text", "text": "\n".join(lines)}]
    img = preview_image(Path(meta["folder"]))
    if img is not None:
        content.append(_png(img))
    return {"content": content, "isError": False}


def _merge(base: dict, changes: dict) -> dict:
    out = dict(base)
    for k, v in changes.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = {**out[k], **v}
        else:
            out[k] = v
    return out


# --- Sunucu -------------------------------------------------------------------------------------------

class PixelMCP:
    """JSON-RPC işleyici. on_change(meta) her yeni/değişen karakterde çağrılır (uygulama ekranı yenilemek için kullanır)."""

    def __init__(self, on_change: Callable[[dict], None] | None = None, on_log: Callable[[str], None] | None = None,
                 on_event: Callable[[dict], None] | None = None, on_call: Callable[[str], None] | None = None) -> None:
        self.on_call = on_call         # her araç çağrısında (pencere "Claude bağlı" gösterir)
        self.on_change = on_change
        self.on_log = on_log
        self.on_event = on_event       # asset/arka plan/paket değişince uygulama ekranı tazeler
        self.lock = threading.Lock()   # aynı anda iki çizim aynı klasöre yazmasın

    def _log(self, text: str) -> None:
        if self.on_log is not None:
            self.on_log(text)

    def _changed(self, meta: dict) -> None:
        if self.on_change is not None:
            self.on_change(meta)

    def call_tool(self, name: str, args: dict) -> dict:
        if self.on_call is not None:
            try:
                self.on_call(name)
            except Exception:  # noqa: BLE001
                pass
        try:
            with self.lock:
                res = self._call(name, args)
        except Exception as e:  # noqa: BLE001
            return _text("Error: %s" % e, True)
        if self.on_event is not None and not res.get("isError"):
            ev = self._event_of(name, args)
            if ev:
                try:
                    self.on_event(ev)
                except Exception:  # noqa: BLE001
                    pass
        return res

    @staticmethod
    def _event_of(name: str, a: dict) -> dict | None:
        """Sohbetten gelen çizimi uygulamada göstermek için olay."""
        ev = sound_mcp.event_of(name, a)
        if ev:
            return ev
        if name == "create_blueprint" and isinstance(a.get("blueprint"), dict):
            return {"type": "asset", "kind_id": "bp:" + config.slug(a["blueprint"].get("name") or "asset"), "theme": a.get("theme")}
        if name in ("render_asset", "make_asset"):
            kind = str(a.get("kind") or "")
            if ":" not in kind:
                kind = ("builtin:" + kind) if kind in assets.KINDS else ("bp:" + config.slug(kind))
            return {"type": "asset", "kind_id": kind, "theme": a.get("theme"), "seed": int(a.get("seed") or 0)}
        if name == "make_background":
            return {"type": "background", "theme": a.get("theme") or themes.DEFAULT, "time": a.get("time") or "day",
                    "seed": int(a.get("seed") or 0)}
        if name == "create_character3d":
            return {"type": "char3d", "key": _key3d(a.get("key"))}
        if name == "resolve_feedback":
            return {"type": "feedback"}
        if name == "recolor_character3d":
            return {"type": "char3d", "key": _key3d(a.get("new_key") or "%s_%s" % (a.get("key"), a.get("preset")))}
        if name == "make_variants":
            pre = [x for x in (a.get("presets") or []) if isinstance(x, str)]
            base = str(a.get("kind") or "").split(":")[-1]
            return {"type": "asset", "kind_id": "bp:" + config.slug("%s_%s" % (base, pre[-1] if pre else "custom"))}
        if name.startswith("pack_") and name not in ("pack_status",):
            return {"type": "pack", "pack": str(a.get("pack") or a.get("name") or ""), "piece": a.get("piece")}
        return None

    def _character3d(self, a: dict) -> dict:
        from . import blender3d as b3
        key = _key3d(a.get("key"))
        if not key or not isinstance(a.get("spec"), dict):
            return _text("Give 'key' (e.g. enemies/skeleton_knight) and 'spec' (see character3d_guide).", True)
        anims = [x for x in (a.get("anims") or b3.default_anims(a["spec"])) if b3.known_anim(a["spec"], x)]
        dest = b3.characters_root() / key
        try:
            res = b3.make_character(a["spec"], key, dest, anims=anims)
        except b3.Blender3DError as e:
            return _text(str(e), True)
        (dest / "spec.json").write_text(json.dumps(a["spec"], ensure_ascii=False, indent=1), encoding="utf-8")
        self._log("MCP: create_character3d %s" % key)
        lines = "\n".join(b3.sheet_line(key, r) for r in res)
        text = ("Saved %d sheets to %s (PNG + JSON per animation).\n\nSheets:\n%s" % (len(res), dest, lines))
        return self._qa_result(dest, a["spec"], text)

    @staticmethod
    def _style_variants(bp: dict, n: int) -> list:
        return [blueprint.render(bp, s)[0][0] for s in range(n)]

    def _style_result(self, bp: dict, kid: str, n: int, head: str = "") -> dict:
        from .pixel import pixstyle
        if bp.get("category") == "effect":
            frames = blueprint.render(bp, 0)[0]
            issues = pixstyle.check_animation(frames, bool(bp.get("loop")), pixstyle.bp_durations(bp))
            if not bp.get("style"):
                issues.insert(0, (pixstyle.WARN, "tarif", "style yok: renkler oyunun paletine kilitli değil"))
            self._log("MCP: stil efekt kontrolü %s: %d sorun" % (kid, sum(1 for i in issues if i[0] != pixstyle.NOTE)))
            text = (head + "\n\n" if head else "") + pixstyle.fx_report_text(issues, kid)
            return {"content": [{"type": "text", "text": text}, _png(pixstyle.fx_review_image(frames, pf=bp.get("style")))],
                    "isError": False}
        variants = self._style_variants(bp, n)
        icon = bp.get("category") in ICON_CATEGORIES
        issues = pixstyle.check_variants(variants, bool(bp.get("tile")), bp.get("style"), icon)
        if not bp.get("style"):
            issues.insert(0, (pixstyle.WARN, "tarif", "style yok: renkler oyunun paletine kilitli değil"))
        self._log("MCP: stil kontrolü %s: %d sorun" % (kid, sum(1 for i in issues if i[0] != pixstyle.NOTE)))
        text = (head + "\n\n" if head else "") + pixstyle.report_text(issues, kid, icon)
        return {"content": [{"type": "text", "text": text},
                            _png(pixstyle.review_image(variants, bool(bp.get("tile")), bp.get("style")))],
                "isError": False}

    def _make_variants(self, a: dict) -> dict:
        from .pixel import pixstyle, recolor
        kind = str(a.get("kind") or "")
        kid = kind if kind.startswith("bp:") else "bp:" + config.slug(kind)
        bp = library.load_blueprint(kid)
        if bp is None:
            return _text("No blueprint %r. Use list_library." % kind, True)
        specs = []
        for p in (a.get("presets") or []):
            spec = {"preset": p}
            if a.get("targets"):
                spec["targets"] = a["targets"]
            specs.append((str(p).lower(), spec))
        if a.get("rules"):
            specs.append(("custom", {"rules": a["rules"]}))
        if not specs:
            return _text("Give 'presets' (%s) or 'rules'.\n%s" % (", ".join(recolor.PRESETS), recolor.presets_text()), True)
        base = {k: v for k, v in bp.items() if k != "recolor"}
        pf = pixstyle.profile(base["style"]) if base.get("style") else None
        rows = [blueprint.sheet(base, range(4))]
        lines, warn = [], []
        base0 = blueprint.render(base, 0)[0][0]
        for tag, spec in specs:
            w: list = []
            rc = recolor.normalize(spec, w)
            if rc is None:
                warn += w
                continue
            v = dict(base, recolor=rc, name="%s_%s" % (base["name"], tag)[:60],
                     description=(base.get("description", "") + " (%s variant)" % tag)[:300])
            v["tags"] = list(dict.fromkeys((base.get("tags") or []) + [tag, "variant"]))[:16]
            clean, w2 = blueprint.validate(v)
            frames, w3 = blueprint.render(clean, 0)
            vid = library.save_blueprint(clean, "variant of %s" % kid)
            library.save_output(frames, clean["name"], tile=clean["tile"], frame_ms=clean["frame_ms"])
            rows.append(blueprint.sheet(clean, range(4)))
            share = recolor.changed_share(base0, frames[0])
            note = "" if share >= 0.15 else "  UYARI: only %d%% of pixels changed, hard to tell apart; try targets 'all' or custom rules" % round(share * 100)
            if pf:
                issues = pixstyle.check_variants(self._style_variants(clean, 4), bool(clean.get("tile")), clean.get("style"),
                                                clean.get("category") in ICON_CATEGORIES) if clean.get("category") != "effect" else []
                bad = [i for i in issues if i[0] != pixstyle.NOTE]
                if bad:
                    note += "  QA: " + "; ".join("%s %s" % (i[0], i[2]) for i in bad[:3])
            lines.append("%s  (%d%% of pixels recoloured)%s" % (vid, round(share * 100), note))
            warn += w2 + w3
        if len(rows) == 1:
            return _text("No variant made: " + "; ".join(warn), True)
        W = max(r.width for r in rows)
        sheet = Image.new("RGBA", (W, sum(r.height + 3 for r in rows)), (0, 0, 0, 0))
        y = 0
        for r in rows:
            sheet.alpha_composite(r, (0, y))
            y += r.height + 3
        self._log("MCP: make_variants %s -> %d" % (kid, len(lines)))
        text = "Base %s on top, then one row per variant (seeds 0..3):\n" % kid + "\n".join(lines)
        if warn:
            text += "\nWarnings: " + "; ".join(warn)
        return {"content": [{"type": "text", "text": text}, _png(self._big(sheet))], "isError": False}

    def _autotile(self, a: dict) -> dict:
        from .pixel import autotile, pixstyle, styles
        style = a.get("style", "db16")
        pf = styles.get(style) if style else None
        if style and pf is None:
            return _text("Unknown style %r (list_styles)." % style, True)
        size = int(a.get("size") or (pf["cell"] if pf else 16))
        seed = int(a.get("seed") or 0)
        mode = a.get("mode") if a.get("mode") in autotile.MODES else "ground"

        def source(v, what):
            v = str(v or "").strip()
            if not v or v.lower() == "none":
                return None
            if v.startswith("#") and len(v) == 7:
                return autotile.texture(pixstyle.snap(v, pf) if pf else v, size, seed, pf)
            kid = v if v.startswith("bp:") else "bp:" + config.slug(v)
            bp = library.load_blueprint(kid)
            if bp is None:
                raise ValueError("%s %r is neither a #rrggbb colour nor a saved blueprint" % (what, v))
            im = blueprint.render(bp, seed)[0][0].convert("RGBA")
            if im.size != (size, size):
                raise ValueError("%s %s is %dx%d, the set is %dx%d" % (what, kid, im.width, im.height, size, size))
            return im
        try:
            fill = source(a.get("fill"), "fill")
            base = source(a.get("base"), "base")
        except ValueError as e:
            return _text(str(e), True)
        if fill is None:
            return _text("'fill' is required.", True)
        rough = max(0.0, min(0.4, float(a.get("rough", 0.16))))
        tiles = autotile.tileset(fill, base, mode, pf, seed, rough)
        files = autotile.export(str(a.get("name") or "autotile"), tiles, mode, size, pf["name"] if pf else None)
        issues = autotile.check(tiles, fill, base, mode, pf)
        sh = autotile.sheet(tiles)
        demo = autotile.demo_map(tiles, base, autotile.demo_corners(12, 8, seed))
        view = Image.new("RGBA", (sh.width + 6 + demo.width, max(sh.height, demo.height)), (0, 0, 0, 0))
        view.alpha_composite(sh, (0, 0))
        view.alpha_composite(demo, (sh.width + 6, 0))
        self._log("MCP: make_autotile %s" % files["png"])
        text = ("Saved %s + %s. Left: the 16 tiles (index = TL*1+TR*2+BL*4+BR*8, column index%%4, row index//4); "
                "right: a demo map.\n\n" % (files["png"], files["json"])) + autotile.report_text(issues, a.get("name", ""))
        scale = max(2, min(6, 900 // view.width))
        return {"content": [{"type": "text", "text": text},
                            _png(view.resize((view.width * scale, view.height * scale), Image.NEAREST))], "isError": False}

    def _recolor3d(self, a: dict) -> dict:
        import shutil
        from . import blender3d as b3
        from .pixel import pixstyle, recolor
        key = _key3d(a.get("key"))
        src = b3.characters_root() / key
        if not key or not src.is_dir():
            return _text("No character folder %s (create_character3d first)." % src, True)
        spec = {"preset": a.get("preset")}
        if a.get("targets"):
            spec["targets"] = a["targets"]
        w: list = []
        rc = recolor.normalize(spec, w)
        if rc is None:
            return _text("; ".join(w) or "Give 'preset'.", True)
        new = _key3d(a.get("new_key") or "%s_%s" % (key, rc["preset"]))
        dest = b3.characters_root() / new
        if dest.resolve() == src.resolve():
            return _text("new_key must differ from key.", True)
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(src, dest)
        spec3 = {}
        if (dest / "spec.json").exists():
            spec3 = json.loads((dest / "spec.json").read_text(encoding="utf-8"))
        # ten kimliktir: varyantta değişmez (tonlarıyla birlikte). Gözler korunmaz: çoğu zaman giysiyle aynı renk
        protect = set()
        for role in ("skin", "hands"):
            col = (spec3.get("colors") or {}).get(role)
            if isinstance(col, str) and col.startswith("#") and a.get("targets") != "all":
                protect |= set(pixstyle.ramp(col, False, pixstyle.BUILTIN))
        res = []
        for png in sorted(dest.glob("*.png")):
            with Image.open(png) as im:
                out = recolor.apply(im.convert("RGBA"), rc, pixstyle.BUILTIN, protect)
            out.save(png)
            js = png.with_suffix(".json")
            if js.exists():
                try:
                    info = json.loads(js.read_text(encoding="utf-8"))
                    if "frame_size" in info:
                        info.setdefault("resolution", 32)
                        res.append(dict(info, png=str(png)))
                except (OSError, ValueError):
                    pass
        if spec3:
            spec3["recolor"] = rc["preset"]
            (dest / "spec.json").write_text(json.dumps(spec3, ensure_ascii=False, indent=1), encoding="utf-8")
        self._log("MCP: recolor_character3d %s -> %s (%s)" % (key, new, rc["preset"]))
        lines = []
        for r in res:
            try:
                lines.append(b3.sheet_line(new, r))
            except (KeyError, TypeError, ValueError):
                continue
        text = "Saved %s variant of %s to %s\nSheets:\n%s" % (rc["preset"], key, dest, "\n".join(lines))
        return self._qa_result(dest, spec3, text) if spec3 else _text(text)

    def _style_export(self, a: dict) -> dict:
        from .pixel import pixstyle
        kinds = [str(k) for k in (a.get("kinds") or []) if str(k).strip()]
        if not a.get("name") or not kinds:
            return _text("Give 'name' and 'kinds' (saved blueprint kinds).", True)
        n = max(1, min(16, int(a.get("variants") or 4)))
        rows, refused = [], []
        for kind in kinds:
            kid = kind if kind.startswith("bp:") else "bp:" + config.slug(kind)
            bp = library.load_blueprint(kid)
            if bp is None:
                refused.append("%s: no such blueprint" % kind)
                continue
            variants = self._style_variants(bp, n)
            errs = [i for i in pixstyle.check_variants(variants, bool(bp.get("tile")), bp.get("style"),
                                                      bp.get("category") in ICON_CATEGORIES) if i[0] == pixstyle.ERROR]
            if errs or not bp.get("style"):
                refused.append("%s: %s" % (kid, errs[0][2] if errs else "no style profile (e.g. style db16)"))
                continue
            rows.append((kid[3:], variants))
        if not rows:
            return _text("Nothing exported. " + "; ".join(refused), True)
        res = pixstyle.export_sheet(str(a["name"]), rows)
        self._log("MCP: export_cell_sheet %s" % res["png"])
        text = ("Sheet %s (%d kinds x %d variants, 16x16 cells) + manifest %s.\nCells (column, row) per kind:\n%s"
                % (res["png"], len(rows), n, res["json"], res["cells"]))
        if refused:
            text += "\nNot exported: " + "; ".join(refused)
        sheet = res["sheet"]
        return {"content": [{"type": "text", "text": text}, _png(on_bg(sheet).resize((sheet.width * 4, sheet.height * 4), Image.NEAREST))],
                "isError": False}

    def _style_export_fx(self, a: dict) -> dict:
        from .pixel import pixstyle
        kind = str(a.get("kind") or "")
        kid = kind if kind.startswith("bp:") else "bp:" + config.slug(kind)
        bp = library.load_blueprint(kid)
        if bp is None:
            return _text("No blueprint %r. Use list_library." % kind, True)
        if not bp.get("style") or bp.get("category") != "effect":
            return _text("%s is not a styled effect (style db16 or another profile, category effect)." % kid, True)
        frames = blueprint.render(bp, 0)[0]
        errs = [i for i in pixstyle.check_animation(frames, bool(bp.get("loop")), pixstyle.bp_durations(bp)) if i[0] == pixstyle.ERROR]
        if errs:
            return _text("Not exported, fix first: " + "; ".join("%s: %s" % (w, m) for _l, w, m in errs), True)
        res = pixstyle.export_effect(str(a.get("name") or kid[3:]), bp, frames)
        self._log("MCP: export_effect_sheet %s" % res["png"])
        info = res["info"]
        text = ("Effect sheet %s + %s: frame %dx%d, %d frames, pivot %s, durations %s, loop %s."
                % (res["png"], res["json"], info["frame_size"][0], info["frame_size"][1], info["frames"], info["pivot"],
                   info["durations"], "yes" if info["loop"] else "no"))
        sheet = res["sheet"]
        return {"content": [{"type": "text", "text": text}, _png(on_bg(sheet).resize((sheet.width * 4, sheet.height * 4), Image.NEAREST))],
                "isError": False}

    def _qa_result(self, folder: Path, spec: dict | None, head: str = "") -> dict:
        from .blender3d import qa
        rep = qa.check_folder(folder, spec)
        n_err = sum(1 for i in rep["issues"] if i[0] == qa.ERROR)
        n_warn = sum(1 for i in rep["issues"] if i[0] == qa.WARN)
        self._log("MCP: kalite kontrolü %s: %d hata, %d uyarı" % (folder.name, n_err, n_warn))
        text = (head + "\n\n" if head else "") + qa.report_text(rep)
        content = [{"type": "text", "text": text}]
        if rep["sheets"]:
            content.append(_png(qa.review_image(folder)))
        return {"content": content, "isError": False}

    def _check3d(self, a: dict) -> dict:
        from . import blender3d as b3
        if a.get("folder"):
            folder = Path(str(a["folder"]))
        elif a.get("key"):
            folder = b3.characters_root() / _key3d(a["key"])
        else:
            return _text("Give 'key' or 'folder'.", True)
        if not folder.is_dir():
            return _text("No such folder: %s" % folder, True)
        return self._qa_result(folder, None)

    def _call(self, name: str, a: dict) -> dict:
        if name in sound_mcp.NAMES:
            return sound_mcp.call(self, name, a)
        if name == "pixel_guide":
            return _text(GUIDE)
        if name == "list_characters":
            items = pixel_pipeline.list_characters()
            if not items:
                return _text("No characters yet.")
            return _text("\n".join("- %s | folder: %s | updated %s" % (m.get("name"), Path(m["folder"]).name, m.get("updated", ""))
                                   for m in items))
        if name == "create_character":
            if not isinstance(a.get("spec"), dict):
                return _text("'spec' must be a JSON object (the recipe).", True)
            spec, warn = validate(a["spec"])
            cname = str(a.get("name") or "Character").strip() or "Character"
            self._log("MCP: create_character %s" % cname)
            meta = pixel_pipeline.save_character(spec, cname, concept=str(a.get("description") or ""), summary=str(a.get("summary") or ""))
            self._changed(meta)
            return _result(meta, warn, "Created '%s'." % meta["name"])
        if name in ("draw_asset", "get_drawing"):
            folder = pixel_pipeline.output_root() / "_esyalar"
            src_dir = folder / "_cizimler"
            slug = config.slug(a.get("name") or "cizim")
            if name == "get_drawing":
                src = src_dir / ("%s.json" % slug)
                if not src.exists():
                    have = sorted(p.stem for p in src_dir.glob("*.json")) if src_dir.exists() else []
                    return _text("No drawing named %r. Saved drawings: %s" % (a.get("name"), ", ".join(have) or "none"), True)
                data = json.loads(src.read_text(encoding="utf-8"))
                imgs, _w = freedraw.render_frames(data["drawing"], data.get("tile", False))
                return {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)},
                                    _png(self._big(self._strip(imgs), data.get("tile") and len(imgs) == 1))], "isError": False}
            drawing = a.get("drawing")
            tile = bool(a.get("tile"))
            imgs, warn = freedraw.render_frames(drawing, tile)
            src_dir.mkdir(parents=True, exist_ok=True)
            path = folder / ("%s.png" % slug)
            fw, fh = imgs[0].size
            if len(imgs) == 1:
                imgs[0].save(path)
                text = "Saved %s (%dx%d px)." % (path, fw, fh)
            else:   # kare kare: yatay şerit + GIF önizleme + tek tek kareler
                self._strip(imgs).save(path)
                (folder / ("%s_kareler" % slug)).mkdir(exist_ok=True)
                for k, im in enumerate(imgs):
                    im.save(folder / ("%s_kareler" % slug) / ("%02d.png" % k))
                ms = max(40, min(1000, int(a.get("frame_ms") or 120)))
                big = [on_bg(im).resize((fw * 6, fh * 6), Image.NEAREST) for im in imgs]
                big[0].save(folder / ("%s.gif" % slug), save_all=True, append_images=big[1:], duration=ms, loop=0)
                text = ("Saved %d frames of %dx%d px: sprite strip %s (left to right), GIF preview %s.gif, single frames in %s_kareler."
                        % (len(imgs), fw, fh, path, slug, slug))
            (src_dir / ("%s.json" % slug)).write_text(json.dumps({"name": a.get("name"), "tile": tile, "frame_ms": a.get("frame_ms"),
                                                                 "drawing": drawing}, ensure_ascii=False), encoding="utf-8")
            self._log("MCP: draw_asset %s (%d kare)" % (path.name, len(imgs)))
            if warn:
                text += "\nWarnings: " + "; ".join(warn)
            return {"content": [{"type": "text", "text": text}, _png(self._big(self._strip(imgs), tile and len(imgs) == 1))],
                    "isError": False}
        if name in ("add_character_part", "remove_character_part", "animate_character_part"):
            meta = pixel_pipeline.find_character(str(a.get("character", "")))
            if meta is None:
                return _text("Character not found: %r. Use list_characters." % a.get("character"), True)
            spec = dict(meta.get("spec") or {})
            parts = [p for p in spec.get("custom_parts") or []]
            if name == "add_character_part":
                clean, warn = freedraw.validate_part(a.get("part") or {})
                if clean is None:
                    return _text("Part not added: " + "; ".join(warn), True)
                parts = [p for p in parts if p.get("name") != clean["name"]] + [clean]
                note = "part: %s (%s)" % (clean["name"], clean["attach"])
            elif name == "animate_character_part":
                found = [p for p in parts if p.get("name") == a.get("name")]
                if not found:
                    return _text("No part named %r. Parts: %s" % (a.get("name"), ", ".join(p["name"] for p in parts) or "none"), True)
                raw = {k: v for k, v in found[0].items() if k not in ("motion", "amount", "speed")}
                raw.update({k: a[k] for k in ("motion", "amount", "speed") if a.get(k) is not None})
                clean, warn = freedraw.validate_part(raw)
                parts = [clean if p.get("name") == a.get("name") else p for p in parts]
                note = "motion %s: %s" % (a.get("name"), clean.get("motion", "none"))
            else:
                before = len(parts)
                parts = [p for p in parts if p.get("name") != a.get("name")]
                if len(parts) == before:
                    return _text("No part named %r. Parts: %s" % (a.get("name"), ", ".join(p["name"] for p in parts) or "none"), True)
                warn, note = [], "removed part: %s" % a.get("name")
            spec["custom_parts"] = parts
            spec, w2 = validate(spec)
            meta = pixel_pipeline.save_character(spec, meta.get("name", ""), folder=Path(meta["folder"]),
                                                 summary=meta.get("summary", ""), change=note)
            self._changed(meta)
            return _result(meta, warn + w2, "%s '%s'." % ("Removed from" if name == "remove_character_part" else "Updated", meta["name"]))
        if name in ("update_character", "get_character", "preview_animation"):
            meta = pixel_pipeline.find_character(str(a.get("character", "")))
            if meta is None:
                return _text("Character not found: %r. Use list_characters." % a.get("character"), True)
            folder = Path(meta["folder"])
            if name == "get_character":
                return _result(meta, [], "Character '%s'." % meta.get("name"))
            if name == "preview_animation":
                key = "%s_%s" % (a.get("animation"), a.get("direction"))
                files, ms = pixel_pipeline.load_frames(folder)
                if key not in files:
                    return _text("Unknown animation %r. Options: %s" % (key, ", ".join(ANIM_KEYS)), True)
                return {"content": [{"type": "text", "text": "%s: %d frames, %d ms each (left to right)." % (key, len(files[key]), ms[key])},
                                    _png(_strip(files[key], 4))], "isError": False}
            if isinstance(a.get("spec"), dict):
                raw = a["spec"]
            elif isinstance(a.get("changes"), dict):
                raw = _merge(meta.get("spec") or {}, a["changes"])
            else:
                return _text("Give 'changes' (fields to change) or 'spec' (full recipe).", True)
            spec, warn = validate(raw)
            note = str(a.get("note") or json.dumps(a.get("changes") or "full recipe", ensure_ascii=False))[:200]
            self._log("MCP: update_character %s" % meta.get("name"))
            meta = pixel_pipeline.save_character(spec, meta.get("name", ""), folder=folder, summary=meta.get("summary", ""), change=note)
            self._changed(meta)
            return _result(meta, warn, "Updated '%s'." % meta["name"])
        if name.startswith("pack_"):
            return self._pack_tool(name, a)
        if name == "asset_guide":
            return _text(ASSET_GUIDE)
        if name == "create_blueprint":
            bp = a.get("blueprint")
            if not isinstance(bp, dict):
                return _text("'blueprint' must be a JSON object. Read asset_guide.", True)
            theme = a.get("theme") or None
            try:
                clean, warn = blueprint.validate(bp)
                frames, w2 = blueprint.render(clean, 0, theme)
            except Exception as e:  # noqa: BLE001
                return _text("Blueprint not saved: %s" % e, True)
            kid = library.save_blueprint(clean, str(a.get("request") or ""))
            n = max(1, min(12, int(a.get("variants") or 6)))
            sheet = blueprint.sheet(clean, range(n), theme)
            files = library.save_output(frames, clean["name"], tile=clean["tile"], frame_ms=clean["frame_ms"])
            self._log("MCP: create_blueprint %s" % kid)
            text = "Saved as %s (%dx%d, %d frame(s)). Preview shows seeds 0..%d left to right. File: %s" % (
                kid, clean["size"][0], clean["size"][1], clean["frames"], n - 1, files["png"])
            if warn or w2:
                text += "\nWarnings: " + "; ".join(warn + w2)
            if clean.get("style"):
                return self._style_result(clean, kid, max(n, 6), text)
            return {"content": [{"type": "text", "text": text}, _png(self._big(sheet))], "isError": False}
        if name == "render_asset":
            kind = str(a.get("kind") or "")
            if ":" not in kind:
                kind = ("builtin:" + kind) if kind in assets.KINDS else ("bp:" + config.slug(kind))
            r = asset_pipeline.render_kind(kind, int(a.get("seed") or 0), a.get("theme") or None, str(a.get("description") or ""))
            self._log("MCP: render_asset %s" % kind)
            text = "Saved %s (%dx%d px, %d frame(s))." % (r["files"]["png"], r["frames"][0].width, r["frames"][0].height, len(r["frames"]))
            if r["warnings"]:
                text += "\nWarnings: " + "; ".join(r["warnings"])
            return {"content": [{"type": "text", "text": text}, _png(self._big(self._strip(r["frames"]), r["tile"] and len(r["frames"]) == 1))],
                    "isError": False}
        if name == "check_asset":
            kind = str(a.get("kind") or "")
            kid = kind if kind.startswith("bp:") else "bp:" + config.slug(kind)
            bp = library.load_blueprint(kid)
            if bp is None:
                return _text("No blueprint %r. Use list_library." % kind, True)
            return self._style_result(bp, kid, max(1, min(12, int(a.get("variants") or 6))))
        if name == "export_cell_sheet":
            return self._style_export(a)
        if name == "export_effect_sheet":
            return self._style_export_fx(a)
        if name == "make_variants":
            return self._make_variants(a)
        if name == "make_autotile":
            return self._autotile(a)
        if name == "recolor_character3d":
            return self._recolor3d(a)
        if name == "get_feedback":
            from . import feedback
            items = feedback.all_items(60) if a.get("all") else feedback.pending()
            head = "%d pending note(s)." % len(feedback.pending())
            liked = feedback.liked(8)
            if liked and not a.get("all"):
                head += " Recently liked (style references): " + ", ".join(i["target"].get("id", "") for i in liked)
            return _text(head + "\n" + feedback.text(items))
        if name == "resolve_feedback":
            from . import feedback
            item = feedback.resolve(str(a.get("id") or ""), str(a.get("reply") or ""), bool(a.get("done", True)))
            if item is None:
                return _text("No note with id %r (see get_feedback)." % a.get("id"), True)
            self._log("MCP: resolve_feedback %s" % item["id"])
            return _text("Note %s is now %s." % (item["id"], item["status"]))
        if name == "measure_style":
            from .pixel import styles
            try:
                pf = styles.measure(str(a.get("name") or ""), Path(str(a.get("folder") or "")), int(a.get("cell") or 16),
                                    str(a.get("title") or ""))
            except ValueError as e:
                return _text(str(e), True)
            self._log("MCP: measure_style %s" % pf["name"])
            sw = styles.swatch(pf)
            text = styles.summary(pf) + "\n\nUse it with \"style\": \"%s\"." % pf["name"]
            return {"content": [{"type": "text", "text": text},
                                _png(sw.resize((sw.width * 2, sw.height * 2), Image.NEAREST))], "isError": False}
        if name == "list_styles":
            from .pixel import styles
            return _text("\n\n".join(styles.summary(pf) for pf in styles.all_styles().values()))
        if name == "list_library":
            q = str(a.get("query") or "").lower()
            ks = [k for k in library.kinds("en") if not q or q in (k["name"] + " " + " ".join(k["tags"]) + " " + k["category"]).lower()]
            lines = ["%s | %s | %s" % (k["id"], k["category"], k["name"]) for k in ks]
            lines.append("\nTHEMES: " + ", ".join(themes.all_themes()))
            return _text("\n".join(lines) or "Nothing found.")
        if name == "get_blueprint":
            kind = str(a.get("kind") or "")
            bp = library.load_blueprint(kind if kind.startswith("bp:") else "bp:" + config.slug(kind))
            if bp is None:
                return _text("No blueprint %r. Use list_library." % kind, True)
            return _text(json.dumps(bp, ensure_ascii=False))
        if name == "character3d_guide":
            return _text(_character3d_guide())
        if name == "create_character3d":
            return self._character3d(a)
        if name == "check_character3d":
            return self._check3d(a)
        if name == "make_background":
            theme = a.get("theme") or themes.DEFAULT
            seed = int(a.get("seed") or 0)
            tm = a.get("time") or "day"
            folder = library.output_dir() / "_arka_planlar" / ("%s-%s-%d" % (config.slug(theme), tm, seed))
            res = backgrounds.export(folder, theme, seed, tm, int(a.get("width") or 320), int(a.get("height") or 180), a.get("feature"))
            self._log("MCP: make_background %s" % folder.name)
            comp = Image.open(res["composite"]).convert("RGBA")
            return {"content": [{"type": "text", "text": "Saved to %s: %s" % (res["folder"], json.dumps(res["meta"]))},
                                _png(on_bg(comp).resize((comp.width * 2, comp.height * 2), Image.NEAREST))], "isError": False}
        if name == "create_theme":
            raw = dict(a.get("roles") or {})
            raw.update({k: a[k] for k in ("name", "feature", "words") if a.get(k)})
            th, warn = themes.validate(raw, a.get("base") or themes.DEFAULT)
            key = themes.save_custom(str(a.get("name")), th)
            self._log("MCP: create_theme %s" % key)
            prev = backgrounds.make(key, 0, "day", 192, 108)["_composite"]
            return {"content": [{"type": "text", "text": "Theme saved as %r.%s" % (key, (" Warnings: " + "; ".join(warn)) if warn else "")},
                                _png(on_bg(prev).resize((prev.width * 2, prev.height * 2), Image.NEAREST))], "isError": False}
        if name == "make_asset":
            kind = str(a.get("kind", ""))
            if kind not in assets.KINDS:
                return _text("Unknown kind %r. Options: %s" % (kind, ", ".join(assets.KINDS)), True)
            seed = int(a.get("seed") or 0)
            opts = a.get("options") if isinstance(a.get("options"), dict) else {}
            img = library.make(kind, seed, a.get("theme") or None, **opts)[0][0]
            folder = pixel_pipeline.output_root() / "_esyalar"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / ("%s.png" % config.slug(a.get("name") or "%s-%d" % (kind, seed)))
            img.save(path)
            self._log("MCP: make_asset %s -> %s" % (kind, path.name))
            big = on_bg(img).resize((img.width * 8, img.height * 8), Image.NEAREST)
            return {"content": [{"type": "text", "text": "Saved %s (%dx%d px)." % (path, img.width, img.height)}, _png(big)], "isError": False}
        return _text("Unknown tool: %s" % name, True)

    def _pack_tool(self, name: str, a: dict) -> dict:
        from . import pack as packs
        if name == "pack_create":
            if not a.get("pieces"):
                return _text("Give 'pieces': the list of things this pack needs (you design every piece afterwards).", True)
            pk = packs.new_pack(str(a.get("name") or a.get("request") or "pack"), str(a.get("request") or a.get("name") or ""),
                                a.get("theme") or None, str(a.get("style") or ""), a["pieces"])
            self._log("MCP: pack_create %s" % pk["slug"])
            return _text(self._pack_text(pk) + "\nNext: pack_status with a piece for its brief, then pack_set_piece for each piece.")
        if name == "pack_status" and not a.get("pack"):
            items = packs.list_packs()
            return _text("\n".join("- %s | %s | %d/%d done" % (p["slug"], p["name"], *p["progress"]) for p in items) or "No packs yet.")
        pk = packs.load(str(a.get("pack") or ""))
        if pk is None:
            return _text("Pack not found: %r. Use pack_status without arguments." % a.get("pack"), True)
        if name == "pack_status":
            if a.get("piece"):
                p = packs.piece(pk, str(a["piece"]))
                brief = {"piece": {k: p[k] for k in ("id", "name", "group", "category", "size", "variants", "request", "builtin", "status")},
                         "pack_style": pk.get("style"), "theme": pk.get("theme"), "reference_blueprints": packs._refs(pk, p, 2)}
                if p.get("blueprint"):
                    brief["current_blueprint"] = p["blueprint"]
                return _text(json.dumps(brief, ensure_ascii=False))
            content = [{"type": "text", "text": self._pack_text(pk)}]
            if packs.progress(pk)[0]:
                content.append(_png(packs.preview_sheet(pk, scale=1)))
            return {"content": content, "isError": False}
        if name == "pack_add_piece":
            p = packs.add_piece(pk, str(a.get("name")), str(a.get("request") or ""), str(a.get("category") or ""), a.get("size"),
                                a.get("variants"), a.get("builtin"), str(a.get("group") or ""))
            return _text("Added piece %s (%s, %s)." % (p["id"], p["category"], p["size"]))
        if name == "pack_remove_piece":
            packs.remove_piece(pk, str(a.get("piece")))
            return _text("Removed. " + self._pack_text(pk))
        if name == "pack_export":
            out = packs.export_pack(pk)
            self._log("MCP: pack_export %s" % pk["slug"])
            prev = Image.open(out["preview"]).convert("RGBA")
            return {"content": [{"type": "text", "text": "Exported %d images. Folder %s, atlas %s, zip %s" % (
                out["count"], out["folder"], out["atlas"], out.get("zip"))}, _png(prev)], "isError": False}
        # pack_set_piece / pack_build_piece
        bp = a.get("blueprint") if name == "pack_set_piece" else None
        if name == "pack_set_piece" and not isinstance(bp, dict):
            return _text("'blueprint' must be an object (see asset_guide).", True)
        target = packs.piece(pk, str(a.get("piece")))
        if bp is not None and list(bp.get("size") or []) != list(target["size"]) and target["category"] != "background":
            return _text("Size must be %s for piece %s (got %s)." % (target["size"], target["id"], bp.get("size")), True)
        p = packs.build_piece(pk, target["id"], use_claude=False, new_seed=bool(a.get("new_seed")), bp=bp)
        self._log("MCP: %s %s/%s" % (name, pk["slug"], p["id"]))
        if p["status"] != packs.DONE:
            return _text("Piece %s failed: %s" % (p["id"], p.get("error")), True)
        imgs = packs.piece_images(pk, p)
        strip = self._strip_any(imgs, p.get("tile"))
        text = "Piece %s done: %d file(s). %s" % (p["id"], len(p["files"]), self._pack_text(pk).splitlines()[0])
        if p.get("warnings"):
            text += "\nWarnings: " + "; ".join(p["warnings"])
        return {"content": [{"type": "text", "text": text}, _png(self._big(strip))], "isError": False}

    @staticmethod
    def _pack_text(pk: dict) -> str:
        from . import pack as packs
        done, total = packs.progress(pk)
        lines = ["Pack %s (%s): %d/%d pieces done, theme %s. Style: %s" % (pk["slug"], pk["name"], done, total, pk.get("theme"),
                                                                           pk.get("style") or "-")]
        for p in pk["pieces"]:
            how = "builtin:%s" % p["builtin"] if p.get("builtin") else ("blueprint" if p.get("blueprint") else
                                                                        "background" if p["category"] == "background" else "needs blueprint")
            lines.append("- %s | %s | %s %dx%d x%d | %s | %s%s" % (p["id"], p.get("status"), p["category"], p["size"][0], p["size"][1],
                                                               p["variants"], how, p.get("request", "")[:80],
                                                               (" | error: " + p["error"]) if p.get("error") else ""))
        return "\n".join(lines)

    @staticmethod
    def _strip_any(imgs: list, tile: bool = False) -> Image.Image:
        if not imgs:
            return Image.new("RGBA", (8, 8))
        if tile:   # çeşitler karışık 3x3 döşenmiş
            w, h = imgs[0].size
            out = Image.new("RGBA", (w * 3, h * 3))
            for k in range(9):
                out.paste(imgs[k % len(imgs)], ((k % 3) * w, (k // 3) * h))
            return out
        W = sum(i.width for i in imgs) + 2 * (len(imgs) - 1)
        out = Image.new("RGBA", (W, max(i.height for i in imgs)), (0, 0, 0, 0))
        x = 0
        for i in imgs:
            out.alpha_composite(i, (x, out.height - i.height))
            x += i.width + 2
        return out

    @staticmethod
    def _strip(imgs: list) -> Image.Image:
        if len(imgs) == 1:
            return imgs[0]
        w, h = imgs[0].size
        out = Image.new("RGBA", (w * len(imgs), h), (0, 0, 0, 0))
        for k, im in enumerate(imgs):
            out.alpha_composite(im, (k * w, 0))
        return out

    @staticmethod
    def _big(img: Image.Image, tile: bool = False) -> Image.Image:
        show = assets.tile_preview(img, 3) if tile else img
        scale = max(2, min(10, 256 // max(show.size)))
        return on_bg(show).resize((show.width * scale, show.height * scale), Image.NEAREST)

    def handle(self, msg: dict) -> dict | None:
        method = msg.get("method", "")
        rid = msg.get("id")
        if rid is None:
            return None
        if method == "initialize":
            ver = (msg.get("params") or {}).get("protocolVersion") or PROTOCOL
            result = {"protocolVersion": ver, "capabilities": {"tools": {}},
                      "serverInfo": {"name": "movix", "version": VERSION},
                      "instructions": INSTRUCTIONS}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            p = msg.get("params") or {}
            result = self.call_tool(str(p.get("name", "")), p.get("arguments") or {})
        elif method == "ping":
            result = {}
        else:
            return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "method not found: %s" % method}}
        return {"jsonrpc": "2.0", "id": rid, "result": result}


def _handler(app: PixelMCP, token: str):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_a) -> None:  # konsolu doldurmasın
            pass

        def _send(self, code: int, body: bytes = b"", ctype: str = "application/json", extra: dict | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _authorized(self) -> bool:
            got = self.headers.get("Authorization", "")
            return bool(token) and hmac.compare_digest(got.encode(), ("Bearer " + token).encode())

        def do_POST(self) -> None:  # noqa: N802
            if self.path.split("?")[0].rstrip("/") != "/mcp":
                return self._send(404, b'{"error":"not found"}')
            if not self._authorized():
                return self._send(401, b'{"error":"unauthorized"}', extra={"WWW-Authenticate": "Bearer"})
            try:
                n = int(self.headers.get("Content-Length", "0"))
                msg = json.loads(self.rfile.read(n).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return self._send(400, json.dumps({"jsonrpc": "2.0", "id": None,
                                                   "error": {"code": -32700, "message": "parse error"}}).encode())
            msgs = msg if isinstance(msg, list) else [msg]
            replies = [r for r in (app.handle(m) for m in msgs if isinstance(m, dict)) if r is not None]
            extra = {}
            if any(isinstance(m, dict) and m.get("method") == "initialize" for m in msgs):
                extra["Mcp-Session-Id"] = uuid.uuid4().hex
            if not replies:
                return self._send(202, extra=extra)
            body = replies if isinstance(msg, list) else replies[0]
            self._send(200, json.dumps(body, ensure_ascii=False).encode("utf-8"), extra=extra)

        def do_GET(self) -> None:  # noqa: N802
            self._send(405, b"", extra={"Allow": "POST"})   # sunucudan istemciye akış (SSE) yok

        def do_DELETE(self) -> None:  # noqa: N802
            self._send(200 if self._authorized() else 401)

    return H


def get_token() -> str:
    tok = os.environ.get("MOVIX_MCP_TOKEN", "").strip()
    if tok:
        return tok
    s = config.load_settings()
    if s.get("mcp_token"):
        return str(s["mcp_token"])
    tok = secrets.token_hex(24)
    s["mcp_token"] = tok
    config.save_settings(s)
    return tok


def get_port() -> int:
    try:
        return int(os.environ.get("MOVIX_MCP_PORT") or config.load_settings().get("mcp_port") or DEFAULT_PORT)
    except ValueError:
        return DEFAULT_PORT


def serve(on_change=None, on_log=None, port: int | None = None, token: str | None = None, on_event=None,
          on_call=None) -> ThreadingHTTPServer:
    """Sunucuyu arka planda başlatır; port doluysa OSError verir. Durdurmak için: srv.shutdown()."""
    app = PixelMCP(on_change, on_log, on_event, on_call)
    srv = ThreadingHTTPServer((HOST, port or get_port()), _handler(app, token or get_token()))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def client_config() -> dict:
    """Claude Code / Claude masaüstü için MCP ayarı (claude mcp add-json movix '<bu>' --scope user)."""
    return {"type": "http", "url": "http://%s:%d/mcp" % (HOST, get_port()), "headers": {"Authorization": "Bearer " + get_token()}}


def _forward(msg: dict, timeout: float = 180.0) -> dict | None:
    """Movix uygulaması açıksa araç çağrısını ona iletir (karakter pencerede anında görünsün). Kapalıysa None."""
    import urllib.error
    import urllib.request
    req = urllib.request.Request("http://%s:%d/mcp" % (HOST, get_port()), data=json.dumps(msg).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + get_token()})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return None


def stdio_main() -> None:
    """Claude'un kendisinin başlattığı mod (stdio). Uygulama açıksa çağrılar ona gider, değilse burada çalışır."""
    app = PixelMCP()
    out = sys.stdout.buffer
    for raw in sys.stdin.buffer:
        raw = raw.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw.decode("utf-8"))
        except ValueError:
            continue
        if not isinstance(msg, dict):
            continue
        reply = None
        if msg.get("method") == "tools/call" and msg.get("id") is not None:
            reply = _forward(msg)
        if reply is None:
            reply = app.handle(msg)
        if reply is not None:
            out.write((json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8"))
            out.flush()


def main() -> None:
    if "--stdio" in sys.argv:
        return stdio_main()
    srv = serve(on_log=lambda s: print(s, flush=True))
    print("Movix MCP: http://%s:%d/mcp  (durdurmak için Ctrl+C)" % srv.server_address, flush=True)
    if "--print-config" in sys.argv:
        print(json.dumps(client_config()))
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        srv.shutdown()


if __name__ == "__main__":
    main()
