"""Piksel karakter üretim hattı: istek -> Claude tarifi (JSON) -> doğrulama -> 4 yönlü iskeletli animasyonlar -> kayıt.

Arayüzden bağımsızdır. Blender gerekmez; Claude yalnızca tarifi yazar, çizim ve animasyon yerelde yapılır.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Callable

from . import claude_runner, config, i18n, pixel_prompts
from .i18n import t
from .pixel import designer
from .pixel.export import export
from .pixel.spec import validate

ANIMS = ["idle", "walk", "run", "jump", "attack", "hurt"]
DIRS = ["down", "up", "left", "right"]


def output_root() -> Path:
    p = config.documents_dir() / "Movix" / "Pixel"
    p.mkdir(parents=True, exist_ok=True)
    return p


def unique_folder(title: str) -> Path:
    base = output_root() / config.slug(title)
    p, n = base, 2
    while p.exists():
        p = Path("%s-%d" % (base, n))
        n += 1
    return p


def read_meta(folder: Path) -> dict | None:
    try:
        return json.loads((Path(folder) / "karakter.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def list_characters() -> list[dict]:
    out = []
    root = output_root()
    for d in sorted(root.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if d.is_dir() and not d.name.startswith("_"):
            meta = read_meta(d)
            if meta and meta.get("spec"):
                meta["folder"] = str(d)
                out.append(meta)
    return out


def load_frames(folder: Path) -> tuple[dict[str, list[Path]], dict[str, int]]:
    """{'walk_down': [png, ...], ...}, {'walk_down': kare süresi ms, ...}"""
    folder = Path(folder)
    try:
        rows = json.loads((folder / "sprite_sheet.json").read_text(encoding="utf-8"))["animations"]
    except (OSError, ValueError, KeyError):
        rows = {}
    files, ms = {}, {}
    for key, info in rows.items():
        found = sorted((folder / "frames").glob(key + "_[0-9]*.png"))
        if found:
            files[key] = found
            ms[key] = int(info.get("frame_ms", 120))
    return files, ms


def make_character(title: str, concept: str, on_progress: Callable[[str], None], cancel: claude_runner.Cancel | None = None,
                   refine: str | None = None, folder: Path | None = None, effort: str = "low", use_claude: bool = True,
                   spec: dict | None = None) -> dict:
    """Karakteri üretir (refine verilirse mevcut tarifi değiştirir; folder zorunlu). Döner: meta sözlüğü.

    Tarifi Claude yazar; Claude kullanılamıyorsa (giriş yok, kurulu değil, hata) bu bilgisayardaki yerel tasarımcı yazar.
    spec verilirse (ör. yerel öneriden) doğrudan o çizilir."""
    old: dict = {}
    if refine:
        if folder is None:
            raise ValueError(t("need_folder"))
        old = read_meta(folder) or {}
    reply: dict = {}
    if spec is None and use_claude:
        prompt = pixel_prompts.refine_prompt(old.get("spec") or {}, refine) if refine else pixel_prompts.spec_prompt(concept)
        on_progress(t("pix_writing_spec"))
        try:
            reply = claude_runner.ask_json(prompt, cancel, effort)
            raw = reply.get("spec") if isinstance(reply.get("spec"), dict) else reply
            spec, warnings = validate(raw)
            for w in warnings:
                on_progress(t("pix_fixed", w))
        except claude_runner.ClaudeError as e:
            if str(e) == claude_runner.CANCELLED:
                raise
            on_progress(t("pix_local_fallback", str(e)[:160]))
    if spec is None:
        on_progress(t("pix_local"))
        spec, _name = designer.design(refine or concept, base=old.get("spec") if refine else None)
    else:
        spec, _w = validate(spec)
    if cancel is not None and cancel.event.is_set():
        raise claude_runner.ClaudeError(claude_runner.CANCELLED)
    on_progress(t("pix_drawing"))
    summary = str(reply.get("summary") or "") or designer.describe(spec, i18n.get_lang())
    return save_character(spec, str(reply.get("name") or old.get("name") or title), folder=folder, title=title,
                          concept=concept, summary=summary, change=refine)


def save_character(spec: dict, name: str, folder: Path | None = None, title: str = "", concept: str = "",
                   summary: str = "", change: str | None = None) -> dict:
    """Doğrulanmış tarifi çizer, klasöre yazar ve meta bilgisini kaydeder (uygulama da MCP sunucusu da bunu kullanır)."""
    if folder is None:
        folder = unique_folder(title or name)
    old = read_meta(folder) or {}
    counts = export(spec, folder)
    now = time.strftime("%Y-%m-%d %H:%M")
    meta = {
        "title": old.get("title") or title or name,
        "concept": old.get("concept") or concept,
        "name": str(name or old.get("name") or title)[:60],
        "summary": str(summary).strip()[:400],
        "spec": spec,
        "animations": len(counts),
        "created": old.get("created") or now,
        "updated": now,
        "history": (old.get("history") or []) + ([change] if change else []),
    }
    (Path(folder) / "karakter.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    meta["folder"] = str(folder)
    return meta


def find_character(key: str) -> dict | None:
    """Klasör adı ya da karakter adıyla (büyük/küçük harf fark etmez) kayıtlı karakteri bulur."""
    key = str(key or "").strip()
    if not key:
        return None
    k = key.lower()
    slug = config.slug(key)
    for m in list_characters():
        if Path(m["folder"]).name in (key, slug) or str(m.get("name", "")).lower() == k or str(m.get("title", "")).lower() == k:
            return m
    return None


def open_path(path: Path) -> None:
    if hasattr(os, "startfile"):
        os.startfile(str(path))  # noqa: S606
