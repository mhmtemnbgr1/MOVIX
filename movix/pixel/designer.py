"""Yerel tarif yazıcı: Türkçe/İngilizce bir tariften karakter tarifi (spec) çıkarır. Claude gerekmez.

Claude'a erişim yokken (giriş yapılmamış, internet yok) uygulamanın düğmeleri bununla çalışır. Kelime tabanlıdır:
karakter türünü (büyücü, şövalye, korsan…), renkleri ve hangi rengin hangi parçaya ait olduğunu ("kırmızı pelerinli",
"mor taşlı asa"), vücut tipini ve "kaldır / olmasın" gibi değişiklik isteklerini anlar.
"""
from __future__ import annotations

import colorsys
import random
import re

from .spec import validate

# --- Sözlük ------------------------------------------------------------------------------------------

COLORS = {  # ad (TR/EN kök) -> hex
    "kırmızı": "#c0392b", "red": "#c0392b", "bordo": "#7b1e2b", "maroon": "#7b1e2b", "turuncu": "#e67e22", "orange": "#e67e22",
    "sarı": "#f1c40f", "yellow": "#f1c40f", "altın": "#d4af37", "gold": "#d4af37", "yeşil": "#3e8e41", "green": "#3e8e41",
    "turkuaz": "#1abc9c", "turquoise": "#1abc9c", "teal": "#1abc9c", "mavi": "#2f6fcf", "blue": "#2f6fcf",
    "lacivert": "#1f2f5f", "navy": "#1f2f5f", "mor": "#7d3c98", "purple": "#7d3c98", "violet": "#7d3c98", "eflatun": "#a569bd",
    "pembe": "#e86fa3", "pink": "#e86fa3", "kahverengi": "#7a4b2a", "kahve": "#7a4b2a", "brown": "#7a4b2a",
    "siyah": "#23232b", "kara": "#23232b", "black": "#23232b", "beyaz": "#eeeeee", "ak": "#eeeeee", "white": "#eeeeee",
    "gri": "#8d8d96", "gray": "#8d8d96", "grey": "#8d8d96", "gümüş": "#c9d1d9", "silver": "#c9d1d9", "bej": "#d9c7a3",
    "beige": "#d9c7a3", "krem": "#efe6cf", "cream": "#efe6cf", "bakır": "#b87333", "copper": "#b87333", "bronz": "#b08d57",
    "bronze": "#b08d57", "zümrüt": "#2e8b57", "emerald": "#2e8b57", "kızıl": "#c2461f", "crimson": "#b0203a",
}
# hex -> görünen ad (öneri metinleri için; design() bu adları geri okuyabilmeli)
_NAMED = [("#c0392b", "kırmızı", "red"), ("#7b1e2b", "bordo", "maroon"), ("#e67e22", "turuncu", "orange"),
          ("#f1c40f", "sarı", "yellow"), ("#d4af37", "altın", "gold"), ("#3e8e41", "yeşil", "green"), ("#1abc9c", "turkuaz", "teal"),
          ("#2f6fcf", "mavi", "blue"), ("#1f2f5f", "lacivert", "navy"), ("#7d3c98", "mor", "purple"), ("#e86fa3", "pembe", "pink"),
          ("#7a4b2a", "kahverengi", "brown"), ("#23232b", "siyah", "black"), ("#eeeeee", "beyaz", "white"), ("#8d8d96", "gri", "grey"),
          ("#c9d1d9", "gümüş", "silver"), ("#d9c7a3", "bej", "beige"), ("#efe6cf", "krem", "cream"), ("#b87333", "bakır", "copper"),
          ("#2e8b57", "zümrüt", "emerald"), ("#c2461f", "kızıl", "crimson")]
COLOR_NAMES = {"tr": {h: tr for h, tr, _en in _NAMED}, "en": {h: en for h, _tr, en in _NAMED}}

LIGHT = ("açık", "light", "pale")
DARK = ("koyu", "dark", "deep")

# parça -> kökler. Sıra önemli: önce özel olanlar.
ITEMS = [
    ("gem", ("taş", "kristal", "mücevher", "gem", "crystal", "jewel", "orb", "küre")),
    ("eyepatch", ("gözband", "eyepatch")),
    ("glasses", ("gözlük", "glasses", "spectacle", "monokl", "monocle")),
    ("cape", ("pelerin", "cape", "cloak", "harmani")),
    ("robe", ("cüppe", "cübbe", "robe", "elbise", "dress", "entari", "gown")),
    ("armor", ("zırh", "armor", "armour", "plate")),
    ("coat", ("palto", "ceket", "coat", "manto", "pardesü", "trençkot", "redingot", "frak", "jacket")),
    ("vest", ("yelek", "vest", "deri")),
    ("tunic", ("tunik", "tunic")),
    ("shirt", ("gömlek", "tişört", "shirt", "kazak", "sweater")),
    ("shorts", ("şort", "shorts")),
    ("helmet", ("miğfer", "kask", "helmet", "helm")),
    ("hood", ("kapüşon", "kukulet", "hood")),
    ("crown", ("taç", "crown", "tiara")),
    ("tophat", ("silindir", "tophat")),
    ("straw", ("hasır", "straw", "sombrero", "kovboy", "cowboy")),
    ("bandana", ("bandana", "headband", "puşi")),
    ("scarf", ("atkı", "eşarp", "scarf", "fular")),
    ("mask", ("maske", "mask", "peçe")),
    ("viking", ("viking",)),
    ("horns", ("boynuz", "horn")),
    ("backpack", ("çanta", "backpack", "bag", "heybe")),
    ("gloves", ("eldiven", "glove", "gauntlet")),
    ("shield", ("kalkan", "shield")),
    ("book", ("kitap", "book", "grimoire", "tome")),
    ("lantern", ("fener", "lantern")),
    ("wizard_hat", ("sivri", "pointy", "pointed")),
    ("hat", ("şapka", "hat")),
    ("cap", ("kep", "cap", "bere", "beret")),
    ("hair", ("saç", "hair")),
    ("beard", ("sakal", "beard", "bıyık", "moustache", "mustache")),
    ("legs", ("pantolon", "trouser", "pants", "şalvar", "tayt", "leggings")),
    ("shoes", ("çizme", "ayakkab", "bot", "boots", "shoe", "sandalet")),
    ("belt", ("kemer", "belt", "kuşak", "sash")),
    ("eyes", ("göz", "eye")),
    ("skin", ("ten", "skin")),
    ("sword", ("kılıç", "sword", "blade", "hançer", "dagger", "pala", "katana")),
    ("axe", ("balta", "axe")),
    ("staff", ("asa", "staff", "değnek", "wand", "baston")),
    ("spear", ("mızrak", "spear", "lance", "zıpkın", "trident")),
    ("bow", ("yay", "bow", "okçu")),
]
WEAPON_ITEMS = ("sword", "axe", "staff", "spear", "bow")
HAT_ITEMS = {"helmet": "helmet", "hood": "hood", "crown": "crown", "bandana": "bandana", "viking": "viking", "cap": "cap",
             "wizard_hat": "wizard", "tophat": "tophat", "straw": "straw"}
TOP_ITEMS = {"robe": "robe", "armor": "armor", "vest": "vest", "shirt": "shirt", "tunic": "tunic", "coat": "coat"}
OFFHAND_ITEMS = ("shield", "book", "lantern")
EXTRA_COLOR_ITEMS = {"glasses": "#2b2b2b", "mask": "#23232b", "scarf": "#c0392b", "backpack": "#7a4b2a", "gloves": "#5b3a24"}
PHRASES = [("göz bandı", "gözbandı"), ("göz bantı", "gözbandı"), ("eye patch", "eyepatch"), ("top hat", "tophat"),
           ("silindir şapka", "silindir"), ("kısa pantolon", "şort"), ("sırt çanta", "çanta"), ("hasır şapka", "hasır"),
           ("sivri kulak", "elfkulak"), ("uzun kulak", "elfkulak"), ("pointy ear", "elfear"), ("pointed ear", "elfear")]
ELF_EARS = ("elfkulak", "elfear", "elf")

INSTEAD = ("yerine", "instead")
NOT_COLORS = ("sarışın", "kızıl saç", "blonde", "blond", "redhead", "kumral", "esmer", "bronz ten")
REMOVE = ("kaldır", "çıkar", "olmasın", "sil", "yok", "silahsız", "remove", "without", "delete", "drop", "no")

ARCHETYPES = {
    "elf": (("elf",), {"top": "tunic", "weapon": "bow", "ears": "elf", "build": "thin", "palette": ["yeşil", "zümrüt", "kahverengi"]}),
    "demon": (("şeytan", "iblis", "demon", "devil", "tiefling", "imp"),
              {"top": "vest", "weapon": "spear", "horns": "#efe6cf", "skin": "#c0392b", "palette": ["siyah", "bordo", "mor"]}),
    "ninja": (("ninja", "shinobi"), {"top": "shirt", "hat": "hood", "mask": "#23232b", "weapon": "sword", "build": "thin",
                                     "palette": ["siyah", "lacivert"]}),
    "noble": (("beyefendi", "asilzade", "lord", "gentleman", "noble", "dük", "kont", "duke", "aristokrat", "aristocrat"),
              {"top": "coat", "hat": "tophat", "gloves": "#efe6cf", "boots": True, "palette": ["lacivert", "siyah", "bordo", "mor"]}),
    "explorer": (("maceracı", "kaşif", "explorer", "adventurer", "gezgin", "seyyah"),
                 {"top": "vest", "hat": "straw", "backpack": "#7a4b2a", "weapon": "sword", "boots": True,
                  "palette": ["kahverengi", "bej", "yeşil"]}),
    "wizard": (("büyücü", "sihirbaz", "wizard", "mage", "cadı", "witch", "warlock", "sorcer", "magician"),
               {"top": "robe", "hat": "wizard", "weapon": "staff", "palette": ["mor", "mavi", "kırmızı", "yeşil", "lacivert"]}),
    "knight": (("şövalye", "knight", "paladin"),
               {"top": "armor", "hat": "helmet", "weapon": "sword", "cape": True, "offhand": "shield", "boots": True,
                "palette": ["gri", "gümüş", "mavi"]}),
    "warrior": (("savaşçı", "barbar", "warrior", "barbarian", "berserk", "gladyatör", "gladiator"),
                {"top": "vest", "hat": "viking", "weapon": "axe", "build": "fat", "beard": True, "palette": ["kahverengi", "bordo", "gri"]}),
    "archer": (("okçu", "avcı", "archer", "ranger", "hunter", "korucu"),
               {"top": "vest", "hat": "hood", "weapon": "bow", "cape": True, "build": "thin", "palette": ["yeşil", "kahverengi", "zümrüt"]}),
    "rogue": (("hırsız", "haydut", "rogue", "thief", "suikast", "assassin", "bandit"),
              {"top": "shirt", "hat": "hood", "weapon": "sword", "build": "thin", "scarf": "#23232b", "gloves": "#3a2a20",
               "palette": ["siyah", "lacivert", "mor", "gri"]}),
    "pirate": (("korsan", "pirate"),
               {"top": "coat", "hat": "bandana", "weapon": "sword", "beard": True, "eyepatch": True, "boots": True,
                "palette": ["kırmızı", "bordo", "lacivert"]}),
    "royal": (("prens", "kral", "king", "queen", "prince", "sultan", "padişah", "imparator", "emperor"),
              {"top": "robe", "hat": "crown", "cape": True, "palette": ["mor", "kırmızı", "mavi", "pembe"]}),
    "farmer": (("köylü", "çiftçi", "farmer", "peasant", "villager", "çoban", "shepherd"),
               {"top": "shirt", "hat": "straw", "weapon": "spear", "pants": "short", "palette": ["yeşil", "kahverengi", "bej", "mavi"]}),
    "guard": (("asker", "muhafız", "nöbetçi", "guard", "soldier", "bekçi", "lejyoner"),
              {"top": "armor", "hat": "helmet", "weapon": "spear", "offhand": "shield", "palette": ["gri", "kırmızı", "mavi"]}),
    "healer": (("rahip", "şifacı", "priest", "healer", "keşiş", "monk", "rahibe", "nun", "cleric", "derviş"),
               {"top": "robe", "hat": "hood", "weapon": "staff", "offhand": "book", "palette": ["beyaz", "krem", "altın", "mavi"]}),
    "merchant": (("tüccar", "satıcı", "manav", "merchant", "shopkeeper", "aşçı", "cook", "chef", "fırıncı", "baker", "esnaf"),
                 {"top": "shirt", "hat": "cap", "build": "fat", "height": "short", "palette": ["beyaz", "krem", "kırmızı", "turuncu"]}),
    "dwarf": (("cüce", "dwarf"),
              {"top": "armor", "hat": "viking", "weapon": "axe", "build": "fat", "height": "short", "beard": True,
               "palette": ["gri", "kahverengi", "bakır"]}),
}
ARCH_NAMES = {"elf": ("elf", "elf"), "demon": ("iblis", "demon"), "ninja": ("ninja", "ninja"), "noble": ("beyefendi", "noble"),
              "explorer": ("maceracı", "explorer"), "wizard": ("büyücü", "wizard"), "knight": ("şövalye", "knight"), "warrior": ("savaşçı", "warrior"),
              "archer": ("okçu", "archer"), "rogue": ("hırsız", "rogue"), "pirate": ("korsan", "pirate"), "royal": ("prens", "prince"),
              "farmer": ("köylü", "farmer"), "guard": ("muhafız", "guard"), "healer": ("rahip", "healer"), "merchant": ("tüccar", "merchant"),
              "dwarf": ("cüce", "dwarf")}
FEMALE = ("kız", "kadın", "prenses", "kraliçe", "cadı", "rahibe", "hanım", "girl", "woman", "female", "lady", "princess",
          "queen", "witch", "nun", "sultana")
OLD = ("yaşlı", "ihtiyar", "dede", "nine", "old", "elder", "ancient", "aged")
YOUNG = ("genç", "çocuk", "young", "kid", "child", "boy", "girl", "küçük")
FAT = ("şişman", "tombul", "iri", "kilolu", "fat", "chubby", "plump", "stout", "göbekli")
THIN = ("zayıf", "ince", "sıska", "thin", "slim", "skinny", "slender")
TALL = ("uzun boylu", "uzun-boylu", "dev", "tall", "giant", "iri yarı")
SHORT = ("kısa boylu", "kısa-boylu", "ufak", "short", "tiny", "small", "minik", "küçük", "çocuk", "kid", "child")
HAIR_STYLES = [("mohawk", ("mohawk", "mohikan", "mohican", "ibik")), ("afro", ("afro", "kıvırcık", "curly", "kabarık")),
               ("braids", ("örgü", "braid")),
               ("ponytail", ("at kuyruğu", "atkuyruğu", "ponytail")), ("bun", ("topuz", "bun")),
               ("spiky", ("dikenli", "diken diken", "spiky", "punk")), ("bald", ("kel", "saçsız", "bald")),
               ("long", ("uzun saç", "long hair", "uzun beyaz saç", "uzun sarı saç", "uzun siyah saç")), ("short", ("kısa saç", "short hair"))]
HAIR_COLOR_WORDS = {"sarışın": "#e0b24a", "blonde": "#e0b24a", "blond": "#e0b24a", "kumral": "#8a5a32", "esmer": None,
                    "redhead": "#c2461f", "brunette": "#5a3825"}
SKIN_WORDS = {"esmer": "#c68642", "bronz": "#b5835a", "koyu tenli": "#8d5524", "siyahi": "#8d5524", "dark-skinned": "#8d5524",
              "açık tenli": "#f6d5c0", "solgun": "#f3e0d0", "pale": "#f3e0d0", "pembe tenli": "#f6c8b8", "yeşil tenli": "#7fb069",
              "mavi tenli": "#6fa8dc", "orc": "#7fb069", "goblin": "#8fbf5a", "elf": "#f6d5c0", "zombi": "#9bb58a", "zombie": "#9bb58a"}


def _is_remove(tok: str) -> bool:
    """'sil', 'kaldır', 'olmasın', 'remove'... ('silindir' ya da 'yoksul' gibi kelimeler sayılmaz)."""
    if tok in ("sil", "yok", "no", "drop", "çıkar"):
        return True
    if tok.startswith("silindir"):
        return False
    return any(tok.startswith(s) for s in ("kaldır", "çıkart", "çıkarın", "çıkarsın", "olmasın", "silin", "silsin", "silahsız",
                                            "remove", "without", "delete", "yoksun"))


def _lower(text: str) -> str:
    low = text.replace("I", "ı").replace("İ", "i").lower()
    for a, b in PHRASES:
        low = low.replace(a, b)
    return low


def _words(text: str) -> list[str]:
    return re.findall(r"[a-zçğıöşüâîû#0-9]+", _lower(text))


def _starts(tok: str, stems) -> bool:
    return any(tok.startswith(s) for s in stems)


def _color_of(tok: str) -> str | None:
    if tok in ("sarışın", "blonde", "blond", "kumral", "esmer", "redhead"):
        return None
    if re.fullmatch(r"#[0-9a-f]{6}", tok):
        return tok
    for name in sorted(COLORS, key=len, reverse=True):
        if tok.startswith(name) and (len(name) >= 4 or tok == name or tok.startswith(name + "l") or tok.startswith(name + "n")):
            return COLORS[name]
    return None


def _item_of(tok: str) -> str | None:
    for item, stems in ITEMS:
        for s in stems:
            # kısa kökler (yay, bot, ten, taş…) yalnız tam ya da ekli kelimede eşleşsin: "yaylı", "taşlı", "tenli"
            if tok == s or (tok.startswith(s) and (len(s) >= 4 or tok[len(s):len(s) + 1] in ("l", "ı", "i", "u", "ü", "s", "a", "e"))):
                if item == "bow" and tok.startswith("yay") and tok not in ("yay", "yaylı", "yayı", "yayla", "yaylar"):
                    continue
                return item
    return None


def _shade(hexcol: str, mode: str | None) -> str:
    if not mode:
        return hexcol
    r, g, b = (int(hexcol[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    v = min(1.0, v * 1.3 + 0.1) if mode == "light" else v * 0.6
    s = s * 0.75 if mode == "light" else s
    r, g, b = colorsys.hsv_to_rgb(h, s, v)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def _has(text: str, words) -> bool:
    low = " " + _lower(text) + " "
    return any((" " + w) in low for w in words)


# --- Çözümleme --------------------------------------------------------------------------------------

def parse(text: str) -> dict:
    """Metindeki karakter türü, renk-parça eşleşmeleri, vücut ve kaldırma isteklerini çıkarır."""
    toks = _words(text)
    found: dict = {"archetype": None, "items": {}, "colors": {}, "remove": set(), "free_colors": []}
    for name, (stems, _d) in ARCHETYPES.items():
        if any(_starts(t, stems) for t in toks):
            found["archetype"] = name
            break
    # Cümle parçalara (virgül, "ve", "and") bölünür; kaldırma ve "yerine" yalnız kendi parçasında geçerlidir.
    clauses = [c for c in re.split(r"[,;.!]|\s+ve\s+|\s+and\s+|\s+ama\s+|\s+but\s+", _lower(text)) if c.strip()]
    for clause in clauses:
        ctoks = _words(clause)
        removing = any(_is_remove(t) for t in ctoks)
        cut = next((i for i, t in enumerate(ctoks) if t in INSTEAD), -1)  # "kılıç yerine balta": kılıç sayılmaz
        pending = None   # (renk, konum)
        shade = None
        last_plain = None  # rengi olmayan son parça: "miğferi kırmızı yap"
        for i, tok in enumerate(ctoks):
            if tok in LIGHT:
                shade = "light"
                continue
            if tok in DARK:
                shade = "dark"
                continue
            item = _item_of(tok)
            col = None if item else _color_of(tok)
            if col:
                if pending:
                    found["free_colors"].append(pending[0])
                pending = (_shade(col, shade), i)
                shade = None
                continue
            if not item:
                continue
            if i < cut:   # yerine geçen parça zaten aynı yuvaya oturur (silah, şapka, kıyafet)
                continue
            found["items"][item] = True
            if removing:
                found["remove"].add(item)
            if pending and i - pending[1] <= 3:
                found["colors"].setdefault(item, pending[0])
                pending = None
            elif item not in found["colors"]:
                last_plain = item
        if pending:
            if last_plain and last_plain not in found["colors"]:
                found["colors"][last_plain] = pending[0]
            else:
                found["free_colors"].append(pending[0])
    return found


def _palette(rng: random.Random, names: list[str]) -> list[str]:
    cols = [COLORS[n] for n in names]
    rng.shuffle(cols)
    return cols


def design(text: str, seed: int = 0, base: dict | None = None) -> tuple[dict, str]:
    """Metinden tarif üretir. base verilirse (değişiklik isteği) onun üstüne yalnızca istenenleri uygular.
    Döner: (doğrulanmış tarif, kısa ad)."""
    species = find_species(text)
    if (base is not None and base.get("animal")) or (base is None and species):
        spec = design_animal(text, species, seed, (base or {}).get("animal"))
        if base is not None:
            spec["custom_parts"] = base.get("custom_parts") or []
        name = _animals.SPECIES_NAMES.get(spec["animal"].get("species"), ("",))[0]
        return spec, (_name(text) if base is None else name)
    p = parse(text)
    rng = random.Random("%s|%d" % (_lower(text), seed))
    female = _has(text, FEMALE)
    old = _has(text, OLD)
    young = _has(text, YOUNG)
    items, colors = p["items"], p["colors"]

    if base is not None:
        s = {k: (dict(v) if isinstance(v, dict) else v) for k, v in base.items()}
    else:
        arch = ARCHETYPES.get(p["archetype"] or "", (None, {}))[1]
        pal = _palette(rng, arch.get("palette") or ["mavi", "kırmızı", "yeşil", "mor", "kahverengi", "turuncu"])
        main, second = pal[0], pal[1 % len(pal)]
        s = {"skin": rng.choice(["#f1c27d", "#e0ac69", "#f6d5c0", "#c68642"]), "eyes": "#1d1a26",
             "build": arch.get("build", "normal"), "height": arch.get("height", "normal"),
             "top": {"style": arch.get("top", "shirt"), "color": main},
             "legs": rng.choice(["#4a4e69", "#3d3d5c", "#5b4636", "#2f3b48"]), "shoes": rng.choice(["#3a2a20", "#2b2118", "#4a2f1e"]),
             "belt": rng.choice([None, "#5b3a24", "#d4af37"]),
             "hair": {"style": rng.choice(["long", "ponytail", "bun"]) if female else rng.choice(["short", "spiky", "short"]),
                      "color": "#e6e6ea" if old else rng.choice(["#5a3825", "#2b2b2b", "#e0b24a", "#8a5a32", "#b5341e"])},
             "beard": ("#e6e6ea" if old else "#5a3825") if (arch.get("beard") or old) and not female and not young else None,
             "hat": {"style": arch["hat"], "color": second} if arch.get("hat") else None,
             "cape": _shade(second, "dark") if arch.get("cape") else None,
             "weapon": {"type": arch["weapon"], "seed": rng.randint(0, 99)} if arch.get("weapon") else None}
        if s["hat"] and s["hat"]["style"] == "wizard":
            s["hat"]["band"] = COLORS["altın"]
        for key in ("horns", "mask", "scarf", "gloves", "backpack", "ears", "pants", "boots", "eyepatch", "glasses"):
            if arch.get(key) is not None:
                s[key] = arch[key]
        if arch.get("skin"):
            s["skin"] = arch["skin"]
        if arch.get("offhand"):
            s["offhand"] = {"type": arch["offhand"], "color": second if arch["offhand"] != "lantern" else "#ffe066"}
    name_bits = []

    # Vücut
    if _has(text, FAT):
        s["build"] = "fat"
    if _has(text, THIN):
        s["build"] = "thin"
    if _has(text, TALL):
        s["height"] = "tall"
    if _has(text, SHORT):
        s["height"] = "short"
    for word, col in SKIN_WORDS.items():
        if _has(text, (word,)):
            s["skin"] = col
    for word, col in HAIR_COLOR_WORDS.items():
        if col and _has(text, (word,)):
            s["hair"] = {**(s.get("hair") or {"style": "short"}), "color": col}
    for style, words in HAIR_STYLES:
        if _has(text, words):
            s["hair"] = {**(s.get("hair") or {"color": "#5a3825"}), "style": style}
            break
    if _has(text, ("çizme", "boot")) and not p["remove"] & {"shoes"}:
        s["boots"] = True
    if _has(text, ELF_EARS):
        s["ears"] = "elf"
    if old and base is None and not female and s.get("hair"):
        s["hair"]["color"] = "#e6e6ea"

    # Parçalar
    for item in items:
        col = colors.get(item)
        if item in p["remove"]:
            continue
        if item in TOP_ITEMS:
            s["top"] = {"style": TOP_ITEMS[item], "color": col or (s.get("top") or {}).get("color", "#3b6fb6")}
        elif item in HAT_ITEMS or item == "hat":
            cur = s.get("hat") or {}
            if item == "helmet" and "horns" in items:
                item = "viking"
            style = HAT_ITEMS.get(item) or (cur.get("style") if cur else None) or ("wizard" if p["archetype"] == "wizard" else "cap")
            s["hat"] = {**cur, "style": style, "color": col or cur.get("color") or "#7a4b2a"}
        elif item == "horns" and not ("helmet" in items or "viking" in items):
            s["horns"] = col or s.get("horns") or "#efe6cf"
        elif item in EXTRA_COLOR_ITEMS:
            s[item] = col or s.get(item) or EXTRA_COLOR_ITEMS[item]
        elif item == "eyepatch":
            s["eyepatch"] = True
        elif item == "shorts":
            s["pants"] = "short"
            if col:
                s["legs"] = col
        elif item in OFFHAND_ITEMS:
            cur = s.get("offhand") if (s.get("offhand") or {}).get("type") == item else {}
            s["offhand"] = {"type": item, "color": col or (cur or {}).get("color") or
                            {"shield": "#8b2e2e", "book": "#5c3b24", "lantern": "#ffe066"}[item]}
        elif item == "cape":
            s["cape"] = col or s.get("cape") or "#7b1e2b"
        elif item == "hair":
            s["hair"] = {**(s.get("hair") or {"style": "short"}), **({"color": col} if col else {})}
            if s["hair"].get("style") == "bald":
                s["hair"]["style"] = "short"
        elif item == "beard":
            s["beard"] = col or (s.get("hair") or {}).get("color") or "#5a3825"
        elif item in ("legs", "shoes", "belt", "eyes", "skin"):
            if col or item == "belt":
                s[item] = col or s.get(item) or "#5b3a24"
        elif item in WEAPON_ITEMS:
            cur = s.get("weapon") if (s.get("weapon") or {}).get("type") == item else {}
            s["weapon"] = {**(cur or {}), "type": item, "seed": (cur or {}).get("seed", rng.randint(0, 99))}
            if col:
                key = {"sword": "blade", "axe": "head", "staff": "handle", "spear": "tip", "bow": "wood"}[item]
                s["weapon"][key] = col
        elif item == "gem":
            w = s.get("weapon")
            if col and w and w.get("type") == "staff":
                w["gem"] = col
    for item in p["remove"]:
        if item in HAT_ITEMS or item == "hat":
            s["hat"] = None
        elif item in ("cape", "beard", "belt", "horns") or item in EXTRA_COLOR_ITEMS:
            s[item] = None
        elif item == "eyepatch":
            s["eyepatch"] = False
        elif item in OFFHAND_ITEMS:
            s["offhand"] = None
        elif item == "shorts":
            s["pants"] = "long"
        elif item in WEAPON_ITEMS:
            s["weapon"] = None
        elif item == "hair":
            s["hair"] = {"style": "bald", "color": (s.get("hair") or {}).get("color", "#5a3825")}
    if _has(text, ("silahsız", "unarmed", "silah olmasın", "no weapon")):
        s["weapon"] = None
    if _has(text, ("şapkasız", "başı açık", "bareheaded", "no hat")):
        s["hat"] = None
    if _has(text, ("sakalsız", "beardless", "clean-shaven", "tıraşlı")):
        s["beard"] = None
    if female and base is None:
        s["beard"] = None

    # Bir parçaya bağlanmamış renk: önce kıyafete, sonra şapkaya
    free = list(p["free_colors"])
    if free and "robe" not in colors and "armor" not in colors and "vest" not in colors and "shirt" not in colors:
        s["top"] = {**s["top"], "color": free.pop(0)}
    if free and s.get("hat") and "hat" not in colors and not any(h in colors for h in HAT_ITEMS):
        s["hat"] = {**s["hat"], "color": free.pop(0)}

    spec, _warn = validate(s)
    if p["archetype"]:
        name_bits.append(p["archetype"])
    return spec, _name(text)


def _name(text: str) -> str:
    words = [w for w in re.findall(r"[^\s,.;:!?]+", text.strip()) if len(w) > 1][:4]
    name = " ".join(words) or "Karakter"
    return name[:1].upper() + name[1:]


# --- Öneriler ---------------------------------------------------------------------------------------

def _cname(hexcol: str | None, lang: str) -> str:
    if not hexcol:
        return ""
    table = COLOR_NAMES[lang]
    if hexcol in table:
        return table[hexcol]
    # en yakın adlı renk
    r, g, b = (int(hexcol[i:i + 2], 16) for i in (1, 3, 5))
    best = min(table, key=lambda h: sum((int(h[i:i + 2], 16) - c) ** 2 for i, c in zip((1, 3, 5), (r, g, b))))
    return table[best]


WORDS = {
    "tr": {"robe": "cüppe", "armor": "zırh", "vest": "yelek", "shirt": "gömlek", "wizard": "sivri büyücü şapkası", "hood": "kapüşon",
           "helmet": "miğfer", "viking": "boynuzlu miğfer", "cap": "kep", "crown": "taç", "bandana": "bandana",
           "sword": "kılıç", "axe": "balta", "staff": "asa", "spear": "mızrak", "bow": "yay", "cape": "pelerin", "beard": "sakal",
           "hair": "saç", "long": "uzun", "short": "kısa", "spiky": "dikenli", "ponytail": "at kuyruğu", "bun": "topuz", "bald": "kel",
           "fat": "şişman", "thin": "zayıf", "tall": "uzun boylu", "kısa boylu": "kısa boylu", "gem": "taşlı",
           "tunic": "tunik", "coat": "palto", "tophat": "silindir şapka", "straw": "hasır şapka", "mohawk": "mohawk",
           "afro": "kıvırcık", "braids": "örgülü", "shield": "kalkan", "book": "kitap", "lantern": "fener", "glasses": "gözlük",
           "eyepatch": "göz bandı", "scarf": "atkı", "mask": "maske", "elf": "sivri kulak", "horns": "boynuz",
           "backpack": "sırt çantası", "gloves": "eldiven", "boots": "çizme", "short_pants": "şort"},
    "en": {"robe": "robe", "armor": "armor", "vest": "vest", "shirt": "shirt", "wizard": "pointed wizard hat", "hood": "hood",
           "helmet": "helmet", "viking": "horned helmet", "cap": "cap", "crown": "crown", "bandana": "bandana",
           "sword": "sword", "axe": "axe", "staff": "staff", "spear": "spear", "bow": "bow", "cape": "cape", "beard": "beard",
           "hair": "hair", "long": "long", "short": "short", "spiky": "spiky", "ponytail": "ponytail", "bun": "bun", "bald": "bald",
           "fat": "fat", "thin": "thin", "tall": "tall", "kısa boylu": "short", "gem": "gem",
           "tunic": "tunic", "coat": "coat", "tophat": "top hat", "straw": "straw hat", "mohawk": "mohawk",
           "afro": "curly", "braids": "braided", "shield": "shield", "book": "book", "lantern": "lantern", "glasses": "glasses",
           "eyepatch": "eye patch", "scarf": "scarf", "mask": "mask", "elf": "pointy ears", "horns": "horns",
           "backpack": "backpack", "gloves": "gloves", "boots": "boots", "short_pants": "shorts"},
}


def describe(spec: dict, lang: str = "tr") -> str:
    """Tarifi, design() tarafından yeniden okunabilecek bir cümleye çevirir."""
    if spec.get("animal"):
        return describe_animal(spec, lang)
    W = WORDS[lang]
    c = lambda h: _cname(h, lang)  # noqa: E731
    parts = []
    body = [W[spec["build"]]] if spec.get("build") in ("fat", "thin") else []
    if spec.get("height") == "tall":
        body.append(W["tall"])
    elif spec.get("height") == "short":
        body.append(W["kısa boylu"])
    top = spec["top"]
    parts.append(" ".join(body + ["%s %s" % (c(top["color"]), W[top["style"]])]))
    hair = spec.get("hair") or {}
    if hair.get("style") and hair["style"] != "bald":
        parts.append("%s %s %s" % (c(hair["color"]), W[hair["style"]], W["hair"]))
    elif hair.get("style") == "bald":
        parts.append(W["bald"])
    if spec.get("beard"):
        parts.append("%s %s" % (c(spec["beard"]), W["beard"]))
    if spec.get("hat"):
        parts.append("%s %s" % (c(spec["hat"]["color"]), W[spec["hat"]["style"]]))
    if spec.get("cape"):
        parts.append("%s %s" % (c(spec["cape"]), W["cape"]))
    for key in ("glasses", "scarf", "mask", "backpack", "gloves", "horns"):
        if spec.get(key):
            parts.append("%s %s" % (c(spec[key]), W[key]))
    if spec.get("eyepatch"):
        parts.append(W["eyepatch"])
    if spec.get("ears") == "elf":
        parts.append(W["elf"])
    if spec.get("pants") == "short":
        parts.append("%s %s" % (c(spec.get("legs")), W["short_pants"]))
    if spec.get("boots"):
        parts.append("%s %s" % (c(spec.get("shoes")), W["boots"]))
    w = spec.get("weapon")
    if w:
        gem = (" (%s %s)" % (c(w["gem"]), "taş" if lang == "tr" else "gem")) if w.get("gem") else ""
        parts.append(W[w["type"]] + gem)
    oh = spec.get("offhand")
    if oh:
        parts.append("%s %s" % (c(oh.get("color")), W[oh["type"]]) if oh["type"] != "lantern" else W["lantern"])
    return ", ".join(p for p in parts if p).capitalize() + "."


# Öneri çeşitliliği: her türün başlık / silah seçenekleri ("-" = yok). Her öneri farklı bir sıra alır.
VARIANTS = {
    "elf": (["şapkasız", "kapüşon", "taç"], ["yay", "kılıç", "asa"]),
    "demon": (["şapkasız", "kapüşon", "taç"], ["mızrak", "kılıç", "balta"]),
    "ninja": (["kapüşon", "bandana", "şapkasız"], ["kılıç", "mızrak", "yay"]),
    "noble": (["silindir", "taç", "şapkasız"], ["silahsız", "kılıç", "asa"]),
    "explorer": (["hasır", "kep", "bandana"], ["kılıç", "mızrak", "yay"]),
    "wizard": (["sivri şapka", "kapüşon", "taç"], ["asa", "asa", "kılıç"]),
    "knight": (["miğfer", "şapkasız", "miğfer"], ["kılıç", "mızrak", "balta"]),
    "warrior": (["boynuzlu", "bandana", "şapkasız"], ["balta", "kılıç", "mızrak"]),
    "archer": (["kapüşon", "kep", "bandana"], ["yay", "yay", "mızrak"]),
    "rogue": (["kapüşon", "bandana", "şapkasız"], ["kılıç", "yay", "kılıç"]),
    "pirate": (["bandana", "kep", "şapkasız"], ["kılıç", "balta", "kılıç"]),
    "royal": (["taç", "taç", "taç"], ["silahsız", "kılıç", "asa"]),
    "farmer": (["kep", "bandana", "şapkasız"], ["mızrak", "balta", "silahsız"]),
    "guard": (["miğfer", "kep", "boynuzlu"], ["mızrak", "kılıç", "balta"]),
    "healer": (["kapüşon", "şapkasız", "sivri şapka"], ["asa", "silahsız", "asa"]),
    "merchant": (["kep", "bandana", "şapkasız"], ["silahsız", "silahsız", "balta"]),
    "dwarf": (["boynuzlu", "miğfer", "şapkasız"], ["balta", "kılıç", "mızrak"]),
}
BODY_VARIANTS = [("", ""), ("şişman", "kısa boylu"), ("zayıf", "uzun boylu")]
ACCESSORY_VARIANTS = ["", "atkı", "sırt çantası", "eldiven", "gözlük", "çizme", "kalkan", "fener", "kitap"]


def _acc_items(text: str) -> list[str]:
    return [i for i in (_item_of(t) for t in _words(text)) if i]
HAIR_VARIANTS = {False: ["kısa saç", "dikenli", "uzun saç"], True: ["uzun saç", "at kuyruğu", "topuz"]}


def suggest(request: str, lang: str = "tr", count: int = 3) -> list[dict]:
    """İstekten birbirinden belirgin biçimde farklı öneriler (yerel). Her öneri çizilecek tarifi de taşır.
    İstekte açıkça söylenen şeyler (renk, şapka, silah, vücut) her öneride korunur; söylenmeyenler değişir."""
    out = []
    req = (request or "").strip()
    species = find_species(req)
    if species or _has(req, GENERIC_ANIMAL):
        li = 0 if lang == "tr" else 1
        names = list(_animals.SPECIES)
        sizes = ["", "küçük", "büyük"]
        for k in range(count):
            sp = species or names[(random.Random(req).randrange(len(names)) + k * 7) % len(names)]
            text = "%s %s" % (req, sizes[k % 3] if species and not _has(req, ("küçük", "büyük", "small", "large")) else "")
            spec = design_animal(text, sp, seed=k + 1)
            title = "%s %s" % (_cname(spec["animal"]["color"], lang).capitalize(), _animals.SPECIES_NAMES[sp][li])
            out.append({"title": title, "description": describe(spec, lang), "spec": spec})
        return out
    p = parse(req)
    asked = set(p["items"])
    names = list(ARCHETYPES)
    li = 0 if lang == "tr" else 1
    female = _has(req, FEMALE)
    seen_titles = set()
    for k in range(count):
        arch = p["archetype"]
        extra = []
        if not arch:  # tür yoksa her öneri başka tür
            arch = names[(random.Random(req).randrange(len(names)) + k * 5) % len(names)]
            extra.append(ARCH_NAMES[arch][0])
        hats, weapons = VARIANTS[arch]
        if not asked & (set(HAT_ITEMS) | {"hat"}):
            extra.append(hats[k % len(hats)])
        if not asked & set(WEAPON_ITEMS) and not _has(req, ("silahsız", "unarmed")):
            extra.append(weapons[k % len(weapons)])
        build, height = BODY_VARIANTS[k % len(BODY_VARIANTS)]
        if not _has(req, FAT + THIN):
            extra.append(build)
        if not _has(req, TALL + SHORT):
            extra.append(height)
        if "hair" not in asked and not any(_has(req, w) for _s, w in HAIR_STYLES):
            extra.append(HAIR_VARIANTS[female][k % 3])
        acc = ACCESSORY_VARIANTS[(random.Random(req + "acc").randrange(len(ACCESSORY_VARIANTS)) + k) % len(ACCESSORY_VARIANTS)]
        if acc and not asked & set(_acc_items(acc)):
            extra.append(acc)
        spec, _n = design((req + " , " + " , ".join(e for e in extra if e)).strip(" ,"), seed=k + 1)
        title = "%s %s" % (_cname(spec["top"]["color"], lang).capitalize(), ARCH_NAMES[arch][li])
        if title in seen_titles:
            title = "%s %s" % (title, ("II", "III", "IV")[min(k, 3) - 1] if k else "")
        seen_titles.add(title)
        out.append({"title": title.strip(), "description": describe(spec, lang), "spec": spec})
    return out


# --- Hayvanlar -----------------------------------------------------------------------------------------

from . import animals as _animals  # noqa: E402

ANIMAL_WORDS = {  # tür -> kelime kökleri (kısa kökler tam kelime olarak aranır)
    "dog": ("köpek", "dog", "puppy", "enik", "kuçu"), "wolf": ("kurt", "wolf"), "fox": ("tilki", "fox"),
    "cat": ("kedi", "cat", "kitten", "pisi"), "horse": ("horse", "pony", "midilli", "aygır", "kısrak", "tay"),
    "bear": ("ayı", "bear"), "deer": ("geyik", "deer", "ceylan", "karaca"), "pig": ("domuz", "pig", "piggy"),
    "cow": ("inek", "cow", "öküz", "boğa", "bull", "dana"), "rabbit": ("tavşan", "rabbit", "bunny"),
    "lion": ("aslan", "lion"), "tiger": ("kaplan", "tiger", "pars", "leopar", "leopard"), "sheep": ("koyun", "sheep", "kuzu", "lamb"),
    "lizard": ("kertenkele", "lizard", "timsah", "croc", "iguana", "salamander"),
    "chicken": ("tavuk", "chicken", "horoz", "rooster", "civciv", "chick"), "duck": ("ördek", "duck", "kaz", "goose"),
    "owl": ("baykuş", "owl"), "eagle": ("kartal", "eagle", "şahin", "hawk", "atmaca", "falcon"),
    "crow": ("karga", "crow", "raven", "kuzgun"), "parrot": ("papağan", "parrot", "muhabbet"),
    "penguin": ("penguen", "penguin"), "pigeon": ("güvercin", "pigeon", "kuş", "bird", "serçe", "sparrow"),
    "slime": ("slime", "balçık", "sümük", "ooze"), "jelly": ("jöle", "jelly"), "blob": ("blob", "damla"),
}
EXACT_ANIMAL = {"at", "atı", "atlar", "kaz", "tay", "pars", "kuş", "dana"}
GENERIC_ANIMAL = ("hayvan", "animal", "yaratık", "creature", "canavar", "monster", "evcil", "pet")
ANIMAL_PARTS = {"belly": ("karın", "belly", "göğüs", "breast"), "crest": ("tepe", "ibik", "crest", "taraç"),
                "beak": ("gaga", "beak", "bill"), "wing": ("kanat", "wing"), "mane": ("yele", "mane"),
                "nose": ("burun", "nose"), "core": ("çekirdek", "core", "kalp", "heart"), "head": ("kafa", "baş", "head")}
NOT_HUMAN = ("adam", "kız", "kadın", "insan", "man", "woman", "girl", "boy", "person")


def find_species(text: str) -> str | None:
    """Metinde bir hayvan türü geçiyorsa onu döndürür (kurt adam, kedi kız gibi insan tarifleri hariç)."""
    toks = _words(text)
    if any(_starts(t, NOT_HUMAN) and len(t) <= 6 for t in toks) and not _has(text, ("hayvan", "animal")):
        return None
    for sp, stems in ANIMAL_WORDS.items():
        for t in toks:
            for s in stems:
                if (s in EXACT_ANIMAL or len(s) <= 3) and t != s and not (t.startswith(s) and t[len(s):] in ("lar", "ler", "ı", "i", "u", "ü")):
                    continue
                if t.startswith(s):
                    return sp
    for t in toks:
        if t in EXACT_ANIMAL:
            return {"at": "horse", "atı": "horse", "atlar": "horse", "kaz": "duck", "tay": "horse", "pars": "tiger",
                    "kuş": "pigeon", "dana": "cow"}[t]
    return None


def design_animal(text: str, species: str | None, seed: int = 0, base: dict | None = None) -> dict:
    """Metinden hayvan tarifi: türün varsayılanları + renkler, desen, boyut, kulak/kuyruk/bacak sözcükleri."""
    rng = random.Random("%s|a%d" % (_lower(text), seed))
    a = dict(base) if base else dict(_animals.SPECIES.get(species or "dog"))
    if species and base and _animals.SPECIES[species]["type"] == base.get("type") and species != base.get("species"):
        a.update({k: v for k, v in _animals.SPECIES[species].items()})
    if species and (base is None or _animals.SPECIES[species]["type"] == base.get("type")):
        a["species"] = species
    t = a["type"]
    toks = _words(text)
    # parça renkleri: "beyaz karınlı", "kırmızı ibikli", "sarı gagalı"
    pending = None
    free = []
    for tok in toks:
        part = next((k for k, stems in ANIMAL_PARTS.items() if any(tok.startswith(s) for s in stems)), None)
        col = None if part else _color_of(tok)
        if col:
            if pending:
                free.append(pending)
            pending = col
        elif part:
            key = {"core": "core"}.get(part, part)
            if t == "bird" and key in ("belly", "crest", "beak", "wing", "head") or t == "quadruped" and key in ("belly", "mane", "nose") \
                    or t == "slime" and key == "core":
                a[key] = pending or a.get(key) or ("#9c5a1c" if key == "mane" else "#ffffff")
                pending = None
        elif _item_of(tok) == "eyes" and pending:
            a["eyes"] = pending
            pending = None
    if pending:
        free.append(pending)
    if free:
        a["color"] = free[0]
        if len(free) > 1:
            a["belly" if t != "slime" else "core"] = free[1]
    elif base is None and seed > 1:   # öneri çeşitleri: ilki türün kendi rengi, diğerleri farklı renkler
        pal = [COLORS[n] for n in ("kahverengi", "siyah", "beyaz", "turuncu", "krem", "gri", "sarı", "bakır")]
        if t == "slime":
            pal = [COLORS[n] for n in ("mavi", "mor", "pembe", "turuncu", "turkuaz", "yeşil")]
        pal = [c for c in pal if c != a["color"]]
        a["color"] = pal[(random.Random(species or t).randrange(len(pal)) + seed) % len(pal)]
    # desen, boyut, bacak, kulak, kuyruk
    if _has(text, ("benekli", "spotted", "lekeli", "puantiyeli")):
        a["pattern"] = "spots"
    if _has(text, ("çizgili", "striped", "tabby", "kaplan desen")):
        a["pattern"] = "stripes"
    if _has(text, ("desensiz", "düz renk", "plain")):
        a["pattern"] = "none"
    if _has(text, ("küçük", "minik", "ufak", "yavru", "small", "tiny", "baby")):
        a["size"] = "small"
    if _has(text, ("büyük", "iri", "dev", "kocaman", "large", "big", "giant", "huge")):
        a["size"] = "large"
    if _has(text, ("uzun bacak", "long leg", "long-legged")):
        a["legs"] = "long"
    if _has(text, ("kısa bacak", "short leg", "bodur")):
        a["legs"] = "short"
    if t == "quadruped":
        if _has(text, ("sarkık kulak", "floppy")):
            a["ears"] = "floppy"
        if _has(text, ("elfkulak", "elfear", "dik kulak")):
            a["ears"] = "pointy"
        if _has(text, ("uzun kulak", "long ear")):
            a["ears"] = "long"
        if _has(text, ("kabarık kuyruk", "püsküllü", "bushy", "fluffy tail")):
            a["tail"] = "bushy"
        if _has(text, ("kıvrık kuyruk", "curly")):
            a["tail"] = "curly"
        if _has(text, ("kuyruksuz", "tailless")):
            a["tail"] = "none"
        if _has(text, ("boynuz", "horn", "geweih", "antler")):
            a["horns"] = a.get("horns") or "#efe6cf"
        if _has(text, ("boynuzsuz", "hornless")):
            a["horns"] = None
        if _has(text, ("yele", "mane")) and not a.get("mane"):
            a["mane"] = "#9c5a1c"
    if t == "slime":
        if _has(text, ("uzun", "tall")):
            a["shape"] = "tall"
        if _has(text, ("damla", "drop")):
            a["shape"] = "drop"
    spec, _w = validate({"animal": a})
    return spec


def describe_animal(spec: dict, lang: str = "tr") -> str:
    a = spec["animal"]
    li = 0 if lang == "tr" else 1
    name = _animals.SPECIES_NAMES.get(a.get("species"), (a["type"], a["type"]))[li]
    words = []
    if a.get("size") in ("small", "large"):
        words.append({"small": ("küçük", "small"), "large": ("büyük", "large")}[a["size"]][li])
    words.append(_cname(a["color"], lang))
    pat = {"spots": ("benekli", "spotted"), "stripes": ("çizgili", "striped")}.get(a.get("pattern"))
    if pat:
        words.append(pat[li])
    words.append(name)
    extra = []
    if a.get("belly") and a["belly"] != a["color"] and a["type"] != "slime":
        extra.append("%s %s" % (_cname(a["belly"], lang), ("karınlı", "belly")[li]))
    if a.get("horns"):
        extra.append(("boynuzlu", "horned")[li])
    if a.get("mane"):
        extra.append("%s %s" % (_cname(a["mane"], lang), ("yeleli", "mane")[li]))
    if a.get("crest"):
        extra.append("%s %s" % (_cname(a["crest"], lang), ("ibikli", "crest")[li]))
    text = " ".join(words)
    return (text + (", " + ", ".join(extra) if extra else "")).capitalize() + "."
