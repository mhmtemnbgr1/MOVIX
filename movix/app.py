"""Movix penceresi (Tkinter): solda karakter isteği + 3 öneri, sağda 4 yönlü piksel karakter animasyonları."""
from __future__ import annotations

import queue
import random
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

from . import asset_pipeline, claude_runner, pack as packs, config, i18n, pixel_mcp, pixel_prompts
from . import pixel_pipeline as pipeline
from .pixel import assets, designer, library, themes
from .pixel.canvas import on_bg
from .i18n import t

PAL = {"bg": "#0c0f16", "panel": "#141823", "panel2": "#1b2130", "panel3": "#232a3b", "border": "#262d3e", "text": "#e8ebf2", "dim": "#8a93a8",
       "accent": "#7c9cff", "accent_hi": "#9bb2ff", "on_accent": "#0b0f1a", "ok": "#4cc38a", "bad": "#ef5b5b", "warn": "#e8b64c"}
FONT = ("Segoe UI", 10)
FONT_B = ("Segoe UI", 10, "bold")
FONT_H = ("Segoe UI Semibold", 17)
FONT_T = ("Segoe UI Semibold", 12)
FONT_S = ("Segoe UI", 9)
FONT_SB = ("Segoe UI Semibold", 9)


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
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        need = self.inner.winfo_reqheight() > self.canvas.winfo_height() + 1
        if need and not self.bar.winfo_ismapped():
            self.bar.pack(side="right", fill="y", before=self.canvas)
        elif not need and self.bar.winfo_ismapped():
            self.bar.pack_forget()
            self.canvas.yview_moveto(0)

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
        except tk.TclError:  # dil değişince eski panel yok edilmiş olabilir
            pass

    def scroll_to(self, widget: tk.Misc) -> None:
        """Verilen öğeyi görünür bölgenin üstüne getirir."""
        self.update_idletasks()
        total = max(1, self.inner.winfo_height())
        y = widget.winfo_rooty() - self.inner.winfo_rooty()
        self.canvas.yview_moveto(max(0.0, min(1.0, (y - 8) / total)))


class AnimBox(tk.Frame):
    """Bir animasyonun döngüde oynadığı kart."""

    def __init__(self, master: tk.Misc, title: str, frame: int, zoom: int) -> None:
        super().__init__(master, bg=PAL["panel"], highlightthickness=1, highlightbackground=PAL["border"])
        self.zoom = zoom  # piksel kareler tam sayı katıyla büyütülür (keskin kalır)
        size = frame * zoom
        self.size = size
        head = tk.Frame(self, bg=PAL["panel"])
        head.pack(fill="x", padx=12, pady=(10, 6))
        tk.Frame(head, bg=PAL["accent"], width=3, height=14).pack(side="left", padx=(0, 8))
        self.title_lbl = tk.Label(head, text=title, bg=PAL["panel"], fg=PAL["text"], font=FONT_B)
        self.title_lbl.pack(side="left")
        self.canvas = tk.Canvas(self, width=size, height=size, bg=PAL["panel2"], highlightthickness=0)
        self.canvas.pack(padx=12)
        self.caption = tk.Label(self, text="", bg=PAL["panel"], fg=PAL["dim"], font=FONT_S)
        self.caption.pack(anchor="w", padx=12, pady=(6, 10))
        self._frames: list[tk.PhotoImage] = []
        self._fps = 8
        self._i = 0
        self._job: str | None = None
        self._item = self.canvas.create_image(size // 2, size // 2, image="")

    def set_frames(self, files: list[Path], fps: int) -> None:
        self.stop()
        self._frames = []
        for f in files:
            try:
                img = tk.PhotoImage(file=str(f))
            except tk.TclError:
                continue
            self._frames.append(img.zoom(self.zoom, self.zoom) if self.zoom > 1 else img)
        self._fps = max(1, fps)
        self._i = 0
        self.caption.config(text=t("frames_fps", len(self._frames), self._fps) if self._frames else "")
        if self._frames:
            self._tick()

    def clear(self) -> None:
        self.stop()
        self._frames = []
        self.canvas.itemconfig(self._item, image="")
        self.caption.config(text="")

    def stop(self) -> None:
        if self._job is not None:
            self.after_cancel(self._job)
            self._job = None

    def _tick(self) -> None:
        if not self._frames:
            return
        self.canvas.itemconfig(self._item, image=self._frames[self._i % len(self._frames)])
        self._i += 1
        self._job = self.after(int(1000 / self._fps), self._tick)


class App(tk.Tk):
    def __init__(self, boot: bool = True) -> None:
        super().__init__()
        self.title("Movix")
        self.configure(bg=PAL["bg"])
        assets = Path(__file__).parent / "assets"
        try:
            if sys.platform == "win32":
                import ctypes  # görev çubuğunda python.exe yerine kendi simgesi görünsün
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("movix.app")
                self.iconbitmap(default=str(assets / "icon.ico"))
            self._icon = tk.PhotoImage(file=str(assets / "icon.png")).subsample(4, 4)
            self.iconphoto(True, self._icon)
        except (tk.TclError, OSError):
            pass
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.compact = sw < 1500  # dar ekran: animasyon kutucukları küçülür
        self.left_w = 380 if self.compact else 420
        w, h = min(1320, int(sw * 0.94)), min(840, int(sh * 0.9))
        self.geometry("%dx%d+%d+%d" % (w, h, (sw - w) // 2, max(0, (sh - h) // 2 - 20)))
        self.minsize(min(1000, w), min(660, h))
        self.q: "queue.Queue" = queue.Queue()
        self.cancel: claude_runner.Cancel | None = None
        self.busy = False
        self.ideas: list[dict] = []
        self.current: dict | None = None  # {title, concept, folder}
        self._placeholder = True
        self._pills = {"claude": ("", PAL["dim"]), "mcp": ("", PAL["dim"])}
        self.mcp_server = None
        self.claude_ok: bool | None = None   # Claude Code CLI giriş yapılmış mı (açılışta kontrol edilir)
        self.anim = "walk"
        self._log_entries: list = []
        self._style()
        self._build()
        self.update_idletasks()
        need = self.winfo_reqwidth() + 8  # içerik ne kadar genişlik istiyorsa pencere en az o kadar olsun
        w2 = min(max(w, need), sw - 10)
        self.geometry("%dx%d+%d+%d" % (w2, h, max(0, (sw - w2) // 2), max(0, (sh - h) // 2 - 20)))
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(50, self._pump)
        if boot:
            self.after(200, self._boot)

    # --- Stil ve yerleşim -------------------------------------------------------------------------

    def _style(self) -> None:
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("TCombobox", fieldbackground=PAL["panel2"], background=PAL["panel3"], foreground=PAL["text"], arrowcolor=PAL["text"],
                     bordercolor=PAL["border"], lightcolor=PAL["panel2"], darkcolor=PAL["panel2"], padding=4)
        st.map("TCombobox", fieldbackground=[("readonly", PAL["panel2"])], foreground=[("readonly", PAL["text"])])
        st.configure("Horizontal.TProgressbar", troughcolor=PAL["panel3"], background=PAL["accent"], bordercolor=PAL["panel3"],
                     lightcolor=PAL["accent"], darkcolor=PAL["accent"], thickness=6)
        st.configure("Dark.Vertical.TScrollbar", background=PAL["panel3"], troughcolor=PAL["panel"], bordercolor=PAL["panel"],
                     arrowcolor=PAL["dim"], lightcolor=PAL["panel3"], darkcolor=PAL["panel3"], gripcount=0, width=10)
        st.map("Dark.Vertical.TScrollbar", background=[("active", PAL["accent"])])
        self.option_add("*TCombobox*Listbox.background", PAL["panel2"])
        self.option_add("*TCombobox*Listbox.foreground", PAL["text"])
        self.option_add("*TCombobox*Listbox.selectBackground", PAL["accent"])
        self.option_add("*TCombobox*Listbox.selectForeground", PAL["on_accent"])

    def _btn(self, parent: tk.Misc, text: str, cmd, accent: bool = False, small: bool = False) -> tk.Button:
        base = PAL["accent"] if accent else PAL["panel3"]
        hover = PAL["accent_hi"] if accent else PAL["border"]
        b = tk.Button(parent, text=text, command=cmd, font=FONT_B if accent else FONT, bd=0, relief="flat", padx=10 if small else 14,
                      pady=4 if small else 7, cursor="hand2", bg=base, fg=PAL["on_accent"] if accent else PAL["text"],
                      activebackground=hover, activeforeground=PAL["on_accent"] if accent else PAL["text"], disabledforeground=PAL["dim"],
                      highlightthickness=0)
        b.bind("<Enter>", lambda _e: b.config(bg=hover) if str(b["state"]) == "normal" else None)
        b.bind("<Leave>", lambda _e: b.config(bg=base))
        return b

    def _section(self, parent: tk.Misc, number: str, title: str, hint: str = "") -> None:
        row = tk.Frame(parent, bg=PAL["panel"])
        row.pack(fill="x", pady=(0, 6))
        tk.Label(row, text=number, bg=PAL["accent"], fg=PAL["on_accent"], font=FONT_SB, width=2).pack(side="left")
        tk.Label(row, text=title, bg=PAL["panel"], fg=PAL["text"], font=FONT_T).pack(side="left", padx=8)
        if hint:
            tk.Label(parent, text=hint, bg=PAL["panel"], fg=PAL["dim"], font=FONT_S, wraplength=self.left_w - 80, justify="left").pack(
                anchor="w", pady=(0, 8))

    def _build(self) -> None:
        top = tk.Frame(self, bg=PAL["panel"], highlightthickness=1, highlightbackground=PAL["border"])
        top.pack(fill="x", padx=14, pady=(14, 10))
        tk.Label(top, text="◆", bg=PAL["panel"], fg=PAL["accent"], font=("Segoe UI", 16)).pack(side="left", padx=(16, 6), pady=10)
        tk.Label(top, text="Movix", bg=PAL["panel"], fg=PAL["text"], font=FONT_H).pack(side="left")
        tk.Label(top, text=t("app_subtitle"), bg=PAL["panel"], fg=PAL["dim"], font=FONT).pack(side="left", padx=12)
        self.lang_btn = self._btn(top, t("lang_button"), self._toggle_lang, small=True)
        self.lang_btn.pack(side="right", padx=(6, 14))
        self.claude_pill = tk.Label(top, text="", bg=PAL["panel"], font=FONT_S)
        self.claude_pill.pack(side="right", padx=(6, 6))
        self.mcp_pill = tk.Label(top, text="", bg=PAL["panel"], font=FONT_S)
        self.mcp_pill.pack(side="right", padx=6)
        self._set_pill("claude", *self._pills["claude"])
        self._set_pill("mcp", *self._pills["mcp"])

        body = tk.Frame(self, bg=PAL["bg"])
        body.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        left = tk.Frame(body, bg=PAL["panel"], width=self.left_w, highlightthickness=1, highlightbackground=PAL["border"])
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        right = tk.Frame(body, bg=PAL["bg"])
        right.pack(side="left", fill="both", expand=True, padx=(14, 0))
        self._build_left(left)
        self._build_right(right)

    def _build_left(self, p: tk.Frame) -> None:
        # Alt çubuk (durum, ilerleme, iptal) kaydırmanın dışında kalır: iş sürerken her zaman görünür.
        footer = tk.Frame(p, bg=PAL["panel2"], highlightthickness=1, highlightbackground=PAL["border"])
        footer.pack(side="bottom", fill="x")
        fin = tk.Frame(footer, bg=PAL["panel2"])
        fin.pack(fill="x", padx=14, pady=10)
        self.status = tk.Label(fin, text=t("ready"), bg=PAL["panel2"], fg=PAL["dim"], font=FONT_S, wraplength=self.left_w - 60, justify="left", anchor="w")
        self.status.pack(fill="x")
        self.progress = ttk.Progressbar(fin, mode="indeterminate", style="Horizontal.TProgressbar")
        self.cancel_btn = self._btn(fin, t("cancel"), self._on_cancel, small=True)

        self.scroll = ScrollFrame(p, PAL["panel"])
        self.scroll.pack(side="top", fill="both", expand=True)
        inner = tk.Frame(self.scroll.inner, bg=PAL["panel"])
        inner.pack(fill="both", expand=True, padx=16, pady=14)

        self._section(inner, "1", t("sec1_title"), t("sec1_hint"))
        self.request = tk.Text(inner, height=4, wrap="word", bg=PAL["panel2"], fg=PAL["dim"], insertbackground=PAL["text"], bd=0, font=FONT,
                               padx=10, pady=8, highlightthickness=1, highlightbackground=PAL["border"], highlightcolor=PAL["accent"])
        self.request.pack(fill="x", pady=(0, 10))
        self.request.insert("1.0", t("placeholder"))
        self._placeholder = True
        self.request.bind("<FocusIn>", self._req_focus_in)
        self.request.bind("<FocusOut>", self._req_focus_out)
        self.request.bind("<Control-Return>", lambda _e: (self._suggest(), "break")[1])

        brow = tk.Frame(inner, bg=PAL["panel"])
        brow.pack(fill="x")
        self.suggest_btn = self._btn(brow, t("suggest"), self._suggest, accent=True)
        self.suggest_btn.pack(side="left", fill="x", expand=True)
        self.direct_btn = self._btn(brow, t("direct"), self._direct)
        self.direct_btn.pack(side="left", padx=(8, 0))

        self.cards = tk.Frame(inner, bg=PAL["panel"])
        self.cards.pack(fill="x", pady=(12, 0))

        tk.Frame(inner, bg=PAL["border"], height=1).pack(fill="x", pady=14)
        self._section(inner, "2", t("sec2_title"), t("sec2_hint"))
        rrow = tk.Frame(inner, bg=PAL["panel"])
        rrow.pack(fill="x", pady=(0, 4))
        self.refine = tk.Entry(rrow, bg=PAL["panel2"], fg=PAL["text"], insertbackground=PAL["text"], bd=0, font=FONT, highlightthickness=1,
                               highlightbackground=PAL["border"], highlightcolor=PAL["accent"])
        self.refine.pack(side="left", fill="x", expand=True, ipady=7)
        self.refine.bind("<Return>", lambda _e: self._refine())
        self.refine_btn = self._btn(rrow, t("apply"), self._refine)
        self.refine_btn.pack(side="left", padx=(8, 0))
        self._build_assets(inner)
        self._build_packs(inner)

    # --- Asset üretimi (sınırsız: hazır türler + kütüphane tarifleri + Claude + arka plan + paket) ------------

    CAT_NAMES = {"tile": ("Karo", "Tile"), "prop": ("Dekor", "Prop"), "item": ("Eşya", "Item"), "weapon": ("Silah", "Weapon"),
                 "building": ("Yapı", "Building"), "plant": ("Bitki", "Plant"), "creature": ("Yaratık", "Creature"),
                 "effect": ("Efekt", "Effect"), "icon": ("İkon", "Icon"), "ui": ("Arayüz", "UI"), "decal": ("Süs", "Decal"),
                 "furniture": ("Mobilya", "Furniture"), "vehicle": ("Araç", "Vehicle"), "terrain": ("Arazi", "Terrain"),
                 "other": ("Diğer", "Other")}

    def _asset_choices(self) -> list[tuple[str, str]]:
        li = 0 if i18n.get_lang() == "tr" else 1
        out = [("bg", t("asset_kind_bg"))]
        for k in library.kinds(i18n.get_lang()):
            cat = self.CAT_NAMES.get(k["category"], (k["category"], k["category"]))[li]
            star = "★ " if k["source"] == "blueprint" else ""
            out.append((k["id"], "%s%s · %s" % (star, cat, k["name"])))
        return out

    def _theme_choices(self) -> list[tuple[str | None, str]]:
        lang = i18n.get_lang()
        return [(None, t("asset_theme_auto"))] + [(k, themes.label(k, lang)) for k in themes.all_themes()]

    def _build_assets(self, inner: tk.Frame) -> None:
        tk.Frame(inner, bg=PAL["border"], height=1).pack(fill="x", pady=14)
        self._section(inner, "3", t("ws_assets_title"), t("ws_assets_hint"))
        self._claude_card(inner, t("ws_assets_card"))
        last = getattr(self, "asset_last", None)
        sel = tk.Frame(inner, bg=PAL["panel"])
        sel.pack(fill="x", pady=(0, 8))
        sel.columnconfigure(1, weight=1)
        tk.Label(sel, text=t("asset_kind"), bg=PAL["panel"], fg=PAL["dim"], font=FONT_S).grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.asset_items = self._asset_choices()
        self.asset_kind = ttk.Combobox(sel, state="readonly", values=[label for _k, label in self.asset_items], height=24)
        self.asset_kind.grid(row=0, column=1, sticky="ew")
        keys = [k for k, _l in self.asset_items]
        self.asset_kind.current(keys.index(last["kind"]) if last and last["kind"] in keys else 0)
        tk.Label(sel, text=t("asset_theme"), bg=PAL["panel"], fg=PAL["dim"], font=FONT_S).grid(row=1, column=0, sticky="w", padx=(0, 8), pady=(6, 0))
        self.theme_items = self._theme_choices()
        self.asset_theme = ttk.Combobox(sel, state="readonly", values=[label for _k, label in self.theme_items], height=20)
        self.asset_theme.grid(row=1, column=1, sticky="ew", pady=(6, 0))
        tkeys = [k for k, _l in self.theme_items]
        self.asset_theme.current(tkeys.index(last.get("theme")) if last and last.get("theme") in tkeys else 0)
        arow = tk.Frame(inner, bg=PAL["panel"])
        arow.pack(fill="x")
        self.asset_btn = self._btn(arow, t("asset_make"), lambda: self._make_asset(new_seed=False), accent=True)
        self.asset_btn.pack(side="left", fill="x", expand=True)
        self._btn(arow, t("asset_again"), lambda: self._make_asset(new_seed=True)).pack(side="left", padx=(8, 0))
        self._btn(arow, "📂", self._open_assets).pack(side="left", padx=(8, 0))
        box = tk.Frame(inner, bg=PAL["panel2"], highlightthickness=1, highlightbackground=PAL["border"])
        box.pack(fill="x", pady=(10, 0))
        self.asset_canvas = tk.Canvas(box, width=208, height=208, bg=PAL["panel2"], highlightthickness=0)
        self.asset_canvas.pack(pady=8)
        self.asset_caption = tk.Label(box, text="", bg=PAL["panel2"], fg=PAL["dim"], font=FONT_S, wraplength=self.left_w - 70,
                                      justify="left")
        self.asset_caption.pack(fill="x", padx=10, pady=(0, 8))
        self._build_feedback(box)
        self._asset_photos: list = []
        self._asset_anim = None
        if getattr(self, "asset_result", None):
            self._show_asset(self.asset_result)

    def _build_feedback(self, box: tk.Frame) -> None:
        """Gösterilen asset için onay ya da düzeltme notu: dosyaya yazılır, Claude sohbette MCP ile okur."""
        fb = tk.Frame(box, bg=PAL["panel2"])
        fb.pack(fill="x", padx=10, pady=(0, 8))
        self.fb_note = tk.Entry(fb, bg=PAL["panel3"], fg=PAL["text"], insertbackground=PAL["text"], relief="flat", font=FONT_S)
        self.fb_note.pack(fill="x", ipady=4)
        self._fb_ph = True
        self.fb_note.insert(0, t("fb_note_ph"))
        self.fb_note.config(fg=PAL["dim"])

        def focus_in(_e=None):
            if self._fb_ph:
                self.fb_note.delete(0, "end")
                self.fb_note.config(fg=PAL["text"])
                self._fb_ph = False
        self.fb_note.bind("<FocusIn>", focus_in)
        row = tk.Frame(fb, bg=PAL["panel2"])
        row.pack(fill="x", pady=(6, 0))
        self._btn(row, t("fb_like"), lambda: self._send_feedback("ok"), small=True).pack(side="left")
        self._btn(row, t("fb_fix"), lambda: self._send_feedback("fix"), small=True).pack(side="left", padx=(6, 0))
        self.fb_status = tk.Label(fb, text="", bg=PAL["panel2"], fg=PAL["dim"], font=FONT_S, anchor="w", justify="left",
                                  wraplength=self.left_w - 90)
        self.fb_status.pack(fill="x", pady=(6, 0))
        self._fb_refresh()

    def _send_feedback(self, verdict: str) -> None:
        from . import feedback
        res = getattr(self, "asset_result", None)
        if not res:
            self.fb_status.config(text=t("fb_nothing"), fg=PAL["warn"])
            return
        note = "" if self._fb_ph else self.fb_note.get().strip()
        if verdict == "fix" and not note:
            self.fb_status.config(text=t("fb_need_note"), fg=PAL["warn"])
            self.fb_note.focus_set()
            return
        item = feedback.add(feedback.target_of(res), verdict, note)
        self.fb_note.delete(0, "end")
        self._log(t("fb_saved_ok" if verdict == "ok" else "fb_saved_fix", item["target"]["label"]), "ok")
        self._fb_refresh()

    def _fb_refresh(self) -> None:
        from . import feedback
        if not hasattr(self, "fb_status"):
            return
        items = feedback.all_items(30)
        pend = [i for i in items if i.get("status") == "pending"]
        replied = [i for i in items if i.get("reply")]
        lines = [t("fb_pending", len(pend))] if pend else []
        if replied:
            last = replied[-1]
            lines.append(t("fb_reply", last["target"].get("label", ""), last["reply"]))
        self.fb_status.config(text="\n".join(lines), fg=PAL["warn"] if pend else PAL["dim"])

    def _claude_card(self, inner: tk.Frame, text: str) -> None:
        card = tk.Frame(inner, bg=PAL["panel2"], highlightthickness=1, highlightbackground=PAL["accent"])
        card.pack(fill="x", pady=(0, 10))
        tk.Label(card, text=t("ws_card_title"), bg=PAL["panel2"], fg=PAL["accent"], font=FONT_SB, anchor="w").pack(
            fill="x", padx=10, pady=(8, 2))
        tk.Label(card, text=text, bg=PAL["panel2"], fg=PAL["text"], font=FONT_S, anchor="w", justify="left",
                 wraplength=self.left_w - 90).pack(fill="x", padx=10, pady=(0, 8))

    def _make_asset(self, new_seed: bool) -> None:
        """Kütüphanedeki bir türü (hazır ya da Claude'un sohbette tasarladığı) seçilen tema ve tohumla burada çizer."""
        i = self.asset_kind.current()
        if i < 0:
            return
        kind = self.asset_items[i][0]
        theme = self.theme_items[max(0, self.asset_theme.current())][0]
        last = getattr(self, "asset_last", None)
        same = last and last["kind"] == kind and last.get("theme") == theme
        seed = random.randrange(10000) if (new_seed or not same) else last["seed"]
        self.asset_last = {"kind": kind, "seed": seed, "theme": theme}
        may_claude = False
        self.asset_caption.config(text=t("as_working"), fg=PAL["warn"])

        def job() -> dict:
            if kind == "bg":
                return asset_pipeline.make_background("", theme, seed)
            return asset_pipeline.render_kind(kind, seed, theme)

        def done(res, err) -> None:
            if may_claude:
                self._set_busy(False)
            if err:
                self.asset_caption.config(text=t("error") + str(err), fg=PAL["bad"])
                if str(err) != claude_runner.CANCELLED:
                    self._log(t("error") + str(err), "bad")
                return
            self.asset_result = res
            if res.get("new_kind"):
                self.asset_items = self._asset_choices()
                self.asset_kind.config(values=[label for _k, label in self.asset_items])
                keys = [k for k, _l in self.asset_items]
                if res["kind_id"] in keys:
                    self.asset_kind.current(keys.index(res["kind_id"]))
                    self.asset_last["kind"] = res["kind_id"]
            self._show_asset(res)
            self._log(t("asset_saved", res["files"].get("folder") or res["files"].get("png")), "ok")
        self._work(job, done)

    def _show_asset(self, res: dict) -> None:
        if self._asset_anim is not None:
            self.after_cancel(self._asset_anim)
            self._asset_anim = None
        frames = res["frames"]
        imgs = []
        for k in range(len(frames)):
            one = dict(res, frames=[frames[k]])
            imgs.append(ImageTk.PhotoImage(asset_pipeline.preview(one, 200)))
        self._asset_photos = imgs
        tall = max(208, imgs[0].height() + 8)
        self.asset_canvas.config(height=tall, width=max(208, imgs[0].width() + 8))
        cw = int(self.asset_canvas["width"])

        def tick(k: int = 0) -> None:
            self.asset_canvas.delete("all")
            self.asset_canvas.create_image(cw // 2, tall // 2, image=imgs[k % len(imgs)])
            if len(imgs) > 1:
                self._asset_anim = self.after(int(res.get("frame_ms") or 120), tick, k + 1)
        tick()
        im = frames[0]
        parts = ["%s · %d×%d px" % (res.get("name", ""), im.width, im.height)]
        if res.get("route") == "background":
            parts[0] = "%s · %s" % (res.get("name", ""), t("as_bg_layers", len(asset_pipeline.backgrounds.ORDER)))
        elif res.get("route") == "char3d":
            parts[0] = "%s · 8 %s · %d %s" % (res.get("name", ""), "yön" if i18n.get_lang() == "tr" else "directions",
                                             len(frames), "kare" if i18n.get_lang() == "tr" else "frames")
        elif res.get("route") == "pack":
            parts[0] = "%s · %s" % (res.get("name", ""), t("as_pack_done", len(res.get("items") or [])))
        else:
            parts[0] += " · %s %d" % (t("asset_variant"), res.get("seed", 0))
            if len(frames) > 1:
                parts[0] += " · %d kare" % len(frames) if i18n.get_lang() == "tr" else " · %d frames" % len(frames)
        if res.get("theme"):
            parts.append(t("as_theme_l", themes.label(res["theme"], i18n.get_lang()) if isinstance(res["theme"], str) else "custom"))
        if res.get("summary"):
            parts.append(res["summary"])
        if res.get("options"):
            parts.append(t("asset_understood", ", ".join("%s=%s" % kv for kv in res["options"].items())))
        path = res["files"].get("folder") or res["files"].get("png")
        if path:
            parts.append(t("asset_saved", Path(path).name))
        self.asset_caption.config(text="\n".join(parts), fg=PAL["dim"])

    # --- Paket: parça parça (texture / asset pack) -----------------------------------------------------

    def _build_packs(self, inner: tk.Frame) -> None:
        tk.Frame(inner, bg=PAL["border"], height=1).pack(fill="x", pady=14)
        self._section(inner, "4", t("ws_packs_title"), t("ws_packs_hint"))
        self._claude_card(inner, t("ws_packs_card"))
        sel = tk.Frame(inner, bg=PAL["panel"])
        sel.pack(fill="x", pady=(0, 8))
        sel.columnconfigure(1, weight=1)
        tk.Label(sel, text=t("pk_open"), bg=PAL["panel"], fg=PAL["dim"], font=FONT_S).grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.pk_pick = ttk.Combobox(sel, state="readonly", height=16)
        self.pk_pick.grid(row=0, column=1, sticky="ew")
        self.pk_pick.bind("<<ComboboxSelected>>", lambda _e: self._pk_open_selected())
        row = tk.Frame(inner, bg=PAL["panel"])
        row.pack(fill="x")
        self.pk_btns = []
        for key, cmd, acc in (("pk_export", self._pk_export, True),):
            b = self._btn(row, t(key), cmd, accent=acc)
            b.pack(side="left", fill="x", expand=True, padx=(0 if not self.pk_btns else 6, 0))
            self.pk_btns.append(b)
        self._btn(row, "📂", self._pk_folder).pack(side="left", padx=(6, 0))
        self.pk_status = tk.Label(inner, text="", bg=PAL["panel"], fg=PAL["dim"], font=FONT_S, anchor="w", justify="left",
                                  wraplength=self.left_w - 80)
        self.pk_status.pack(fill="x", pady=(8, 4))
        lb_frame = tk.Frame(inner, bg=PAL["panel2"], highlightthickness=1, highlightbackground=PAL["border"])
        lb_frame.pack(fill="x")
        self.pk_list = tk.Listbox(lb_frame, height=10, bg=PAL["panel2"], fg=PAL["text"], selectbackground=PAL["accent"],
                                  selectforeground=PAL["on_accent"], bd=0, highlightthickness=0, font=FONT_S, activestyle="none")
        sb = ttk.Scrollbar(lb_frame, orient="vertical", command=self.pk_list.yview)
        self.pk_list.config(yscrollcommand=sb.set)
        self.pk_list.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=4)
        sb.pack(side="right", fill="y")
        self.pk_list.bind("<<ListboxSelect>>", lambda _e: self._pk_show_selected())
        prow = tk.Frame(inner, bg=PAL["panel"])
        prow.pack(fill="x", pady=(8, 0))
        for key, cmd in (("pk_rebuild", lambda: self._pk_build_one(new_seed=True)), ("pk_remove", self._pk_remove)):
            b = self._btn(prow, t(key), cmd, small=True)
            b.pack(side="left", fill="x", expand=True, padx=(0 if key == "pk_rebuild" else 4, 0))
            self.pk_btns.append(b)
        box = tk.Frame(inner, bg=PAL["panel2"], highlightthickness=1, highlightbackground=PAL["border"])
        box.pack(fill="x", pady=(10, 0))
        self.pk_canvas = tk.Canvas(box, width=208, height=208, bg=PAL["panel2"], highlightthickness=0)
        self.pk_canvas.pack(pady=8)
        self.pk_caption = tk.Label(box, text="", bg=PAL["panel2"], fg=PAL["dim"], font=FONT_S, wraplength=self.left_w - 70, justify="left")
        self.pk_caption.pack(fill="x", padx=10, pady=(0, 8))
        self._pk_photo = None
        self._pk_refresh_packs()
        if getattr(self, "pack_cur", None):
            self._pk_load(self.pack_cur["slug"])

    def _pk_refresh_packs(self) -> None:
        self.pk_items = packs.list_packs()
        self.pk_pick.config(values=["%s  ·  %d/%d" % (p["name"], *p["progress"]) for p in self.pk_items] or [t("pk_none")])
        cur = getattr(self, "pack_cur", None)
        slugs = [p["slug"] for p in self.pk_items]
        if cur and cur["slug"] in slugs:
            self.pk_pick.current(slugs.index(cur["slug"]))

    def _pk_open_selected(self) -> None:
        i = self.pk_pick.current()
        if 0 <= i < len(getattr(self, "pk_items", [])):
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
            how = "★" if p.get("blueprint") else ("◆" if p.get("builtin") else ("🌄" if p["category"] == "background" else "✎"))
            self.pk_list.insert("end", " %s %s %s  ·  %s %d×%d ×%d" % (icon.get(p.get("status"), "○"), how, p["name"], p["category"],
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
        pk = getattr(self, "pack_cur", None)
        cur = self.pk_list.curselection() if hasattr(self, "pk_list") else ()
        if not pk or not cur or cur[0] >= len(pk["pieces"]):
            return None
        return pk["pieces"][cur[0]]["id"]

    def _pk_put_image(self, im: Image.Image, caption: str) -> None:
        im = im.convert("RGBA")
        s = max(1, 200 // max(im.size))
        if max(im.size) > 200:
            r = 200 / max(im.size)
            show = on_bg(im).resize((max(1, int(im.width * r)), max(1, int(im.height * r))), Image.NEAREST)
        else:
            show = on_bg(im).resize((im.width * s, im.height * s), Image.NEAREST)
        self._pk_photo = ImageTk.PhotoImage(show)
        h = max(208, show.height + 8)
        self.pk_canvas.config(height=h)
        self.pk_canvas.delete("all")
        self.pk_canvas.create_image(104, h // 2, image=self._pk_photo)
        self.pk_caption.config(text=caption, fg=PAL["dim"])

    def _pk_show_pack(self) -> None:
        pk = self.pack_cur
        if packs.progress(pk)[0]:
            self._pk_put_image(packs.preview_sheet(pk, scale=1), pk.get("summary") or pk.get("style") or pk["name"])
        else:
            self.pk_canvas.delete("all")
            self.pk_caption.config(text=pk.get("summary") or pk.get("style") or "", fg=PAL["dim"])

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
            self.pk_canvas.delete("all")
            self.pk_caption.config(text="\n".join(lines), fg=PAL["bad"] if p.get("error") else PAL["dim"])
            return
        imgs = packs.piece_images(self.pack_cur, p)
        if imgs:
            self._pk_put_image(pixel_mcp.PixelMCP._strip_any(imgs, p.get("tile")), "\n".join(lines))

    def _pk_job(self, fn, needs_claude: bool, after=None) -> None:
        """Paket işini arka planda çalıştırır; her parça bitince liste tazelenir."""
        if needs_claude and not self._need_ready():
            return
        c = None
        if needs_claude:
            self.cancel = claude_runner.Cancel()
            c = self.cancel
            self._set_busy(True, t("as_working"))
        for b in self.pk_btns:
            b.config(state="disabled")

        def on_piece(_p) -> None:
            self.post(lambda: (self._pk_fill(), self._pk_show_pack()))

        def done(res, err) -> None:
            if needs_claude:
                self._set_busy(False)
            for b in self.pk_btns:
                b.config(state="normal")
            if getattr(self, "pack_cur", None):
                fresh = packs.load(self.pack_cur["slug"])
                if fresh:
                    self.pack_cur = fresh
                self._pk_fill()
            self._pk_refresh_packs()
            if err:
                self._error(err)
                return
            if after:
                after(res)
        self._work(lambda: fn(c, on_piece), done)

    def _pk_need(self) -> bool:
        if not getattr(self, "pack_cur", None):
            self.pk_status.config(text=t("pk_none"), fg=PAL["bad"])
            return False
        return True

    def _pk_build_one(self, new_seed: bool = False, new_recipe: bool = False) -> None:
        if not self._pk_need():
            return
        pid = self._pk_selected_id()
        if not pid:
            self.pk_status.config(text=t("pk_select_first"), fg=PAL["warn"])
            return
        pk = self.pack_cur
        p = packs.piece(pk, pid)
        if not p.get("builtin") and not p.get("blueprint") and p["category"] != "background":
            # Henüz tarifi yok: çizimi Claude sohbeti yapar (uygulama Claude'u çağırmaz).
            msg = t("ws_piece_needs_claude", pk["name"], p["name"])
            self.pk_caption.config(text=msg, fg=PAL["warn"])
            self.pk_status.config(text=msg, fg=PAL["warn"])
            return
        self._pk_job(lambda c, _op: packs.build_piece(pk, pid, self._progress, c, False, False, new_seed), False,
                     lambda _r: self._pk_show_selected())

    def _pk_remove(self) -> None:
        pid = self._pk_selected_id()
        if not self._pk_need() or not pid:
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
            self._pk_put_image(Image.open(out["preview"]).convert("RGBA"), pk["name"])
        self._pk_job(lambda c, _op: packs.export_pack(pk), False, after)

    def _pk_folder(self) -> None:
        pk = getattr(self, "pack_cur", None)
        pipeline.open_path(packs.folder_of(pk) if pk else packs.root())

    # --- Claude sohbetine devretme (API yok) ve sohbetten gelen çizimleri gösterme --------------------

    def _on_mcp_event(self, ev: dict) -> None:
        """Claude sohbeti bir asset/arka plan/paket çizdi: pencerede göster."""
        try:
            if ev["type"] == "asset":
                res = asset_pipeline.render_kind(ev["kind_id"], int(ev.get("seed") or 0), ev.get("theme") or None)
                self.asset_result = res
                self.asset_items = self._asset_choices()
                self.asset_kind.config(values=[label for _k, label in self.asset_items])
                keys = [k for k, _l in self.asset_items]
                if ev["kind_id"] in keys:
                    self.asset_kind.current(keys.index(ev["kind_id"]))
                self._show_asset(res)
                self._log(t("mcp_got_asset", res["name"]), "ok")
            elif ev["type"] == "background":
                res = asset_pipeline.make_background("", ev.get("theme"), int(ev.get("seed") or 0), ev.get("time"))
                self.asset_result = res
                self._show_asset(res)
                self._log(t("mcp_got_asset", res["name"]), "ok")
            elif ev["type"] == "char3d":
                from . import blender3d
                folder = blender3d.characters_root() / ev["key"]
                frames = blender3d.front_frames(folder)
                if not frames:
                    return
                res = {"name": ev["key"], "frames": frames, "frame_ms": 100, "seed": 0, "route": "char3d",
                       "files": {"folder": str(folder)}}
                self.asset_result = res
                self._show_asset(res)
                self._log(t("mcp_got_asset", ev["key"]), "ok")
            elif ev["type"] == "feedback":
                self._fb_refresh()
                self._log(t("fb_claude_replied"), "ok")
            elif ev["type"] == "pack":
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
                done, total = packs.progress(pk)
                self._log(t("mcp_got_pack", pk["name"], done, total), "ok")
        except Exception as e:  # noqa: BLE001
            self._log(t("error") + str(e), "bad")

    def _open_assets(self) -> None:
        res = getattr(self, "asset_result", None)
        folder = Path(res["files"].get("folder") or Path(res["files"]["png"]).parent) if res else library.output_dir()
        folder.mkdir(parents=True, exist_ok=True)
        pipeline.open_path(folder)

    def _req_focus_in(self, _e=None) -> None:
        if self._placeholder:
            self.request.delete("1.0", "end")
            self.request.config(fg=PAL["text"])
            self._placeholder = False

    def _req_focus_out(self, _e=None) -> None:
        if not self.request.get("1.0", "end").strip():
            self.request.delete("1.0", "end")
            self.request.insert("1.0", t("placeholder"))
            self.request.config(fg=PAL["dim"])
            self._placeholder = True

    def _request_text(self) -> str:
        return "" if self._placeholder else self.request.get("1.0", "end").strip()

    def _build_right(self, p: tk.Frame) -> None:
        head = tk.Frame(p, bg=PAL["bg"])
        head.pack(fill="x")
        self.char_title = tk.Label(head, text=t("animations"), bg=PAL["bg"], fg=PAL["text"], font=FONT_H)
        self.char_title.pack(side="left")
        self.char_info = tk.Label(head, text="", bg=PAL["panel3"], fg=PAL["dim"], font=FONT_S, padx=10, pady=2)  # karakter etiketi: yalnızca karakter varken görünür
        tabs = tk.Frame(p, bg=PAL["bg"])
        tabs.pack(fill="x", pady=(12, 0))
        self.anim_btns: dict[str, tk.Button] = {}
        for key in pipeline.ANIMS:
            b = self._btn(tabs, t("anim_" + key), lambda k=key: self._pick_anim(k), small=True)
            b.pack(side="left", padx=(0, 6))
            self.anim_btns[key] = b
        self._mark_anim()
        boxes = tk.Frame(p, bg=PAL["bg"])
        boxes.pack(fill="x", pady=(10, 0))
        self.boxes: dict[str, AnimBox] = {}
        for i, d in enumerate(pipeline.DIRS):
            b = AnimBox(boxes, t("dir_" + d), 48, 3 if self.compact else 4)
            b.grid(row=0, column=i, padx=(0 if i == 0 else 10, 0), sticky="n")
            self.boxes[d] = b
        self.empty = tk.Label(p, text=t("empty"), bg=PAL["bg"], fg=PAL["dim"], font=FONT, wraplength=720, justify="left")
        self.empty.pack(anchor="w", pady=14)

        act = tk.Frame(p, bg=PAL["bg"])
        act.pack(fill="x", pady=(4, 0))
        self.folder_btn = self._btn(act, t("open_folder"), self._open_folder)
        self.folder_btn.pack(side="left")
        self.blend_btn = self._btn(act, t("open_sheet"), self._open_sheet)
        self.blend_btn.pack(side="left", padx=8)
        tk.Label(act, text=t("saved"), bg=PAL["bg"], fg=PAL["dim"], font=FONT_S).pack(side="left", padx=(18, 6))
        self.saved = ttk.Combobox(act, state="readonly", width=30, values=[])
        self.saved.pack(side="left")
        self.saved.bind("<<ComboboxSelected>>", self._load_saved)
        self._refresh_saved()

        lhead = tk.Frame(p, bg=PAL["bg"])
        lhead.pack(fill="x", pady=(16, 6))
        tk.Label(lhead, text=t("live"), bg=PAL["bg"], fg=PAL["text"], font=FONT_T).pack(side="left")
        tk.Label(lhead, text=t("live_sub"), bg=PAL["bg"], fg=PAL["dim"], font=FONT_S).pack(side="left", padx=8)
        self._btn(lhead, t("clear"), self._clear_log, small=True).pack(side="right")
        self.logbox = tk.Text(p, height=8, wrap="word", bg=PAL["panel"], fg=PAL["text"], bd=0, font=("Consolas", 9), padx=10, pady=8,
                              highlightthickness=1, highlightbackground=PAL["border"], state="disabled")
        self.logbox.pack(fill="both", expand=True)
        self.logbox.tag_config("ok", foreground=PAL["ok"])
        self.logbox.tag_config("bad", foreground=PAL["bad"])
        self.logbox.tag_config("dim", foreground=PAL["dim"])
        for stamp, text, tag in self._log_entries:  # dil değişince akış korunur
            self.logbox.config(state="normal")
            self.logbox.insert("end", stamp + text + "\n", tag or ())
            self.logbox.config(state="disabled")
        self.logbox.see("end")

    def _log(self, text: str, tag: str = "") -> None:
        stamp = time.strftime("%H:%M:%S  ")
        self._log_entries.append((stamp, text, tag))
        self.logbox.config(state="normal")
        self.logbox.insert("end", stamp + text + "\n", tag or ())
        self.logbox.see("end")
        self.logbox.config(state="disabled")

    def _clear_log(self) -> None:
        self._log_entries.clear()
        self.logbox.config(state="normal")
        self.logbox.delete("1.0", "end")
        self.logbox.config(state="disabled")

    def _toggle_lang(self) -> None:
        if self.busy:
            self.status.config(text=t("busy_wait"), fg=PAL["warn"])
            return
        i18n.set_lang("en" if i18n.get_lang() == "tr" else "tr")
        self._rebuild()

    def _rebuild(self) -> None:
        """Seçilen dille tüm arayüzü yeniden kurar; karakter, öneriler ve akış korunur."""
        request = self._request_text()
        refine = self.refine.get()
        for b in getattr(self, "boxes", {}).values():
            b.stop()
        for w in self.winfo_children():
            w.destroy()
        self._build()
        if request:
            self._req_focus_in()
            self.request.insert("1.0", request)
        self.refine.insert(0, refine)
        if self.ideas:
            self._on_ideas(self.ideas, None)
            self.status.config(text=t("ready"), fg=PAL["dim"])
        if self.current:
            self._show(self.current)

    # --- İş parçacığı köprüsü -----------------------------------------------------------------------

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
                res = fn()
                err = None
            except Exception as e:  # noqa: BLE001
                res, err = None, e
            if on_done is not None:
                self.post(on_done, res, err)
        threading.Thread(target=run, daemon=True).start()

    # --- Açılış ve durum ------------------------------------------------------------------------------

    def _set_pill(self, which: str, key: str, color: str) -> None:
        """Durum etiketini anahtarla saklar; dil değişince yeniden yazılabilir."""
        self._pills[which] = (key, color)
        label = self.claude_pill if which == "claude" else self.mcp_pill
        label.config(text=(t(key, pixel_mcp.get_port()) if which == "mcp" else t(key)) if key else "", fg=color)

    def _boot(self) -> None:
        # API kullanılmaz: uygulama Claude'u hiç çağırmaz. Yeni çizimler Claude sohbetinden MCP ile gelir.
        self._start_mcp()
        self.claude_ok = False
        self._set_pill("claude", "claude_mcp", PAL["ok"])
        self._log(t("claude_mcp_log"), "dim")

    def _start_mcp(self) -> None:
        """Claude'un MCP ile bağlanacağı sunucuyu başlatır; gelen karakterler anında ekranda gösterilir."""
        try:
            self.mcp_server = pixel_mcp.serve(on_change=lambda m: self.post(self._on_mcp_character, m),
                                              on_log=lambda s: self.post(self._log, s, "dim"),
                                              on_event=lambda ev: self.post(self._on_mcp_event, ev))
            self._set_pill("mcp", "mcp_ready", PAL["ok"])
            self._log(t("mcp_log_ready", pixel_mcp.get_port()), "ok")
        except OSError:
            self._set_pill("mcp", "mcp_busy", PAL["warn"])
            self._log(t("mcp_log_busy", pixel_mcp.get_port()), "bad")

    def _on_mcp_character(self, meta: dict) -> None:
        self.current = meta
        self._show(meta)
        self._refresh_saved()
        self.status.config(text=t("mcp_got", meta.get("name", "")), fg=PAL["ok"])
        self._log(t("mcp_got", meta.get("name", "")) + " · " + meta.get("folder", ""), "ok")

    # --- Meşgul durumu ---------------------------------------------------------------------------------

    def _set_busy(self, on: bool, text: str = "") -> None:
        self.busy = on
        state = "disabled" if on else "normal"
        for b in (self.suggest_btn, self.direct_btn, self.refine_btn):
            b.config(state=state)
        for card_btn in self._card_buttons():
            card_btn.config(state=state)
        if on:
            self.progress.pack(fill="x", pady=(8, 6))
            self.progress.start(12)
            self.cancel_btn.pack(anchor="w")
        else:
            self.progress.stop()
            self.progress.pack_forget()
            self.cancel_btn.pack_forget()
        if text:
            self.status.config(text=text, fg=PAL["warn"] if on else PAL["dim"])
            self._log(text, "dim")

    def _card_buttons(self) -> list:
        return [w for card in self.cards.winfo_children() for w in card.winfo_children() if isinstance(w, tk.Button)]

    def _progress(self, text: str) -> None:
        def show() -> None:
            if not text.startswith("Claude: "):
                self.status.config(text=text, fg=PAL["warn"])
            self._log(text)
        self.post(show)

    def _error(self, err: Exception) -> None:
        msg = str(err)
        if msg == claude_runner.CANCELLED:
            self.status.config(text=t("cancelled"), fg=PAL["dim"])
            self._log(t("cancelled"), "dim")
        else:
            self.status.config(text=t("error") + msg, fg=PAL["bad"])
            self._log(t("error") + msg, "bad")
            messagebox.showerror("Movix", msg)

    def _on_cancel(self) -> None:
        if self.cancel is not None:
            self.status.config(text=t("cancelling"))
            self.cancel.set()

    def _need_ready(self) -> bool:
        if self.busy:
            self.status.config(text=t("busy_wait"), fg=PAL["warn"])
            self._log(t("busy_ignored"), "bad")
            return False
        return True

    # --- Öneri -----------------------------------------------------------------------------------------

    def _suggest(self) -> None:
        if not self._need_ready():
            return
        text = self._request_text()
        self.cancel = claude_runner.Cancel()
        c = self.cancel
        use_claude = bool(self.claude_ok)
        self._set_busy(True, t("thinking") if use_claude else t("thinking_local"))

        def job() -> list:
            if use_claude:
                try:
                    return claude_runner.suggest(text, c, pixel_prompts.ideas_prompt)
                except claude_runner.ClaudeError as e:
                    if str(e) == claude_runner.CANCELLED:
                        raise
                    self._progress(t("pix_local_fallback", str(e)[:160]))
            return designer.suggest(text, i18n.get_lang())
        self._work(job, self._on_ideas)

    def _on_ideas(self, ideas, err) -> None:
        self._set_busy(False)
        if err:
            self._error(err)
            return
        self.ideas = ideas
        for w in self.cards.winfo_children():
            w.destroy()
        for n, idea in enumerate(ideas, 1):
            card = tk.Frame(self.cards, bg=PAL["panel2"], highlightthickness=1, highlightbackground=PAL["border"])
            card.pack(fill="x", pady=(0, 10))
            tk.Frame(card, bg=PAL["accent"], width=3).pack(side="left", fill="y")
            body = tk.Frame(card, bg=PAL["panel2"])
            body.pack(side="left", fill="x", expand=True, padx=12, pady=10)
            tk.Label(body, text="%d · %s" % (n, idea["title"]), bg=PAL["panel2"], fg=PAL["text"], font=FONT_B, anchor="w").pack(fill="x")
            tk.Label(body, text=idea["description"], bg=PAL["panel2"], fg=PAL["dim"], font=FONT_S, wraplength=self.left_w - 100, justify="left",
                     anchor="w").pack(fill="x", pady=(3, 8))
            self._btn(body, t("make"), lambda i=idea: self._start_build(i["title"], i["description"], spec=i.get("spec")), accent=True, small=True).pack(anchor="e")
        self.status.config(text=t("pick_one"), fg=PAL["dim"])
        self.after(50, lambda: self.scroll.scroll_to(self.cards))

    def _direct(self) -> None:
        text = self._request_text()
        if not text:
            self.status.config(text=t("describe_first"), fg=PAL["bad"])
            return
        self._start_build(" ".join(text.split()[:3]), text)

    # --- Üretim ----------------------------------------------------------------------------------------

    def _start_build(self, title: str, concept: str, refine: str | None = None, spec: dict | None = None) -> None:
        if not self._need_ready():
            return
        self._log(t("log_change", refine) if refine else t("log_started", title), "ok")
        folder = Path(self.current["folder"]) if refine and self.current else None
        self.cancel = claude_runner.Cancel()
        c = self.cancel
        self._set_busy(True, t("working"))
        use_claude = bool(self.claude_ok)
        self._work(lambda: pipeline.make_character(title, concept, self._progress, c, refine, folder, use_claude=use_claude, spec=spec),
                   lambda res, err: self._on_built(res, err, refine is not None))

    def _on_built(self, meta, err, was_refine: bool) -> None:
        self._set_busy(False)
        if err:
            self._error(err)
            return
        self.current = meta
        self._show(meta)
        self._refresh_saved()
        name = meta.get("name") or t("character")
        self.status.config(text=t("done_status", meta.get("title", ""), name), fg=PAL["ok"])
        self._log(t("log_done", meta.get("title", ""), name, meta.get("folder", "")), "ok")
        if meta.get("summary"):
            self._log(t("summary") + meta["summary"][:400])

    def _refine(self) -> None:
        text = self.refine.get().strip()
        if not text:
            return
        if not self.current:
            self.status.config(text=t("need_character"), fg=PAL["bad"])
            return
        self.refine.delete(0, "end")
        self._start_build(self.current["title"], self.current["concept"], refine=text)

    # --- Gösterim --------------------------------------------------------------------------------------

    def _pick_anim(self, key: str) -> None:
        self.anim = key
        self._mark_anim()
        if self.current:
            self._show(self.current)

    def _mark_anim(self) -> None:
        for k, b in self.anim_btns.items():
            on = k == self.anim
            b.config(bg=PAL["accent"] if on else PAL["panel3"], fg=PAL["on_accent"] if on else PAL["text"])
            b.bind("<Leave>", lambda _e, b=b, on=on: b.config(bg=PAL["accent"] if on else PAL["panel3"]))

    def _show(self, meta: dict) -> None:
        folder = Path(meta["folder"])
        files, ms = pipeline.load_frames(folder)
        self.empty.pack_forget()
        self.char_title.config(text=meta.get("name") or meta.get("title", "Karakter"))
        self.char_info.config(text=t("char_badge", len(files)))
        self.char_info.pack(side="left", padx=12)
        for d, box in self.boxes.items():
            key = "%s_%s" % (self.anim, d)
            if key in files:
                box.set_frames(files[key], max(1, round(1000 / ms.get(key, 120))))
            else:
                box.clear()

    def _refresh_saved(self) -> None:
        self.saved_items = pipeline.list_characters()
        self.saved.config(values=["%s  (%s)" % (m.get("name") or m.get("title", "?"), m.get("updated", "")) for m in self.saved_items])

    def _load_saved(self, _e=None) -> None:
        i = self.saved.current()
        if 0 <= i < len(self.saved_items):
            self.current = self.saved_items[i]
            self._show(self.current)

    def _open_folder(self) -> None:
        folder = Path((self.current or {}).get("folder") or pipeline.output_root())
        folder.mkdir(parents=True, exist_ok=True)
        pipeline.open_path(folder)

    def _open_sheet(self) -> None:
        if self.current:
            sheet = Path(self.current["folder"]) / "sprite_sheet_x3.png"
            if sheet.exists():
                pipeline.open_path(sheet)

    def _on_close(self) -> None:
        if self.cancel is not None:
            self.cancel.set()
        for b in self.boxes.values():
            b.stop()
        if self.mcp_server is not None:
            self.mcp_server.shutdown()
            self.mcp_server.server_close()
        self.destroy()


def main() -> None:
    App().mainloop()


if __name__ == "__main__":
    main()
