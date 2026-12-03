"""Asset kütüphanesi: hazır türler + kaydedilmiş tarifler tek bir kayıt defterinde.

Her tür bir kimlikle çağrılır ve her tohumla farklı, her temada uyumlu çeşit verir:
    builtin:tree      (assets.py'deki elle yazılmış üreticiler)
    bp:mossy-stump    (Claude'un ya da kullanıcının yazdığı tarifler, Belgeler/Movix/Library/blueprints/*.json)

Yeni bir tarif kaydedildiği anda yeni bir tür olur: sınır, yazılabilecek tarif sayısı kadardır.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from PIL import Image

from . import assets, blueprint, themes

# Hazır türleri temaya bağlamak: tür -> {seçenek: tema rolü}. Kullanıcı rengi verdiyse o kazanır.
THEME_OPTS = {
    "tree": {"leaves": "foliage", "trunk": "wood"}, "bush": {"leaves": "foliage"}, "rock": {"color": "stone"},
    "mushroom": {}, "crate": {"wood": "wood"}, "torch": {"handle": "wood"}, "barrel": {"wood": "wood"},
    "fence": {"color": "wood"}, "sign": {"board": "wood"}, "well": {"roof": "roof"}, "lamp": {"light": "glow"},
    "house": {"roof": "roof", "wall": "wall"}, "wall": {"color": "stone"}, "flowers": {"color": "accent"},
    "tent": {"color": "accent"}, "chest": {"wood": "wood"}, "shield": {"rim": "metal"},
    "grass": {"color": "grass"}, "dirt": {"color": "ground"}, "sand": {"color": "ground"}, "water": {"color": "water"},
    "stone_floor": {"color": "stone"}, "wood_floor": {"color": "wood"}, "brick_wall": {"color": "wall"},
    "stone_wall": {"color": "stone"},
}
BUILTIN_CATEGORY = {}
for _k in assets.WEAPONS:
    BUILTIN_CATEGORY[_k] = "weapon"
for _k in assets.ITEMS16:
    BUILTIN_CATEGORY[_k] = "item"
for _k in list(assets.PROPS32) + list(assets.PROPS48):
    BUILTIN_CATEGORY[_k] = "prop"
for _k in assets.TILES:
    BUILTIN_CATEGORY[_k] = "tile"
for _k in ("tree", "bush", "flowers", "mushroom"):
    BUILTIN_CATEGORY[_k] = "plant"
BUILTIN_CATEGORY["house"] = "building"


def root() -> Path:
    from .. import config
    p = config.documents_dir() / "Movix" / "Library"
    p.mkdir(parents=True, exist_ok=True)
    return p


def bp_dir() -> Path:
    p = root() / "blueprints"
    p.mkdir(parents=True, exist_ok=True)
    return p


def output_dir() -> Path:
    from .. import config
    p = config.documents_dir() / "Movix" / "Assets"
    p.mkdir(parents=True, exist_ok=True)
    return p


# --- Tarif kayıt/okuma ---------------------------------------------------------------------------

def save_blueprint(bp: dict, request: str = "") -> str:
    """Tarifi doğrular, kütüphaneye yazar ve kimliğini döner ('bp:<slug>'). Aynı ad varsa üzerine yazar."""
    from .. import config
    clean, _w = blueprint.validate(bp)
    slug = config.slug(clean["name"])
    data = {**clean, "request": request[:300] or clean.get("description", ""), "saved": time.strftime("%Y-%m-%d %H:%M")}
    (bp_dir() / ("%s.json" % slug)).write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    return "bp:" + slug


def load_blueprint(kind_id: str) -> dict | None:
    slug = kind_id[3:] if kind_id.startswith("bp:") else kind_id
    f = bp_dir() / ("%s.json" % slug)
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def delete_blueprint(kind_id: str) -> bool:
    slug = kind_id[3:] if kind_id.startswith("bp:") else kind_id
    f = bp_dir() / ("%s.json" % slug)
    if f.exists():
        f.unlink()
        return True
    return False


def blueprints() -> list[dict]:
    out = []
    for f in sorted(bp_dir().glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({"id": "bp:" + f.stem, "name": d.get("name", f.stem), "category": d.get("category", "other"),
                    "tags": d.get("tags") or [], "request": d.get("request", ""), "source": "blueprint"})
    return out


# --- Birleşik katalog ----------------------------------------------------------------------------

def kinds(lang: str = "tr") -> list[dict]:
    """Tüm türler: [{'id', 'name', 'category', 'source'}...]. Önce kaydedilmiş tarifler (en yeni üstte)."""
    li = 0 if lang == "tr" else 1
    out = blueprints()
    for k in assets.KINDS:
        nm = assets.KIND_NAMES.get(k, (k, k))
        out.append({"id": "builtin:" + k, "name": nm[li], "category": BUILTIN_CATEGORY.get(k, "other"),
                    "tags": [_low(nm[0]), _low(nm[1]), k], "source": "builtin"})
    return out


FILLER = {"bir", "ve", "ile", "için", "gibi", "olan", "lütfen", "tane", "bana", "yap", "üret", "çiz", "istiyorum", "renkli", "renk",
          "a", "an", "the", "and", "with", "of", "for", "please", "make", "draw", "some", "colored", "coloured", "color", "colour"}


SETTING_WORDS = {"kış", "kışlık", "winter", "snowy", "frozen", "çöl", "desert", "sonbahar", "güz", "autumn", "fall", "bahar", "spring",
                 "gece", "night", "orman", "forest", "zindan", "dungeon", "mağara", "cave", "korku", "spooky", "tropik", "tropical",
                 "karlı", "buzlu", "icy", "kumlu", "sandy"}


def _low(s: str) -> str:
    return str(s).replace("I", "ı").replace("İ", "i").lower().replace("̇", "")


def find(text: str) -> dict | None:
    """İstek kütüphanedeki bir türün ta kendisiyse o türü döner: 'kırmızı çatılı ev' -> builtin:house.
    İstekte o türün karşılamadığı bir kelime varsa ('ağaç ev', 'eski ev', 'uzay gemisi kapısı') eşleşmez:
    o istek yeni bir şeydir ve sıfırdan tasarlanır. Yalnız renk, ton, tema ve türün kendi seçenek kelimeleri serbesttir."""
    from .designer import DARK, LIGHT, _color_of, _lower, _words
    words = _words(text)
    if not words:
        return None

    def covers(tag: str, i: int) -> int:
        """tag, words[i:] başında eşleşiyorsa kapladığı kelime sayısı (yoksa 0)."""
        parts = tag.split()
        if i + len(parts) > len(words):
            return 0
        if words[i:i + len(parts) - 1] != parts[:-1]:
            return 0
        last, tok = parts[-1], words[i + len(parts) - 1]
        # ünsüz yumuşaması: ağaç -> ağacı, kanat -> kanadı, kitap -> kitabı, ırmak -> ırmağı
        alts = [last] + ([last[:-1] + {"ç": "c", "t": "d", "p": "b", "k": "ğ"}[last[-1]]] if last[-1] in "çtpk" else [])
        for L in alts:
            if tok == last or (len(L) >= 4 and tok.startswith(L)) or                     (len(L) >= 2 and tok.startswith(L) and tok[len(L):] in ("lar", "ler", "ı", "i", "u", "ü", "sı", "si", "yı", "yi")):
                return len(parts)
        return 0

    def free(tok: str, kind: str | None) -> bool:
        if tok in FILLER or tok in LIGHT or tok in DARK or _color_of(tok):
            return True
        # tema kelimesi yalnız ortam sıfatı olarak serbest ("karlı", "buzlu", "kış"); nesne olarak ("ağaç", "kristal") değil
        if tok in SETTING_WORDS:
            return True
        if kind:   # türün kendi seçenekleri: "çatılı", "taş", "bacalı", "çam"...
            stems = [st for v in assets.SUBPARTS.get(kind, {}).values() for st in v]
            stems += [st for st_list, kinds_, _k, _v in assets.WORD_OPTIONS if kind in kinds_ for st in st_list]
            if any(tok.startswith(st) for st in stems if len(st) >= 3):
                return True
        return False

    best, best_score = None, 0
    for k in kinds():
        kind = k["id"].split(":", 1)[1] if k["source"] == "builtin" else None
        tags = {_low(tg).replace("_", " ").replace("-", " ").strip() for tg in k["tags"] + [k["name"].lower()]}
        tags = {tg for tg in tags if len(tg) >= 2}
        covered = [False] * len(words)
        matched = 0
        for i in range(len(words)):
            for tg in tags:
                n = covers(tg, i)
                if n:
                    for j in range(i, i + n):
                        covered[j] = True
                    matched = max(matched, len(tg))
        if not matched:
            continue
        if any(not c and not free(w, kind) for w, c in zip(words, covered)):
            continue       # tanımadığı bir kelime var: bu istek başka bir şey
        score = matched + (5 if k["source"] == "blueprint" else 0)
        if score > best_score:
            best, best_score = k, score
    return best


def make(kind_id: str, seed: int = 0, theme=None, desc: str = "", **opts) -> tuple[list[Image.Image], dict]:
    """Türü çizer. Döner: (kareler, bilgi{'tile', 'frame_ms', 'options', 'warnings', 'name'})."""
    if kind_id.startswith("bp:"):
        bp = load_blueprint(kind_id)
        if bp is None:
            raise ValueError("blueprint not found: %s" % kind_id)
        frames, warn = blueprint.render(bp, seed, theme)
        return frames, {"tile": bool(bp.get("tile")), "frame_ms": bp.get("frame_ms", 120), "options": {}, "warnings": warn,
                        "name": bp.get("name", kind_id)}
    kind = kind_id.split(":", 1)[1] if kind_id.startswith("builtin:") else kind_id
    if kind not in assets.KINDS:
        raise ValueError("unknown kind %r" % kind_id)
    o = dict(assets.options_from_text(kind, desc)) if desc else {}
    if theme:
        th = themes.get(theme)
        for opt, role in THEME_OPTS.get(kind, {}).items():
            o.setdefault(opt, th[role])
    o.update(opts)
    img = assets.make(kind, seed, **o)
    return [img], {"tile": kind in assets.TILES, "frame_ms": 120, "options": o, "warnings": [],
                   "name": assets.KIND_NAMES.get(kind, (kind, kind))[1]}


# --- Kayıt ---------------------------------------------------------------------------------------

def save_output(frames: list[Image.Image], name: str, folder: Path | None = None, tile: bool = False, frame_ms: int = 120,
                scale: int = 6) -> dict:
    """Kareleri kaydeder: tek kare -> name.png (+ karo ise 3x3 önizleme); çok kare -> şerit + GIF + tek tek kareler."""
    from .. import config
    from .canvas import on_bg
    folder = Path(folder) if folder else output_dir() / "_tekil"
    folder.mkdir(parents=True, exist_ok=True)
    slug = config.slug(name)
    files = {}
    if len(frames) == 1:
        p = folder / ("%s.png" % slug)
        frames[0].save(p)
        files["png"] = str(p)
        if tile:
            assets.tile_preview(frames[0], 3).save(folder / ("%s_3x3.png" % slug))
    else:
        w, h = frames[0].size
        strip = Image.new("RGBA", (w * len(frames), h), (0, 0, 0, 0))
        for k, im in enumerate(frames):
            strip.alpha_composite(im, (k * w, 0))
        p = folder / ("%s_strip.png" % slug)
        strip.save(p)
        files["png"] = str(p)
        big = [on_bg(im).resize((w * scale, h * scale), Image.NEAREST) for im in frames]
        g = folder / ("%s.gif" % slug)
        big[0].save(g, save_all=True, append_images=big[1:], duration=frame_ms, loop=0)
        files["gif"] = str(g)
    return files
