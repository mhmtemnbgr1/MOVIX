"""Movix'in Blender hattı: kendi gövde, iskelet ve animasyonlarımızla 8 yönlü piksel karakter sheet'leri.

Akış: spec (Claude yazar) -> Blender (blender_side.py, arka planda) -> kareler -> piksel rötuşu (palet, dış çizgi,
başıboş piksel temizliği) -> oyunun sheet biçimi (satır = yön, sütun = kare) + JSON.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

from .. import config
from . import skeleton

SIDE = Path(__file__).with_name("blender_side.py")
DIRS = ["right", "front_right", "front", "front_left", "left", "back_left", "back", "back_right"]

# DawnBringer 16 paleti (16 renk, açık kaynak; yerleşik piksel tarzının paleti)
DB16 = ["#140c1c", "#442434", "#30346d", "#4e4a4e", "#854c30", "#346524", "#d04648", "#757161",
        "#597dce", "#d27d2c", "#8595a1", "#6daa2c", "#d2aa99", "#6dc2ca", "#dad45e", "#deeed6"]
OUTLINE = "#140c1c"

# Her DB16 rengi için (gölge, ışık) tonu: piksel sanatçılarının rampası (gölge soğuk/koyu, ışık sıcak/açık)
RAMPS = {
    "#140c1c": ("#140c1c", "#442434"), "#442434": ("#140c1c", "#854c30"), "#30346d": ("#140c1c", "#597dce"),
    "#4e4a4e": ("#140c1c", "#757161"), "#854c30": ("#442434", "#d27d2c"), "#346524": ("#140c1c", "#6daa2c"),
    "#d04648": ("#442434", "#d27d2c"), "#757161": ("#4e4a4e", "#8595a1"), "#597dce": ("#30346d", "#6dc2ca"),
    "#d27d2c": ("#854c30", "#dad45e"), "#8595a1": ("#4e4a4e", "#deeed6"), "#6daa2c": ("#346524", "#dad45e"),
    "#d2aa99": ("#854c30", "#d2aa99"), "#6dc2ca": ("#597dce", "#deeed6"), "#dad45e": ("#d27d2c", "#deeed6"),
    "#deeed6": ("#8595a1", "#deeed6"),
}
SHADOW_BELOW = 0.47   # ışık geçişinde bu parlaklığın altı gölge tonu
LIGHT_ABOVE = 0.66    # bunun üstü ışık tonu
LIGHT_MAX = 0.35      # bir renk bölgesinin en fazla bu kadarı ışık tonu olur (ana renk baskın kalsın)
SHADOW_MAX = 0.45     # en fazla bu kadarı gölge tonu

# Animasyon -> (sheet adı, kare süreleri, döngü). Vuruş kareleri kısa.
ANIMS = {
    "idle": ("Idle_Loop", [0.25] * 4, True),
    "walk": ("Walk_Loop", [0.1] * 8, True),
    "attack": ("Sword_Attack", [0.1, 0.1, 0.05, 0.05, 0.1, 0.14], False),
    "cast": ("Hero_Cast", [0.12, 0.12, 0.12, 0.08, 0.12, 0.16], False),
    "hurt": ("Hit_Chest", [0.06, 0.06, 0.08, 0.1], False),
    "death": ("Death01", [0.1, 0.1, 0.12, 0.12, 0.15, 0.4], False),
    "shoot": ("Bow_Shoot", [0.12, 0.14, 0.18, 0.06, 0.08, 0.14], False),
    "bite": ("Bite", [0.1, 0.12, 0.06, 0.1, 0.14], False),
    "heavy": ("Heavy_Attack", [0.14, 0.16, 0.14, 0.05, 0.1, 0.22], False),
    "summon": ("Summon", [0.14, 0.14, 0.18, 0.18, 0.06, 0.12, 0.24], False),
    "roar": ("Roar", [0.14, 0.2, 0.08, 0.1, 0.1, 0.1, 0.1, 0.16], False),
    "enrage": ("Enrage", [0.12, 0.14, 0.1, 0.1, 0.1, 0.06, 0.16, 0.18, 0.16], False),
    "slam": ("Ground_Slam", [0.12, 0.22, 0.22, 0.08, 0.14, 0.05, 0.22, 0.18], False),
}
BOSS_ANIMS = ["slam", "roar", "enrage"]
BOSS_SIZES = (64, 96, 128)    # spec "boss": önden boy (px)
DEFAULT_ANIMS = ["idle", "walk", "attack", "hurt", "death"]
BODY_TYPES = ("humanoid", "big", "quadruped", "flyer", "custom")
BODY_DEFAULT_ANIMS = {"humanoid": DEFAULT_ANIMS, "big": ["idle", "walk", "heavy", "hurt", "death"],
                      "quadruped": ["idle", "walk", "bite", "hurt", "death"],
                      "flyer": ["idle", "walk", "attack", "hurt", "death"]}


def body_type(spec: dict | None) -> str:
    bt = str((spec or {}).get("body_type") or "humanoid")
    return bt if bt in BODY_TYPES else "humanoid"


def boss_size(spec: dict | None) -> int:
    """spec "boss": 64 | 96 | 128 (true = 96; ara değer en yakına yuvarlanır); 0 = normal karakter."""
    v = (spec or {}).get("boss")
    if not v:
        return 0
    if v is True:
        return 96
    try:
        v = float(v)
    except (TypeError, ValueError):
        return 96
    return min(BOSS_SIZES, key=lambda s: abs(s - v))


def default_anims(spec: dict | None) -> list[str]:
    a = skeleton.default_anims(spec) if body_type(spec) == "custom" else list(BODY_DEFAULT_ANIMS[body_type(spec)])
    return a[:3] + [x for x in BOSS_ANIMS if x not in a] + a[3:] if boss_size(spec) else a


def known_anim(spec: dict | None, name: str) -> bool:
    """Hazır animasyon adı ya da serbest iskelette Claude'un kendi yazdığı animasyon."""
    own = (spec or {}).get("animations") if body_type(spec) == "custom" else None
    return name in ANIMS or (isinstance(own, dict) and name in own)


PPU = 18.0       # dünya birimi başına piksel
PITCH = 30.0


def walk_speed(spec: dict) -> float:
    """Yürüme döngüsünde ayakların kat ettiği yol / döngü süresi (birim/sn): kayma olmasın diye oyun bununla yürütür."""
    import math
    b = spec.get("body") or {}
    bt = body_type(spec)
    walk = (spec.get("anim_params") or {}).get("walk") or {}
    cycle = sum(ANIMS["walk"][1])
    if bt == "flyer":       # bacak yok: uçuş hızı kanat açıklığıyla orantılı, ayak kayması sorunu yok
        return float(walk.get("speed", 1.6 * float(b.get("wings", 1.0)) * float(b.get("height", 1.0))))
    height = float(b.get("height", 1.45 if bt == "big" else 1.0))
    seg = 0.21 if bt == "quadruped" else 0.27
    leg = 2 * seg * float(b.get("legs", 1.0)) * height
    stride = float(walk.get("stride", 28.0 if bt == "quadruped" else 32.0))
    return 4 * leg * math.sin(math.radians(stride)) / cycle


def velocity_px(speed: float, ppu: float = PPU) -> dict:
    """Her yön için ekrandaki hız (px/sn): yatay tam, dikey eğim açısıyla kısalır (oyundaki JSON'larla aynı kural)."""
    import math
    out = {}
    for i, d in enumerate(DIRS):
        ang = math.radians(-45 * i)          # right=0, front_right=-45 (aşağı-sağ), front=-90 ...
        out[d] = [round(speed * ppu * math.cos(ang), 2), round(-speed * ppu * math.sin(ang) * math.sin(math.radians(PITCH)), 2)]
    return out


class Blender3DError(RuntimeError):
    pass


def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


# --- Piksel rötuşu ------------------------------------------------------------------------------------------------

def quantize(im: Image.Image, palette: list[str]) -> Image.Image:
    """Her opak pikseli paletteki en yakın renge indirir (ağırlıklı RGB uzaklığı); saydamlık ya hep ya hiç."""
    pal = [_rgb(c) for c in palette]
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    src = im.convert("RGBA").load()
    dst = out.load()
    cache: dict = {}
    for y in range(im.height):
        for x in range(im.width):
            r, g, b, a = src[x, y]
            if a < 128:
                continue
            key = (r, g, b)
            if key not in cache:
                cache[key] = min(pal, key=lambda p: 2 * (p[0] - r) ** 2 + 4 * (p[1] - g) ** 2 + 3 * (p[2] - b) ** 2)
            dst[x, y] = cache[key] + (255,)
    return out


def clean_orphans(im: Image.Image) -> Image.Image:
    """Dört komşusundan hiçbiriyle aynı renkte olmayan iç pikselleri en sık komşu renge çevirir (render kumlanması)."""
    src = im.load()
    out = im.copy()
    dst = out.load()
    w, h = im.size
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            p = src[x, y]
            if p[3] == 0:
                continue
            nb = [src[x + 1, y], src[x - 1, y], src[x, y + 1], src[x, y - 1]]
            if any(n[3] == 0 for n in nb) or p in nb:
                continue
            counts: dict = {}
            for n in nb:
                counts[n] = counts.get(n, 0) + 1
            best, cnt = max(counts.items(), key=lambda kv: kv[1])
            if cnt >= 2:
                dst[x, y] = best
    return out


def outline(im: Image.Image, color: str = OUTLINE) -> Image.Image:
    """Siluetin dışına 1 px koyu çizgi (oyundaki sprite'lar gibi, 4 komşu)."""
    c = _rgb(color) + (255,)
    src = im.load()
    out = im.copy()
    dst = out.load()
    w, h = im.size
    for y in range(h):
        for x in range(w):
            if src[x, y][3]:
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < w and 0 <= ny < h and src[nx, ny][3]:
                    dst[x, y] = c
                    break
    return out


def _quantile(vals: list[float], q: float) -> float:
    s = sorted(vals)
    return s[min(len(s) - 1, max(0, int(q * len(s))))]


def shade(col: Image.Image, lit: Image.Image, lo: float = SHADOW_BELOW, hi: float = LIGHT_ABOVE,
          light_max: float = LIGHT_MAX, shadow_max: float = SHADOW_MAX) -> Image.Image:
    """Renk geçişini palete indirir, ışık geçişine göre her pikselin rampadaki tonunu (gölge/ana/ışık) seçer.

    Ana renk her pozda baskın kalır: bir renk bölgesinin en fazla light_max kadarı ışık, shadow_max kadarı gölge
    tonu olur. Yoksa ışığa dönen pozlarda (yerde yatma, geriye savrulma) bölgenin tamamı başka bir renge döner.
    """
    base = quantize(col, DB16)
    b = base.load()
    l_px = lit.convert("RGBA").load()
    out = base.copy()
    o = out.load()
    tone = {k: (_rgb(v[0]) + (255,), _rgb(v[1]) + (255,)) for k, v in RAMPS.items()}
    lums: dict = {}
    for y in range(base.height):
        for x in range(base.width):
            p = b[x, y]
            if p[3]:
                r, g, bb, _a = l_px[x, y]
                lums.setdefault(p[:3], []).append(((0.299 * r + 0.587 * g + 0.114 * bb) / 255, x, y))
    for rgb, items in lums.items():
        vals = [v for v, _x, _y in items]
        lo_c, hi_c = lo, hi
        if len(vals) >= 10:
            hi_c = max(hi, _quantile(vals, 1 - light_max))
            lo_c = min(lo, _quantile(vals, shadow_max))
        sh, li = tone["#%02x%02x%02x" % rgb]
        for lum, x, y in items:
            if lum < lo_c:
                o[x, y] = sh
            elif lum > hi_c:
                o[x, y] = li
    return out


def finish(col: Image.Image, lit: Image.Image | None = None) -> Image.Image:
    # yalnız dolu bölge işlenir (büyük boss tuvallerinin çoğu boş)
    full, box = col.size, col.convert("RGBA").getchannel("A").getbbox()
    if box:
        box = (max(0, box[0] - 2), max(0, box[1] - 2), min(full[0], box[2] + 2), min(full[1], box[3] + 2))
        col, lit = col.crop(box), lit.crop(box) if lit is not None else None
    im = shade(col, lit) if lit is not None else quantize(col, DB16)
    im = outline(clean_orphans(im))
    if box and im.size != full:
        out = Image.new("RGBA", full, (0, 0, 0, 0))
        out.paste(im, box[:2])
        return out
    return im


# --- Blender'ı çalıştırma -----------------------------------------------------------------------------------------

def run_blender(spec: dict, out: Path, anims: dict[str, int], canvas: int = 96, ppu: float = PPU, pitch: float = PITCH,
                timeout: float | None = None) -> dict:
    boss = boss_size(spec)
    timeout = timeout or (1800.0 if boss else 600.0)
    exe = config.find_blender()
    if not exe:
        raise Blender3DError("Blender not found")
    out.mkdir(parents=True, exist_ok=True)
    job = out / "job.json"
    job.write_text(json.dumps({"spec": spec, "out": str(out).replace("\\", "/"), "canvas": canvas, "ppu": ppu,
                               "pitch": pitch, "anims": anims, "boss": boss}), encoding="utf-8")
    flags = 0x08000000 if sys.platform == "win32" else 0
    res = subprocess.run([exe, "--background", "--factory-startup", "--python", str(SIDE), "--", str(job)],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=flags)
    if "MOVIX_DONE" not in res.stdout:
        tail = (res.stdout + res.stderr)[-1500:]
        raise Blender3DError("Blender failed:\n" + tail)
    return json.loads((out / "render_meta.json").read_text(encoding="utf-8"))


# --- Sheet üretimi ------------------------------------------------------------------------------------------------

def build_sheets(meta: dict, dest: Path, key: str, spec: dict | None = None, res: int | None = None) -> list[dict]:
    """Ham kareleri rötuşlar, animasyon başına ortak kırpma kutusu bulur ve oyunun biçiminde yazar."""
    speed = walk_speed(spec or {}) if body_type(spec) != "custom" else 0.0
    res = res or boss_size(spec) or 32
    dest.mkdir(parents=True, exist_ok=True)
    _drop_other_sizes(dest, res)
    pv = meta["pivot"]
    written = []
    rig = meta.get("rig")
    if rig:
        speed = skeleton.walk_speed(rig)
    for name, info in meta["anims"].items():
        frames = [[finish(Image.open(p + "_col.png"), Image.open(p + "_lit.png")) for p in row] for row in info["files"]]
        boxes = [f.getbbox() for row in frames for f in row if f.getbbox()]
        if not boxes:
            continue
        x0 = min(b[0] for b in boxes)
        y0 = min(b[1] for b in boxes)
        x1 = max(b[2] for b in boxes)
        y1 = max(b[3] for b in boxes)
        # pivot yatayda ortalansın: kutuyu pivot etrafında simetrik genişlet
        half = max(pv[0] - x0, x1 - pv[0])
        x0, x1 = int(round(pv[0] - half)), int(round(pv[0] + half))
        fw, fh = x1 - x0, y1 - y0
        n = len(frames[0])
        sheet = Image.new("RGBA", (fw * n, fh * len(frames)), (0, 0, 0, 0))
        for r, row in enumerate(frames):
            for c, f in enumerate(row):
                sheet.alpha_composite(f.crop((x0, y0, x1, y1)), (c * fw, r * fh))
        anim_name, durs, loop = ANIMS.get(name, (name, [0.1] * n, True))
        if rig:
            durs, loop = rig["animations"][name]["durations"], rig["animations"][name]["loop"]
            if name not in ANIMS:
                anim_name = name.title()
        durs = (list(durs) + [durs[-1]] * n)[:n]
        stem = "%s_%d_three_quarter" % (anim_name, res)
        sheet.save(dest / (stem + ".png"))
        info_json = {"format": sheet_format(), "character": key, "animation": anim_name, "source": "movix",
                     "view": "three_quarter", "pitch": 30.0, "resolution": res, "fps": round(n / sum(durs), 3), "frames": n,
                     "durations": durs, "loop": loop, "directions": DIRS, "frame_size": [fw, fh],
                     "pivot": [round(pv[0] - x0), round(pv[1] - y0)], "generator": "movix.blender3d",
                     "ground_speed": round(speed, 4) if name == "walk" else 0.0,
                     "velocity_px": velocity_px(speed if name == "walk" else 0.0, meta.get("ppu", PPU))}
        (dest / (stem + ".json")).write_text(json.dumps(info_json, indent=1), encoding="utf-8")
        written.append({"png": str(dest / (stem + ".png")), **info_json})
    return written


def _drop_other_sizes(dest: Path, res: int) -> None:
    """Aynı karakter başka boyda yeniden üretilirse eski boyun sheet'leri karışmasın (yalnız bu hattın ürettikleri)."""
    for js in dest.glob("*_three_quarter.json"):
        try:
            info = json.loads(js.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if info.get("generator") == "movix.blender3d" and info.get("resolution") != res:
            js.with_suffix(".png").unlink(missing_ok=True)
            js.unlink()


def make_character(spec: dict, key: str, dest: Path, anims: dict[str, int] | list[str] | None = None,
                   **render_kw) -> list[dict]:
    """anims: ad listesi (kare sayıları tablodan) ya da {ad: kare sayısı}."""
    anims = anims or DEFAULT_ANIMS
    rig = None
    if body_type(spec) == "custom":
        try:
            rig = skeleton.compile_rig(spec)
        except skeleton.SkeletonError as e:
            raise Blender3DError(str(e)) from e
        anims = {a: rig["animations"][a]["frames"] for a in anims if a in rig["animations"]}
    elif isinstance(anims, (list, tuple)):
        anims = {a: len(ANIMS[a][1]) for a in anims if a in ANIMS}
    with tempfile.TemporaryDirectory(prefix="movix3d_") as tmp:
        raw = Path(tmp)
        meta = run_blender(dict(spec, _rig=rig) if rig else spec, raw, anims, **render_kw)
        meta["rig"] = rig
        return build_sheets(meta, dest, key, spec)


# --- Çıktı yardımcıları (MCP ve uygulama) -------------------------------------------------------------------------

def characters_root() -> Path:
    p = config.documents_dir() / "Movix" / "Characters3D"
    p.mkdir(parents=True, exist_ok=True)
    return p


def sheet_format() -> str:
    """Sheet JSON'larının "format" alanı. Varsayılan movix.sprites/1; ayarlar dosyasındaki "sheet_format" ile değişir
    (kendi oyun motorunun beklediği adı yazmak için)."""
    return str(config.load_settings().get("sheet_format") or "movix.sprites/1")


def sheet_line(key: str, r: dict) -> str:
    """Bir sheet'in tek satırlık özeti: oyun motoruna tanıtırken gereken alanlar (anahtar, kare, pivot, süreler)."""
    stem = Path(r["png"]).stem
    durs = ", ".join(_fnum(d) for d in r["durations"])
    return ("%s/%s: frame %dx%d, pivot (%s, %s), %d frames x 8 directions, durations [%s], loop %s, res %s"
            % (key, stem, r["frame_size"][0], r["frame_size"][1], _fnum(r["pivot"][0]), _fnum(r["pivot"][1]), r["frames"],
               durs, "yes" if r["loop"] else "no", _fnum(r["resolution"])))


def _fnum(v) -> str:
    s = ("%.4f" % float(v)).rstrip("0")
    return s + "0" if s.endswith(".") else s


def preview(res: list[dict], scale: int = 3) -> Image.Image:
    """Her animasyonun sağ ve ön satırı alt alta, büyütülmüş, koyu zeminde (Claude'un kontrolü için)."""
    rows = []
    for r in res:
        im = Image.open(r["png"]).convert("RGBA")
        fw, fh = r["frame_size"]
        for d in (0, 2):
            rows.append(im.crop((0, d * fh, fw * r["frames"], (d + 1) * fh)))
    if not rows:
        return Image.new("RGBA", (8, 8), (40, 44, 52, 255))
    w = max(x.width for x in rows)
    h = sum(x.height + 3 for x in rows)
    c = Image.new("RGBA", (w, h), (40, 44, 52, 255))
    y = 0
    for x in rows:
        c.alpha_composite(x, (0, y))
        y += x.height + 3
    return c.resize((w * scale, h * scale), Image.NEAREST)


def front_frames(folder: Path, anim: str = "Walk_Loop") -> list[Image.Image]:
    """Uygulamada göstermek için bir animasyonun ön yön kareleri."""
    js = next(iter(sorted(folder.glob("%s_*_three_quarter.json" % anim))), None)
    if js is None:
        found = sorted(folder.glob("*_three_quarter.json"))
        if not found:
            return []
        js = found[0]
    info = json.loads(js.read_text(encoding="utf-8"))
    im = Image.open(js.with_suffix(".png")).convert("RGBA")
    fw, fh = info["frame_size"]
    return [im.crop((i * fw, 2 * fh, (i + 1) * fw, 3 * fh)) for i in range(info["frames"])]
