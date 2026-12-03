"""Temalar: bir dünyanın renk dili. Aynı tarif (blueprint) ya da hazır tür, temayı değiştirince o dünyaya uyar.

Tema, adlandırılmış renk rollerinden oluşur. Tariflerde renk yerine "$rol" yazılır ("$foliage", "$stone"…);
çizim anında seçilen temanın rengiyle değiştirilir. Böylece bir "ağaç" tarifi orman, kış, çöl, lav… her temada çalışır.

    themes.get("snow")["foliage"]          -> "#dfe9f2"
    themes.resolve("$wood", "desert")      -> "#a07a4c"
    themes.from_text("karlı bir kış köyü") -> "snow"
"""
from __future__ import annotations

import json
import re
from pathlib import Path

# Her temanın dolduracağı roller. Yeni rol eklenirse tüm temalara yazılmalı (test bunu denetler).
ROLES = {
    "ground": "ana zemin (toprak/kum/kar)", "ground2": "ikinci zemin tonu, yollar",
    "grass": "çimen / bitki örtüsü", "foliage": "yaprak", "foliage2": "ikinci yaprak tonu",
    "wood": "ahşap, gövde", "stone": "taş, kaya", "metal": "metal", "water": "su / sıvı",
    "roof": "çatı", "wall": "bina duvarı", "accent": "vurgu rengi (çiçek, bayrak)", "accent2": "ikinci vurgu",
    "glow": "ışık, büyü, alev", "sky_top": "gökyüzü üstü", "sky_bottom": "gökyüzü ufku",
    "far": "uzak dağlar", "mid": "orta tepeler", "near": "yakın silüetler", "cloud": "bulut / sis",
}

# (TR ad, EN ad, anahtar kelimeler, arka plan özelliği, roller)
_T = {
    "meadow": ("Çayır", "Meadow", ("çayır", "meadow", "field", "tarla", "bahar", "spring", "yayla"), "round",
               "#8a6a45 #a5835a #5fa84a #4f9d4f #6fbf56 #8b5a2b #8d8d96 #c9d1d9 #4a90d9 #b5402c #e8dcc0 #ffd166 #e63946 #ffe066 "
               "#5fb3e8 #bfe6ff #8fb6d9 #6fa860 #3e7d3e #ffffff"),
    "forest": ("Orman", "Forest", ("orman", "forest", "woods", "ağaç", "elf"), "pine",
               "#5c4630 #6f5539 #3e7d3e #2d6a4f #40916c #6b4423 #7a7266 #8a93a6 #3a7ca5 #6b4f2a #c9b28a #e9c46a #d1495b #f4d35e "
               "#4f8fbf #a8d5ba #5f8f7a #3c6e57 #1f3d2e #e0f0e8"),
    "autumn": ("Sonbahar", "Autumn", ("sonbahar", "güz", "autumn", "fall", "hasat", "harvest"), "round",
               "#6f4e37 #8a6448 #a7a14a #d1702c #e9a23b #6b3e26 #8d8079 #b87333 #4a7fa7 #7d2e2e #e8d2b0 #c0392b #f2c230 #ffb347 "
               "#e6a06b #f9d9a8 #b07a6a #9a5b3a #5b2e1e #fff1e0"),
    "snow": ("Kış", "Snow", ("kış", "kar", "buz", "snow", "winter", "ice", "frozen", "kutup", "arctic", "noel", "christmas"), "pine",
             "#e8eef4 #c9d6e3 #b8cfd8 #dfe9f2 #2f5d50 #5a4636 #8a9aaa #c9d1d9 #7fc8f8 #3d5a80 #d9c7a3 #c0392b #4cc9f0 #fff2b2 "
             "#5c7fa8 #cfe3f5 #9fb3c8 #7a91a8 #4b5d70 #ffffff"),
    "desert": ("Çöl", "Desert", ("çöl", "kum", "desert", "sand", "vaha", "oasis", "mısır", "egypt", "sahra"), "cactus",
               "#e0b872 #c99a5b #a3a84f #6f9e4f #8fae5a #a07a4c #c2a27a #d4af37 #3aa0b8 #b5652c #efdcb4 #e76f51 #2a9d8f #ffd166 "
               "#e98a4a #ffd9a0 #d9a173 #c48a5a #8f5d3a #fff6e0"),
    "beach": ("Sahil", "Beach", ("sahil", "plaj", "deniz", "ada", "beach", "island", "tropic", "tropik", "korsan", "pirate"), "palm",
              "#f2d8a0 #e6c487 #6fc276 #3fa34d #7bd389 #9c7046 #b8a99a #c9d1d9 #29b6d8 #e07a5f #fff3d6 #ff6b6b #ffd166 #fffbcc "
              "#3fb8f0 #bff0ff #8fd3e8 #4fb38a #2e7d5b #ffffff"),
    "swamp": ("Bataklık", "Swamp", ("bataklık", "swamp", "marsh", "bayou", "zehir", "poison"), "dead",
              "#4a4a32 #5c5a3c #5b7a3a #4f6b2f #6e8b3d #4a3b2a #6b705c #7f8c6a #4d6b4a #5a4a3a #9a9a78 #b5c94c #8e6bbf #c6ff6b "
              "#5b6b5a #9aaa8a #6a7a62 #4c5a45 #2e3a2a #c8d0b8"),
    "graveyard": ("Mezarlık", "Graveyard", ("mezar", "hayalet", "korku", "cadılar", "graveyard", "spooky", "halloween", "ghost",
                                           "haunted", "lanetli", "cursed", "zombi", "zombie"), "tomb",
                  "#4a4458 #5a5368 #4b5d4a #3b4a3a #556b52 #4a3c3a #7a7a8a #8a8f9e #3c5a7a #3a2f4a #8f8a9a #ff7b00 #8e44ad #c6ff9e "
                  "#1e1a33 #4a3f6b #3d3a5a #2c2a42 #17162a #b8b8d0"),
    "dungeon": ("Zindan", "Dungeon", ("zindan", "dungeon", "kale içi", "mahzen", "cellar", "hapishane", "prison", "labirent"), "pillar",
                "#3e3a42 #4d4851 #4f5b47 #3f4a39 #56634d #5a4532 #6d6a72 #8a93a6 #3a5a7a #4a3a3a #77707a #c0392b #d4af37 #ffb347 "
                "#141218 #2a2530 #26222b #1c1a20 #110f14 #5a5560"),
    "cave": ("Mağara", "Cave", ("mağara", "cave", "kristal", "crystal", "maden", "mine", "yeraltı", "underground"), "crystal",
             "#4a4038 #5a4e44 #4f6b5a #3d5a4f #5a7d6a #5a4632 #6a6060 #9aa0a6 #3f7fa8 #4a3a3a #7a7068 #9d4edd #4cc9f0 #b8f2ff "
             "#16141c #2b2638 #2e2a35 #221f28 #141218 #6a6478"),
    "volcano": ("Volkan", "Volcano", ("volkan", "lav", "ateş", "cehennem", "volcano", "lava", "fire", "hell", "magma", "ejder", "dragon"), "spike",
                "#3a2a2a #4a3230 #5a4a3a #6b3a2a #7a4a2a #3a2a24 #4a4044 #6b6b72 #ff6a00 #2a2224 #5a4a48 #ff3d00 #ffb703 #ffd166 "
                "#3a0f0f #c2410c #5a2020 #3a1414 #1a0a0a #8a5a50"),
    "candy": ("Şeker", "Candy", ("şeker", "tatlı", "candy", "sweet", "pasta", "cake", "dondurma", "pembe", "pink"), "lollipop",
              "#f7c6d9 #f2a7c3 #a8e6cf #ff8fab #ffc8dd #c97b63 #d8c3e8 #f1f1f1 #8ad7ff #ff5d8f #fff0f5 #ffd166 #9b5de5 #fff3b0 "
              "#ffb3d9 #ffe5f1 #e7b8f0 #d99ad9 #b56fb5 #ffffff"),
    "scifi": ("Bilimkurgu", "Sci-fi", ("uzay", "robot", "gelecek", "bilimkurgu", "space", "scifi", "sci-fi", "cyber", "siber",
                                      "neon", "futur", "laboratuvar", "lab"), "building",
              "#3a3f4b #4a5060 #3fa38a #2bb3a0 #46d9c1 #5a6070 #6a7080 #b8c4d0 #2ec4ff #2a3040 #8a94a6 #ff2e88 #39ff14 #7df9ff "
              "#0b0f2a #3a2a6b #2a3060 #1c2040 #10142a #9aa8ff"),
    "underwater": ("Sualtı", "Underwater", ("sualtı", "okyanus", "mercan", "underwater", "ocean", "sea", "coral", "deniz dibi"), "coral",
                   "#d8c49a #b8a47a #3fa38a #2a9d8f #52b69a #8a6a4a #7a8a8a #9aa8b0 #4cc9f0 #5a4a6a #c0d8d8 #ff6b6b #ffd166 #bff0ff "
                   "#0f4c75 #3282b8 #2a6f97 #1b5a7a #0b3a55 #bbe1fa"),
    # DB16: yalnız DawnBringer 16 renkleri; style "db16" tarifleri bunu kullanır
    "db16": ("DB16 Piksel", "DB16 Pixel", ("db16", "dawnbringer", "16 renk", "16 colour", "retro"), "tomb",
                "#854c30 #4e4a4e #346524 #346524 #6daa2c #854c30 #757161 #8595a1 #597dce #442434 #4e4a4e #d04648 #dad45e #d27d2c "
                "#140c1c #30346d #30346d #442434 #140c1c #8595a1"),
    "city": ("Şehir", "City", ("şehir", "kasaba", "sokak", "city", "town", "street", "urban", "kent"), "building",
             "#7a7a80 #9a9aa0 #5fa84a #4f9d4f #6fbf56 #7a5a3a #8d8d96 #b8c0c8 #4a90d9 #8a3a3a #d9c7a3 #ffd166 #e63946 #fff2a8 "
             "#6fa8dc #d6ecff #8a9ab0 #6a7a90 #3a4a60 #ffffff"),
}

_ROLE_ORDER = list(ROLES)
THEMES: dict[str, dict] = {}
for _k, (_tr, _en, _words, _feat, _cols) in _T.items():
    _c = _cols.split()
    assert len(_c) == len(_ROLE_ORDER), _k
    THEMES[_k] = {"name": (_tr, _en), "words": _words, "feature": _feat, **dict(zip(_ROLE_ORDER, _c))}

DEFAULT = "meadow"
# Arka planda yakın plandaki silüet türleri (backgrounds.py çizer)
FEATURES = ["round", "pine", "cactus", "palm", "dead", "tomb", "pillar", "crystal", "spike", "lollipop", "building", "coral", "none"]
HEX = re.compile(r"^#[0-9a-f]{6}$")


def _custom_dir() -> Path:
    from .. import config
    p = config.documents_dir() / "Movix" / "Library" / "themes"
    p.mkdir(parents=True, exist_ok=True)
    return p


def custom_themes() -> dict[str, dict]:
    out = {}
    try:
        for f in sorted(_custom_dir().glob("*.json")):
            try:
                out[f.stem] = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
    except OSError:
        pass
    return out


def all_themes() -> dict[str, dict]:
    return {**THEMES, **custom_themes()}


def get(name: str | dict | None) -> dict:
    """Tema sözlüğü. Bilinmeyen ad varsayılan temaya düşer; sözlük verilirse eksik roller varsayılandan tamamlanır."""
    if isinstance(name, dict):
        base = THEMES[DEFAULT]
        return {**base, **{k: v for k, v in name.items() if k in ROLES or k in ("name", "feature", "words")}}
    return all_themes().get(str(name or DEFAULT), THEMES[DEFAULT])


def validate(raw: dict, base: str = DEFAULT) -> tuple[dict, list[str]]:
    """Claude'un ya da kullanıcının yazdığı özel temayı doğrular. Eksik roller 'base' temadan gelir."""
    from .designer import _color_of
    warn = []
    out = dict(get(base))
    for role in ROLES:
        v = raw.get(role)
        if v is None:
            continue
        c = str(v).strip().lower()
        c = c if HEX.match(c) else _color_of(c)
        if c:
            out[role] = c
        else:
            warn.append("theme role %s: invalid colour %r" % (role, v))
    if raw.get("feature") in FEATURES:
        out["feature"] = raw["feature"]
    nm = str(raw.get("name") or "custom")[:40]
    out["name"] = (nm, nm)
    out["words"] = tuple(str(w).lower() for w in (raw.get("words") or [])[:12])
    return out, warn


def save_custom(key: str, theme: dict) -> str:
    from .. import config
    slug = config.slug(key)
    data = dict(theme)
    data["name"] = list(data.get("name") or (key, key))
    data["words"] = list(data.get("words") or [])
    (_custom_dir() / ("%s.json" % slug)).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return slug


def resolve(color, theme) -> str | None:
    """'$rol' -> temanın rengi; '#hex' olduğu gibi; renk adı ('kırmızı', 'red') -> hex. Okunamazsa None."""
    if not isinstance(color, str):
        return None
    c = color.strip().lower()
    th = theme if isinstance(theme, dict) else get(theme)
    if c.startswith("$"):
        return th.get(c[1:]) if c[1:] in ROLES else None
    if HEX.match(c):
        return c
    if re.fullmatch(r"#[0-9a-f]{3}", c):
        return "#" + "".join(ch * 2 for ch in c[1:])
    from .designer import _color_of
    return _color_of(c)


def from_text(text: str) -> str | None:
    """Metinde geçen tema kelimesine göre tema adı (yoksa None)."""
    from .designer import _lower, _words
    low = " " + _lower(str(text or "")) + " "
    toks = _words(str(text or ""))

    def hit(w: str) -> bool:
        if " " in w:
            return (" " + w) in low
        # kısa kökler ("kar", "buz") yalnız tam ya da bilinen eklerle; "karanlık" kar sayılmasın
        return any(tk == w or (tk.startswith(w) and (len(w) >= 4 or tk[len(w):] in ("lı", "li", "lu", "lü", "da", "de", "ı", "i", "lar", "ler")))
                   for tk in toks)
    best, score = None, 0
    for key, th in all_themes().items():
        n = sum(1 for w in th.get("words", ()) if w and hit(w))
        if n > score:
            best, score = key, n
    return best


def label(key: str, lang: str = "tr") -> str:
    nm = get(key).get("name") or (key, key)
    return nm[0 if lang == "tr" else 1]


def describe_for_prompt() -> str:
    """Claude yönergesi için: roller ve hazır temalar."""
    lines = ["THEME ROLES (write \"$role\" instead of a colour so the asset follows the chosen theme):"]
    lines += ["  $%s: %s" % (k, v) for k, v in ROLES.items()]
    lines.append("BUILT-IN THEMES: " + ", ".join("%s (%s)" % (k, v["name"][1]) for k, v in THEMES.items()))
    return "\n".join(lines)
