"""Deneme karakterleri (tarif örnekleri). Claude ileride bu biçimde tarif üretecek."""

PRESETS = {
    "yesil_buyucu": {
        "weapon": {"type": "staff", "gem": "#80ed99"},
        "skin": "#f1c27d", "hair": {"style": "long", "color": "#e6e6ea"}, "beard": "#e6e6ea",
        "top": {"style": "robe", "color": "#3f8f4a"}, "belt": "#c9a227", "shoes": "#5b3a24",
        "hat": {"style": "wizard", "color": "#2e6b37", "band": "#c9a227"},
    },
    "celik_sovalye": {
        "weapon": {"type": "sword", "seed": 1, "blade": "#c9d1d9"},
        "skin": "#e0ac69", "hair": {"style": "short", "color": "#3b2a1e"},
        "top": {"style": "armor", "color": "#8fa3bf"}, "legs": "#6c7a91", "shoes": "#4a5468",
        "hat": {"style": "helmet", "color": "#9fb2cc", "plume": "#c83a3a"}, "cape": "#2d4f9e", "belt": "#5b3a24",
    },
    "kizil_haydut": {
        "weapon": {"type": "sword", "seed": 4, "length": 6},
        "skin": "#c68642", "hair": {"style": "ponytail", "color": "#b5341e"},
        "top": {"style": "vest", "color": "#4a3b5c"}, "legs": "#2f2a36", "shoes": "#1f1a22",
        "hat": {"style": "bandana", "color": "#b5341e"}, "build": "thin",
    },
    "sisman_manav": {
        "skin": "#f3d2b3", "hair": {"style": "short", "color": "#2b2b2b"}, "beard": "#2b2b2b",
        "top": {"style": "shirt", "color": "#e8e2d0"}, "legs": "#6b4f2a", "shoes": "#3a2a20",
        "hat": {"style": "cap", "color": "#d1495b"}, "build": "fat", "height": "short", "belt": "#5b3a24",
    },
    "kuzey_savascisi": {
        "weapon": {"type": "axe", "double": True},
        "skin": "#e8b98f", "hair": {"style": "long", "color": "#e0a030"}, "beard": "#e0a030",
        "top": {"style": "vest", "color": "#7a5230"}, "legs": "#4b5a3a", "shoes": "#3a2a20",
        "hat": {"style": "viking", "color": "#8d8d96"}, "build": "fat", "height": "tall", "belt": "#2b2118",
    },
    "genc_prenses": {
        "skin": "#f6d5c0", "hair": {"style": "bun", "color": "#6b3e26"},
        "top": {"style": "robe", "color": "#d36ba6"}, "shoes": "#7a2e5a",
        "hat": {"style": "crown", "color": "#f2c230"}, "build": "thin", "cape": "#7b3fa0",
    },
    "golge_avci": {
        "weapon": {"type": "bow"},
        "skin": "#a8774f", "hair": {"style": "spiky", "color": "#1d1d24"},
        "top": {"style": "shirt", "color": "#2f3b48"}, "legs": "#23262e", "shoes": "#15161a",
        "hat": {"style": "hood", "color": "#3c4a3a"}, "cape": "#2c3a2b", "height": "tall",
    },
    "koylu_cocuk": {
        "weapon": {"type": "spear", "length": 10},
        "skin": "#f1c27d", "hair": {"style": "spiky", "color": "#e0b24a"},
        "top": {"style": "shirt", "color": "#4f9d69"}, "legs": "#3d5a80", "shoes": "#5b3a24",
        "height": "short",
    },
}
