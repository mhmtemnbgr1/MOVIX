"""Serbest çizim: Claude'un hazır listede olmayan asset'leri ve karakter parçalarını kendisinin çizmesi.

Bir çizim (drawing) şöyle tarif edilir:

    {
      "palette": {"A": "#6b4f2a", "B": "#a0703c", "W": "#ffffff"},   # tek karakterlik anahtar -> renk
      "pixels": ["..AA..",                                          # satır satır; "." ya da " " = boş
                 ".ABBA.",
                 "AB..BA"],
      "shapes": [{"shape": "rect", "color": "A", "x": 0, "y": 0, "w": 4, "h": 2}, ...],   # isteğe bağlı
      "width": 32, "height": 32,        # yalnız shapes kullanılıyorsa gerekli (pixels varsa ondan bulunur)
      "shade": false,                   # true: her renge otomatik gölge/ışık (diğer asset'lerle aynı stil)
      "outline": true                   # dışa 1 px koyu hat
    }

Şekiller önce, piksel satırları sonra çizilir (satırlar şekillerin üstüne yazar). Şekiller:
rect {x, y, w, h}, ellipse {cx, cy, rx, ry}, line {x0, y0, x1, y1, width}, poly {points: [[x, y], ...]}, pixel {x, y}.
"""
from __future__ import annotations

import re

from PIL import Image

from .canvas import Canvas, Painter, shade as shade_image

HEX = re.compile(r"^#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})$")
EMPTY = ".  "
MAX_ASSET = 64
MAX_PART = 32


def _hex(v) -> str | None:
    if isinstance(v, str):
        m = HEX.match(v.strip())
        if m:
            h = m.group(1)
            return "#" + ("".join(c * 2 for c in h) if len(h) == 3 else h).lower()
    return None


def _int(v, default=0) -> int:
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return default


def parse(drawing: dict, max_size: int = MAX_ASSET) -> tuple[dict, list[str]]:
    """Çizimi doğrular ve sadeleştirir. Döner: ({"w","h","px": {(x,y): renk}, "shade", "outline"}, uyarılar).
    Hata varsa ValueError verir (boş ya da okunamaz çizim)."""
    if not isinstance(drawing, dict):
        raise ValueError("drawing must be an object with 'palette' and 'pixels' and/or 'shapes'")
    warn: list[str] = []
    palette: dict[str, str] = {}
    for k, v in (drawing.get("palette") or {}).items():
        c = _hex(v)
        if len(str(k)) != 1 or str(k) in EMPTY:
            warn.append("palette key %r must be a single character other than '.' or space" % k)
        elif c is None:
            warn.append("palette %r: invalid colour %r" % (k, v))
        else:
            palette[str(k)] = c
    rows = drawing.get("pixels") or []
    if isinstance(rows, str):
        rows = rows.splitlines()
    rows = [str(r) for r in rows]
    w = max([len(r) for r in rows] + [_int(drawing.get("width"))])
    h = max(len(rows), _int(drawing.get("height")))
    if w <= 0 or h <= 0:
        raise ValueError("empty drawing: give 'pixels' rows or 'width'/'height' with 'shapes'")
    if w > max_size or h > max_size:
        raise ValueError("drawing is %dx%d, the limit is %dx%d" % (w, h, max_size, max_size))

    cv = Canvas(w, h)
    keys: dict[str, int] = {}

    def pid(key: str) -> int | None:
        if key not in palette:
            return None
        if key not in keys:
            keys[key] = cv.part(palette[key], flat=True)
        return keys[key]

    unknown: set[str] = set()
    for i, sh in enumerate(drawing.get("shapes") or []):
        if not isinstance(sh, dict):
            continue
        p = pid(str(sh.get("color", "")))
        if p is None:
            unknown.add(str(sh.get("color")))
            continue
        kind = sh.get("shape")
        g = lambda k, d=0: _int(sh.get(k), d)  # noqa: E731
        if kind == "rect":
            cv.rect(g("x"), g("y"), g("x") + max(1, g("w", 1)) - 1, g("y") + max(1, g("h", 1)) - 1, p)
        elif kind == "ellipse":
            cv.ellipse(g("cx"), g("cy"), max(0, g("rx", 1)), max(0, g("ry", 1)), p)
        elif kind == "line":
            cv.line(g("x0"), g("y0"), g("x1"), g("y1"), p, max(1, g("width", 1)))
        elif kind == "poly":
            pts = [(_int(q[0]), _int(q[1])) for q in sh.get("points") or [] if isinstance(q, (list, tuple)) and len(q) >= 2]
            if len(pts) >= 3:
                cv.poly(pts, p)
        elif kind == "pixel":
            cv.put(g("x"), g("y"), p)
        else:
            warn.append("shape %d: unknown shape %r (rect, ellipse, line, poly, pixel)" % (i, kind))
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch in EMPTY:
                continue
            p = pid(ch)
            if p is None:
                unknown.add(ch)
            else:
                cv.px[(x, y)] = p
    if unknown:
        warn.append("colours not in palette were skipped: %s" % ", ".join(sorted(unknown)))
    if not cv.px:
        raise ValueError("the drawing has no visible pixels")
    colour_of = {p: palette[k] for k, p in keys.items()}
    return {"w": w, "h": h, "px": {xy: colour_of[p] for xy, p in cv.px.items()},
            "shade": bool(drawing.get("shade", False)), "outline": bool(drawing.get("outline", True))}, warn


def render(drawing: dict, tile: bool = False) -> tuple[Image.Image, list[str]]:
    """Çizimi resme çevirir. tile=True: kenarlar sarar, dış hat çizilmez (dikişsiz karo)."""
    d, warn = parse(drawing)
    cv = Canvas(d["w"], d["h"])
    parts: dict[str, int] = {}
    for (x, y), col in d["px"].items():
        if col not in parts:
            parts[col] = cv.part(col, flat=not d["shade"])
        cv.px[(x, y)] = parts[col]
    if tile:
        return shade_image(cv.px, cv.parts, d["w"], d["h"], outline=False), warn
    pad = 1 if d["outline"] else 0
    px = {(x + pad, y + pad): p for (x, y), p in cv.px.items()}
    return shade_image(px, cv.parts, d["w"] + 2 * pad, d["h"] + 2 * pad, outline=d["outline"]), warn


def paint(painter: Painter, d: dict, ox: int, oy: int, mirror: bool = False) -> None:
    """Ayrıştırılmış çizimi (parse çıktısı) bir çiziciye/katmana koyar; (ox, oy) çizimin sol üstü."""
    parts: dict[str, int] = {}
    for (x, y), col in d["px"].items():
        if col not in parts:
            parts[col] = painter.part(col, flat=not d["shade"])
        xx = d["w"] - 1 - x if mirror else x
        painter.put(ox + xx, oy + y, parts[col])


# --- Karakter parçaları ------------------------------------------------------------------------------

ATTACH = ["head", "face", "chest", "back", "hand", "offhand", "hip"]
# Parçanın kendi hareketi: flap = kanat çırpma (önden/arkadan iki yarı ters yönde), sway = sallanma (kuyruk, bayrak),
# bob = aşağı yukarı süzülme (hale, aura). amount: derece (bob için piksel), speed: animasyon başına tur sayısı (1-4).
MOTIONS = ["none", "flap", "sway", "bob"]
MAX_FRAMES = 8
VIEW_KEYS = ("side", "front", "back")


def validate_part(raw: dict) -> tuple[dict | None, list[str]]:
    """Özel karakter parçasını doğrular.

    {"name": "kanatlar", "attach": "back", "layer": "behind"|"front" (isteğe bağlı),
     "palette": {...}, "shade": false,
     "side":  {"pixels": [...], "anchor": [x, y]},     # en az biri gerekli; eksik görünüm diğerinden türetilir
     "front": {"pixels": [...], "anchor": [x, y]},
     "back":  {"pixels": [...], "anchor": [x, y]}}
    anchor: çizimde, bağlanma noktasına oturacak piksel (varsayılan: çizimin alt ortası)."""
    warn: list[str] = []
    if not isinstance(raw, dict):
        return None, ["custom part must be an object"]
    name = str(raw.get("name") or "part")[:40]
    attach = raw.get("attach")
    if attach not in ATTACH:
        return None, ["custom part %r: 'attach' must be one of %s" % (name, ", ".join(ATTACH))]
    out = {"name": name, "attach": attach, "palette": raw.get("palette") or {}, "shade": bool(raw.get("shade", False))}
    if raw.get("layer") in ("front", "behind"):
        out["layer"] = raw["layer"]
    motion = raw.get("motion") or "none"
    if motion not in MOTIONS:
        warn.append("custom part %r: unknown motion %r (%s), none used" % (name, motion, ", ".join(MOTIONS)))
        motion = "none"
    if motion != "none":
        out["motion"] = motion
        if raw.get("amount") is not None:
            lim = 4 if motion == "bob" else 60
            try:
                out["amount"] = max(-lim, min(lim, float(raw["amount"])))
            except (TypeError, ValueError):
                warn.append("custom part %r: amount must be a number" % name)
        if raw.get("speed") is not None:
            out["speed"] = max(1, min(4, _int(raw["speed"], 1)))
    if raw.get("frame_speed") is not None:
        out["frame_speed"] = max(1, min(4, _int(raw["frame_speed"], 1)))
    for v in VIEW_KEYS:
        view = raw.get(v)
        if view is None:
            continue
        if isinstance(view, list):
            view = {"pixels": view}
        # Kare kare: "frames" listesi; her kare kendi pixels/shapes ve isteğe bağlı anchor'ını taşır
        # (anchor verilmezse görünümün anchor'ı, o da yoksa çizimin alt ortası).
        raw_frames = view.get("frames") if isinstance(view.get("frames"), list) and view.get("frames") else [view]
        if len(raw_frames) > MAX_FRAMES:
            warn.append("custom part %r, %s view: only the first %d frames are used" % (name, v, MAX_FRAMES))
        frames = []
        for k, fr in enumerate(raw_frames[:MAX_FRAMES]):
            if isinstance(fr, list):
                fr = {"pixels": fr}
            if not isinstance(fr, dict):
                continue
            drawing = {"palette": out["palette"], "pixels": fr.get("pixels"), "shapes": fr.get("shapes"),
                       "width": fr.get("width") or view.get("width"), "height": fr.get("height") or view.get("height")}
            label = "%s view" % v if len(raw_frames) == 1 else "%s view frame %d" % (v, k)
            try:
                d, w2 = parse(drawing, MAX_PART)
            except ValueError as e:
                warn.append("custom part %r, %s: %s" % (name, label, e))
                continue
            warn += ["custom part %r, %s: %s" % (name, label, m) for m in w2]
            anchor = fr.get("anchor") or view.get("anchor")
            if not (isinstance(anchor, (list, tuple)) and len(anchor) == 2):
                anchor = [d["w"] // 2, d["h"] - 1]
            frames.append({"pixels": fr.get("pixels"), "shapes": fr.get("shapes"), "width": drawing["width"],
                           "height": drawing["height"], "anchor": [_int(anchor[0]), _int(anchor[1])]})
        if not frames:
            continue
        out[v] = frames[0] if len(frames) == 1 else {"frames": frames}
    if not any(v in out for v in VIEW_KEYS):
        return None, warn + ["custom part %r has no valid drawing (give 'side', 'front' and/or 'back')" % name]
    return out, warn


def view_drawings(part: dict, view: str) -> list[tuple[dict, list[int]]]:
    """Bir görünümün kareleri: [(ayrıştırılmış çizim, anchor), ...]. Tek çizimde liste tek elemanlıdır.
    Eksik görünüm: back <- front (aynalı) <- side."""
    order = {"side": [("side", False), ("front", False), ("back", False)],
             "front": [("front", False), ("back", True), ("side", False)],
             "back": [("back", False), ("front", True), ("side", False)]}[view]
    for key, mirror in order:
        v = part.get(key)
        if not v:
            continue
        out = []
        for fr in v.get("frames") or [v]:
            d, _w = parse({"palette": part["palette"], "pixels": fr.get("pixels"), "shapes": fr.get("shapes"),
                           "width": fr.get("width"), "height": fr.get("height"), "shade": part.get("shade")}, MAX_PART)
            ax, ay = fr["anchor"]
            if mirror:
                d = {**d, "px": {(d["w"] - 1 - x, y): c for (x, y), c in d["px"].items()}}
                ax = d["w"] - 1 - ax
            out.append((d, [ax, ay]))
        return out
    return []


def view_drawing(part: dict, view: str) -> tuple[dict, list[int], bool] | None:
    """Geriye uyumluluk: görünümün ilk karesi."""
    got = view_drawings(part, view)
    return (got[0][0], got[0][1], False) if got else None


def render_frames(drawing: dict, tile: bool = False) -> tuple[list[Image.Image], list[str]]:
    """Kare kare asset: drawing["frames"] her biri pixels/shapes içeren kareler (palet ve ayarlar ortak).
    Tüm kareler aynı boyuta getirilir. frames yoksa tek kare döner."""
    frames = drawing.get("frames")
    if not isinstance(frames, list) or not frames:
        img, warn = render(drawing, tile)
        return [img], warn
    common = {k: drawing.get(k) for k in ("palette", "width", "height", "shade", "outline") if k in drawing}
    imgs, warn = [], []
    for k, fr in enumerate(frames[:MAX_ASSET_FRAMES]):
        if isinstance(fr, list):
            fr = {"pixels": fr}
        img, w2 = render({**common, **{kk: fr.get(kk) for kk in ("pixels", "shapes", "width", "height") if fr.get(kk) is not None}}, tile)
        imgs.append(img)
        warn += ["frame %d: %s" % (k, m) for m in w2]
    if len(frames) > MAX_ASSET_FRAMES:
        warn.append("only the first %d frames are used" % MAX_ASSET_FRAMES)
    w = max(i.width for i in imgs)
    h = max(i.height for i in imgs)
    out = []
    for img in imgs:   # alta ve ortaya hizala
        c = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        c.alpha_composite(img, ((w - img.width) // 2, h - img.height))
        out.append(c)
    return out, warn


MAX_ASSET_FRAMES = 16
