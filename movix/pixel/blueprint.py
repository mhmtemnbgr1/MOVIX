"""Tarif (blueprint) motoru: herhangi bir piksel asset'i tarif eden, tohumla sonsuz çeşit üreten JSON dili.

Hazır türler (assets.py) sınırlıdır; tarifler sınırsızdır. Claude bir isteği ("kristal lamba", "uzay gemisi kapısı",
"bataklık kütüğü") bir tarife çevirir; tarif kütüphaneye kaydedilir ve o andan sonra yeni bir tür gibi her tohumla
farklı, her temada uyumlu çeşitler verir.

    {
      "name": "crystal lamp", "category": "prop", "size": [32, 32],
      "tile": false, "shade": true, "outline": true, "frames": 1,
      "materials": {"stone": "$stone", "glow": "#7df9ff", "pole": {"color": "$metal", "darker": true}},
      "vars": {"h": "rand(10, 14)", "lean": "choice(-1, 0, 1)"},
      "layers": [
        {"op": "ellipse", "m": "stone", "cx": 16, "cy": 29, "rx": 7, "ry": 2},
        {"op": "rect", "m": "pole", "x": 15, "y": "28 - h", "w": 2, "h": "h"},
        {"op": "repeat", "count": 3, "layers": [{"op": "pixel", "m": "glow", "x": "15 + i", "y": "27 - h"}]},
        {"op": "mirror", "axis": "x"}
      ]
    }

Sayı yerine ifade yazılabilir: + - * / // % ** ( ), w h (boyut), f (kare no), n (kare sayısı), i (repeat sırası),
vars içindeki adlar ve işlevler: rand(a,b) tam sayı, randf(a,b), choice(...), chance(p) 0/1, min max abs round
floor ceil sin cos sqrt clamp(v,a,b), wave(periyot, genlik[, faz]) kareye göre salınım (animasyon için).
Renk: "#rrggbb", renk adı ("kırmızı", "gold") ya da tema rolü "$foliage". Bilinmeyen alanlar yok sayılır;
hatalar uyarı olarak döner, tarif çizilebildiği sürece resim üretilir.
"""
from __future__ import annotations

import ast
import math
import operator
import random

from PIL import Image

from . import pixstyle, themes
from .canvas import Canvas, shade

MAX_SIZE = 128
MAX_FRAMES = 16
MAX_OPS = 6000          # repeat açıldıktan sonra toplam işlem sınırı
MAX_REPEAT = 256
CATEGORIES = ["tile", "prop", "item", "weapon", "building", "plant", "creature", "effect", "icon", "ui", "decal", "furniture",
              "vehicle", "terrain", "other"]
OPS = ["rect", "ellipse", "line", "poly", "pixel", "pixels", "noise", "scatter", "bricks", "planks", "stripes", "gradient",
       "repeat", "mirror", "outline_inner", "erase"]

OP_DOC = """\
OPS (every op takes "m": material name; numbers can be expressions; add "if": "<expr>" to draw only when true,
"erase": true to cut pixels instead of drawing):
  rect      x y w h
  ellipse   cx cy rx ry
  line      x0 y0 x1 y1 [width]
  poly      points [[x,y],...] (3+ points, filled)
  pixel     x y
  pixels    x y rows ["..aa..", ...] key {"a": "material", ...}   - stamp hand-drawn pixel rows ('.'/space = empty)
  noise     m density(0-1) [x y w h] [on: material]              - speckle; with "on" only over pixels of that material
  scatter   m count [x y w h] [shape: dot|cross|blade|flower|pebble] [on: material]
  bricks    x y w h m(mortar) [bw bh]                            - mortar lines over the area (draw the wall first)
  planks    x y w h m(gap colour) [size] [dir: h|v]
  stripes   x y w h m [width gap] [dir: h|v|d]
  gradient  x y w h from(material) to(material) [dir: v|h] [steps] - dithered band gradient (skies, glows)
  repeat    count layers[...]                                    - runs the inner layers with i = 0..count-1
  mirror    axis: x|y [at]                                       - mirror everything drawn so far (symmetry)
  outline_inner m                                                - recolour the inner edge of the shape (rims)
"""


# --- Güvenli ifade değerlendirici --------------------------------------------------------------------

_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
_CMP = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge, ast.Eq: operator.eq,
        ast.NotEq: operator.ne}


class Expr:
    """Sayısal ifade: yalnız aritmetik, karşılaştırma, and/or/not ve izinli işlevler. Öznitelik, indeks, lambda yok."""

    def __init__(self, rng: random.Random, frame: int = 0, frames: int = 1) -> None:
        self.rng = rng
        self.names: dict[str, float] = {"f": frame, "n": frames, "pi": math.pi}
        r = rng
        self.funcs = {
            "rand": lambda a, b: r.randint(int(min(a, b)), int(max(a, b))),
            "randf": lambda a, b: r.uniform(a, b),
            "choice": lambda *xs: r.choice(xs) if xs else 0,
            "chance": lambda p: 1 if r.random() < p else 0,
            "min": min, "max": max, "abs": abs, "round": lambda v: int(round(v)), "floor": lambda v: math.floor(v),
            "ceil": lambda v: math.ceil(v), "sin": math.sin, "cos": math.cos, "sqrt": lambda v: math.sqrt(max(0, v)),
            "clamp": lambda v, a, b: max(a, min(b, v)),
            "wave": lambda period, amp, phase=0: amp * math.sin(2 * math.pi * (self.names["f"] / max(1, period) + phase)),
        }

    def eval(self, v, default=0):
        if isinstance(v, bool):
            return int(v)
        if isinstance(v, (int, float)):
            return v
        if isinstance(v, str):
            s = v.strip()
            if not s:
                return default
            if len(s) > 200:
                raise ValueError("expression too long: %r" % s[:40])
            return self._node(ast.parse(s, mode="eval").body)
        if v is None:
            return default
        raise ValueError("not a number or expression: %r" % (v,))

    def _node(self, n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.Name):
            if n.id in self.names:
                return self.names[n.id]
            raise ValueError("unknown name %r" % n.id)
        if isinstance(n, ast.BinOp) and type(n.op) in _BIN:
            a, b = self._node(n.left), self._node(n.right)
            if isinstance(n.op, ast.Pow) and abs(b) > 8:
                raise ValueError("power too large")
            if isinstance(n.op, (ast.Div, ast.FloorDiv, ast.Mod)) and b == 0:
                return 0
            return _BIN[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp):
            v = self._node(n.operand)
            if isinstance(n.op, ast.USub):
                return -v
            if isinstance(n.op, ast.UAdd):
                return v
            if isinstance(n.op, ast.Not):
                return int(not v)
        if isinstance(n, ast.BoolOp):
            vals = [self._node(x) for x in n.values]
            return int(all(vals)) if isinstance(n.op, ast.And) else int(any(vals))
        if isinstance(n, ast.Compare) and len(n.ops) == 1 and type(n.ops[0]) in _CMP:
            return int(_CMP[type(n.ops[0])](self._node(n.left), self._node(n.comparators[0])))
        if isinstance(n, ast.IfExp):
            return self._node(n.body) if self._node(n.test) else self._node(n.orelse)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in self.funcs and not n.keywords:
            return self.funcs[n.func.id](*[self._node(a) for a in n.args])
        raise ValueError("unsupported expression part: %s" % type(n).__name__)

    def i(self, v, default=0) -> int:
        return int(round(self.eval(v, default)))


# --- Tuval ---------------------------------------------------------------------------------------

class _Wrap(Canvas):
    def put(self, x, y, p) -> None:
        self.px[(x % self.w, y % self.h)] = p

    def clear(self, x, y) -> None:
        self.px.pop((x % self.w, y % self.h), None)


class _Eraser:
    """Aynı çizim işlevlerini silgi olarak kullanmak için tuvali saran ince katman."""

    def __init__(self, cv: Canvas) -> None:
        self.cv = cv

    def put(self, x, y, _p) -> None:
        self.cv.clear(x, y)

    def __getattr__(self, k):
        attr = getattr(type(self.cv), k)
        return lambda *a: attr(self, *a)


# --- Doğrulama -----------------------------------------------------------------------------------

def validate(raw: dict) -> tuple[dict, list[str]]:
    """Tarifi biçim olarak denetler ve sadeleştirir. Ciddi hata varsa ValueError (boyut yok, katman yok...)."""
    if not isinstance(raw, dict):
        raise ValueError("blueprint must be a JSON object")
    warn: list[str] = []
    size = raw.get("size") or [raw.get("width") or 32, raw.get("height") or 32]
    try:
        w, h = int(size[0]), int(size[1])
    except (TypeError, ValueError, IndexError):
        raise ValueError("'size' must be [width, height]") from None
    if not (4 <= w <= MAX_SIZE and 4 <= h <= MAX_SIZE):
        raise ValueError("size %dx%d out of range (4..%d)" % (w, h, MAX_SIZE))
    cat = str(raw.get("category") or "other").lower()
    if cat not in CATEGORIES:
        warn.append("unknown category %r, 'other' used" % cat)
        cat = "other"
    mats = raw.get("materials") or {}
    if not isinstance(mats, dict) or not mats:
        raise ValueError("'materials' must name at least one colour, e.g. {\"wood\": \"$wood\"}")
    layers = raw.get("layers")
    if not isinstance(layers, list) or not layers:
        raise ValueError("'layers' must be a non-empty list of drawing ops")
    _check_layers(layers, set(mats), warn, "layers")
    frames = max(1, min(MAX_FRAMES, int(raw.get("frames") or 1)))
    style = str(raw.get("style") or "").lower()
    pf = None
    if style:
        from . import styles
        pf = styles.get(style)
        if pf is None:
            warn.append("unknown style %r ignored (styles: %s)" % (style, ", ".join(styles.all_styles())))
            style = ""
        else:
            style = pf["name"]
    if pf is not None:
        cell = int(pf["cell"])
        if cat == "effect":
            if not (8 <= w <= 64 and 8 <= h <= 64):
                raise ValueError("style %s effects are 8..64 px per side (the game's explosion is 26x26)" % style)
        elif (w, h) != (cell, cell):
            raise ValueError("style %s draws the game's cells: 'size' must be [%d, %d] (the game scales it); "
                             "animated effects use category 'effect'" % (style, cell, cell))
        elif frames > 2:
            warn.append("%s: the game animates cells with 2 frames at most, %d frames kept" % (style, frames))
    out = {
        "name": str(raw.get("name") or "asset")[:60],
        "category": cat,
        "size": [w, h],
        "tile": bool(raw.get("tile", cat == "tile")),
        "shade": bool(raw.get("shade", True)),
        "outline": bool(raw.get("outline", cat not in ("tile", "decal", "effect"))),
        "frames": frames,
        "frame_ms": max(40, min(1000, int(raw.get("frame_ms") or 120))),
        "materials": mats,
        "vars": raw.get("vars") if isinstance(raw.get("vars"), dict) else {},
        "layers": layers,
        "tags": [str(t).lower()[:24] for t in (raw.get("tags") or [])][:16],
        "description": str(raw.get("description") or "")[:300],
    }
    if raw.get("recolor"):
        from . import recolor
        rc = recolor.normalize(raw.get("recolor"), warn)
        if rc:
            out["recolor"] = rc
    if style:
        out["style"] = style
        if cat == "effect":
            # oyunun efekt sayfaları dış çizgili; mermiler döngülü, patlamalar tek seferlik
            out["outline"] = bool(raw.get("outline", True))
            out["loop"] = bool(raw.get("loop", False))
            pv = raw.get("pivot")
            if isinstance(pv, (list, tuple)) and len(pv) == 2:
                out["pivot"] = [int(pv[0]), int(pv[1])]
            durs = raw.get("durations")
            if isinstance(durs, list) and durs:
                out["durations"] = [max(0.02, min(1.0, float(d))) for d in durs][:frames]
    return out, warn


def _check_layers(layers, mats: set, warn: list, where: str) -> None:
    for k, L in enumerate(layers):
        if not isinstance(L, dict):
            warn.append("%s[%d] is not an object, skipped" % (where, k))
            continue
        op = L.get("op")
        if op not in OPS:
            warn.append("%s[%d]: unknown op %r (%s)" % (where, k, op, ", ".join(OPS)))
            continue
        for key in ("m", "on", "from", "to"):
            if key in L and L[key] not in mats:
                warn.append("%s[%d] %s: material %r not in materials" % (where, k, op, L[key]))
        if op == "pixels":
            for v in (L.get("key") or {}).values():
                if v not in mats:
                    warn.append("%s[%d] pixels: key material %r not in materials" % (where, k, v))
        if op == "repeat":
            _check_layers(L.get("layers") or [], mats, warn, "%s[%d].layers" % (where, k))


# --- Çizim ---------------------------------------------------------------------------------------

def render(bp: dict, seed: int = 0, theme=None) -> tuple[list[Image.Image], list[str]]:
    """Tarifi çizer. Döner: (kareler, uyarılar). Tek kareli tariflerde liste tek elemanlıdır."""
    bp, warn = validate(bp)
    if bp.get("style") and not theme:
        theme = pixstyle.profile(bp["style"]).get("theme")
    th = themes.get(theme)
    out = []
    # Malzeme ve değişkenler tohumla bir kez seçilir; kareler arasında sabit kalır (yalnız f değişir).
    base_rng = random.Random("bp-%s-%s" % (bp["name"], seed))
    mat_seed = base_rng.random()
    var_seed = base_rng.random()
    for f in range(bp["frames"]):
        img = _render_frame(bp, th, f, mat_seed, var_seed, seed, warn if f == 0 else [])
        out.append(img)
    if bp.get("recolor"):   # varyant ailesi: çizim aynı, renk ailesi değişir (tarz paletinin içinde kalır)
        from . import recolor
        out = recolor.apply_frames(out, bp["recolor"], pixstyle.profile(bp["style"]) if bp.get("style") else None)
    return out, warn


def _render_frame(bp, th, f, mat_seed, var_seed, seed, warn) -> Image.Image:
    w, h = bp["size"]
    rm = pixstyle.profile(bp["style"]) if bp.get("style") else None
    cv = _Wrap(w, h) if bp["tile"] else Canvas(w, h)
    ex = Expr(random.Random(var_seed), f, bp["frames"])
    ex.names.update({"w": w, "h": h})
    for k, v in bp["vars"].items():
        if not str(k).isidentifier():
            continue
        try:
            ex.names[str(k)] = ex.eval(v)
        except Exception as e:  # noqa: BLE001
            warn.append("var %s: %s" % (k, e))
            ex.names[str(k)] = 0
    # malzemeler -> parça numaraları
    mrng = random.Random(mat_seed)
    parts: dict[str, int] = {}
    for name, spec in bp["materials"].items():
        if isinstance(spec, str) or isinstance(spec, list):
            spec = {"color": spec}
        if not isinstance(spec, dict):
            warn.append("material %s: must be a colour or an object" % name)
            continue
        col = spec.get("color")
        if isinstance(col, list):           # ["#a", "#b", "$wood"]: tohumla biri seçilir
            col = mrng.choice(col) if col else None
        hexc = themes.resolve(col, th)
        if hexc is None:
            warn.append("material %s: unreadable colour %r, grey used" % (name, col))
            hexc = "#8a8a8a"
        flat = bool(spec.get("flat", not bp["shade"]))
        parts[name] = cv.part(hexc, darker=bool(spec.get("darker")), flat=flat)
        if rm:   # tarz profili: renk palete kilitli, gölge/ışık DB16 rampasından
            sh, base, li = pixstyle.ramp(hexc, bool(spec.get("darker")), rm)
            cv.parts[parts[name]] = (((base, base, base) if flat else (sh, base, li)), flat)
    # işlem rng'si kareye bağlı değil: kareler aynı dağılımı paylaşsın (titreme olmasın), yalnız wave/f farkı
    ctx = {"cv": cv, "ex": ex, "parts": parts, "rng": random.Random("ops-%s" % seed), "warn": warn, "count": 0}
    _run(bp["layers"], ctx)
    if rm:   # hücre 16x16 kalır: dış çizgi hücrenin içine, sonra her piksel DB16'ya
        img = shade(cv.px, cv.parts, w, h, outline=bp["outline"] and not bp["tile"])
        return pixstyle.finish(img, rm)
    pad = 1 if bp["outline"] and not bp["tile"] else 0
    if bp["tile"]:
        return shade(cv.px, cv.parts, w, h, outline=False)
    if pad:
        px = {(x + pad, y + pad): p for (x, y), p in cv.px.items()}
        img = shade(px, cv.parts, w + 2, h + 2, outline=True)
        return img
    return shade(cv.px, cv.parts, w, h, outline=False)


def _run(layers, ctx) -> None:
    ex, warn = ctx["ex"], ctx["warn"]
    for k, L in enumerate(layers):
        if not isinstance(L, dict) or L.get("op") not in OPS:
            continue
        ctx["count"] += 1
        if ctx["count"] > MAX_OPS:
            if ctx["count"] == MAX_OPS + 1:
                warn.append("too many ops (limit %d), the rest was skipped" % MAX_OPS)
            return
        try:
            if "if" in L and not ex.eval(L["if"], 1):
                continue
            _op(L, ctx)
        except Exception as e:  # noqa: BLE001
            warn.append("%s #%d: %s" % (L.get("op"), k, e))


def _op(L: dict, ctx: dict) -> None:
    cv, ex, parts, rng = ctx["cv"], ctx["ex"], ctx["parts"], ctx["rng"]
    op = L["op"]
    g = lambda key, d=0: ex.i(L.get(key), d)  # noqa: E731
    if op == "repeat":
        n = max(0, min(MAX_REPEAT, g("count", 1)))
        old = ex.names.get("i")
        for i in range(n):
            ex.names["i"] = i
            _run(L.get("layers") or [], ctx)
        if old is None:
            ex.names.pop("i", None)
        else:
            ex.names["i"] = old
        return
    if op == "mirror":
        axis = L.get("axis", "x")
        if axis == "x":
            at = ex.eval(L.get("at"), (cv.w - 1) / 2)
            for (x, y), p in list(cv.px.items()):
                cv.put(int(round(2 * at - x)), y, p)
        else:
            at = ex.eval(L.get("at"), (cv.h - 1) / 2)
            for (x, y), p in list(cv.px.items()):
                cv.put(x, int(round(2 * at - y)), p)
        return
    erase = bool(L.get("erase")) or op == "erase"
    m = L.get("m")
    if op == "erase":
        op = L.get("shape", "rect")
        p = 0
    else:
        p = parts.get(m) if op not in ("pixels", "gradient") else 0
        if p is None:
            raise ValueError("unknown material %r" % m)
    pen = _Eraser(cv) if erase else cv
    x, y = g("x"), g("y")
    w, h = g("w", cv.w), g("h", cv.h)
    if op == "rect":
        if w > 0 and h > 0:
            pen.rect(x, y, x + w - 1, y + h - 1, p)
    elif op == "ellipse":
        pen.ellipse(g("cx"), g("cy"), max(0, g("rx", 1)), max(0, g("ry", 1)), p)
    elif op == "line":
        pen.line(g("x0"), g("y0"), g("x1"), g("y1"), p, max(1, min(16, g("width", 1))))
    elif op == "poly":
        pts = [(ex.i(q[0]), ex.i(q[1])) for q in L.get("points") or [] if isinstance(q, (list, tuple)) and len(q) >= 2]
        if len(pts) >= 3:
            pen.poly(pts, p)
    elif op == "pixel":
        pen.put(x, y, p)
    elif op == "pixels":
        key = L.get("key") or {}
        rows = L.get("rows") or []
        if isinstance(rows, str):
            rows = rows.splitlines()
        for dy, row in enumerate(rows[:MAX_SIZE]):
            for dx, ch in enumerate(str(row)[:MAX_SIZE]):
                if ch in ". ":
                    continue
                mp = parts.get(key.get(ch))
                if mp is not None:
                    (cv.clear(x + dx, y + dy) if erase else cv.put(x + dx, y + dy, mp))
    elif op in ("noise", "scatter"):
        on = parts.get(L.get("on")) if L.get("on") else None
        region = [(xx, yy) for yy in range(y, y + h) for xx in range(x, x + w)]
        if on is not None:
            region = [q for q in region if cv.px.get((q[0] % cv.w, q[1] % cv.h) if isinstance(cv, _Wrap) else q) == on]
        if not region:
            return
        if op == "noise":
            d = max(0.0, min(1.0, ex.eval(L.get("density"), 0.15)))
            for q in region:
                if rng.random() < d:
                    pen.put(q[0], q[1], p)
        else:
            shape = L.get("shape", "dot")
            for _ in range(max(0, min(512, g("count", 6)))):
                qx, qy = rng.choice(region)
                _stamp(pen, shape, qx, qy, p, rng)
    elif op == "bricks":
        bw, bh = max(2, g("bw", 6)), max(2, g("bh", 3))
        for row, yy in enumerate(range(y, y + h, bh)):
            pen.rect(x, yy, x + w - 1, yy, p)
            off = (bw // 2) * (row % 2)
            for xx in range(x + off, x + w, bw):
                pen.rect(xx, yy, xx, min(yy + bh - 1, y + h - 1), p)
    elif op == "planks":
        size = max(2, g("size", 4))
        vertical = L.get("dir", "h") == "v"
        rng2 = random.Random(rng.random())
        for k, v in enumerate(range((x if vertical else y), (x + w if vertical else y + h), size)):
            if vertical:
                pen.rect(v, y, v, y + h - 1, p)
                pen.put(v + size // 2, y + rng2.randrange(max(1, h)), p)
            else:
                pen.rect(x, v, x + w - 1, v, p)
                pen.put(x + rng2.randrange(max(1, w)), v + size // 2, p)
    elif op == "stripes":
        sw, gap = max(1, g("width", 1)), max(1, g("gap", 2))
        d = L.get("dir", "h")
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                t = (yy - y) if d == "h" else (xx - x) if d == "v" else (xx - x + yy - y)
                if t % (sw + gap) < sw:
                    pen.put(xx, yy, p)
    elif op == "gradient":
        a, b = parts.get(L.get("from")), parts.get(L.get("to"))
        if a is None or b is None:
            raise ValueError("gradient needs 'from' and 'to' materials")
        ca = cv.parts[a][0][1]
        cb = cv.parts[b][0][1]
        steps = max(2, min(12, g("steps", 5)))
        horiz = L.get("dir", "v") == "h"
        band_parts = []
        for s in range(steps):
            t = s / (steps - 1)
            c = tuple(round(ca[i] + (cb[i] - ca[i]) * t) for i in range(3))
            band_parts.append(cv.part("#%02x%02x%02x" % c, flat=True))
        span = w if horiz else h
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                pos = (xx - x) if horiz else (yy - y)
                t = pos / max(1, span - 1) * (steps - 1)
                lo = int(t)
                frac = t - lo
                k = lo + (1 if frac > 0.5 + (0.25 if (xx + yy) % 2 else -0.25) else 0)   # 2x2 kafes ditheri
                pen.put(xx, yy, band_parts[max(0, min(steps - 1, k))])
    elif op == "outline_inner":
        own = set(cv.px)
        for (xx, yy) in list(own):
            if any((xx + dx, yy + dy) not in own for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                pen.put(xx, yy, p)


def _stamp(pen, shape, x, y, p, rng) -> None:
    if shape == "cross":
        for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
            pen.put(x + dx, y + dy, p)
    elif shape == "blade":
        pen.put(x, y, p)
        pen.put(x, y - 1, p)
        pen.put(x + rng.choice((-1, 1)), y - 2, p)
    elif shape == "flower":
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            pen.put(x + dx, y + dy, p)
    elif shape == "pebble":
        pen.put(x, y, p)
        pen.put(x + 1, y, p)
    else:
        pen.put(x, y, p)


# --- Yardımcılar ---------------------------------------------------------------------------------

def sheet(bp: dict, seeds=range(6), theme=None, pad: int = 2) -> Image.Image:
    """Aynı tarifin farklı tohumlarla çeşitleri yan yana (karo ise her biri 2x2 döşenmiş)."""
    imgs = []
    for s in seeds:
        fr, _w = render(bp, s, theme)
        im = fr[0]
        if bp.get("tile"):
            t = Image.new("RGBA", (im.width * 2, im.height * 2))
            for yy in range(2):
                for xx in range(2):
                    t.paste(im, (xx * im.width, yy * im.height))
            im = t
        imgs.append(im)
    W = sum(i.width for i in imgs) + pad * (len(imgs) - 1)
    H = max(i.height for i in imgs)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    x = 0
    for im in imgs:
        out.alpha_composite(im, (x, H - im.height))
        x += im.width + pad
    return out


EXAMPLES = [
    {"name": "mossy stump", "category": "plant", "size": [24, 20], "tags": ["stump", "kütük", "tree"],
     "materials": {"bark": "$wood", "ring": {"color": "$wood", "darker": True}, "top": "#c9a47a", "moss": "$grass"},
     "vars": {"r": "rand(7, 9)", "hh": "rand(8, 11)"},
     "layers": [
         {"op": "rect", "m": "bark", "x": "12 - r", "y": "19 - hh", "w": "2 * r", "h": "hh"},
         {"op": "poly", "m": "bark", "points": [["12 - r - 2", 19], ["12 - r", "15"], ["12 - r", 19]]},
         {"op": "poly", "m": "bark", "points": [["12 + r + 1", 19], ["12 + r - 1", "15"], ["12 + r - 1", 19]]},
         {"op": "ellipse", "m": "top", "cx": 12, "cy": "19 - hh", "rx": "r - 1", "ry": 2},
         {"op": "ellipse", "m": "ring", "cx": 12, "cy": "19 - hh", "rx": 2, "ry": 1},
         {"op": "stripes", "m": "ring", "x": "13 - r", "y": "21 - hh", "w": "2 * r - 2", "h": "hh - 3", "dir": "v", "width": 1, "gap": 3},
         {"op": "scatter", "m": "moss", "count": "rand(6, 12)", "shape": "pebble", "on": "bark"}]},
    {"name": "glowing mushroom patch tile", "category": "tile", "size": [16, 16], "tile": True,
     "materials": {"ground": {"color": "$ground", "flat": True}, "dark": {"color": "$ground", "darker": True, "flat": True},
                   "cap": {"color": "$glow", "flat": True}},
     "layers": [
         {"op": "rect", "m": "ground", "x": 0, "y": 0, "w": 16, "h": 16},
         {"op": "noise", "m": "dark", "density": 0.18},
         {"op": "scatter", "m": "cap", "count": "rand(2, 4)", "shape": "cross"}]},
    {"name": "flickering campfire", "category": "effect", "size": [20, 20], "frames": 4, "frame_ms": 110,
     "materials": {"log": "$wood", "stone": "$stone", "fire": {"color": "#ff7b00", "flat": True}, "core": {"color": "#ffe066", "flat": True}},
     "layers": [
         {"op": "repeat", "count": 5, "layers": [{"op": "ellipse", "m": "stone", "cx": "3 + i * 3.5", "cy": 17, "rx": 1, "ry": 1}]},
         {"op": "line", "m": "log", "x0": 4, "y0": 16, "x1": 15, "y1": 13, "width": 2},
         {"op": "line", "m": "log", "x0": 4, "y0": 13, "x1": 15, "y1": 16, "width": 2},
         {"op": "poly", "m": "fire", "points": [[5, 14], [15, 14], ["10 + wave(4, 2)", "3 + abs(wave(4, 1.5, 0.25))"]]},
         {"op": "poly", "m": "core", "points": [[8, 14], [12, 14], ["10 + wave(4, 1, 0.5)", 8]]}]},
]
