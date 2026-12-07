"""Movix 2 penceresi (Tkinter). Claude sohbette MCP araçlarıyla çizer, sonuçlar burada canlı görünür; beğen/düzelt notları Claude'a gider.

Sayfalar: Canlı (son çizim + geçmiş + başlangıç rehberi), Kütüphane (kayıtlı türleri yeniden çiz, renk ailesi önizle),
Karakterler (8 yönlü Blender karakterleri ve hızlı 4 yönlü karakterler), Paketler, Notlar. Uygulama hiçbir yapay zekâ modelini çağırmaz.
"""
from __future__ import annotations

import json
import queue
import random
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

from . import asset_pipeline, audio, feedback, i18n, pixel_mcp
from . import pack as packs
from . import pixel_pipeline as pipeline
from .i18n import t
from .pixel import library, recolor, themes
from .pixel.canvas import on_bg

try:
    import winsound   # Windows'ta WAV çalma (standart kütüphane)
except ImportError:   # pragma: no cover
    winsound = None

PAL = {"bg": "#0c0f16", "panel": "#141823", "panel2": "#1b2130", "panel3": "#232a3b", "border": "#262d3e", "text": "#e8ebf2",
       "dim": "#8a93a8", "accent": "#7c9cff", "accent_hi": "#9bb2ff", "accent_bg": "#20294a", "on_accent": "#0b0f1a",
       "ok": "#4cc38a", "bad": "#ef5b5b", "warn": "#e8b64c"}
FONT = ("Segoe UI", 10)
FONT_B = ("Segoe UI", 10, "bold")
FONT_H = ("Segoe UI Semibold", 17)
FONT_T = ("Segoe UI Semibold", 12)
FONT_S = ("Segoe UI", 9)
FONT_SB = ("Segoe UI Semibold", 9)
FONT_NAV = ("Segoe UI Semibold", 11)
FONT_MONO = ("Consolas", 9)

PAGES = [("live", "◉"), ("library", "▦"), ("chars", "☻"), ("sounds", "♪"), ("packs", "▤"), ("notes", "✎")]
DIRS3 = ["right", "front_right", "front", "front_left", "left", "back_left", "back", "back_right"]
ARROW3 = {"right": "→", "front_right": "↘", "front": "↓", "front_left": "↙", "left": "←", "back_left": "↖", "back": "↑", "back_right": "↗"}
GRID3 = ["back_left", "back", "back_right", "left", "right", "front_left", "front", "front_right"]  # 8 yön pusula düzeninde (ortası boş)
HISTORY_MAX = 16
MOOD_NAMES = {"epic_menu": ("Destansı menü (orkestra)", "Epic menu (orchestra)"), "epic_battle": ("Destansı savaş (orkestra)", "Epic battle (orchestra)"),
              "emotional_piano": ("Duygusal piyano", "Emotional piano"), "acoustic_town": ("Kasaba (akustik gitar)", "Town (acoustic guitar)"),
              "rock_battle": ("Savaş (rock)", "Battle (rock)"), "victory_epic": ("Zafer (orkestra, kısa)", "Victory (orchestra, jingle)"),
              "game_over_piano": ("Oyun bitti (piyano, kısa)", "Game over (piano, jingle)"),
              "menu_calm": ("Sakin menü (retro)", "Calm menu (retro)"), "menu_epic": ("Destansı menü (retro)", "Epic menu (retro)"),
              "battle": ("Savaş (retro)", "Battle (retro)"), "boss": ("Boss (retro)", "Boss (retro)"), "dungeon": ("Zindan (retro)", "Dungeon (retro)"),
              "town": ("Kasaba (retro)", "Town (retro)"), "overworld": ("Dünya haritası (retro)", "Overworld (retro)"),
              "victory": ("Zafer (retro, kısa)", "Victory (retro, jingle)"), "game_over": ("Oyun bitti (retro, kısa)", "Game over (retro, jingle)"),
              "music": ("Müzik", "Music")}


# --- Yardımcılar ---------------------------------------------------------------------------------------------------

def fit(im: Image.Image, w: int, h: int) -> Image.Image:
    """Piksel görüntüyü kutuya sığdırır: büyütürken tam sayı katı (keskin kalır)."""
    im = im.convert("RGBA")
    s = min(w / im.width, h / im.height)
    if s >= 1:
        s = int(s)
        return im.resize((im.width * s, im.height * s), Image.NEAREST)
    return im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), Image.NEAREST)


def prepared_frames(res: dict, box: int) -> list[Image.Image]:
    """Asset sonucunun her karesi önizleme biçiminde (karo 3x3, zeminli)."""
    return [asset_pipeline.preview(dict(res, frames=[f]), box) for f in res["frames"]]


def connect_command() -> str:
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").exists():
        exe = exe.parent / "python.exe"
    root = Path(__file__).resolve().parent.parent
    return 'claude mcp add movix --scope user -e "PYTHONPATH=%s" -- "%s" -m movix.pixel_mcp --stdio' % (root, exe)


def desktop_config() -> str:
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").exists():
        exe = exe.parent / "python.exe"
    root = Path(__file__).resolve().parent.parent
    return json.dumps({"mcpServers": {"movix": {"command": str(exe), "args": ["-m", "movix.pixel_mcp", "--stdio"],
                                                "env": {"PYTHONPATH": str(root)}}}}, indent=2)


def char3d_anims(folder: Path) -> list[str]:
    """Klasördeki 8 yönlü sheet adları (ör. Idle_Loop_32): önce bekleme ve yürüme."""
    stems = [p.name[:-len("_three_quarter.json")] for p in folder.glob("*_three_quarter.json")]
    order = ("idle", "walk", "run")
    return sorted(stems, key=lambda s: (next((i for i, w in enumerate(order) if s.lower().startswith(w)), 9), s))


def anim_label(stem: str) -> str:
    head, _, tail = stem.rpartition("_")
    return (head if tail.isdigit() else stem).replace("_", " ")


def char3d_frames(folder: Path, stem: str, direction: str) -> tuple[list[Image.Image], int]:
    js = folder / (stem + "_three_quarter.json")
    info = json.loads(js.read_text(encoding="utf-8"))
    im = Image.open(js.with_suffix(".png")).convert("RGBA")
    fw, fh = info["frame_size"]
    dirs = info.get("directions") or DIRS3
    row = dirs.index(direction) if direction in dirs else 0
    frames = [im.crop((i * fw, row * fh, (i + 1) * fw, (row + 1) * fh)) for i in range(int(info["frames"]))]
    durs = info.get("durations") or []
    ms = int(1000 * (sum(durs) / len(durs))) if durs else int(1000 / max(1.0, float(info.get("fps") or 8)))
    return frames, max(40, ms)


def list_chars3d() -> list[dict]:
    from . import blender3d
    root = blender3d.characters_root()
    if not root.exists():
        return []
    found: dict[Path, float] = {}
    for js in root.rglob("*_three_quarter.json"):
        found[js.parent] = max(found.get(js.parent, 0.0), js.stat().st_mtime)
    return [{"kind": "3d", "key": d.relative_to(root).as_posix(), "folder": d}
            for d, _m in sorted(found.items(), key=lambda kv: kv[1], reverse=True)]


# --- Bileşenler ----------------------------------------------------------------------------------------------------

class ScrollFrame(tk.Frame):
    """Dikey kaydırılabilir alan: içerik sığmazsa kaydırma çubuğu çıkar, fare tekerleği çalışır."""

    def __init__(self, master: tk.Misc, bg: str) -> None:
        super().__init__(master, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview, style="Dark.Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner.bind("<Configure>", lambda _e: self._sync())
        self.canvas.bind("<Configure>", self._on_canvas)
        self.winfo_toplevel().bind_all("<MouseWheel>", self._on_wheel, add="+")

    def _on_canvas(self, e: tk.Event) -> None:
        self.canvas.itemconfigure(self._win, width=e.width)
        self._sync()

    def _sync(self) -> None:
        try:
            self.canvas.configure(scrollregion=self.canvas.bbox("all"))
            need = self.inner.winfo_reqheight() > self.canvas.winfo_height() + 1
            if need and not self.bar.winfo_ismapped():
                self.bar.pack(side="right", fill="y", before=self.canvas)
            elif not need and self.bar.winfo_ismapped():
                self.bar.pack_forget()
                self.canvas.yview_moveto(0)
        except tk.TclError:
            pass

    def _inside(self, x: int, y: int) -> bool:
        w = self.winfo_containing(x, y)
        while w is not None:
            if w is self:
                return True
            w = w.master
        return False

    def _on_wheel(self, e: tk.Event) -> None:
        try:
            if self.bar.winfo_ismapped() and self._inside(e.x_root, e.y_root):
                self.canvas.yview_scroll(int(-e.delta / 120) * 3, "units")
        except (tk.TclError, KeyError):  # dil değişince eski panel yok edilmiş olabilir
            pass


class Player(tk.Canvas):
    """Kareleri döngüde oynatan ya da tek görüntü gösteren tuval."""

    def __init__(self, master: tk.Misc, w: int, h: int, bg: str = PAL["panel2"]) -> None:
        super().__init__(master, width=w, height=h, bg=bg, highlightthickness=0, bd=0)
        self.w, self.h = w, h
        self._imgs: list = []
        self._ms = 120
        self._i = 0
        self._job: str | None = None
        self._item = self.create_image(w // 2, h // 2)
        self._text = self.create_text(w // 2, h // 2, text="", fill=PAL["dim"], font=FONT_S, width=max(60, w - 30), justify="center")
        self.bind("<Destroy>", lambda _e: self.stop())

    def show(self, images: list[Image.Image], ms: int = 120, prepared: bool = False) -> None:
        self.stop()
        self._imgs = [ImageTk.PhotoImage(im if prepared else fit(im, self.w - 8, self.h - 8)) for im in images]
        self._ms = max(40, int(ms or 120))
        self._i = 0
        self.itemconfig(self._text, text="")
        self._tick()

    def message(self, text: str) -> None:
        self.stop()
        self._imgs = []
        self.itemconfig(self._item, image="")
        self.itemconfig(self._text, text=text)

    def stop(self) -> None:
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def _tick(self) -> None:
        if not self._imgs:
            return
        try:
            self.itemconfig(self._item, image=self._imgs[self._i % len(self._imgs)])
        except tk.TclError:
            return
        self._i += 1
        if len(self._imgs) > 1:
            self._job = self.after(self._ms, self._tick)


class Placeholder(tk.Entry):
    """Gri yer tutucu metinli tek satır giriş."""

    def __init__(self, master: tk.Misc, placeholder: str, bg: str = PAL["panel3"], **kw) -> None:
        super().__init__(master, bg=bg, fg=PAL["dim"], insertbackground=PAL["text"], relief="flat", bd=0, highlightthickness=1,
                         highlightbackground=PAL["border"], highlightcolor=PAL["accent"], **kw)
        self.ph = placeholder
        self._empty = True
        self.insert(0, placeholder)
        self.bind("<FocusIn>", self._in)
        self.bind("<FocusOut>", self._out)

    def _in(self, _e=None) -> None:
        if self._empty:
            self.delete(0, "end")
            self.config(fg=PAL["text"])
            self._empty = False

    def _out(self, _e=None) -> None:
        if not super().get().strip():
            self.delete(0, "end")
            self.insert(0, self.ph)
            self.config(fg=PAL["dim"])
            self._empty = True

    def value(self) -> str:
        return "" if self._empty else super().get().strip()

    def clear(self) -> None:
        self.delete(0, "end")
        if self.focus_get() is not self:
            self._empty = False
            self._out()


class FeedbackBar(tk.Frame):
    """Gösterilen sonuç için 👍 / ✏ notu: dosyaya yazılır, Claude sohbette get_feedback ile okur."""

    def __init__(self, master: tk.Misc, app: "App", get_res, bg: str = PAL["panel"]) -> None:
        super().__init__(master, bg=bg)
        self.app, self.get_res = app, get_res
        tk.Label(self, text=t("fb_title"), bg=bg, fg=PAL["dim"], font=FONT_SB, anchor="w").pack(fill="x")
        row = tk.Frame(self, bg=bg)
        row.pack(fill="x", pady=(4, 0))
        self.note = Placeholder(row, t("fb_note_ph"), font=FONT_S)
        self.note.pack(side="left", fill="x", expand=True, ipady=5)
        self.note.bind("<Return>", lambda _e: self.send("fix" if self.note.value() else "ok"))
        app._btn(row, t("fb_like"), lambda: self.send("ok"), small=True).pack(side="left", padx=(6, 0))
        app._btn(row, t("fb_fix"), lambda: self.send("fix"), small=True).pack(side="left", padx=(6, 0))
        self.msg = tk.Label(self, text="", bg=bg, fg=PAL["dim"], font=FONT_S, anchor="w", justify="left")
        self.msg.pack(fill="x", pady=(4, 0))

    def send(self, verdict: str) -> None:
        res = self.get_res()
        if not res:
            self.msg.config(text=t("fb_nothing"), fg=PAL["warn"])
            return
        note = self.note.value()
        if verdict == "fix" and not note:
            self.msg.config(text=t("fb_need_note"), fg=PAL["warn"])
            self.note.focus_set()
            return
        item = feedback.add(feedback.target_of(res), verdict, note)
        self.note.clear()
        text = t("fb_saved_ok" if verdict == "ok" else "fb_saved_fix", item["target"]["label"])
        self.msg.config(text=text, fg=PAL["ok"])
        self.app._log(text, "ok")
        self.app._notes_changed()


# --- Pencere -------------------------------------------------------------------------------------------------------

class App(tk.Tk):
    def __init__(self, boot: bool = True) -> None:
        super().__init__()
        self.title("Movix")
        self.configure(bg=PAL["bg"])
        here = Path(__file__).parent / "assets"
        try:
            if sys.platform == "win32":
                import ctypes  # görev çubuğunda python.exe yerine kendi simgesi görünsün
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("movix.app")
                self.iconbitmap(default=str(here / "icon.ico"))
            self._icon = tk.PhotoImage(file=str(here / "icon.png")).subsample(4, 4)
            self.iconphoto(True, self._icon)
        except (tk.TclError, OSError):
            pass
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.compact = sw < 1500 or sh < 900
        w, h = min(1320, int(sw * 0.94)), min(860, int(sh * 0.9))
        self.geometry("%dx%d+%d+%d" % (w, h, (sw - w) // 2, max(0, (sh - h) // 2 - 20)))
        self.minsize(min(1080, w), min(640, h))
        self.q: "queue.Queue" = queue.Queue()
        self.busy = False
        self.mcp_server = None
        self.page = "live"
        self.history: list[dict] = []
        self.live_res: dict | None = None
        self.live_anim: str | None = None
        self.live_dir = "front"
        self.lib_res: dict | None = None
        self.lib_base: dict | None = None
        self.lib_last: dict | None = None
        self.char_sel: dict | None = None
        self.char_anim: str | None = None
        self.pack_cur: dict | None = None
        self.claude_last: tuple[str, str] | None = None
        self.unseen: set[str] = set()
        self.log_open = False
        self._log_entries: list = []
        self._style()
        self._build()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(50, self._pump)
        if boot:
            self.after(200, self._boot)

    # --- Stil ve ortak parçalar -------------------------------------------------------------------------------------

    def _style(self) -> None:
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("TCombobox", fieldbackground=PAL["panel3"], background=PAL["panel3"], foreground=PAL["text"], arrowcolor=PAL["text"],
                     bordercolor=PAL["border"], lightcolor=PAL["panel3"], darkcolor=PAL["panel3"], padding=4)
        st.map("TCombobox", fieldbackground=[("readonly", PAL["panel3"])], foreground=[("readonly", PAL["text"])])
        st.configure("Horizontal.TProgressbar", troughcolor=PAL["panel3"], background=PAL["accent"], bordercolor=PAL["panel3"],
                     lightcolor=PAL["accent"], darkcolor=PAL["accent"], thickness=5)
        st.configure("Dark.Vertical.TScrollbar", background=PAL["panel3"], troughcolor=PAL["panel"], bordercolor=PAL["panel"],
                     arrowcolor=PAL["dim"], lightcolor=PAL["panel3"], darkcolor=PAL["panel3"], gripcount=0, width=10)
        st.map("Dark.Vertical.TScrollbar", background=[("active", PAL["accent"])])
        self.option_add("*TCombobox*Listbox.background", PAL["panel2"])
        self.option_add("*TCombobox*Listbox.foreground", PAL["text"])
        self.option_add("*TCombobox*Listbox.selectBackground", PAL["accent"])
        self.option_add("*TCombobox*Listbox.selectForeground", PAL["on_accent"])

    def _btn(self, parent: tk.Misc, text: str, cmd, accent: bool = False, small: bool = False, bg: str | None = None) -> tk.Button:
        base = PAL["accent"] if accent else (bg or PAL["panel3"])
        hover = PAL["accent_hi"] if accent else PAL["border"]
        b = tk.Button(parent, text=text, command=cmd, font=FONT_B if accent else (FONT_S if small else FONT), bd=0, relief="flat",
                      padx=10 if small else 14, pady=4 if small else 7, cursor="hand2", bg=base,
                      fg=PAL["on_accent"] if accent else PAL["text"], activebackground=hover,
                      activeforeground=PAL["on_accent"] if accent else PAL["text"], disabledforeground=PAL["dim"], highlightthickness=0)
        b._base = base  # type: ignore[attr-defined]
        b.bind("<Enter>", lambda _e: b.config(bg=hover) if str(b["state"]) == "normal" else None)
        b.bind("<Leave>", lambda _e: b.config(bg=b._base))  # type: ignore[attr-defined]
        return b

    def _toggle_on(self, b: tk.Button, on: bool) -> None:
        b._base = PAL["accent"] if on else PAL["panel3"]  # type: ignore[attr-defined]
        b.config(bg=b._base, fg=PAL["on_accent"] if on else PAL["text"])  # type: ignore[attr-defined]

    def _card(self, parent: tk.Misc, bg: str = PAL["panel"], **kw) -> tk.Frame:
        return tk.Frame(parent, bg=bg, highlightthickness=1, highlightbackground=PAL["border"], **kw)

    def _head(self, parent: tk.Misc, title: str, sub: str) -> None:
        h = tk.Frame(parent, bg=PAL["bg"])
        h.pack(fill="x", pady=(0, 12))
        tk.Label(h, text=title, bg=PAL["bg"], fg=PAL["text"], font=FONT_H).pack(anchor="w")
        tk.Label(h, text=sub, bg=PAL["bg"], fg=PAL["dim"], font=FONT, anchor="w", justify="left").pack(anchor="w")

    def _listbox(self, parent: tk.Misc, height: int = 10) -> tk.Listbox:
        fr = tk.Frame(parent, bg=PAL["panel2"], highlightthickness=1, highlightbackground=PAL["border"])
        fr.pack(fill="both", expand=True)
        lb = tk.Listbox(fr, height=height, bg=PAL["panel2"], fg=PAL["text"], selectbackground=PAL["accent"],
                        selectforeground=PAL["on_accent"], bd=0, highlightthickness=0, font=FONT, activestyle="none", exportselection=False)
        sb = ttk.Scrollbar(fr, orient="vertical", command=lb.yview, style="Dark.Vertical.TScrollbar")
        lb.config(yscrollcommand=sb.set)
        lb.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=4)
        sb.pack(side="right", fill="y")
        return lb

    def _copy(self, text: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(text)
        short = text if len(text) < 70 else text[:67] + "…"
        self._status(t("copied", short), PAL["ok"])

    # --- Yerleşim ---------------------------------------------------------------------------------------------------

    def _build(self) -> None:
        top = tk.Frame(self, bg=PAL["panel"], highlightthickness=1, highlightbackground=PAL["border"])
        top.pack(fill="x")
        tk.Label(top, text="◆", bg=PAL["panel"], fg=PAL["accent"], font=("Segoe UI", 16)).pack(side="left", padx=(18, 6), pady=10)
        tk.Label(top, text="Movix", bg=PAL["panel"], fg=PAL["text"], font=FONT_H).pack(side="left")
        tk.Label(top, text="2", bg=PAL["accent_bg"], fg=PAL["accent"], font=FONT_SB, padx=6).pack(side="left", padx=(6, 0))
        tk.Label(top, text=t("app_subtitle2"), bg=PAL["panel"], fg=PAL["dim"], font=FONT).pack(side="left", padx=14)
        self.lang_btn = self._btn(top, t("lang_button"), self._toggle_lang, small=True)
        self.lang_btn.pack(side="right", padx=(6, 16))
        self.claude_pill = tk.Label(top, text="", bg=PAL["panel"], font=FONT_S, cursor="hand2")
        self.claude_pill.pack(side="right", padx=8)
        self.claude_pill.bind("<Button-1>", lambda _e: self._connect_dialog())
        self.mcp_pill = tk.Label(top, text="", bg=PAL["panel"], fg=PAL["dim"], font=FONT_S)
        self.mcp_pill.pack(side="right", padx=8)
        self._paint_pills()

        bottom = tk.Frame(self, bg=PAL["panel"], highlightthickness=1, highlightbackground=PAL["border"])
        bottom.pack(side="bottom", fill="x")
        self.status = tk.Label(bottom, text=t("ready"), bg=PAL["panel"], fg=PAL["dim"], font=FONT_S, anchor="w")
        self.status.pack(side="left", padx=14, pady=6, fill="x", expand=True)
        self.log_btn = self._btn(bottom, t("log_hide") if self.log_open else t("log_show"), self._toggle_log, small=True, bg=PAL["panel"])
        self.log_btn.pack(side="right", padx=8, pady=3)
        self.progress = ttk.Progressbar(bottom, mode="indeterminate", length=160, style="Horizontal.TProgressbar")
        self.log_frame = tk.Frame(self, bg=PAL["panel"], highlightthickness=1, highlightbackground=PAL["border"])
        self.logbox = tk.Text(self.log_frame, height=8, wrap="word", bg=PAL["panel"], fg=PAL["text"], bd=0, font=FONT_MONO, padx=12, pady=6,
                              state="disabled")
        self.logbox.pack(fill="both", expand=True)
        for tag, col in (("ok", PAL["ok"]), ("bad", PAL["bad"]), ("dim", PAL["dim"])):
            self.logbox.tag_config(tag, foreground=col)
        for stamp, text, tag in self._log_entries:
            self._log_write(stamp, text, tag)
        if self.log_open:
            self.log_frame.pack(side="bottom", fill="x")

        body = tk.Frame(self, bg=PAL["bg"])
        body.pack(fill="both", expand=True)
        nav = tk.Frame(body, bg=PAL["panel"], width=196, highlightthickness=1, highlightbackground=PAL["border"])
        nav.pack(side="left", fill="y")
        nav.pack_propagate(False)
        self.content = tk.Frame(body, bg=PAL["bg"])
        self.content.pack(side="left", fill="both", expand=True, padx=20, pady=16)
        self._build_nav(nav)
        self.pages: dict[str, tk.Frame] = {}
        for key, _icon in PAGES:
            f = tk.Frame(self.content, bg=PAL["bg"])
            self.pages[key] = f
            getattr(self, "_page_" + key)(f)
        self._show_page(self.page)

    def _build_nav(self, nav: tk.Frame) -> None:
        tk.Frame(nav, bg=PAL["panel"], height=12).pack()
        self.nav_btns: dict[str, tk.Label] = {}
        for key, icon in PAGES:
            lb = tk.Label(nav, text="  %s   %s" % (icon, t("nav_" + key)), bg=PAL["panel"], fg=PAL["text"], font=FONT_NAV, anchor="w",
                          padx=10, pady=9, cursor="hand2")
            lb.pack(fill="x", padx=10, pady=2)
            lb.bind("<Button-1>", lambda _e, k=key: self._show_page(k))
            lb.bind("<Enter>", lambda _e, k=key: self._nav_hover(k, True))
            lb.bind("<Leave>", lambda _e, k=key: self._nav_hover(k, False))
            self.nav_btns[key] = lb
        foot = tk.Frame(nav, bg=PAL["panel"])
        foot.pack(side="bottom", fill="x", padx=12, pady=14)
        self._btn(foot, t("nav_connect"), self._connect_dialog).pack(fill="x")
        tk.Label(foot, text=t("conn_note"), bg=PAL["panel"], fg=PAL["dim"], font=FONT_S, wraplength=160, justify="left").pack(
            fill="x", pady=(8, 0))

    def _nav_hover(self, key: str, on: bool) -> None:
        if key != self.page:
            self.nav_btns[key].config(bg=PAL["panel3"] if on else PAL["panel"])

    def _paint_nav(self) -> None:
        for key, icon in PAGES:
            lb = self.nav_btns[key]
            text = "  %s   %s" % (icon, t("nav_" + key))
            if key == "notes":
                n = len(feedback.pending())
                if n:
                    text += "  (%d)" % n
            if key in self.unseen and key != self.page:
                text += "  ●"
            sel = key == self.page
            lb.config(text=text, bg=PAL["accent_bg"] if sel else PAL["panel"], fg=PAL["accent_hi"] if sel else PAL["text"])

    def _show_page(self, key: str) -> None:
        for f in self.pages.values():
            f.pack_forget()
        self.page = key
        self.unseen.discard(key)
        self.pages[key].pack(fill="both", expand=True)
        if key == "notes":
            self._notes_fill()
        self._paint_nav()

    def _mark_unseen(self, key: str) -> None:
        if key != self.page:
            self.unseen.add(key)
            self._paint_nav()

    # --- Sayfa: Canlı ---------------------------------------------------------------------------------------------

    def _page_live(self, p: tk.Frame) -> None:
        self._head(p, t("nav_live"), t("live_sub"))
        row = tk.Frame(p, bg=PAL["bg"])
        row.pack(fill="both", expand=True)
        hist = self._card(row, width=236)
        hist.pack(side="right", fill="y", padx=(14, 0))
        hist.pack_propagate(False)
        tk.Label(hist, text=t("live_history"), bg=PAL["panel"], fg=PAL["text"], font=FONT_T, anchor="w").pack(fill="x", padx=14, pady=(12, 6))
        self.hist_scroll = ScrollFrame(hist, PAL["panel"])
        self.hist_scroll.pack(fill="both", expand=True, padx=(8, 4), pady=(0, 8))

        self.live_card = self._card(row)
        self.live_card.pack(side="left", fill="both", expand=True)
        self.live_empty = tk.Frame(self.live_card, bg=PAL["panel"])
        self._build_onboarding(self.live_empty)
        self.live_body = tk.Frame(self.live_card, bg=PAL["panel"])
        self._build_live_body(self.live_body)
        self._hist_fill()
        if self.live_res:
            self._live_show(self.live_res)
        else:
            self.live_empty.pack(fill="both", expand=True, padx=24, pady=20)

    def _build_onboarding(self, f: tk.Frame) -> None:
        tk.Label(f, text=t("ob_title"), bg=PAL["panel"], fg=PAL["text"], font=FONT_T, anchor="w").pack(fill="x", pady=(0, 12))
        steps = [("1", "ob1_t", "ob1_d"), ("2", "ob2_t", "ob2_d"), ("3", "ob3_t", "ob3_d")]
        for num, tt, dd in steps:
            card = tk.Frame(f, bg=PAL["panel2"], highlightthickness=1, highlightbackground=PAL["border"])
            card.pack(fill="x", pady=(0, 10))
            tk.Label(card, text=num, bg=PAL["accent"], fg=PAL["on_accent"], font=FONT_T, width=3).pack(side="left", fill="y")
            body = tk.Frame(card, bg=PAL["panel2"])
            body.pack(side="left", fill="x", expand=True, padx=14, pady=10)
            tk.Label(body, text=t(tt), bg=PAL["panel2"], fg=PAL["text"], font=FONT_B, anchor="w").pack(fill="x")
            tk.Label(body, text=t(dd), bg=PAL["panel2"], fg=PAL["dim"], font=FONT_S, anchor="w", justify="left", wraplength=560).pack(
                fill="x", pady=(2, 6))
            if num == "1":
                r = tk.Frame(body, bg=PAL["panel2"])
                r.pack(anchor="w")
                self._btn(r, t("ob_copy_cmd"), lambda: self._copy(connect_command()), accent=True, small=True).pack(side="left")
                self._btn(r, t("ob_details"), self._connect_dialog, small=True).pack(side="left", padx=(6, 0))
            elif num == "2":
                for ex in ("ex1", "ex2", "ex4", "ex3"):
                    lb = tk.Label(body, text="›  " + t(ex), bg=PAL["panel3"], fg=PAL["accent_hi"], font=FONT_S, anchor="w", padx=10, pady=5,
                                  cursor="hand2")
                    lb.pack(fill="x", pady=2)
                    lb.bind("<Button-1>", lambda _e, s=t(ex): self._copy(s))

    def _build_live_body(self, f: tk.Frame) -> None:
        head = tk.Frame(f, bg=PAL["panel"])
        head.pack(fill="x", padx=18, pady=(14, 0))
        self.live_title = tk.Label(head, text="", bg=PAL["panel"], fg=PAL["text"], font=FONT_T, anchor="w")
        self.live_title.pack(side="left")
        self._btn(head, t("open_folder2"), lambda: self._open_res_folder(self.live_res), small=True).pack(side="right")
        self.live_stop = self._btn(head, t("snd_stop"), self._stop_sound, small=True)
        self.live_play = self._btn(head, t("snd_play"), lambda: self._play_sound(self.live_res), accent=True, small=True)
        self.live_meta = tk.Label(f, text="", bg=PAL["panel"], fg=PAL["dim"], font=FONT_S, anchor="w", justify="left", wraplength=640)
        self.live_meta.pack(fill="x", padx=18, pady=(2, 8))
        size = 300 if self.compact else 380
        self.live_player = Player(f, size + 120, size)
        self.live_player.pack(padx=18)
        self.live_c3d = tk.Frame(f, bg=PAL["panel"])
        r1 = tk.Frame(self.live_c3d, bg=PAL["panel"])
        r1.pack(fill="x")
        tk.Label(r1, text=t("anim_l"), bg=PAL["panel"], fg=PAL["dim"], font=FONT_S).pack(side="left", padx=(0, 8))
        self.live_anim_cb = ttk.Combobox(r1, state="readonly", width=22)
        self.live_anim_cb.pack(side="left")
        self.live_anim_cb.bind("<<ComboboxSelected>>", lambda _e: self._live_c3d_pick(anim=self.live_anims[self.live_anim_cb.current()]))
        r2 = tk.Frame(self.live_c3d, bg=PAL["panel"])
        r2.pack(fill="x", pady=(6, 0))
        self.live_dir_btns: dict[str, tk.Button] = {}
        for d in DIRS3:
            b = self._btn(r2, ARROW3[d], lambda d=d: self._live_c3d_pick(direction=d), small=True)
            b.config(font=("Segoe UI", 11), width=3)
            b.pack(side="left", padx=(0, 4))
            self.live_dir_btns[d] = b
        self.live_dir_lbl = tk.Label(r2, text="", bg=PAL["panel"], fg=PAL["dim"], font=FONT_S)
        self.live_dir_lbl.pack(side="left", padx=8)
        self.live_fb = FeedbackBar(f, self, lambda: self.live_res)
        self.live_fb.pack(side="bottom", fill="x", padx=18, pady=(8, 14))

    def _hist_fill(self) -> None:
        inner = self.hist_scroll.inner
        for w in inner.winfo_children():
            w.destroy()
        if not self.history:
            tk.Label(inner, text=t("live_history_empty"), bg=PAL["panel"], fg=PAL["dim"], font=FONT_S, anchor="w").pack(fill="x", padx=6)
            return
        for res in self.history:
            sel = res is self.live_res
            item = tk.Frame(inner, bg=PAL["accent_bg"] if sel else PAL["panel"], cursor="hand2")
            item.pack(fill="x", pady=2)
            thumb = res.get("_thumb")
            if thumb is None:
                thumb = ImageTk.PhotoImage(fit(on_bg(res["frames"][0]), 44, 44))
                res["_thumb"] = thumb
            bg = item["bg"]
            a = tk.Label(item, image=thumb, bg=PAL["panel2"], width=48, height=48)
            a.pack(side="left", padx=4, pady=4)
            txt = tk.Frame(item, bg=bg)
            txt.pack(side="left", fill="x", expand=True)
            b = tk.Label(txt, text=res.get("name", ""), bg=bg, fg=PAL["text"], font=FONT_SB, anchor="w")
            b.pack(fill="x")
            c = tk.Label(txt, text="%s · %s" % (self._route_label(res), res.get("_time", "")), bg=bg, fg=PAL["dim"], font=FONT_S, anchor="w")
            c.pack(fill="x")
            for w in (item, a, txt, b, c):
                w.bind("<Button-1>", lambda _e, r=res: self._live_show(r))

    def _route_label(self, res: dict) -> str:
        tr = i18n.get_lang() == "tr"
        return {"sound": ("müzik" if tr else "music") if res.get("kind") == "music" else ("ses" if tr else "sound"),
                "char3d": "8 yön" if tr else "8 dir", "char2d": "4 yön" if tr else "4 dir", "background": "arka plan" if tr else "background",
                "pack": "paket" if tr else "pack"}.get(res.get("route") or "", "asset")

    def _add_result(self, res: dict) -> None:
        res["_time"] = time.strftime("%H:%M")
        self.history = [h for h in self.history if not (h.get("name") == res.get("name") and h.get("route") == res.get("route"))]
        self.history.insert(0, res)
        del self.history[HISTORY_MAX:]
        self._live_show(res)
        self._mark_unseen("live")

    def _live_show(self, res: dict) -> None:
        self.live_res = res
        self.live_empty.pack_forget()
        self.live_body.pack(fill="both", expand=True)
        self.live_title.config(text=res.get("name", ""))
        self.live_meta.config(text=self._caption(res))
        if res.get("route") == "char3d":
            folder = Path(res["files"]["folder"])
            self.live_anims = char3d_anims(folder)
            self.live_anim_cb.config(values=[anim_label(s) for s in self.live_anims])
            anim = self.live_anim if self.live_anim in self.live_anims else (self.live_anims[0] if self.live_anims else None)
            self.live_c3d.pack(fill="x", padx=18, pady=(10, 0), before=self.live_fb)
            self._live_c3d_pick(anim=anim)
        else:
            self.live_c3d.pack_forget()
            if res.get("route") == "sound":
                self.live_player.show(res["frames"])
            else:
                box = self.live_player.h - 10
                self.live_player.show(prepared_frames(res, box), res.get("frame_ms") or 120, prepared=True)
        if res.get("route") == "sound":
            self.live_stop.pack(side="right", padx=6)
            self.live_play.pack(side="right")
        else:
            self.live_play.pack_forget()
            self.live_stop.pack_forget()
        self._hist_fill()

    def _live_c3d_pick(self, anim: str | None = None, direction: str | None = None) -> None:
        res = self.live_res
        if not res or res.get("route") != "char3d":
            return
        if anim:
            self.live_anim = anim
        if direction:
            self.live_dir = direction
        if not self.live_anims or self.live_anim not in self.live_anims:
            self.live_player.message("—")
            return
        self.live_anim_cb.current(self.live_anims.index(self.live_anim))
        for d, b in self.live_dir_btns.items():
            self._toggle_on(b, d == self.live_dir)
        self.live_dir_lbl.config(text=t("dir3_" + self.live_dir))
        frames, ms = char3d_frames(Path(res["files"]["folder"]), self.live_anim, self.live_dir)
        self.live_player.show(frames, ms)

    def _caption(self, res: dict) -> str:
        tr = i18n.get_lang() == "tr"
        frames = res.get("frames") or []
        route = res.get("route")
        if route == "sound":
            parts = [self._sound_meta(res)]
        elif route == "char3d":
            n = len(char3d_anims(Path(res["files"]["folder"])))
            parts = [t("chars_badge3", n)]
        elif route == "char2d":
            parts = [t("chars_badge2", len(pipeline.ANIMS))]
        elif route == "background":
            parts = [t("as_bg_layers", len(asset_pipeline.backgrounds.ORDER))]
        elif route == "pack":
            parts = [t("as_pack_done", len(res.get("items") or []))] if res.get("items") is not None else [t("nav_packs")]
        else:
            im = frames[0]
            parts = ["%d×%d px" % (im.width, im.height), "%s %d" % (t("asset_variant"), res.get("seed", 0))]
            if len(frames) > 1:
                parts.append(("%d kare" if tr else "%d frames") % len(frames))
        if res.get("theme") and isinstance(res["theme"], str):
            parts.append(t("as_theme_l", themes.label(res["theme"], i18n.get_lang())))
        if res.get("variant"):
            parts.append("%s: %s" % (t("lib_family"), res["variant"]))
        text = "  ·  ".join(parts)
        if res.get("summary"):
            text += "\n" + res["summary"]
        return text

    def _open_res_folder(self, res: dict | None) -> None:
        if not res:
            folder = library.output_dir()
        else:
            files = res.get("files") or {}
            folder = Path(files.get("folder") or (Path(files["png"]).parent if files.get("png") else library.output_dir()))
        folder.mkdir(parents=True, exist_ok=True)
        pipeline.open_path(folder)

    # --- Sayfa: Kütüphane -----------------------------------------------------------------------------------------

    CAT_NAMES = {"tile": ("Karo", "Tile"), "prop": ("Dekor", "Prop"), "item": ("Eşya", "Item"), "weapon": ("Silah", "Weapon"),
                 "building": ("Yapı", "Building"), "plant": ("Bitki", "Plant"), "creature": ("Yaratık", "Creature"),
                 "effect": ("Efekt", "Effect"), "icon": ("İkon", "Icon"), "ui": ("Arayüz", "UI"), "decal": ("Süs", "Decal"),
                 "furniture": ("Mobilya", "Furniture"), "vehicle": ("Araç", "Vehicle"), "terrain": ("Arazi", "Terrain"),
                 "other": ("Diğer", "Other")}

    def _kind_items(self) -> list[tuple[str, str]]:
        li = 0 if i18n.get_lang() == "tr" else 1
        out = [("bg", t("asset_kind_bg"))]
        for k in library.kinds(i18n.get_lang()):
            cat = self.CAT_NAMES.get(k["category"], (k["category"], k["category"]))[li]
            star = "★ " if k["source"] == "blueprint" else "   "
            out.append((k["id"], "%s%s  ·  %s" % (star, k["name"], cat)))
        return out

    def _page_library(self, p: tk.Frame) -> None:
        self._head(p, t("nav_library"), t("lib_sub"))
        row = tk.Frame(p, bg=PAL["bg"])
        row.pack(fill="both", expand=True)
        left = self._card(row, width=330)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        lin = tk.Frame(left, bg=PAL["panel"])
        lin.pack(fill="both", expand=True, padx=14, pady=14)
        self.lib_search = Placeholder(lin, t("lib_search"), font=FONT)
        self.lib_search.pack(fill="x", ipady=6)
        self.lib_search.bind("<KeyRelease>", lambda _e: self._lib_filter())
        self.lib_count = tk.Label(lin, text="", bg=PAL["panel"], fg=PAL["dim"], font=FONT_S, anchor="w")
        self.lib_count.pack(fill="x", pady=(6, 4))
        lbw = tk.Frame(lin, bg=PAL["panel"])
        lbw.pack(fill="both", expand=True)
        self.lib_list = self._listbox(lbw)
        self.lib_list.bind("<Double-Button-1>", lambda _e: self._lib_draw(False))
        bottom = tk.Frame(lin, bg=PAL["panel"])
        bottom.pack(fill="x", pady=(10, 0))
        tk.Label(bottom, text=t("lib_theme"), bg=PAL["panel"], fg=PAL["dim"], font=FONT_S).pack(anchor="w")
        self.theme_items = [(None, t("asset_theme_auto"))] + [(k, themes.label(k, i18n.get_lang())) for k in themes.all_themes()]
        self.lib_theme = ttk.Combobox(bottom, state="readonly", values=[lb for _k, lb in self.theme_items], height=20)
        self.lib_theme.pack(fill="x", pady=(2, 10))
        tk_keys = [k for k, _l in self.theme_items]
        last = self.lib_last
        self.lib_theme.current(tk_keys.index(last["theme"]) if last and last.get("theme") in tk_keys else 0)
        br = tk.Frame(bottom, bg=PAL["panel"])
        br.pack(fill="x")
        self.lib_draw_btn = self._btn(br, t("lib_draw"), lambda: self._lib_draw(False), accent=True)
        self.lib_draw_btn.pack(side="left", fill="x", expand=True)
        self._btn(br, t("lib_again"), lambda: self._lib_draw(True)).pack(side="left", padx=(8, 0))

        right = self._card(row)
        right.pack(side="left", fill="both", expand=True, padx=(14, 0))
        head = tk.Frame(right, bg=PAL["panel"])
        head.pack(fill="x", padx=18, pady=(14, 0))
        self.lib_title = tk.Label(head, text="", bg=PAL["panel"], fg=PAL["text"], font=FONT_T, anchor="w")
        self.lib_title.pack(side="left")
        self._btn(head, t("open_folder2"), lambda: self._open_res_folder(self.lib_res), small=True).pack(side="right")
        self.lib_meta = tk.Label(right, text="", bg=PAL["panel"], fg=PAL["dim"], font=FONT_S, anchor="w", justify="left", wraplength=560)
        self.lib_meta.pack(fill="x", padx=18, pady=(2, 8))
        size = 220 if self.compact else 280
        self.lib_player = Player(right, size + 160, size)
        self.lib_player.pack(padx=18)
        fam = tk.Frame(right, bg=PAL["panel"])
        fam.pack(fill="x", padx=18, pady=(12, 0))
        tk.Label(fam, text=t("lib_family"), bg=PAL["panel"], fg=PAL["dim"], font=FONT_SB).pack(anchor="w")
        chips = tk.Frame(fam, bg=PAL["panel"])
        chips.pack(fill="x", pady=(4, 0))
        self.lib_chips: dict[str, tk.Button] = {}
        names = [("", t("lib_original"))] + [(k, v["title"] if i18n.get_lang() == "tr" else k.capitalize()) for k, v in recolor.PRESETS.items()]
        for i, (k, label) in enumerate(names):
            b = self._btn(chips, label, lambda k=k: self._lib_variant(k), small=True)
            b.grid(row=i // 4, column=i % 4, sticky="ew", padx=(0, 4), pady=2)
            self.lib_chips[k] = b
        for c in range(4):
            chips.columnconfigure(c, weight=1)
        self.lib_fb = FeedbackBar(right, self, lambda: self.lib_res)
        self.lib_fb.pack(side="bottom", fill="x", padx=18, pady=(8, 14))
        self._lib_filter()
        if self.lib_res:
            self._lib_show(self.lib_res)
        else:
            self.lib_player.message(t("lib_pick"))
            self._lib_mark_chip("")

    def _lib_filter(self, keep: str | None = None) -> None:
        self.kind_items = self._kind_items()
        q = self.lib_search.value().lower()
        self.lib_view = [(k, lb) for k, lb in self.kind_items if not q or q in lb.lower() or q in k.lower()]
        self.lib_list.delete(0, "end")
        for _k, lb in self.lib_view:
            self.lib_list.insert("end", lb)
        self.lib_count.config(text=t("lib_count", len(self.lib_view)))
        want = keep or (self.lib_last or {}).get("kind")
        keys = [k for k, _l in self.lib_view]
        if want in keys:
            i = keys.index(want)
            self.lib_list.selection_set(i)
            self.lib_list.see(i)

    def _lib_draw(self, new_seed: bool) -> None:
        cur = self.lib_list.curselection()
        if not cur:
            self.lib_player.message(t("lib_pick"))
            return
        kind = self.lib_view[cur[0]][0]
        theme = self.theme_items[max(0, self.lib_theme.current())][0]
        last = self.lib_last
        same = last and last["kind"] == kind and last.get("theme") == theme
        seed = random.randrange(10000) if (new_seed or not same) else last["seed"]
        self.lib_last = {"kind": kind, "seed": seed, "theme": theme}

        def job() -> dict:
            if kind == "bg":
                return asset_pipeline.make_background("", theme, seed)
            return asset_pipeline.render_kind(kind, seed, theme)

        def done(res, err) -> None:
            self._set_busy(False)
            if err:
                self._fail(err)
                return
            self.lib_base = res
            self._lib_show(res)
            path = res["files"].get("folder") or res["files"].get("png")
            if path:
                self._log(t("asset_saved", path), "ok")
        self._set_busy(True, t("busy_render"))
        self._work(job, done)

    def _lib_show(self, res: dict) -> None:
        self.lib_res = res
        self.lib_title.config(text=res.get("name", ""))
        meta = self._caption(res)
        if res.get("variant"):
            meta += "\n" + t("lib_variant_note", res.get("name", "").split(" · ")[0], res["variant"])
        self.lib_meta.config(text=meta)
        self.lib_player.show(prepared_frames(res, self.lib_player.h - 10), res.get("frame_ms") or 120, prepared=True)
        self._lib_mark_chip(res.get("variant") or "")

    def _lib_mark_chip(self, key: str) -> None:
        for k, b in self.lib_chips.items():
            self._toggle_on(b, k == key)

    def _lib_variant(self, preset: str) -> None:
        base = self.lib_base or self.lib_res
        if not base:
            self.lib_player.message(t("lib_pick"))
            return
        if not preset:
            self._lib_show(base)
            return
        try:
            frames = recolor.apply_frames(base["frames"], preset)
        except Exception as e:  # noqa: BLE001
            self._fail(e)
            return
        self._lib_show(dict(base, frames=frames, variant=preset, name="%s · %s" % (base.get("name", ""), preset)))

    # --- Sayfa: Karakterler ---------------------------------------------------------------------------------------

    def _page_chars(self, p: tk.Frame) -> None:
        self._head(p, t("nav_chars"), t("chars_sub"))
        row = tk.Frame(p, bg=PAL["bg"])
        row.pack(fill="both", expand=True)
        left = self._card(row, width=300)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        lin = tk.Frame(left, bg=PAL["panel"])
        lin.pack(fill="both", expand=True, padx=14, pady=14)
        quick = tk.Frame(lin, bg=PAL["panel2"], highlightthickness=1, highlightbackground=PAL["border"])
        quick.pack(side="bottom", fill="x", pady=(10, 0))
        tk.Label(quick, text=t("chars_quick"), bg=PAL["panel2"], fg=PAL["text"], font=FONT_SB, anchor="w").pack(fill="x", padx=10, pady=(8, 0))
        tk.Label(quick, text=t("chars_quick_hint"), bg=PAL["panel2"], fg=PAL["dim"], font=FONT_S, anchor="w", justify="left",
                 wraplength=250).pack(fill="x", padx=10)
        qr = tk.Frame(quick, bg=PAL["panel2"])
        qr.pack(fill="x", padx=10, pady=(6, 10))
        self.quick_entry = Placeholder(qr, t("chars_quick_ph"), font=FONT_S)
        self.quick_entry.pack(side="left", fill="x", expand=True, ipady=5)
        self.quick_entry.bind("<Return>", lambda _e: self._quick_char())
        self.quick_btn = self._btn(qr, t("chars_make"), self._quick_char, accent=True, small=True)
        self.quick_btn.pack(side="left", padx=(6, 0))
        hr = tk.Frame(lin, bg=PAL["panel"])
        hr.pack(fill="x", pady=(0, 6))
        self.chars_count = tk.Label(hr, text="", bg=PAL["panel"], fg=PAL["dim"], font=FONT_S, anchor="w")
        self.chars_count.pack(side="left")
        self._btn(hr, "⟳", self._chars_fill, small=True).pack(side="right")
        lbw = tk.Frame(lin, bg=PAL["panel"])
        lbw.pack(fill="both", expand=True)
        self.chars_list = self._listbox(lbw)
        self.chars_list.bind("<<ListboxSelect>>", lambda _e: self._chars_pick())

        self.char_view = self._card(row)
        self.char_view.pack(side="left", fill="both", expand=True, padx=(14, 0))
        head = tk.Frame(self.char_view, bg=PAL["panel"])
        head.pack(fill="x", padx=18, pady=(14, 0))
        self.char_title = tk.Label(head, text="", bg=PAL["panel"], fg=PAL["text"], font=FONT_T, anchor="w")
        self.char_title.pack(side="left")
        self.char_badge = tk.Label(head, text="", bg=PAL["panel3"], fg=PAL["dim"], font=FONT_S, padx=8)
        self.char_badge.pack(side="left", padx=10)
        self._btn(head, t("chars_sheet"), self._char_sheet, small=True).pack(side="right")
        self._btn(head, t("open_folder2"), lambda: self._char_sel_folder(), small=True).pack(side="right", padx=6)
        self.char_anims = tk.Frame(self.char_view, bg=PAL["panel"])
        self.char_anims.pack(fill="x", padx=18, pady=(10, 0))
        self.char_grid = tk.Frame(self.char_view, bg=PAL["panel"])
        self.char_grid.pack(fill="both", expand=True, padx=18, pady=(10, 0))
        self.char_fb = FeedbackBar(self.char_view, self, self._char_res)
        self.char_fb.pack(side="bottom", fill="x", padx=18, pady=(8, 14))
        self._chars_fill()

    def _chars_fill(self) -> None:
        self.char_items: list[dict | None] = []
        self.chars_list.delete(0, "end")
        c3 = list_chars3d()
        c2 = pipeline.list_characters()
        if c3:
            self.chars_list.insert("end", t("chars_3d"))
            self.chars_list.itemconfig("end", fg=PAL["dim"], selectbackground=PAL["panel2"], selectforeground=PAL["dim"])
            self.char_items.append(None)
            for c in c3:
                self.chars_list.insert("end", "  ◆  " + c["key"])
                self.char_items.append(c)
        if c2:
            self.chars_list.insert("end", t("chars_2d"))
            self.chars_list.itemconfig("end", fg=PAL["dim"], selectbackground=PAL["panel2"], selectforeground=PAL["dim"])
            self.char_items.append(None)
            for m in c2:
                self.chars_list.insert("end", "  ○  " + (m.get("name") or m.get("title") or "?"))
                self.char_items.append({"kind": "2d", "key": m.get("name") or m.get("title") or "?", "folder": Path(m["folder"]), "meta": m})
        self.chars_count.config(text=t("chars_count", len(c3) + len(c2)))
        sel = self.char_sel
        folders = [c["folder"] if c else None for c in self.char_items]
        if sel and sel["folder"] in folders:
            i = folders.index(sel["folder"])
            self.chars_list.selection_set(i)
            self.chars_list.see(i)
            self._char_render()
        elif not c3 and not c2:
            self._char_empty(t("chars_none"))
        else:
            self._char_empty(t("chars_pick"))

    def _char_empty(self, text: str) -> None:
        for w in self.char_anims.winfo_children() + self.char_grid.winfo_children():
            w.destroy()
        self.char_title.config(text="")
        self.char_badge.config(text="")
        tk.Label(self.char_grid, text=text, bg=PAL["panel"], fg=PAL["dim"], font=FONT, wraplength=520, justify="left").pack(anchor="w", pady=20)

    def _chars_pick(self) -> None:
        cur = self.chars_list.curselection()
        if not cur:
            return
        c = self.char_items[cur[0]]
        if c is None:
            self.chars_list.selection_clear(0, "end")
            return
        self.char_sel = c
        self._char_render()

    def _char_res(self) -> dict | None:
        c = self.char_sel
        if not c:
            return None
        return {"route": "char3d" if c["kind"] == "3d" else "char2d", "name": c["key"], "files": {"folder": str(c["folder"])}}

    def _char_render(self) -> None:
        c = self.char_sel
        for w in self.char_anims.winfo_children() + self.char_grid.winfo_children():
            w.destroy()
        if not c:
            return
        self.char_title.config(text=c["key"])
        if c["kind"] == "3d":
            anims = char3d_anims(c["folder"])
            labels = [(s, anim_label(s)) for s in anims]
            self.char_badge.config(text=t("chars_badge3", len(anims)))
        else:
            files, _ms = pipeline.load_frames(c["folder"])
            anims = [a for a in pipeline.ANIMS if any(k.startswith(a + "_") for k in files)]
            labels = [(a, t("anim_" + a)) for a in anims]
            self.char_badge.config(text=t("chars_badge2", len(anims)))
        if not anims:
            return
        if self.char_anim not in anims:
            self.char_anim = anims[0]
        for i, (key, label) in enumerate(labels):
            b = self._btn(self.char_anims, label, lambda k=key: self._char_pick_anim(k), small=True)
            b.grid(row=i // 6, column=i % 6, sticky="ew", padx=(0, 4), pady=2)
            self._toggle_on(b, key == self.char_anim)
        if c["kind"] == "3d":
            cell = 104 if self.compact else 132
            for i, d in enumerate(GRID3):
                r, col = divmod(i if i < 4 else i + 1, 3)
                self._dir_cell(self.char_grid, r, col, t("dir3_" + d), cell, *char3d_frames(c["folder"], self.char_anim, d))
        else:
            files, ms = pipeline.load_frames(c["folder"])
            cell = 130 if self.compact else 160
            for i, d in enumerate(pipeline.DIRS):
                key = "%s_%s" % (self.char_anim, d)
                frames = [Image.open(f).convert("RGBA") for f in files.get(key, [])]
                self._dir_cell(self.char_grid, 0, i, t("dir_" + d), cell, frames, ms.get(key, 120))

    def _dir_cell(self, grid: tk.Frame, r: int, c: int, label: str, cell: int, frames: list, ms: int) -> None:
        box = tk.Frame(grid, bg=PAL["panel2"], highlightthickness=1, highlightbackground=PAL["border"])
        box.grid(row=r, column=c, padx=(0, 8), pady=(0, 8), sticky="n")
        tk.Label(box, text=label, bg=PAL["panel2"], fg=PAL["dim"], font=FONT_S, anchor="w").pack(fill="x", padx=8, pady=(4, 0))
        pl = Player(box, cell, cell)
        pl.pack(padx=4, pady=(0, 4))
        if frames:
            pl.show(frames, ms)
        else:
            pl.message("—")

    def _char_pick_anim(self, key: str) -> None:
        self.char_anim = key
        self._char_render()

    def _char_sel_folder(self) -> None:
        c = self.char_sel
        pipeline.open_path(c["folder"] if c else pipeline.output_root())

    def _char_sheet(self) -> None:
        c = self.char_sel
        if not c:
            return
        if c["kind"] == "3d":
            sheet = c["folder"] / ((self.char_anim or "") + "_three_quarter.png")
        else:
            sheet = c["folder"] / "sprite_sheet_x3.png"
        if sheet.exists():
            pipeline.open_path(sheet)

    def _quick_char(self) -> None:
        text = self.quick_entry.value()
        if not text:
            self.quick_entry.focus_set()
            return
        if not self._need_ready():
            return
        title = " ".join(text.split()[:3])

        def done(meta, err) -> None:
            self._set_busy(False)
            if err:
                self._fail(err)
                return
            self.quick_entry.clear()
            self._got_char2d(meta)
        self._set_busy(True, t("busy_render"))
        self._work(lambda: pipeline.make_character(title, text, self._progress, None, use_claude=False), done)

    def _got_char2d(self, meta: dict) -> None:
        folder = Path(meta["folder"])
        self.char_sel = {"kind": "2d", "key": meta.get("name") or meta.get("title") or "?", "folder": folder, "meta": meta}
        self.char_anim = "walk"
        self._chars_fill()
        files, ms = pipeline.load_frames(folder)
        frames = [Image.open(f).convert("RGBA") for f in files.get("walk_down", [])]
        if frames:
            self._add_result({"route": "char2d", "name": self.char_sel["key"], "frames": frames, "frame_ms": ms.get("walk_down", 120),
                              "files": {"folder": str(folder)}, "summary": meta.get("summary", "")})
        self._log(t("mcp_got", self.char_sel["key"]) + " · " + str(folder), "ok")
        self._mark_unseen("chars")

    # --- Sayfa: Paketler ------------------------------------------------------------------------------------------

    def _page_packs(self, p: tk.Frame) -> None:
        self._head(p, t("nav_packs"), t("packs_sub"))
        row = tk.Frame(p, bg=PAL["bg"])
        row.pack(fill="both", expand=True)
        left = self._card(row, width=340)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        lin = tk.Frame(left, bg=PAL["panel"])
        lin.pack(fill="both", expand=True, padx=14, pady=14)
        self.pk_pick = ttk.Combobox(lin, state="readonly", height=16)
        self.pk_pick.pack(fill="x")
        self.pk_pick.bind("<<ComboboxSelected>>", lambda _e: self._pk_open_selected())
        self.pk_status = tk.Label(lin, text="", bg=PAL["panel"], fg=PAL["dim"], font=FONT_S, anchor="w", justify="left", wraplength=300)
        self.pk_status.pack(fill="x", pady=(8, 6))
        bot = tk.Frame(lin, bg=PAL["panel"])
        bot.pack(side="bottom", fill="x", pady=(10, 0))
        self.pk_btns: list[tk.Button] = []
        r1 = tk.Frame(bot, bg=PAL["panel"])
        r1.pack(fill="x")
        for key, cmd in (("pk_rebuild", lambda: self._pk_build_one(new_seed=True)), ("pk_remove", self._pk_remove)):
            b = self._btn(r1, t(key), cmd, small=True)
            b.pack(side="left", fill="x", expand=True, padx=(0 if key == "pk_rebuild" else 6, 0))
            self.pk_btns.append(b)
        r2 = tk.Frame(bot, bg=PAL["panel"])
        r2.pack(fill="x", pady=(8, 0))
        b = self._btn(r2, t("pk_export"), self._pk_export, accent=True)
        b.pack(side="left", fill="x", expand=True)
        self.pk_btns.append(b)
        self._btn(r2, "📂", self._pk_folder).pack(side="left", padx=(6, 0))
        lbw = tk.Frame(lin, bg=PAL["panel"])
        lbw.pack(fill="both", expand=True)
        self.pk_list = self._listbox(lbw)
        self.pk_list.config(font=FONT_S)
        self.pk_list.bind("<<ListboxSelect>>", lambda _e: self._pk_show_selected())

        right = self._card(row)
        right.pack(side="left", fill="both", expand=True, padx=(14, 0))
        self.pk_title = tk.Label(right, text="", bg=PAL["panel"], fg=PAL["text"], font=FONT_T, anchor="w")
        self.pk_title.pack(fill="x", padx=18, pady=(14, 0))
        self.pk_caption = tk.Label(right, text="", bg=PAL["panel"], fg=PAL["dim"], font=FONT_S, anchor="w", justify="left", wraplength=560)
        self.pk_caption.pack(fill="x", padx=18, pady=(2, 8))
        size = 340 if self.compact else 440
        self.pk_player = Player(right, size + 60, size)
        self.pk_player.pack(padx=18, pady=(0, 14))
        self._pk_refresh_packs()
        if self.pack_cur:
            self._pk_load(self.pack_cur["slug"])
        else:
            self.pk_player.message(t("pk_none_yet") if not self.pk_items else t("pk_open"))

    def _pk_refresh_packs(self) -> None:
        self.pk_items = packs.list_packs()
        self.pk_pick.config(values=["%s  ·  %d/%d" % (p["name"], *p["progress"]) for p in self.pk_items] or [t("pk_none")])
        slugs = [p["slug"] for p in self.pk_items]
        if self.pack_cur and self.pack_cur["slug"] in slugs:
            self.pk_pick.current(slugs.index(self.pack_cur["slug"]))
        elif not self.pk_items:
            self.pk_pick.current(0)

    def _pk_open_selected(self) -> None:
        i = self.pk_pick.current()
        if 0 <= i < len(self.pk_items):
            self._pk_load(self.pk_items[i]["slug"])

    def _pk_load(self, slug: str) -> None:
        pk = packs.load(slug)
        if pk is None:
            return
        self.pack_cur = pk
        self._pk_fill()
        self._pk_show_pack()

    def _pk_fill(self, keep: str | None = None) -> None:
        pk = self.pack_cur
        sel = keep or self._pk_selected_id()
        self.pk_list.delete(0, "end")
        icon = {packs.DONE: "✓", packs.FAILED: "✗"}
        for p in pk["pieces"]:
            self.pk_list.insert("end", " %s  %s  ·  %s %d×%d ×%d" % (icon.get(p.get("status"), "○"), p["name"], p["category"],
                                                                     p["size"][0], p["size"][1], p["variants"]))
            if p.get("status") == packs.FAILED:
                self.pk_list.itemconfig("end", fg=PAL["bad"])
            elif p.get("status") == packs.DONE:
                self.pk_list.itemconfig("end", fg=PAL["ok"])
        ids = [p["id"] for p in pk["pieces"]]
        if sel in ids:
            self.pk_list.selection_set(ids.index(sel))
            self.pk_list.see(ids.index(sel))
        done, total = packs.progress(pk)
        self.pk_status.config(text=t("pk_status", pk["name"], done, total, themes.label(pk.get("theme") or themes.DEFAULT, i18n.get_lang())),
                              fg=PAL["dim"])

    def _pk_selected_id(self) -> str | None:
        pk = self.pack_cur
        cur = self.pk_list.curselection()
        if not pk or not cur or cur[0] >= len(pk["pieces"]):
            return None
        return pk["pieces"][cur[0]]["id"]

    def _pk_put(self, im: Image.Image, title: str, caption: str) -> None:
        self.pk_title.config(text=title)
        self.pk_caption.config(text=caption, fg=PAL["dim"])
        self.pk_player.show([fit(on_bg(im.convert("RGBA")), self.pk_player.w - 8, self.pk_player.h - 8)], prepared=True)

    def _pk_show_pack(self) -> None:
        pk = self.pack_cur
        text = pk.get("summary") or pk.get("style") or ""
        if packs.progress(pk)[0]:
            self._pk_put(packs.preview_sheet(pk, scale=1), pk["name"], text)
        else:
            self.pk_title.config(text=pk["name"])
            self.pk_caption.config(text=text)
            self.pk_player.message("○")

    def _pk_show_selected(self) -> None:
        pid = self._pk_selected_id()
        if not pid:
            return
        p = packs.piece(self.pack_cur, pid)
        lines = [p.get("request", "")]
        if p.get("summary"):
            lines.append(p["summary"])
        if p.get("error"):
            lines.append(t("error") + p["error"])
        if p.get("status") != packs.DONE:
            self.pk_title.config(text=p["name"])
            self.pk_caption.config(text="\n".join(lines), fg=PAL["bad"] if p.get("error") else PAL["dim"])
            self.pk_player.message("○")
            return
        imgs = packs.piece_images(self.pack_cur, p)
        if imgs:
            self._pk_put(pixel_mcp.PixelMCP._strip_any(imgs, p.get("tile")), p["name"], "\n".join(lines))

    def _pk_job(self, fn, after=None) -> None:
        if not self._need_ready():
            return
        for b in self.pk_btns:
            b.config(state="disabled")
        self._set_busy(True, t("busy_render"))

        def done(res, err) -> None:
            self._set_busy(False)
            for b in self.pk_btns:
                b.config(state="normal")
            if self.pack_cur:
                fresh = packs.load(self.pack_cur["slug"])
                if fresh:
                    self.pack_cur = fresh
                self._pk_fill()
            self._pk_refresh_packs()
            if err:
                self._fail(err)
                return
            if after:
                after(res)
        self._work(fn, done)

    def _pk_need(self) -> bool:
        if not self.pack_cur:
            self.pk_status.config(text=t("pk_none"), fg=PAL["bad"])
            return False
        return True

    def _pk_build_one(self, new_seed: bool = False) -> None:
        if not self._pk_need():
            return
        pid = self._pk_selected_id()
        if not pid:
            self.pk_status.config(text=t("pk_select_first"), fg=PAL["warn"])
            return
        pk = self.pack_cur
        p = packs.piece(pk, pid)
        if not p.get("builtin") and not p.get("blueprint") and p["category"] != "background":
            self.pk_status.config(text=t("ws_piece_needs_claude", pk["name"], p["name"]), fg=PAL["warn"])
            return
        self._pk_job(lambda: packs.build_piece(pk, pid, self._progress, None, False, False, new_seed), lambda _r: self._pk_show_selected())

    def _pk_remove(self) -> None:
        pid = self._pk_selected_id()
        if not self._pk_need() or not pid:
            return
        p = packs.piece(self.pack_cur, pid)
        if not messagebox.askyesno("Movix", "%s?\n%s" % (t("pk_remove"), p["name"])):
            return
        packs.remove_piece(self.pack_cur, pid)
        self._pk_fill()
        self._pk_show_pack()

    def _pk_export(self) -> None:
        if not self._pk_need():
            return
        pk = self.pack_cur

        def after(out) -> None:
            self._log(t("pk_exported", out["count"], out.get("zip") or out["folder"]), "ok")
            self.pk_status.config(text=t("pk_exported", out["count"], Path(out.get("zip") or out["folder"]).name), fg=PAL["ok"])
            self._pk_put(Image.open(out["preview"]).convert("RGBA"), pk["name"], "")
        self._pk_job(lambda: packs.export_pack(pk), after)

    def _pk_folder(self) -> None:
        pipeline.open_path(packs.folder_of(self.pack_cur) if self.pack_cur else packs.root())

    # --- Sayfa: Sesler -------------------------------------------------------------------------------------------

    @staticmethod
    def _mood_order() -> list[str]:
        """Önce gerçek çalgılı havalar, sonra retro."""
        st = audio.music.STYLES
        return st["real"] + st["retro"] + [m for m in audio.music.MOODS if m not in st["real"] + st["retro"]]

    def _mood_label(self, m: str) -> str:
        li = 0 if i18n.get_lang() == "tr" else 1
        return MOOD_NAMES.get(m, (m, m))[li]

    def _cat_label(self, c: str) -> str:
        li = 0 if i18n.get_lang() == "tr" else 1
        return audio.synth.CATEGORY_NAMES.get(c, (c, c))[li]

    def _page_sounds(self, p: tk.Frame) -> None:
        self._head(p, t("nav_sounds"), t("snd_sub"))
        row = tk.Frame(p, bg=PAL["bg"])
        row.pack(fill="both", expand=True)
        left = self._card(row, width=330)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        lin = tk.Frame(left, bg=PAL["panel"])
        lin.pack(fill="both", expand=True, padx=14, pady=14)
        quick = tk.Frame(lin, bg=PAL["panel2"], highlightthickness=1, highlightbackground=PAL["border"])
        quick.pack(side="bottom", fill="x", pady=(10, 0))
        qin = tk.Frame(quick, bg=PAL["panel2"])
        qin.pack(fill="x", padx=10, pady=8)
        tk.Label(qin, text=t("snd_quick_sfx"), bg=PAL["panel2"], fg=PAL["text"], font=FONT_SB, anchor="w").pack(fill="x")
        r1 = tk.Frame(qin, bg=PAL["panel2"])
        r1.pack(fill="x", pady=(4, 8))
        self.snd_cat = ttk.Combobox(r1, state="readonly", width=16, values=[self._cat_label(c) for c in audio.synth.CATEGORIES], height=18)
        self.snd_cat.current(0)
        self.snd_cat.pack(side="left", fill="x", expand=True)
        self.snd_make_btn = self._btn(r1, t("snd_make"), lambda: self._snd_quick(False), accent=True, small=True)
        self.snd_make_btn.pack(side="left", padx=(6, 0))
        self._btn(r1, "🎲", lambda: self._snd_quick(True), small=True).pack(side="left", padx=(4, 0))
        tk.Label(qin, text=t("snd_quick_music"), bg=PAL["panel2"], fg=PAL["text"], font=FONT_SB, anchor="w").pack(fill="x")
        r2 = tk.Frame(qin, bg=PAL["panel2"])
        r2.pack(fill="x", pady=(4, 0))
        self.snd_mood = ttk.Combobox(r2, state="readonly", width=16, values=[self._mood_label(m) for m in self._mood_order()], height=16)
        self.snd_mood.current(0)
        self.snd_mood.pack(side="left", fill="x", expand=True)
        self._btn(r2, t("snd_compose"), lambda: self._snd_compose(False), accent=True, small=True).pack(side="left", padx=(6, 0))
        self._btn(r2, "🎲", lambda: self._snd_compose(True), small=True).pack(side="left", padx=(4, 0))
        hr = tk.Frame(lin, bg=PAL["panel"])
        hr.pack(fill="x", pady=(0, 6))
        self.snd_count = tk.Label(hr, text="", bg=PAL["panel"], fg=PAL["dim"], font=FONT_S, anchor="w")
        self.snd_count.pack(side="left")
        self._btn(hr, "⟳", self._snd_fill, small=True).pack(side="right")
        lbw = tk.Frame(lin, bg=PAL["panel"])
        lbw.pack(fill="both", expand=True)
        self.snd_list = self._listbox(lbw)
        self.snd_list.bind("<<ListboxSelect>>", lambda _e: self._snd_pick())
        self.snd_list.bind("<Double-Button-1>", lambda _e: self._play_sound(self.snd_res))

        right = self._card(row)
        right.pack(side="left", fill="both", expand=True, padx=(14, 0))
        head = tk.Frame(right, bg=PAL["panel"])
        head.pack(fill="x", padx=18, pady=(14, 0))
        self.snd_title = tk.Label(head, text="", bg=PAL["panel"], fg=PAL["text"], font=FONT_T, anchor="w")
        self.snd_title.pack(side="left")
        self._btn(head, t("open_folder2"), lambda: self._open_res_folder(self.snd_res), small=True).pack(side="right")
        self.snd_meta = tk.Label(right, text="", bg=PAL["panel"], fg=PAL["dim"], font=FONT_S, anchor="w", justify="left", wraplength=620)
        self.snd_meta.pack(fill="x", padx=18, pady=(2, 8))
        ctl = tk.Frame(right, bg=PAL["panel"])
        ctl.pack(fill="x", padx=18, pady=(0, 8))
        self._btn(ctl, t("snd_play"), lambda: self._play_sound(self.snd_res), accent=True).pack(side="left")
        self._btn(ctl, t("snd_stop"), self._stop_sound).pack(side="left", padx=(6, 0))
        self.snd_loop = tk.BooleanVar(value=False)
        tk.Checkbutton(ctl, text=t("snd_loop"), variable=self.snd_loop, bg=PAL["panel"], fg=PAL["text"], selectcolor=PAL["panel3"],
                       activebackground=PAL["panel"], activeforeground=PAL["text"], font=FONT_S, bd=0, highlightthickness=0).pack(
            side="left", padx=(12, 0))
        size = 220 if self.compact else 270
        self.snd_player = Player(right, 520 if self.compact else 600, size)
        self.snd_player.pack(padx=18)
        self.snd_report = tk.Label(right, text="", bg=PAL["panel"], fg=PAL["dim"], font=FONT_S, anchor="w", justify="left", wraplength=620)
        self.snd_report.pack(fill="x", padx=18, pady=(8, 0))
        self.snd_sol = tk.Label(right, text="", bg=PAL["panel"], fg=PAL["text"], font=FONT_S, anchor="w", justify="left", wraplength=620)
        self.snd_sol.pack(fill="x", padx=18, pady=(6, 0))
        self.snd_fb = FeedbackBar(right, self, lambda: self.snd_res)
        self.snd_fb.pack(side="bottom", fill="x", padx=18, pady=(8, 14))
        self.snd_res = getattr(self, "snd_res", None)
        self._snd_fill()

    def _snd_fill(self) -> None:
        self.snd_items: list[dict | None] = []
        self.snd_list.delete(0, "end")
        items = audio.list_sounds()
        mus = [e for e in items if e["kind"] == "music"]
        sfx = [e for e in items if e["kind"] == "sfx"]
        for title, group, fmt in ((t("snd_music"), mus, lambda e: "  ♫  %s  ·  %s  ·  %d:%02d" % (
                e["name"], self._mood_label(e["category"]), int(e["duration"] or 0) // 60, int(e["duration"] or 0) % 60)),
                                  (t("snd_sfx"), sfx, lambda e: "  •  %s  ·  %s  ·  %.2f s" % (
                                      e["name"], self._cat_label(e["category"]), e["duration"] or 0))):
            if not group:
                continue
            self.snd_list.insert("end", title)
            self.snd_list.itemconfig("end", fg=PAL["dim"], selectbackground=PAL["panel2"], selectforeground=PAL["dim"])
            self.snd_items.append(None)
            for e in group:
                self.snd_list.insert("end", fmt(e))
                self.snd_items.append(e)
        self.snd_count.config(text=t("snd_count", len(items)))
        cur = self.snd_res
        wavs = [str(e["wav"]) if e else None for e in self.snd_items]
        if cur and str(cur.get("wav")) in wavs:
            i = wavs.index(str(cur["wav"]))
            self.snd_list.selection_set(i)
            self.snd_list.see(i)
            self._snd_show(cur)
        elif not items:
            self.snd_title.config(text="")
            self.snd_player.message(t("snd_none"))
        else:
            self.snd_player.message(t("snd_pick"))

    def _snd_pick(self) -> None:
        cur = self.snd_list.curselection()
        if not cur:
            return
        e = self.snd_items[cur[0]]
        if e is None:
            self.snd_list.selection_clear(0, "end")
            return
        self._snd_token = getattr(self, "_snd_token", 0) + 1
        res = self._sound_res(e, slow=False)
        if res is not None:            # kayıtlı rapor + görüntü: anında
            self._snd_show(res)
            return
        # eski kayıt: ölçüm arka planda yapılır, pencere donmaz; bu arada başka şarkı seçilirse sonuç atılır
        token = self._snd_token
        self.snd_title.config(text=e["name"])
        self.snd_meta.config(text=t("snd_preparing"))
        self.snd_report.config(text="", fg=PAL["dim"])
        self.snd_sol.config(text="")
        self.snd_player.message(t("snd_preparing"))
        self.snd_res = {"route": "sound", "kind": e["kind"], "name": e["name"], "category": e["category"], "wav": e["wav"],
                        "frames": [], "files": {"folder": str(e["wav"].parent)}, "issues": [], "metrics": {}, "extra": ""}

        self._snd_want = (token, e)
        if not getattr(self, "_snd_busy", False):
            self._snd_next()

    def _snd_next(self) -> None:
        """Tek arka plan işçisi: hep en son seçilen eski kaydı ölçer (hızlı tıklamada işler birikmez)."""
        want = getattr(self, "_snd_want", None)
        self._snd_want = None
        if want is None:
            self._snd_busy = False
            return
        token, e = want
        self._snd_busy = True

        def done(summ, err) -> None:
            if token == self._snd_token:
                if err:
                    self._fail(err)
                else:
                    self._snd_show(self._res_from(e, summ))
            self._snd_next()
        self._work(lambda: audio.summary(e) or audio.analyze_saved(e), done)

    def _sound_res(self, e: dict, slow: bool = True) -> dict | None:
        """Kayıtlı ses -> pencere sonucu. Önce kayıtlı rapor ve görüntü (hızlı); yoksa slow=True ise yeniden ölçer."""
        summ = audio.summary(e)
        if summ is None:
            if not slow:
                return None
            summ = audio.analyze_saved(e)
        return self._res_from(e, summ)

    def _res_from(self, e: dict, summ: dict) -> dict:
        d = summ["data"]
        if e["kind"] == "music":
            song = d.get("song") or {}
            extra = "%g bpm · %s %s · %s" % (song.get("bpm", 0), song.get("key", ""), song.get("scale", ""),
                                             t("snd_loop_yes") if (d.get("loop") or {}).get("enabled") else t("snd_loop_no"))
        else:
            extra = self._cat_label(e["category"])
        return {"route": "sound", "kind": e["kind"], "name": e["name"], "category": e["category"], "wav": e["wav"],
                "frames": [summ["image"]], "files": {"folder": str(e["wav"].parent)}, "issues": summ["issues"],
                "metrics": summ["metrics"], "extra": extra, "solfege": d.get("solfege") or ""}

    def _sound_meta(self, res: dict) -> str:
        m = res.get("metrics") or {}
        dur = m.get("duration", 0)
        length = ("%d:%02d" % (int(dur) // 60, int(dur) % 60)) if dur >= 10 else ("%.2f s" % dur)
        return "%s  ·  %s  ·  %.1f dBFS" % (res.get("extra", ""), length, m.get("rms_db", 0))

    def _snd_show(self, res: dict) -> None:
        self.snd_res = res
        self.snd_title.config(text=res["name"])
        self.snd_meta.config(text=self._sound_meta(res))
        self.snd_player.show(res["frames"])
        self.snd_loop.set(res.get("kind") == "music")
        bad = [i for i in res.get("issues", []) if i[0] != audio.qa.NOTE]
        if bad:
            self.snd_report.config(text="\n".join("%s · %s" % (i[0], i[2]) for i in bad[:4]), fg=PAL["warn"])
        else:
            self.snd_report.config(text=t("snd_clean"), fg=PAL["ok"])
        sol = res.get("solfege") or ""
        if len(sol) > 420:
            sol = sol[:420].rsplit(" ", 1)[0] + " …"
        self.snd_sol.config(text=(t("snd_solfege") + "  " + sol) if sol else "")

    def _play_sound(self, res: dict | None) -> None:
        if not res or not res.get("wav"):
            return
        if winsound is None:
            self._status(t("snd_noplay"), PAL["warn"])
            return
        flags = winsound.SND_FILENAME | winsound.SND_ASYNC
        loop = res is self.snd_res and self.snd_loop.get()
        if loop:
            flags |= winsound.SND_LOOP
        winsound.PlaySound(str(res["wav"]), flags)
        self._status("♪ " + res["name"], PAL["accent_hi"])

    def _stop_sound(self) -> None:
        if winsound is not None:
            winsound.PlaySound(None, 0)

    def _snd_quick(self, new_seed: bool) -> None:
        if not self._need_ready():
            return
        cat = audio.synth.CATEGORIES[max(0, self.snd_cat.current())]
        seed = random.randrange(10000) if new_seed else 1
        name = "%s %d" % (self._cat_label(cat), seed)
        self._snd_job(lambda: audio.make_sfx(None, cat, seed, name))

    def _snd_compose(self, new_seed: bool) -> None:
        if not self._need_ready():
            return
        mood = self._mood_order()[max(0, self.snd_mood.current())]
        seed = random.randrange(10000) if new_seed else 1
        name = "%s %d" % (self._mood_label(mood), seed)
        self._snd_job(lambda: audio.make_music(None, mood, seed, name))

    def _snd_job(self, fn) -> None:
        def done(res, err) -> None:
            self._set_busy(False)
            if err:
                self._fail(err)
                return
            e = audio.find(res["name"])
            if e:
                r = self._sound_res(e)
                self.snd_res = r
                self._snd_fill()
                self._play_sound(r)
            self._log(t("asset_saved", res["wav"]), "ok")
        self._set_busy(True, t("busy_render"))
        self._work(fn, done)

    # --- Sayfa: Notlar --------------------------------------------------------------------------------------------

    def _page_notes(self, p: tk.Frame) -> None:
        self._head(p, t("nav_notes"), t("notes_sub"))
        bar = tk.Frame(p, bg=PAL["bg"])
        bar.pack(fill="x", pady=(0, 10))
        self.notes_counts = tk.Label(bar, text="", bg=PAL["bg"], fg=PAL["text"], font=FONT_B)
        self.notes_counts.pack(side="left")
        self._btn(bar, t("notes_copy"), lambda: self._copy(t("notes_prompt")), small=True).pack(side="right")
        self._btn(bar, "⟳", self._notes_fill, small=True).pack(side="right", padx=6)
        self.notes_scroll = ScrollFrame(p, PAL["bg"])
        self.notes_scroll.pack(fill="both", expand=True)
        self._notes_fill()

    def _notes_fill(self) -> None:
        if not hasattr(self, "notes_scroll"):
            return
        inner = self.notes_scroll.inner
        for w in inner.winfo_children():
            w.destroy()
        items = list(reversed(feedback.all_items(80)))
        pend = sum(1 for i in items if i.get("status") == "pending")
        replied = sum(1 for i in items if i.get("reply"))
        likes = sum(1 for i in items if i.get("verdict") == "ok")
        self.notes_counts.config(text=t("notes_counts", pend, replied, likes))
        if not items:
            tk.Label(inner, text=t("notes_empty"), bg=PAL["bg"], fg=PAL["dim"], font=FONT).pack(anchor="w", pady=10)
            return
        for it in items:
            ok = it.get("verdict") == "ok"
            waiting = it.get("status") == "pending"
            stripe = PAL["ok"] if ok else (PAL["warn"] if waiting else PAL["accent"])
            card = tk.Frame(inner, bg=PAL["panel"], highlightthickness=1, highlightbackground=PAL["border"])
            card.pack(fill="x", pady=(0, 8), padx=(0, 6))
            tk.Frame(card, bg=stripe, width=4).pack(side="left", fill="y")
            body = tk.Frame(card, bg=PAL["panel"])
            body.pack(side="left", fill="x", expand=True, padx=14, pady=8)
            top = tk.Frame(body, bg=PAL["panel"])
            top.pack(fill="x")
            tk.Label(top, text=("👍  " if ok else "✏  ") + it["target"].get("label", ""), bg=PAL["panel"], fg=PAL["text"], font=FONT_B).pack(side="left")
            tag = t("notes_like") if ok else (t("notes_wait") if waiting else t("notes_fix"))
            tk.Label(top, text=tag, bg=PAL["panel3"], fg=stripe, font=FONT_S, padx=6).pack(side="left", padx=10)
            tk.Label(top, text=it.get("time", ""), bg=PAL["panel"], fg=PAL["dim"], font=FONT_S).pack(side="right")
            if it.get("note"):
                tk.Label(body, text=it["note"], bg=PAL["panel"], fg=PAL["text"], font=FONT_S, anchor="w", justify="left",
                         wraplength=720).pack(fill="x", pady=(4, 0))
            if it.get("reply"):
                tk.Label(body, text="Claude: " + it["reply"], bg=PAL["panel"], fg=PAL["ok"], font=FONT_S, anchor="w", justify="left",
                         wraplength=720).pack(fill="x", pady=(4, 0))

    def _notes_changed(self) -> None:
        self._notes_fill()
        self._paint_nav()

    # --- Bağlanma rehberi -----------------------------------------------------------------------------------------

    def _connect_dialog(self) -> None:
        win = tk.Toplevel(self, bg=PAL["panel"])
        win.title(t("conn_title"))
        win.transient(self)
        win.resizable(False, False)
        f = tk.Frame(win, bg=PAL["panel"])
        f.pack(fill="both", expand=True, padx=22, pady=18)
        tk.Label(f, text=t("conn_title"), bg=PAL["panel"], fg=PAL["text"], font=FONT_T, anchor="w").pack(fill="x")
        tk.Label(f, text=t("conn_note"), bg=PAL["panel"], fg=PAL["dim"], font=FONT_S, anchor="w").pack(fill="x", pady=(2, 12))
        for title, desc, text, h in ((t("conn_code"), t("conn_code_d"), connect_command(), 3),
                                     (t("conn_desk"), t("conn_desk_d"), desktop_config(), desktop_config().count(chr(10)) + 2)):
            tk.Label(f, text=title, bg=PAL["panel"], fg=PAL["accent_hi"], font=FONT_B, anchor="w").pack(fill="x", pady=(6, 0))
            tk.Label(f, text=desc, bg=PAL["panel"], fg=PAL["dim"], font=FONT_S, anchor="w").pack(fill="x")
            box = tk.Text(f, height=h, width=88, wrap="char", bg=PAL["panel2"], fg=PAL["text"], bd=0, font=FONT_MONO, padx=10, pady=8,
                          highlightthickness=1, highlightbackground=PAL["border"])
            box.insert("1.0", text)
            box.config(state="disabled")
            box.pack(fill="x", pady=(4, 4))
            self._btn(f, t("copy"), lambda s=text: self._copy(s), small=True).pack(anchor="e")
        tk.Label(f, text=t("conn_test"), bg=PAL["panel"], fg=PAL["text"], font=FONT_S, anchor="w", justify="left", wraplength=620).pack(
            fill="x", pady=(12, 10))
        self._btn(f, t("close"), win.destroy, accent=True).pack(anchor="e")
        win.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - win.winfo_width()) // 2
        y = self.winfo_rooty() + (self.winfo_height() - win.winfo_height()) // 3
        win.geometry("+%d+%d" % (max(0, x), max(0, y)))
        win.grab_set()

    # --- Durum, akış, dil ------------------------------------------------------------------------------------------

    def _paint_pills(self) -> None:
        key, color = getattr(self, "_mcp_state", ("", PAL["dim"]))
        self.mcp_pill.config(text=t(key, pixel_mcp.get_port()) if key else "", fg=color)
        if self.claude_last:
            self.claude_pill.config(text=t("claude_seen", *self.claude_last), fg=PAL["ok"])
        else:
            self.claude_pill.config(text=t("claude_wait"), fg=PAL["warn"])

    def _status(self, text: str, color: str = PAL["dim"]) -> None:
        self.status.config(text=text, fg=color)

    def _toggle_log(self) -> None:
        self.log_open = not self.log_open
        if self.log_open:
            self.log_frame.pack(side="bottom", fill="x", before=self.content.master)
            self.logbox.see("end")
        else:
            self.log_frame.pack_forget()
        self.log_btn.config(text=t("log_hide") if self.log_open else t("log_show"))

    def _log_write(self, stamp: str, text: str, tag: str) -> None:
        self.logbox.config(state="normal")
        self.logbox.insert("end", stamp + text + "\n", tag or ())
        self.logbox.see("end")
        self.logbox.config(state="disabled")

    def _log(self, text: str, tag: str = "") -> None:
        stamp = time.strftime("%H:%M:%S  ")
        self._log_entries.append((stamp, text, tag))
        del self._log_entries[:-400]
        self._log_write(stamp, text, tag)
        if tag in ("ok", "bad"):
            self._status(text, PAL["ok"] if tag == "ok" else PAL["bad"])

    def _toggle_lang(self) -> None:
        if self.busy:
            self._status(t("busy_wait"), PAL["warn"])
            return
        i18n.set_lang("en" if i18n.get_lang() == "tr" else "tr")
        self._rebuild()

    def _rebuild(self) -> None:
        """Seçilen dille arayüzü yeniden kurar; sayfa, sonuçlar ve akış korunur."""
        for w in self.winfo_children():
            w.destroy()
        for r in self.history:
            r.pop("_thumb", None)
        self._build()

    # --- İş parçacığı köprüsü -------------------------------------------------------------------------------------

    def post(self, fn, *args) -> None:
        self.q.put((fn, args))

    def _pump(self) -> None:
        try:
            while True:
                fn, args = self.q.get_nowait()
                fn(*args)
        except queue.Empty:
            pass
        self.after(50, self._pump)

    def _work(self, fn, on_done=None) -> None:
        """fn'yi arka planda çalıştırır; sonucu/hatayı arayüz iş parçacığında on_done(result, error) ile verir."""
        def run() -> None:
            try:
                res, err = fn(), None
            except Exception as e:  # noqa: BLE001
                res, err = None, e
            if on_done is not None:
                self.post(on_done, res, err)
        threading.Thread(target=run, daemon=True).start()

    def _set_busy(self, on: bool, text: str = "") -> None:
        self.busy = on
        if on:
            self.progress.pack(side="right", padx=8)
            self.progress.start(12)
        else:
            self.progress.stop()
            self.progress.pack_forget()
        if text:
            self._status(text, PAL["warn"] if on else PAL["dim"])

    def _need_ready(self) -> bool:
        if self.busy:
            self._status(t("busy_wait"), PAL["warn"])
            return False
        return True

    def _progress(self, text: str) -> None:
        self.post(lambda: (self._status(text, PAL["warn"]), self._log(text)))

    def _fail(self, err: Exception) -> None:
        self._log(t("error") + str(err), "bad")

    # --- Açılış ve MCP --------------------------------------------------------------------------------------------

    def _boot(self) -> None:
        try:
            self.mcp_server = pixel_mcp.serve(on_change=lambda m: self.post(self._on_mcp_character, m),
                                              on_log=lambda s: self.post(self._log, s, "dim"),
                                              on_event=lambda ev: self.post(self._on_mcp_event, ev),
                                              on_call=lambda name: self.post(self._on_call, name))
            self._mcp_state = ("mcp_ready", PAL["dim"])
            self._log(t("mcp_log_ready", pixel_mcp.get_port()), "dim")
        except OSError:
            self._mcp_state = ("mcp_busy", PAL["warn"])
            self._log(t("mcp_log_busy", pixel_mcp.get_port()), "bad")
        self._paint_pills()
        self._log(t("claude_mcp_log"), "dim")

    def _on_call(self, name: str) -> None:
        self.claude_last = (name, time.strftime("%H:%M"))
        self._paint_pills()

    def _on_mcp_character(self, meta: dict) -> None:
        self._got_char2d(meta)

    def _on_mcp_event(self, ev: dict) -> None:
        """Claude sohbeti bir şey çizdi: Canlı sayfada göster, ilgili sayfayı tazele."""
        try:
            kind = ev.get("type")
            if kind == "asset":
                res = asset_pipeline.render_kind(ev["kind_id"], int(ev.get("seed") or 0), ev.get("theme") or None)
                self._add_result(res)
                self._log(t("mcp_got_asset", res["name"]), "ok")
            elif kind == "background":
                res = asset_pipeline.make_background("", ev.get("theme"), int(ev.get("seed") or 0), ev.get("time"))
                self._add_result(res)
                self._log(t("mcp_got_asset", res["name"]), "ok")
            elif kind == "char3d":
                from . import blender3d
                folder = blender3d.characters_root() / ev["key"]
                frames = blender3d.front_frames(folder)
                if not frames:
                    return
                self._add_result({"name": ev["key"], "frames": frames, "frame_ms": 100, "seed": 0, "route": "char3d",
                                  "files": {"folder": str(folder)}})
                self.char_sel = {"kind": "3d", "key": ev["key"], "folder": folder}
                self._chars_fill()
                self._mark_unseen("chars")
                self._log(t("mcp_got_asset", ev["key"]), "ok")
            elif kind == "feedback":
                self._notes_changed()
                self._mark_unseen("notes")
                self._log(t("fb_claude_replied"), "ok")
            elif kind == "sound":
                e = audio.find(ev.get("name") or "")
                if e is None:
                    return
                res = self._sound_res(e)
                self.snd_res = res
                self._snd_fill()
                self._add_result(res)
                self._mark_unseen("sounds")
                self._log(t("mcp_got_asset", e["name"]), "ok")
            elif kind == "pack":
                pk = packs.load(ev.get("pack") or "")
                if pk is None:
                    return
                self.pack_cur = pk
                self._pk_refresh_packs()
                self._pk_fill(keep=ev.get("piece"))
                if ev.get("piece"):
                    self._pk_show_selected()
                else:
                    self._pk_show_pack()
                self._mark_unseen("packs")
                done, total = packs.progress(pk)
                if done:
                    self._add_result({"route": "pack", "name": pk["name"], "frames": [packs.preview_sheet(pk, scale=1)],
                                      "files": {"folder": str(packs.folder_of(pk))}, "summary": pk.get("summary") or ""})
                self._log(t("mcp_got_pack", pk["name"], done, total), "ok")
        except Exception as e:  # noqa: BLE001
            self._fail(e)

    def _on_close(self) -> None:
        self._stop_sound()
        if self.mcp_server is not None:
            self.mcp_server.shutdown()
            self.mcp_server.server_close()
        self.destroy()


def main() -> None:
    App().mainloop()


if __name__ == "__main__":
    main()
