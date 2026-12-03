"""Asset üretim hattı: serbest istek -> doğru üreticiye yönlendirme -> çizim -> kayıt.

    "karlı çam ağacı"          -> hazır tür (builtin:tree) + kış teması          (anında, Claude gerekmez)
    "kristal lamba"            -> Claude tarif yazar -> kütüphaneye yeni tür olur  (sonra her tohumla yeni çeşit)
    "gece çöl arka planı"      -> parallax arka plan (katmanlar + birleşik resim)
    "korku temalı asset paketi" -> tema + 6-10 asset + arka plan, tek klasörde
    "kırmızı ejderha"          -> karakter/hayvan: karakter hattına yönlendirilir (route = "character")

Arayüzden bağımsızdır; uygulama, MCP sunucusu ve testler bunu kullanır.
"""
from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Callable

from PIL import Image

from . import asset_prompts, claude_runner, config, i18n
from .i18n import t
from .pixel import assets, backgrounds, blueprint, library, themes
from .pixel.canvas import on_bg

BG_WORDS = ("arka plan", "arkaplan", "background", "manzara", "landscape", "parallax", "gökyüzü", "skybox", "backdrop")
PACK_STEMS = ("paket", "pack", "tileset", "koleksiyon", "collection")
PACK_EXACT = ("set", "seti", "kit")
CHAR_STEMS = ("karakter", "character", "hayvan", "animal")
CHAR_EXACT = ("npc",)
# hayvan adı geçse de nesne olan istekler: "baykuş heykeli", "kurt postu", "tavuk kafesi"
OBJECT_STEMS = ("heykel", "statue", "oyuncak", "toy", "tablo", "painting", "resim", "ikon", "icon", "figür", "kemik", "bone",
                "post", "deri", "yuva", "nest", "kafes", "cage", "yem", "araba", "cart", "kart", "card", "maske", "mask",
                "bayrak", "flag", "tabela", "sign", "simge", "logo", "rozet", "badge", "kafatası", "skull", "boynuz", "horn",
                "kulübe", "kennel", "tasma", "collar", "kase", "bowl", "yatağı", "bed", "ahır", "barn", "kümes", "coop",
                "tüy", "feather", "pençe", "claw", "yumurta", "egg", "robot", "mekanik", "mechanical")
TIME_WORDS = {"night": ("gece", "night", "karanlık", "dark"), "dusk": ("akşam", "gün batımı", "günbatımı", "dusk", "sunset", "alacakaranlık")}
MIN_PIXELS = 12


def _species_words() -> set[str]:
    from .pixel.animals import SPECIES_NAMES
    return {w for tr, en in SPECIES_NAMES.values() for w in (tr, en)}


def detect_route(text: str) -> str:
    """'pack' | 'background' | 'character' | 'asset'. Karakter yalnız açıkça istenince (karakter, hayvan, tür adı)."""
    from .pixel.designer import _lower, _words
    low = " " + _lower(str(text or "")) + " "
    toks = _words(str(text or ""))
    stem = lambda stems: any(tk.startswith(s) for tk in toks for s in stems)  # noqa: E731
    if stem(PACK_STEMS) or any(tk in PACK_EXACT for tk in toks):
        return "pack"
    if any(w in low for w in BG_WORDS):
        return "background"
    species = _species_words()
    if stem(OBJECT_STEMS):
        return "asset"
    # "kurt" / "kurdu", "kedi" / "kedisi": 4+ harfli adlar ekli de eşleşir, kısa adlar ("at") yalnız tam
    if stem(CHAR_STEMS) or any(tk in CHAR_EXACT or (tk in species and (len(tk) >= 3 or len(toks) == 1)) or any(len(sp) >= 4 and tk.startswith(sp) for sp in species)
                               for tk in toks):
        return "character"
    return "asset"


def detect_time(text: str) -> str:
    low = str(text or "").lower()
    for k, words in TIME_WORDS.items():
        if any(w in low for w in words):
            return k
    return "day"


def _progress(cb, msg):
    if cb:
        cb(msg)


def generate(request: str, theme: str | None = None, seed: int | None = None, on_progress: Callable[[str], None] | None = None,
             cancel: claude_runner.Cancel | None = None, use_claude: bool = True, route: str | None = None,
             force_new: bool = False, effort: str = "low") -> dict:
    """İsteği uygun üreticiyle karşılar. Döner: {'route', 'kind_id', 'name', 'frames', 'files', 'theme', 'seed', ...}.
    route verilmezse metinden bulunur. force_new: kütüphanede benzeri olsa da Claude'a yeni tarif yazdırır."""
    request = str(request or "").strip()
    theme = theme or themes.from_text(request)
    seed = random.randrange(10000) if seed is None else int(seed)
    route = route or detect_route(request)
    if route == "character":
        return {"route": "character", "request": request}
    if route == "background":
        return make_background(request, theme, seed)
    if route == "pack":
        return make_pack(request, theme, seed, on_progress, cancel, use_claude, effort)
    hit = None if force_new else library.find(request)
    if hit is not None:
        _progress(on_progress, t("as_found", hit["name"]))
        return render_kind(hit["id"], seed, theme, desc=request)
    if not use_claude:
        raise RuntimeError(t("as_need_claude"))
    return create_with_claude(request, theme, seed, on_progress, cancel, effort)


def render_kind(kind_id: str, seed: int = 0, theme: str | None = None, desc: str = "", folder: Path | None = None) -> dict:
    frames, info = library.make(kind_id, seed, theme, desc=desc)
    name = "%s-%s-%d" % (config.slug(info["name"]), theme or "x", seed)
    files = library.save_output(frames, name, folder, info["tile"], info["frame_ms"])
    return {"route": "asset", "kind_id": kind_id, "name": info["name"], "frames": frames, "files": files, "theme": theme,
            "seed": seed, "tile": info["tile"], "frame_ms": info["frame_ms"], "warnings": info["warnings"],
            "options": info["options"]}


def _pixels(frames: list[Image.Image]) -> int:
    im = frames[0]
    return im.width * im.height - im.getchannel("A").histogram()[0]


def write_blueprint(request: str, theme, seed: int, on_progress=None, cancel=None, effort: str = "low",
                    prompt: str | None = None, size: list | None = None) -> tuple[dict, list[Image.Image], list[str], str]:
    """Claude'a tarif yazdırır ve çizer; sorun varsa bir kez onartır. Döner: (tarif, kareler, uyarılar, özet).
    prompt: hazır yönerge (paket parçaları bağlamla birlikte gelir); size: istenen boyut (uymazsa onarım ister)."""
    _progress(on_progress, t("as_writing"))
    reply = claude_runner.ask_json(prompt or asset_prompts.blueprint_prompt(request, theme), cancel, effort)
    bp = reply.get("blueprint") if isinstance(reply.get("blueprint"), dict) else reply
    summary = str(reply.get("summary") or "")
    frames, problems = _try(bp, seed, theme, size)
    if problems:
        _progress(on_progress, t("as_repair", "; ".join(problems)[:200]))
        try:
            reply2 = claude_runner.ask_json(asset_prompts.repair_prompt(request, bp, problems), cancel, effort)
            bp2 = reply2.get("blueprint") if isinstance(reply2.get("blueprint"), dict) else reply2
            frames2, problems2 = _try(bp2, seed, theme, size)
            if frames2 is not None and (frames is None or len(problems2) < len(problems)):
                bp, frames, problems = bp2, frames2, problems2
                summary = str(reply2.get("summary") or summary)
        except claude_runner.ClaudeError as e:
            if str(e) == claude_runner.CANCELLED:
                raise
    if frames is None:
        raise RuntimeError(t("as_failed", "; ".join(problems)[:300]))
    bp.setdefault("description", summary or request)
    return bp, frames, problems, summary


def create_with_claude(request: str, theme: str | None, seed: int, on_progress=None, cancel=None, effort: str = "low") -> dict:
    """Listede olmayan bir istek: Claude tarif yazar ve kütüphaneye yeni tür olarak kaydeder."""
    bp, _frames, problems, summary = write_blueprint(request, theme, seed, on_progress, cancel, effort)
    kind_id = library.save_blueprint(bp, request)
    _progress(on_progress, t("as_saved_kind", bp.get("name", kind_id)))
    out = render_kind(kind_id, seed, theme)
    out.update({"summary": summary, "new_kind": True, "warnings": problems})
    return out


def _try(bp, seed, theme, size: list | None = None) -> tuple[list[Image.Image] | None, list[str]]:
    try:
        frames, warn = blueprint.render(bp, seed, theme)
    except Exception as e:  # noqa: BLE001
        return None, [str(e)]
    if size and list(bp.get("size") or []) != list(size):
        warn = warn + ["size must be exactly %s for this pack (got %s)" % (list(size), bp.get("size"))]
    if _pixels(frames) < MIN_PIXELS:
        return None, warn + ["the result is almost empty (%d visible pixels)" % _pixels(frames)]
    # bir tohum daha: değişkenler başka değer alınca bozulan tarifleri yakala
    try:
        blueprint.render(bp, seed + 7919, theme)
    except Exception as e:  # noqa: BLE001
        warn = warn + ["another seed fails: %s" % e]
    return frames, warn


def make_background(request: str = "", theme: str | None = None, seed: int = 0, time: str | None = None,
                    width: int = 320, height: int = 180, folder: Path | None = None) -> dict:
    theme = theme or themes.from_text(request) or themes.DEFAULT
    time = time or detect_time(request)
    folder = folder or library.output_dir() / "_arka_planlar" / ("%s-%s-%d" % (theme if isinstance(theme, str) else "ozel", time, seed))
    res = backgrounds.export(folder, theme, seed, time, width, height)
    comp = Image.open(res["composite"]).convert("RGBA")
    return {"route": "background", "kind_id": "background", "name": "%s %s" % (themes.label(theme, i18n.get_lang()) if isinstance(theme, str) else "", time),
            "frames": [comp], "files": {"png": res["composite"], "folder": res["folder"]}, "theme": theme, "seed": seed,
            "tile": False, "frame_ms": 120, "warnings": [], "time": time}


def make_pack(request: str, theme: str | None, seed: int, on_progress=None, cancel=None, use_claude: bool = True,
              effort: str = "low", count: int = 12) -> dict:
    """Tek seferde paket: planla, tüm parçaları sırayla üret, dışa aktar. (Parça parça kontrol için movix.pack.)"""
    from . import pack as packs
    pk = packs.plan_pack(request, theme, count, on_progress, cancel, use_claude, effort)
    packs.build_all(pk, on_progress, cancel, use_claude, effort=effort)
    out = packs.export_pack(pk)
    sheet = Image.open(out["preview"]).convert("RGBA")
    done, total = packs.progress(pk)
    return {"route": "pack", "kind_id": "pack", "name": pk["name"], "frames": [sheet], "files": {"png": out["preview"],
            "folder": out["folder"], "zip": out.get("zip")}, "theme": pk["theme"], "seed": seed, "tile": False, "frame_ms": 120,
            "warnings": [p.get("error") for p in pk["pieces"] if p.get("error")], "summary": pk.get("summary", ""),
            "items": [p for p in pk["pieces"] if p.get("status") == "done"], "pack": pk, "progress": (done, total)}


def contact_sheet(results: list[dict], cell: int = 64, cols: int = 5, scale: int = 2) -> Image.Image:
    """Paket önizlemesi: her asset bir hücrede (karolar 2x2 döşenmiş), arka plan en altta tam genişlikte."""
    tiles = [r for r in results if r.get("route") != "background"]
    bgs = [r for r in results if r.get("route") == "background"]
    rows = max(1, (len(tiles) + cols - 1) // cols)
    W = cols * cell
    bg_h = sum(int(b["frames"][0].height * W / b["frames"][0].width) for b in bgs)
    out = Image.new("RGBA", (W, rows * cell + bg_h), (46, 52, 64, 255))
    for i, r in enumerate(tiles):
        im = r["frames"][0]
        if r.get("tile"):
            im = assets.tile_preview(im, 2)
        s = max(1, min(4, (cell - 6) // max(im.size)))
        im = im.resize((im.width * s, im.height * s), Image.NEAREST)
        x = (i % cols) * cell + (cell - im.width) // 2
        y = (i // cols) * cell + (cell - im.height) // 2
        out.alpha_composite(im, (x, y))
    y = rows * cell
    for b in bgs:
        im = b["frames"][0]
        h = int(im.height * W / im.width)
        out.alpha_composite(im.resize((W, h), Image.NEAREST).convert("RGBA"), (0, y))
        y += h
    return on_bg(out).resize((out.width * scale, out.height * scale), Image.NEAREST)


def preview(result: dict, box: int = 192) -> Image.Image:
    """Arayüz için büyütülmüş önizleme (karo 3x3, animasyonda ilk kare)."""
    im = result["frames"][0]
    if result.get("tile"):
        im = assets.tile_preview(im, 3)
    s = max(1, box // max(im.size))
    if s == 1 and max(im.size) > box:
        r = box / max(im.size)
        return on_bg(im).resize((max(1, int(im.width * r)), max(1, int(im.height * r))), Image.NEAREST)
    return on_bg(im).resize((im.width * s, im.height * s), Image.NEAREST)

