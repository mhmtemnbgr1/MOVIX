"""Parça parça paket (texture / asset pack) üretimi.

Bir paket, asset mağazalarındaki paketler gibi tek stilde, tek paletli ayrı parçalardan oluşur. Üretim üç adımdır:

  1. PLAN    plan_pack("karanlık zindan tileset")  -> parça listesi (çizim yok). Claude yoksa hazır şablon.
  2. PARÇA   build_piece(pack, "mossy-floor")      -> her parça ayrı bir Claude çağrısıyla tarif edilir; önceki
             parçaların tarifleri örnek verilir ki paket tutarlı olsun. Parça beğenilmezse yalnız o yeniden üretilir
             (yeni çeşit = aynı tarif yeni tohum, yeni tarif = Claude baştan yazar). Yarıda kalan paket sonra sürer.
  3. ÇIKTI   export_pack(pack) -> pieces/<grup>/*.png, atlas.png + atlas.json (TexturePacker "hash" biçimi),
             önizleme, pack.json ve tek .zip.

Paket klasörü: Belgeler/Movix/Packs/<ad>/  (pack.json her adımda kaydedilir).
"""
from __future__ import annotations

import json
import random
import time
import zipfile
from pathlib import Path
from typing import Callable

from PIL import Image

from . import asset_pipeline, asset_prompts, claude_runner, config
from .i18n import t
from .pixel import assets, backgrounds, blueprint, library, themes
from .pixel.canvas import on_bg

PENDING, DONE, FAILED = "pending", "done", "failed"
MAX_PIECES = 64
MAX_VARIANTS = 8
CATEGORIES = blueprint.CATEGORIES + ["background"]

# --- Kayıt ---------------------------------------------------------------------------------------

def root() -> Path:
    p = config.documents_dir() / "Movix" / "Packs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def folder_of(pack: dict) -> Path:
    return root() / pack["slug"]


def save(pack: dict) -> dict:
    pack["updated"] = time.strftime("%Y-%m-%d %H:%M")
    f = folder_of(pack)
    f.mkdir(parents=True, exist_ok=True)
    (f / "pack.json").write_text(json.dumps(pack, indent=1, ensure_ascii=False), encoding="utf-8")
    return pack


def load(key: str) -> dict | None:
    """Klasör adı (slug) ya da paket adıyla."""
    key = str(key or "").strip()
    for cand in (key, config.slug(key)):
        f = root() / cand / "pack.json"
        if cand and f.exists():
            try:
                return json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
    low = key.lower()
    for p in list_packs():
        if p["name"].lower() == low:
            return load(p["slug"])
    return None


def list_packs() -> list[dict]:
    out = []
    for f in sorted(root().glob("*/pack.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({"slug": d["slug"], "name": d.get("name", d["slug"]), "progress": progress(d), "updated": d.get("updated", "")})
    return out


def progress(pack: dict) -> tuple[int, int]:
    ps = pack.get("pieces") or []
    return sum(1 for p in ps if p.get("status") == DONE), len(ps)


def piece(pack: dict, pid: str) -> dict:
    for p in pack.get("pieces") or []:
        if p["id"] == pid or p["name"].lower() == str(pid).lower():
            return p
    raise KeyError(t("pk_no_piece", pid, ", ".join(p["id"] for p in pack.get("pieces") or [])))


# --- Plan ----------------------------------------------------------------------------------------

def _clean_piece(raw: dict, taken: set) -> dict | None:
    if not isinstance(raw, dict):
        return None
    name = str(raw.get("name") or "").strip()[:40]
    if not name:
        return None
    pid = base = config.slug(name)
    k = 2
    while pid in taken:
        pid = "%s-%d" % (base, k)
        k += 1
    taken.add(pid)
    builtin = raw.get("builtin") if raw.get("builtin") in assets.KINDS else None
    cat = str(raw.get("category") or "").lower()
    if builtin and cat not in CATEGORIES:
        cat = library.BUILTIN_CATEGORY.get(builtin, "other")
    cat = cat if cat in CATEGORIES else "other"
    size = raw.get("size")
    try:
        w, h = int(size[0]), int(size[1])
    except (TypeError, ValueError, IndexError):
        w, h = {"tile": (16, 16), "item": (16, 16), "icon": (16, 16), "weapon": (20, 20), "building": (48, 48),
                "background": (320, 180)}.get(cat, (32, 32))
    lim = (1024, 512) if cat == "background" else (blueprint.MAX_SIZE, blueprint.MAX_SIZE)
    w, h = max(4, min(lim[0], w)), max(4, min(lim[1], h))
    try:
        variants = int(raw.get("variants") or (3 if cat == "tile" else 1))
    except (TypeError, ValueError):
        variants = 1
    return {"id": pid, "name": name, "group": config.slug(raw.get("group") or cat) or "misc", "category": cat,
            "size": [w, h], "variants": max(1, min(MAX_VARIANTS, variants)),
            "request": str(raw.get("request") or name)[:400], "builtin": builtin,
            "status": PENDING, "seed": random.randrange(10000), "blueprint": None, "files": [], "warnings": [],
            "summary": "", "frames": 1}


def plan_pack(request: str, theme: str | None = None, count: int = 12, on_progress: Callable[[str], None] | None = None,
              cancel: claude_runner.Cancel | None = None, use_claude: bool = True, effort: str = "low") -> dict:
    """Paketi planlar ve kaydeder (parçalar 'pending'). Çizim yapmaz."""
    request = str(request or "").strip() or "game tileset"
    theme = theme or themes.from_text(request)
    name, style, summary, raw_pieces = request[:40], "", "", []
    if not use_claude:
        raise RuntimeError(t("pk_need_claude"))
    if use_claude:
        asset_pipeline._progress(on_progress, t("pk_planning"))
        try:
            reply = claude_runner.ask_json(asset_prompts.plan_prompt(request, theme, max(3, min(MAX_PIECES, count))), cancel, effort)
            name = str(reply.get("name") or name)[:60]
            style = str(reply.get("style") or "")[:300]
            summary = str(reply.get("summary") or "")[:300]
            raw_theme = reply.get("theme")
            if isinstance(raw_theme, dict):
                custom, _w = themes.validate(raw_theme, theme or themes.DEFAULT)
                theme = themes.save_custom(custom["name"][0], custom)
            elif isinstance(raw_theme, str) and raw_theme in themes.all_themes():
                theme = theme or raw_theme
            raw_pieces = reply.get("pieces") or []
        except claude_runner.ClaudeError as e:
            if str(e) == claude_runner.CANCELLED:
                raise
            raise RuntimeError(t("pk_need_claude") + " (" + str(e)[:160] + ")") from None
    if not raw_pieces:
        # Hazır şablon yok: paket kullanıcının istediği şeylerden oluşur, onları da Claude planlar.
        raise RuntimeError(t("pk_need_claude"))
    return new_pack(name, request, theme, style, raw_pieces, summary)


def new_pack(name: str, request: str, theme: str | None, style: str, raw_pieces: list, summary: str = "") -> dict:
    """Verilen parça listesiyle paketi kurar ve kaydeder (plan Claude'dan ya da MCP istemcisinden gelir)."""
    taken: set = set()
    pieces = [p for p in (_clean_piece(r, taken) for r in (raw_pieces or [])[:MAX_PIECES]) if p]
    name = str(name or request or "pack")[:60]
    slug = base = config.slug(name)
    k = 2
    while (root() / slug).exists():
        slug = "%s-%d" % (base, k)
        k += 1
    pack = {"slug": slug, "name": name, "request": str(request or name), "theme": theme or themes.from_text(request or name) or themes.DEFAULT,
            "style": str(style or "")[:300], "summary": summary, "pieces": pieces, "created": time.strftime("%Y-%m-%d %H:%M")}
    return save(pack)


def add_piece(pack: dict, name: str, request: str = "", category: str = "", size=None, variants: int | None = None,
              builtin: str | None = None, group: str = "") -> dict:
    if len(pack["pieces"]) >= MAX_PIECES:
        raise ValueError(t("pk_full", MAX_PIECES))
    p = _clean_piece({"name": name, "request": request or name, "category": category, "size": size, "variants": variants,
                      "builtin": builtin, "group": group}, {x["id"] for x in pack["pieces"]})
    if p is None:
        raise ValueError("piece needs a name")
    pack["pieces"].append(p)
    save(pack)
    return p


def remove_piece(pack: dict, pid: str) -> None:
    p = piece(pack, pid)
    pack["pieces"] = [x for x in pack["pieces"] if x["id"] != p["id"]]
    for f in p.get("files") or []:
        try:
            (folder_of(pack) / f).unlink()
        except OSError:
            pass
    save(pack)


# --- Parça üretimi -------------------------------------------------------------------------------

def _refs(pack: dict, p: dict, n: int = 2) -> list[dict]:
    """Tutarlılık için örnek: aynı kategoriden ve sonra diğerlerinden bitmiş parçaların tarifleri."""
    done = [x for x in pack["pieces"] if x["id"] != p["id"] and x.get("status") == DONE and x.get("blueprint")]
    done.sort(key=lambda x: (x.get("category") != p.get("category"), x.get("group") != p.get("group")))
    out = []
    for x in done[:n]:
        bp = {k: v for k, v in x["blueprint"].items() if k in ("name", "size", "materials", "vars", "layers", "tile", "frames")}
        out.append(bp)
    return out


def build_piece(pack: dict, pid: str, on_progress: Callable[[str], None] | None = None, cancel: claude_runner.Cancel | None = None,
                use_claude: bool = True, new_recipe: bool = False, new_seed: bool = False, bp: dict | None = None,
                effort: str = "low") -> dict:
    """Tek parçayı üretir ve kaydeder. bp verilirse (ör. MCP istemcisinden) o tarif kullanılır.
    Daha önce tarifi yazılmış parça yalnız yeniden çizilir (new_seed ile yeni çeşitler); new_recipe Claude'a baştan yazdırır."""
    p = piece(pack, pid)
    if new_seed:
        p["seed"] = random.randrange(10000)
    theme = pack.get("theme")
    p["warnings"] = []
    try:
        if p["category"] == "background":
            _build_background(pack, p)
        else:
            if bp is not None:
                clean, warn = blueprint.validate(bp)
                p["blueprint"], p["warnings"] = clean, warn
                p["builtin"] = None
            elif p.get("builtin") and not new_recipe:
                pass
            elif p.get("blueprint") and not new_recipe:
                pass
            else:
                if not use_claude:
                    raise RuntimeError(t("as_need_claude"))
                prompt = asset_prompts.piece_prompt(pack, p, _refs(pack, p))
                new_bp, _fr, problems, summary = asset_pipeline.write_blueprint(
                    p["request"], theme, p["seed"], on_progress, cancel, effort, prompt=prompt, size=p["size"])
                new_bp["name"] = "%s %s" % (pack["name"][:30], p["name"])
                new_bp.setdefault("tags", [])
                new_bp["tags"] = list(new_bp["tags"]) + [p["name"].lower(), pack["slug"]]
                p["blueprint"], p["warnings"], p["summary"] = blueprint.validate(new_bp)[0], problems, summary
                p["builtin"] = None
                library.save_blueprint(p["blueprint"], "%s / %s" % (pack["request"], p["request"]))
            _render_variants(pack, p)
        p["status"] = DONE
        p.pop("error", None)
    except claude_runner.ClaudeError as e:
        if str(e) == claude_runner.CANCELLED:
            raise
        p["status"], p["error"] = FAILED, str(e)[:300]
    except Exception as e:  # noqa: BLE001
        p["status"], p["error"] = FAILED, str(e)[:300]
    save(pack)
    return p


def _piece_dir(pack: dict, p: dict) -> Path:
    d = folder_of(pack) / "pieces" / p["group"]
    d.mkdir(parents=True, exist_ok=True)
    return d


def _clear_files(pack: dict, p: dict) -> None:
    for f in p.get("files") or []:
        try:
            (folder_of(pack) / f).unlink()
        except OSError:
            pass
    p["files"] = []


def _render_variants(pack: dict, p: dict) -> None:
    theme = pack.get("theme")
    _clear_files(pack, p)
    d = _piece_dir(pack, p)
    base = folder_of(pack)
    for v in range(p["variants"]):
        seed = p["seed"] + v * 101
        if p.get("builtin"):
            frames, info = library.make("builtin:" + p["builtin"], seed, theme, desc=p.get("request", ""))
            tile, ms = info["tile"], 120
        else:
            frames, warn = blueprint.render(p["blueprint"], seed, theme)
            tile, ms = p["blueprint"].get("tile", False), p["blueprint"].get("frame_ms", 120)
            if v == 0:
                p["warnings"] = list(p.get("warnings") or []) + warn
        stem = p["id"] if p["variants"] == 1 else "%s_%d" % (p["id"], v + 1)
        if len(frames) == 1:
            path = d / ("%s.png" % stem)
            frames[0].save(path)
            p["files"].append(str(path.relative_to(base)).replace("\\", "/"))
        else:
            for k, im in enumerate(frames):
                path = d / ("%s_f%d.png" % (stem, k))
                im.save(path)
                p["files"].append(str(path.relative_to(base)).replace("\\", "/"))
            big = [on_bg(im).resize((im.width * 6, im.height * 6), Image.NEAREST) for im in frames]
            g = d / ("%s.gif" % stem)
            big[0].save(g, save_all=True, append_images=big[1:], duration=ms, loop=0)
            p["files"].append(str(g.relative_to(base)).replace("\\", "/"))
        p["frames"] = len(frames)
        p["tile"] = bool(tile)
        p["frame_ms"] = ms


def _build_background(pack: dict, p: dict) -> None:
    _clear_files(pack, p)
    d = _piece_dir(pack, p) / p["id"]
    tm = asset_pipeline.detect_time(p.get("request", "") + " " + pack.get("request", ""))
    res = backgrounds.export(d, pack.get("theme"), p["seed"], tm, p["size"][0], p["size"][1])
    base = folder_of(pack)
    p["files"] = [str(f.relative_to(base)).replace("\\", "/") for f in sorted(d.glob("*.png"))] + \
                 [str((d / "background.json").relative_to(base)).replace("\\", "/")]
    p["frames"], p["tile"] = 1, False


def build_all(pack: dict, on_progress: Callable[[str], None] | None = None, cancel: claude_runner.Cancel | None = None,
              use_claude: bool = True, only_pending: bool = True, on_piece: Callable[[dict], None] | None = None,
              effort: str = "low") -> dict:
    """Bekleyen (ya da tüm) parçaları sırayla üretir; her parçadan sonra kaydeder, yarıda kesilirse kalanlar bekler.
    Hazır türler önce çizilir (anında), Claude isteyenler sonra; böylece ilk tarifler örnek olarak kullanılabilir."""
    todo = [p for p in pack["pieces"] if not only_pending or p.get("status") != DONE]
    todo.sort(key=lambda p: (not p.get("builtin") and p["category"] != "background", p["category"] != "tile"))
    for n, p in enumerate(todo, 1):
        if cancel is not None and cancel.event.is_set():
            raise claude_runner.ClaudeError(claude_runner.CANCELLED)
        asset_pipeline._progress(on_progress, t("pk_piece", n, len(todo), p["name"]))
        build_piece(pack, p["id"], on_progress, cancel, use_claude, effort=effort)
        if on_piece:
            on_piece(p)
    return pack


# --- Görüntüler ve dışa aktarma ------------------------------------------------------------------

def piece_images(pack: dict, p: dict) -> list[Image.Image]:
    """Parçanın her çeşidinin ilk karesi (önizleme için)."""
    base = folder_of(pack)
    out, seen = [], set()
    for f in p.get("files") or []:
        if not f.endswith(".png") or "/composite_x" in f:
            continue
        stem = f.rsplit("/", 1)[-1][:-4]
        if p["category"] == "background":
            if stem == "composite":
                out.append(Image.open(base / f).convert("RGBA"))
            continue
        if "_f" in stem and stem.rsplit("_f", 1)[1].isdigit():
            key = stem.rsplit("_f", 1)[0]
            if key in seen:
                continue
            seen.add(key)
        try:
            out.append(Image.open(base / f).convert("RGBA"))
        except OSError:
            continue
    return out


def preview_sheet(pack: dict, cell: int = 56, cols: int = 6, scale: int = 2) -> Image.Image:
    """Grup grup önizleme: her parça bir hücrede (karolar 2x2 döşenmiş, çeşitler küçük şerit), arka planlar en altta."""
    rows = []
    for p in pack["pieces"]:
        if p.get("status") != DONE or p["category"] == "background":
            continue
        imgs = piece_images(pack, p)
        if not imgs:
            continue
        if p.get("tile"):
            # çeşitler karışık döşenir: oyunda nasıl duracağını gösterir
            w, h = imgs[0].size
            tile = Image.new("RGBA", (w * 3, h * 3))
            rng = random.Random(p["id"])
            for yy in range(3):
                for xx in range(3):
                    tile.paste(rng.choice(imgs), (xx * w, yy * h))
            rows.append(tile)
        else:
            w = sum(i.width for i in imgs[:4]) + 2 * (len(imgs[:4]) - 1)
            strip = Image.new("RGBA", (w, max(i.height for i in imgs)), (0, 0, 0, 0))
            x = 0
            for i in imgs[:4]:
                strip.alpha_composite(i, (x, strip.height - i.height))
                x += i.width + 2
            rows.append(strip)
    n = max(1, len(rows))
    cols = min(cols, n)
    W = cols * cell
    bgs = [im for p in pack["pieces"] if p["category"] == "background" and p.get("status") == DONE for im in piece_images(pack, p)]
    bg_h = sum(int(b.height * W / b.width) for b in bgs)
    grid_h = ((len(rows) + cols - 1) // cols) * cell if rows else 0
    out = Image.new("RGBA", (W, max(cell, grid_h + bg_h)), (46, 52, 64, 255))
    for i, im in enumerate(rows):
        s = max(1, (cell - 4) // max(im.size))
        if max(im.size) > cell - 4:
            r = (cell - 4) / max(im.size)
            im = im.resize((max(1, int(im.width * r)), max(1, int(im.height * r))), Image.NEAREST)
        else:
            im = im.resize((im.width * s, im.height * s), Image.NEAREST)
        out.alpha_composite(im, ((i % cols) * cell + (cell - im.width) // 2, (i // cols) * cell + (cell - im.height) // 2))
    y = grid_h
    for b in bgs:
        h = int(b.height * W / b.width)
        out.alpha_composite(b.resize((W, h), Image.NEAREST), (0, y))
        y += h
    return on_bg(out).resize((out.width * scale, out.height * scale), Image.NEAREST)


def _atlas(entries: list[tuple[str, Image.Image]], pad: int = 2) -> tuple[Image.Image, dict]:
    """Basit raf yerleşimi: yüksekliğe göre sıralı satırlar; genişlik 2'nin kuvveti."""
    if not entries:
        return Image.new("RGBA", (1, 1)), {}
    area = sum((im.width + pad) * (im.height + pad) for _n, im in entries)
    W = 64
    while W * W < area * 1.3 or W < max(im.width for _n, im in entries) + pad:
        W *= 2
    order = sorted(entries, key=lambda e: (-e[1].height, e[0]))
    x = y = row_h = 0
    pos = {}
    for name, im in order:
        if x + im.width > W:
            x, y, row_h = 0, y + row_h + pad, 0
        pos[name] = (x, y, im)
        x += im.width + pad
        row_h = max(row_h, im.height)
    H = y + row_h
    H2 = 1
    while H2 < H:
        H2 *= 2
    sheet = Image.new("RGBA", (W, H2), (0, 0, 0, 0))
    frames = {}
    for name, (x, y, im) in pos.items():
        sheet.alpha_composite(im, (x, y))
        frames[name] = {"frame": {"x": x, "y": y, "w": im.width, "h": im.height}, "rotated": False, "trimmed": False,
                        "spriteSourceSize": {"x": 0, "y": 0, "w": im.width, "h": im.height},
                        "sourceSize": {"w": im.width, "h": im.height}}
    return sheet, frames


def export_pack(pack: dict, make_zip: bool = True) -> dict:
    """Atlas + atlas.json + önizleme + manifest + zip. Arka planlar atlasa girmez (ayrı katman dosyaları)."""
    base = folder_of(pack)
    entries = []
    for p in pack["pieces"]:
        if p.get("status") != DONE or p["category"] == "background":
            continue
        for f in p.get("files") or []:
            if f.endswith(".png"):
                entries.append((f[len("pieces/"):] if f.startswith("pieces/") else f, Image.open(base / f).convert("RGBA")))
    sheet, frames = _atlas(entries)
    sheet.save(base / "atlas.png")
    animations = {}
    for p in pack["pieces"]:
        if p.get("status") == DONE and (p.get("frames") or 1) > 1:
            names = sorted(n for n in frames if n.split("/")[-1].startswith(p["id"]) and "_f" in n)
            if names:
                animations[p["id"]] = names
    atlas = {"frames": frames, "animations": animations,
             "meta": {"app": "Movix", "version": "1.0", "image": "atlas.png", "format": "RGBA8888",
                      "size": {"w": sheet.width, "h": sheet.height}, "scale": "1", "pack": pack["name"], "theme": pack.get("theme")}}
    (base / "atlas.json").write_text(json.dumps(atlas, indent=1), encoding="utf-8")
    prev = preview_sheet(pack)
    prev.save(base / "preview.png")
    manifest = {"name": pack["name"], "theme": pack.get("theme"), "style": pack.get("style"), "summary": pack.get("summary"),
                "pieces": [{"id": p["id"], "name": p["name"], "group": p["group"], "category": p["category"], "size": p["size"],
                            "variants": p["variants"], "frames": p.get("frames", 1), "tile": p.get("tile", False),
                            "frame_ms": p.get("frame_ms"), "files": p.get("files") or []}
                           for p in pack["pieces"] if p.get("status") == DONE]}
    (base / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    (base / "README.txt").write_text(
        "%s\n%s\n\nGenerated with Movix. Pieces: pieces/<group>/. Texture atlas: atlas.png + atlas.json "
        "(TexturePacker JSON hash format; animations listed under 'animations'). Tiles are seamless; numbered files "
        "(_1, _2...) are variants to mix on maps. Backgrounds: pieces/background/, scroll each layer by camera_x * parallax "
        "(see background.json).\n" % (pack["name"], pack.get("summary") or ""), encoding="utf-8")
    out = {"folder": str(base), "atlas": str(base / "atlas.png"), "preview": str(base / "preview.png"), "count": len(entries)}
    if make_zip:
        z = root() / ("%s.zip" % pack["slug"])
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(base.rglob("*")):
                if f.is_file() and f.name != "pack.json":
                    zf.write(f, Path(pack["slug"]) / f.relative_to(base))
        out["zip"] = str(z)
    pack["exported"] = time.strftime("%Y-%m-%d %H:%M")
    save(pack)
    return out
