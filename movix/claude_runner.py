"""Eski Claude Code CLI köprüsü. Kapalıdır (CLI_DISABLED): Movix Claude'u kendisi çağırmaz."""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable

from . import config
from .i18n import t

CANCELLED = "cancelled"  # içsel işaret; arayüz kendi dilinde gösterir
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


class ClaudeError(RuntimeError):
    pass


class Cancel:
    """İptal bayrağı + çalışan süreç."""

    def __init__(self) -> None:
        self.event = threading.Event()
        self.proc: subprocess.Popen | None = None

    def set(self) -> None:
        self.event.set()
        if self.proc is not None:
            _kill(self.proc)


def _kill(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == "win32":  # alt süreçler (MCP sunucusu) de kapansın
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, creationflags=CREATE_NO_WINDOW)
    else:
        proc.kill()


def _workdir() -> str:
    d = Path(tempfile.gettempdir()) / "movix_claude"
    d.mkdir(exist_ok=True)
    return str(d)


# API/CLI kullanımı kapalı: Movix Claude'u hiç çağırmaz (para harcamaz). Çizimi Claude sohbeti MCP araçlarıyla yapar.
CLI_DISABLED = True


def _run(args: list[str], prompt: str, timeout: float, cancel: Cancel | None, on_line: Callable[[str], None] | None = None, env: dict | None = None,
         stop: Callable[[], bool] | None = None) -> list[str]:
    if CLI_DISABLED:
        raise ClaudeError(t("claude_mcp_log"))
    exe = config.find_claude()
    if not exe:
        raise ClaudeError(t("runner_not_found"))
    proc = subprocess.Popen([exe] + args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", cwd=_workdir(), env=env, creationflags=CREATE_NO_WINDOW)
    if cancel is not None:
        cancel.proc = proc
    lines: "queue.Queue[str | None]" = queue.Queue()

    def reader() -> None:
        assert proc.stdout is not None
        for ln in proc.stdout:
            lines.put(ln)
        lines.put(None)

    threading.Thread(target=reader, daemon=True).start()
    try:
        assert proc.stdin is not None
        proc.stdin.write(prompt)
        proc.stdin.close()
    except OSError:
        pass
    out: list[str] = []
    started = time.time()
    done = False
    while not done:
        if cancel is not None and cancel.event.is_set():
            _kill(proc)
            raise ClaudeError(CANCELLED)
        if time.time() - started > timeout:
            _kill(proc)
            raise ClaudeError(t("runner_timeout", int(timeout / 60)))
        if stop is not None and stop():  # bütçe doldu: hata değil, mevcut sahneyle devam edilir
            _kill(proc)
            break
        try:
            ln = lines.get(timeout=0.2)
        except queue.Empty:
            continue
        if ln is None:
            done = True
        else:
            out.append(ln)
            if on_line is not None:
                on_line(ln)
    proc.wait()
    return out


def extract_json(text: str) -> dict:
    """Metindeki ilk dengeli JSON nesnesini okur (kod çiti ya da ek yazı olsa da)."""
    start = text.find("{")
    while start != -1:
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        obj = json.loads(text[start:i + 1])
                        if isinstance(obj, dict):
                            return obj
                    except ValueError:
                        pass
                    break
        start = text.find("{", start + 1)
    raise ClaudeError("Claude'dan okunabilir cevap gelmedi.")


def logged_in(timeout: float = 25.0) -> bool:
    """Claude Code CLI kurulu ve giriş yapılmış mı? (claude auth status)"""
    if CLI_DISABLED:
        return False
    exe = config.find_claude()
    if not exe:
        return False
    try:
        out = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=timeout, creationflags=CREATE_NO_WINDOW)
        return bool(json.loads(out.stdout or "{}").get("loggedIn"))
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def ask(prompt: str, cancel: Cancel | None = None, effort: str = "low", timeout: float = 180.0) -> str:
    """Araçsız tek soru: Claude'un cevap metnini döndürür."""
    out = _run(["-p", "--tools", "", "--output-format", "json", "--no-session-persistence", "--setting-sources", "project", "--effort", effort],
               prompt, timeout, cancel)
    raw = "".join(out)
    try:
        envelope = json.loads(raw)
    except ValueError:
        return raw
    text = str(envelope.get("result", ""))
    if envelope.get("is_error"):
        if "log in" in text.lower() or "logged in" in text.lower() or "/login" in text.lower():
            raise ClaudeError(t("runner_login"))
        raise ClaudeError(text or t("runner_error"))
    return text


def ask_json(prompt: str, cancel: Cancel | None = None, effort: str = "low") -> dict:
    """ask() + JSON nesnesi okuma; biçim bozuksa bir kez daha sorar."""
    last: Exception | None = None
    for attempt in range(2):
        p = prompt if not attempt else prompt + "\n\nIMPORTANT: your previous reply could not be parsed. Reply with ONLY the JSON object, nothing else."
        try:
            return extract_json(ask(p, cancel, effort))
        except ClaudeError as e:
            if str(e) == CANCELLED:
                raise
            last = e
    assert last is not None
    raise last
