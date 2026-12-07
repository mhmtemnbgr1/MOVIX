"""Kullanıcının onay ve düzeltme notları: Movix penceresinde 👍 / ✏ ile yazılır, Claude sohbette MCP ile okur ve yanıtlar.

Uygulama kimseyi çağırmaz (API yok): not yalnızca bu dosyada saklanır. Claude get_feedback ile bekleyen notları alır,
düzeltip resolve_feedback ile kapatır; yanıtı pencerede görünür.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path

_lock = threading.Lock()
VERDICTS = ("ok", "fix")


def _file() -> Path:
    from . import config
    p = config.documents_dir() / "Movix" / "Feedback"
    p.mkdir(parents=True, exist_ok=True)
    return p / "feedback.json"


def _load() -> list[dict]:
    f = _file()
    if not f.exists():
        return []
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save(items: list[dict]) -> None:
    f = _file()
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def target_of(res: dict) -> dict:
    """Pencerede gösterilen sonuçtan notun hedefi: ne olduğu ve Claude'un onu nasıl yeniden çizeceği."""
    route = res.get("route") or "asset"
    if route == "char3d":
        return {"kind": "char3d", "id": res.get("name", ""), "label": res.get("name", ""),
                "how": "create_character3d with key %s (spec.json in its folder)" % res.get("name", "")}
    if route == "sound":
        return {"kind": "sound", "id": res.get("name", ""), "label": res.get("name", ""),
                "how": "create_%s with the same name (its recipe/song JSON is next to the WAV; check_sound re-checks it)"
                       % ("music" if res.get("kind") == "music" else "sound")}
    if route == "char2d":
        return {"kind": "char2d", "id": res.get("name", ""), "label": res.get("name", ""),
                "how": "get_character %s, then update_character" % res.get("name", "")}
    if route == "pack":
        return {"kind": "pack", "id": res.get("name", ""), "label": res.get("name", ""), "how": "pack_status / pack_set_piece"}
    if route == "background":
        return {"kind": "background", "id": res.get("name", ""), "label": res.get("name", ""), "theme": res.get("theme"),
                "how": "make_background / create_theme"}
    kid = res.get("kind_id") or res.get("name", "")
    return {"kind": "asset", "id": kid, "label": res.get("name", kid), "seed": res.get("seed", 0), "theme": res.get("theme"),
            "how": "get_blueprint %s, fix, create_blueprint with the same name" % kid if str(kid).startswith("bp:") else
            "render_asset %s" % kid}


def add(target: dict, verdict: str, note: str = "") -> dict:
    if verdict not in VERDICTS:
        raise ValueError("verdict must be ok or fix")
    item = {"id": uuid.uuid4().hex[:8], "time": time.strftime("%Y-%m-%d %H:%M"), "verdict": verdict,
            "note": note.strip()[:600], "target": target, "status": "done" if verdict == "ok" else "pending", "reply": ""}
    with _lock:
        items = _load()
        items.append(item)
        _save(items[-500:])
    return item


def pending() -> list[dict]:
    return [i for i in _load() if i.get("status") == "pending"]


def all_items(limit: int = 50) -> list[dict]:
    return _load()[-limit:]


def resolve(fid: str, reply: str = "", done: bool = True) -> dict | None:
    with _lock:
        items = _load()
        for i in items:
            if i["id"] == fid:
                i["reply"] = reply.strip()[:600]
                i["status"] = "done" if done else "pending"
                i["replied"] = time.strftime("%Y-%m-%d %H:%M")
                _save(items)
                return i
    return None


def liked(limit: int = 20) -> list[dict]:
    """Beğenilenler: Claude yeni işlerde bunları tarz örneği olarak kullanabilir."""
    return [i for i in _load() if i.get("verdict") == "ok"][-limit:]


def text(items: list[dict]) -> str:
    if not items:
        return "No feedback."
    lines = []
    for i in items:
        tg = i["target"]
        lines.append("[%s] %s %s | %s %s | note: %s | how to redo: %s%s" % (
            i["id"], i["time"], i["verdict"].upper(), tg.get("kind"), tg.get("id"), i["note"] or "-", tg.get("how", "-"),
            (" | reply: " + i["reply"]) if i.get("reply") else ""))
    return "\n".join(lines)
