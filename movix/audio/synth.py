"""Ses efekti sentezleyici (sfxr tarzı, katmanlı). Tarif JSON'dur; Claude yazar ya da generate() bir kategoriden üretir.

Tarif:
  {"name": "lazer", "category": "laser", "layers": [katman, ...], "echo": {...}, "bitcrush": 8, "drive": 1.5, "volume": 0.9}
Katman:
  wave      square | pulse | saw | triangle | sine | noise
  freq      başlangıç frekansı (Hz); freq_end ile kayar (slide: "exp" | "linear")
  duty      pulse için 0.05-0.5 (duty_end ile kayar)
  env       {"attack", "hold", "decay", "sustain" (0-1 seviye), "sustain_time", "release"} saniye
  vibrato   {"rate": Hz, "depth": oran (0.05 = %5)}
  jumps     [[zaman sn, oran], ...]  o andan sonra frekans oranla çarpılır (coin/arp sesleri)
  repeat    saniye: frekans kayması bu aralıkla baştan başlar (power-up "brrring")
  lowpass   Hz (lowpass_end ile kayar), highpass Hz
  volume    0-1, start: katmanın başlama anı (sn)
Bütün sayılar mantıklı aralıklara kırpılır; uyarılar döner.
"""
from __future__ import annotations

import copy
import math
import operator
import random

from . import dsp

SR = 44100
WAVES = ("square", "pulse", "saw", "triangle", "sine", "noise")
CATEGORIES = ("shoot", "laser", "explosion", "hit", "hurt", "pickup", "coin", "powerup", "jump", "ui_click", "ui_confirm",
              "ui_back", "magic", "heal", "footstep", "death", "whoosh", "blip")
CATEGORY_NAMES = {
    "shoot": ("Atış", "Shoot"), "laser": ("Lazer", "Laser"), "explosion": ("Patlama", "Explosion"), "hit": ("Darbe", "Hit"),
    "hurt": ("Hasar alma", "Hurt"), "pickup": ("Toplama", "Pickup"), "coin": ("Para", "Coin"), "powerup": ("Güçlenme", "Power-up"),
    "jump": ("Zıplama", "Jump"), "ui_click": ("Arayüz tık", "UI click"), "ui_confirm": ("Onay", "Confirm"), "ui_back": ("Geri", "Back"),
    "magic": ("Büyü", "Magic"), "heal": ("İyileşme", "Heal"), "footstep": ("Adım", "Footstep"), "death": ("Ölüm", "Death"),
    "whoosh": ("Savurma", "Whoosh"), "blip": ("Konuşma bip", "Text blip"),
}


def _num(v, lo, hi, default, warn, label):
    if v is None:
        return default
    try:
        x = float(v)
    except (TypeError, ValueError):
        warn.append("%s=%r is not a number, using %s" % (label, v, default))
        return default
    if not (lo <= x <= hi):
        warn.append("%s=%s clamped to %s..%s" % (label, v, lo, hi))
        x = min(hi, max(lo, x))
    return x


def validate(recipe: dict) -> tuple[dict, list[str]]:
    """Tarifi temizler: bilinmeyen alanlar atılır, sayılar kırpılır."""
    warn: list[str] = []
    if not isinstance(recipe, dict):
        raise ValueError("recipe must be an object")
    layers = recipe.get("layers")
    if not isinstance(layers, list) or not layers:
        raise ValueError("recipe needs 'layers': a list of 1-6 layers")
    if len(layers) > 6:
        warn.append("only the first 6 layers are used")
    out_layers = []
    for i, ly in enumerate(layers[:6]):
        if not isinstance(ly, dict):
            warn.append("layer %d is not an object, skipped" % i)
            continue
        L = "layer %d " % i
        wave = str(ly.get("wave", "square")).lower()
        if wave not in WAVES:
            warn.append("%swave %r unknown, using square" % (L, wave))
            wave = "square"
        env = ly.get("env") if isinstance(ly.get("env"), dict) else {}
        o = {
            "wave": wave,
            "freq": _num(ly.get("freq"), 20, 12000, 440, warn, L + "freq"),
            "volume": _num(ly.get("volume"), 0, 1, 0.8, warn, L + "volume"),
            "start": _num(ly.get("start"), 0, 4, 0, warn, L + "start"),
            "env": {
                "attack": _num(env.get("attack"), 0, 2, 0.0, warn, L + "attack"),
                "hold": _num(env.get("hold"), 0, 3, 0.02, warn, L + "hold"),
                "decay": _num(env.get("decay"), 0, 3, 0.15, warn, L + "decay"),
                "sustain": _num(env.get("sustain"), 0, 1, 0.0, warn, L + "sustain"),
                "sustain_time": _num(env.get("sustain_time"), 0, 4, 0.0, warn, L + "sustain_time"),
                "release": _num(env.get("release"), 0, 3, 0.05, warn, L + "release"),
            },
        }
        if ly.get("freq_end") is not None:
            o["freq_end"] = _num(ly.get("freq_end"), 20, 12000, o["freq"], warn, L + "freq_end")
            o["slide"] = "linear" if ly.get("slide") == "linear" else "exp"
        if wave == "pulse" or ly.get("duty") is not None:
            o["duty"] = _num(ly.get("duty"), 0.05, 0.5, 0.5, warn, L + "duty")
            if ly.get("duty_end") is not None:
                o["duty_end"] = _num(ly.get("duty_end"), 0.05, 0.5, o["duty"], warn, L + "duty_end")
        vib = ly.get("vibrato")
        if isinstance(vib, dict):
            o["vibrato"] = {"rate": _num(vib.get("rate"), 0, 60, 6, warn, L + "vibrato.rate"),
                            "depth": _num(vib.get("depth"), 0, 0.5, 0.03, warn, L + "vibrato.depth")}
        if isinstance(ly.get("jumps"), list):
            jumps = []
            for j in ly["jumps"][:8]:
                if isinstance(j, (list, tuple)) and len(j) == 2:
                    jumps.append([_num(j[0], 0, 4, 0, warn, L + "jump time"), _num(j[1], 0.25, 4, 1, warn, L + "jump ratio")])
            if jumps:
                o["jumps"] = sorted(jumps)
        if ly.get("repeat") is not None:
            o["repeat"] = _num(ly.get("repeat"), 0.02, 2, 0.1, warn, L + "repeat")
        for k in ("lowpass", "lowpass_end", "highpass"):
            if ly.get(k) is not None:
                o[k] = _num(ly.get(k), 30, 20000, 4000, warn, L + k)
        out_layers.append(o)
    if not out_layers:
        raise ValueError("no usable layers")
    r = {"name": str(recipe.get("name") or "sound")[:60], "category": str(recipe.get("category") or "other"), "layers": out_layers,
         "volume": _num(recipe.get("volume"), 0.05, 1, 0.9, warn, "volume")}
    if recipe.get("drive") is not None:
        r["drive"] = _num(recipe.get("drive"), 1, 10, 1.5, warn, "drive")
    if recipe.get("bitcrush") is not None:
        r["bitcrush"] = int(_num(recipe.get("bitcrush"), 2, 16, 8, warn, "bitcrush"))
    if recipe.get("downsample") is not None:
        r["downsample"] = int(_num(recipe.get("downsample"), 1, 16, 1, warn, "downsample"))
    rv = recipe.get("reverb")
    if isinstance(rv, dict):
        r["reverb"] = {"time": _num(rv.get("time"), 0.2, 3, 0.8, warn, "reverb.time"), "mix": _num(rv.get("mix"), 0, 1, 0.25, warn, "reverb.mix")}
    echo = recipe.get("echo")
    if isinstance(echo, dict):
        r["echo"] = {"delay": _num(echo.get("delay"), 0.02, 1, 0.12, warn, "echo.delay"),
                     "feedback": _num(echo.get("feedback"), 0, 0.85, 0.35, warn, "echo.feedback"),
                     "mix": _num(echo.get("mix"), 0, 1, 0.3, warn, "echo.mix")}
    return r, warn


# --- Sentez --------------------------------------------------------------------------------------------------------

def layer_length(ly: dict) -> float:
    e = ly["env"]
    return e["attack"] + e["hold"] + e["decay"] + e["sustain_time"] + e["release"]


def _envelope(e: dict, n: int, sr: int) -> list[float]:
    t1 = e["attack"]
    t2 = t1 + e["hold"]
    t3 = t2 + e["decay"]
    t4 = t3 + e["sustain_time"]
    t5 = t4 + e["release"]
    env = dsp.curve([(0.0, 0.0), (t1, 1.0), (t2, 1.0), (t3, e["sustain"]), (t4, e["sustain"]), (t5, 0.0)], n, sr)
    if e["attack"] <= 0 and n:
        env[0] = 1.0
    return [v ** 1.6 for v in env]  # doğal sönüm (doğrusal sönüm kulağa ani biter)


def _freq_curve(ly: dict, n: int, sr: int) -> list[float]:
    f0 = ly["freq"]
    f1 = ly.get("freq_end", f0)
    length = n / sr
    rep = ly.get("repeat")
    span = rep or max(length, 1e-3)
    inv_sr = 1.0 / sr
    if rep:
        us = [min(1.0, ((i * inv_sr) % span) / span) for i in range(n)]
    else:
        us = [min(1.0, i * inv_sr / span) for i in range(n)]
    if ly.get("slide") == "linear":
        f = [f0 + (f1 - f0) * u for u in us]
    else:
        ratio = f1 / f0
        f = [f0 * ratio ** u for u in us]
    for at, r in ly.get("jumps", []):
        i0 = min(n, int(math.ceil(at * sr - 1e-9)))
        f[i0:] = [v * r for v in f[i0:]]
    vib = ly.get("vibrato")
    if vib and vib["depth"] > 0:
        w, d = dsp.TAU * vib["rate"] * inv_sr, vib["depth"]
        f = [v * (1 + d * math.sin(w * i)) for i, v in enumerate(f)]
    hi = sr / 2 - 100
    return [10.0 if v < 10 else hi if v > hi else v for v in f]


def _oscillator(ly: dict, n: int, sr: int, rng: random.Random) -> list[float]:
    f = _freq_curve(ly, n, sr)
    w = ly["wave"]
    if w == "noise":
        # örnekle-tut gürültü: frekans yüksekse tıslama, düşükse gürleme (retro oyun gürültüsü)
        inv = 2.0 / sr
        idx = [int(p) for p in dsp.accumulate(v * inv for v in f)]
        vals = [rng.random() * 2 - 1 for _ in range((idx[-1] + 2) if n else 1)]
        return [vals[i] for i in idx]
    inv = 1.0 / sr
    ph = dsp.phases(v * inv for v in f)
    if w == "sine":
        return [math.sin(dsp.TAU * p) for p in ph]
    if w == "triangle":
        return [1 - 4 * abs(p - 0.5) for p in ph]
    if w == "saw":
        return [2 * p - 1 for p in ph]
    duty = ly.get("duty", 0.5)
    if "duty_end" in ly:   # dar pulse'ta DC kayması olmasın: -(2*duty-1)
        ds = dsp.linspace(duty, ly["duty_end"], n)
        return [(1.0 if p < d else -1.0) - (2 * d - 1) for p, d in zip(ph, ds)]
    off = 2 * duty - 1
    return [(1.0 if p < duty else -1.0) - off for p in ph]


def render_layer(ly: dict, sr: int = SR, rng: random.Random | None = None) -> list[float]:
    rng = rng or random.Random(0)
    n = max(1, int(layer_length(ly) * sr))
    x = list(map(operator.mul, _oscillator(ly, n, sr, rng), _envelope(ly["env"], n, sr)))
    if "lowpass" in ly:
        x = dsp.lowpass(x, sr, ly["lowpass"], ly.get("lowpass_end", ly["lowpass"]))
    if "highpass" in ly:
        x = dsp.highpass(x, sr, ly["highpass"])
    return dsp.scale(x, ly["volume"])


def _echo(x: list[float], delay: float, feedback: float, mix: float, sr: int) -> list[float]:
    d = max(1, int(delay * sr))
    taps = 1
    while feedback ** taps > 0.02 and taps < 12:
        taps += 1
    out = list(x) + [0.0] * (d * taps)
    for k in range(1, taps + 1):
        dsp.add_into(out, x, d * k, mix * feedback ** (k - 1))
    return out


fade = dsp.fade
normalize = dsp.normalize


def trim_tail(x: list[float], sr: int, floor_db: float = -60.0) -> list[float]:
    """Sondaki duyulmayan sessizliği atar (tepeye göre floor_db altı), 20 ms pay bırakır."""
    pk = dsp.peak(x)
    if pk <= 0:
        return x
    thr = pk * 10 ** (floor_db / 20)
    for i in range(len(x) - 1, -1, -1):
        if x[i] > thr or x[i] < -thr:
            return x[:min(len(x), i + int(0.02 * sr))]
    return x


def render(recipe: dict, sr: int = SR, seed: int = 0) -> list[float]:
    """Tarif -> mono float örnek listesi (-1..1), tepe -1 dBFS'e oturtulur."""
    r, _w = validate(recipe)
    rng = random.Random(seed)
    parts = []
    for ly in r["layers"]:
        parts.append((int(ly["start"] * sr), render_layer(ly, sr, rng)))
    n = max(s + len(p) for s, p in parts)
    x = [0.0] * n
    for s, p in parts:
        dsp.add_into(x, p, s)
    if r.get("drive"):
        k, inv = r["drive"], 1 / math.tanh(r["drive"])
        x = [math.tanh(v * k) * inv for v in x]
    if r.get("downsample", 1) > 1:
        k = r["downsample"]
        x = [x[i - i % k] for i in range(n)]
    if r.get("bitcrush"):
        q = 2 ** (r["bitcrush"] - 1)
        x = [round(v * q) / q for v in dsp.normalize(x, 1.0)]
    if r.get("echo"):
        e = r["echo"]
        x = _echo(x, e["delay"], e["feedback"], e["mix"], sr)
    if r.get("reverb"):   # oda yankısı (kendi reverb'ümüz); kuyruk için yer açılır, sonra sessiz son kırpılır
        rv = r["reverb"]
        x = list(x) + [0.0] * int(rv["time"] * 0.6 * sr)
        wl, wr = dsp.reverb(x, sr, rv["time"], damp=6000, predelay=0.006)
        x = [a + (l + q) * 0.5 * rv["mix"] * 2.2 for a, l, q in zip(x, wl, wr)]
    x = dsp.highpass(x, sr, 25.0)   # DC'yi sil (hoparlörü bir yana itmesin)
    x = trim_tail(x, sr)
    x = dsp.fade(x, sr)
    return dsp.normalize(x, 0.89 * r["volume"])


# --- Kategoriden üretim ---------------------------------------------------------------------------------------------

def _env(a=0.0, h=0.02, d=0.15, s=0.0, st=0.0, r=0.05):
    return {"attack": a, "hold": h, "decay": d, "sustain": s, "sustain_time": st, "release": r}


def generate(category: str, seed: int = 0, name: str | None = None) -> dict:
    """Kategoriye uygun, tohumla çeşitlenen bir tarif (Claude bunu temel alıp düzenleyebilir)."""
    c = category if category in CATEGORIES else "blip"
    R = random.Random("%s-%d" % (c, seed))
    u = R.uniform
    if c == "shoot":
        f = u(600, 1100)
        layers = [{"wave": "pulse", "freq": f, "freq_end": f * u(0.15, 0.3), "duty": u(0.2, 0.5), "duty_end": u(0.05, 0.2),
                   "env": _env(0, u(0.01, 0.03), u(0.1, 0.18), 0, 0, 0.04), "volume": 0.8},
                  {"wave": "noise", "freq": u(3000, 6000), "freq_end": 800, "env": _env(0, 0.005, u(0.03, 0.06), 0, 0, 0.01),
                   "volume": 0.45},
                  {"wave": "sine", "freq": u(140, 180), "freq_end": u(45, 60), "env": _env(0, 0.008, u(0.04, 0.06), 0, 0, 0.02),
                   "volume": 0.28}]   # alt gövde: atışa ağırlık verir (ana tonun önüne geçmez)
        rec = {"layers": layers, "drive": 1.4, "reverb": {"time": 0.3, "mix": 0.07}}
    elif c == "laser":
        f = u(1200, 2200)
        rec = {"layers": [{"wave": R.choice(["saw", "square"]), "freq": f, "freq_end": f * u(0.15, 0.3),
                           "vibrato": {"rate": u(25, 45), "depth": u(0.05, 0.12)}, "lowpass": 7000,
                           "env": _env(0, 0.02, u(0.15, 0.25), 0, 0, 0.05), "volume": 0.8}],
               "echo": {"delay": u(0.05, 0.09), "feedback": 0.3, "mix": 0.25}}
    elif c == "explosion":
        rec = {"layers": [{"wave": "noise", "freq": u(500, 900), "freq_end": u(40, 80), "lowpass": u(2500, 4000), "lowpass_end": 300,
                           "env": _env(0, u(0.04, 0.08), u(0.5, 0.9), 0, 0, u(0.2, 0.4)), "volume": 1.0},
                          {"wave": "sine", "freq": u(90, 120), "freq_end": u(30, 45), "env": _env(0, 0.05, u(0.25, 0.4), 0, 0, 0.1),
                           "volume": 0.8}],
               "drive": 2.0, "reverb": {"time": round(u(1.0, 1.5), 2), "mix": 0.3}}
        rec["layers"].append({"wave": "noise", "freq": u(1500, 2500), "freq_end": 400, "start": round(u(0.02, 0.05), 3),
                              "lowpass": 5000, "env": _env(0, 0.02, u(0.25, 0.4), 0, 0, 0.1), "volume": 0.35})   # çatırtı
    elif c == "hit":
        rec = {"layers": [{"wave": "noise", "freq": u(2000, 4000), "freq_end": u(300, 600), "lowpass": 6000,
                           "env": _env(0, 0.005, u(0.05, 0.09), 0, 0, 0.02), "volume": 0.9},
                          {"wave": "square", "freq": u(220, 340), "freq_end": u(60, 90), "env": _env(0, 0.01, u(0.07, 0.12), 0, 0, 0.02),
                           "volume": 0.7},
                          {"wave": "sine", "freq": u(90, 120), "freq_end": 50, "env": _env(0, 0.01, 0.06, 0, 0, 0.02), "volume": 0.6}],
               "drive": 2.5, "reverb": {"time": 0.3, "mix": 0.1}}
    elif c == "hurt":
        f = u(450, 650)
        rec = {"layers": [{"wave": "square", "freq": f, "freq_end": f * u(0.3, 0.45), "vibrato": {"rate": u(25, 40), "depth": u(0.08, 0.15)},
                           "env": _env(0, 0.03, u(0.15, 0.25), 0, 0, 0.05), "volume": 0.8},
                          {"wave": "noise", "freq": 3000, "freq_end": 600, "env": _env(0, 0.005, 0.05, 0, 0, 0.01), "volume": 0.4}],
               "drive": 1.6}
    elif c in ("pickup", "coin"):
        f = u(900, 1000) if c == "coin" else u(600, 900)
        ratio = R.choice([1.335, 1.5]) if c == "coin" else R.choice([1.25, 1.5, 2.0])
        rec = {"layers": [{"wave": "square" if c == "coin" else R.choice(["square", "pulse", "triangle"]), "freq": f,
                           "duty": 0.5 if c == "coin" else u(0.2, 0.5), "jumps": [[u(0.05, 0.08), ratio]],
                           "env": _env(0, u(0.05, 0.08), u(0.2, 0.35), 0, 0, 0.05), "volume": 0.7}]}
    elif c == "powerup":
        f = u(250, 400)
        rep = u(0.09, 0.14)
        rec = {"layers": [{"wave": R.choice(["square", "pulse"]), "freq": f, "freq_end": f * u(1.8, 2.4), "slide": "linear",
                           "duty": 0.35, "repeat": rep, "jumps": [[round(rep * k, 3), 1.122] for k in range(1, 6)],
                           "vibrato": {"rate": 12, "depth": 0.02},
                           "env": _env(0, 0.05, 0.1, 0.8, u(0.35, 0.5), 0.15), "volume": 0.65},
                          {"wave": "triangle", "freq": f * 2, "freq_end": f * 6, "env": _env(0.05, 0.1, 0.4, 0, 0, 0.1), "volume": 0.3}],
               "reverb": {"time": 0.6, "mix": 0.15}}
    elif c == "jump":
        f = u(200, 320)
        rec = {"layers": [{"wave": R.choice(["square", "pulse"]), "freq": f, "freq_end": f * u(2.0, 2.8), "duty": u(0.25, 0.5),
                           "env": _env(0, 0.02, u(0.12, 0.2), 0, 0, 0.04), "volume": 0.7}]}
    elif c == "ui_click":
        rec = {"layers": [{"wave": R.choice(["square", "sine", "triangle"]), "freq": u(900, 1600), "freq_end": u(600, 900),
                           "env": _env(0, 0.004, u(0.02, 0.04), 0, 0, 0.005), "volume": 0.6},
                          {"wave": "noise", "freq": 6000, "env": _env(0, 0.002, 0.008, 0, 0, 0.002), "volume": 0.25}]}
    elif c in ("ui_confirm", "ui_back"):
        f = u(600, 800)
        up = c == "ui_confirm"
        jumps = [[0.06, 1.26], [0.12, 1.19]] if up else [[0.06, 0.8], [0.12, 0.84]]
        rec = {"layers": [{"wave": R.choice(["square", "triangle", "pulse"]), "freq": f if up else f * 1.5, "duty": 0.3, "jumps": jumps,
                           "env": _env(0, 0.12, 0.12, 0, 0, 0.04), "volume": 0.6}]}
    elif c in ("magic", "heal"):
        f = u(500, 700)
        up = [[0.0, 1], [0.08, 1.26], [0.16, 1.19], [0.24, 1.335]] if c == "heal" else []
        rec = {"layers": [{"wave": "triangle", "freq": f, "freq_end": f * (1.0 if c == "heal" else u(1.6, 2.2)),
                           "jumps": up[1:] if up else [], "vibrato": {"rate": u(6, 9), "depth": 0.02},
                           "env": _env(u(0.02, 0.06), 0.15, 0.35, 0.3, 0.15, 0.3), "volume": 0.7},
                          {"wave": "sine", "freq": f * 2.01, "freq_end": f * 4, "env": _env(0.05, 0.1, 0.5, 0, 0, 0.3), "volume": 0.35},
                          {"wave": "noise", "freq": 8000, "lowpass": 9000, "highpass": 4000, "env": _env(0.1, 0.1, 0.4, 0, 0, 0.2),
                           "volume": 0.15}],
               "echo": {"delay": u(0.1, 0.16), "feedback": 0.35, "mix": 0.25}, "reverb": {"time": 1.2, "mix": 0.3}}
        if not rec["layers"][0]["jumps"]:
            del rec["layers"][0]["jumps"]
    elif c == "footstep":
        rec = {"layers": [{"wave": "noise", "freq": u(700, 1400), "freq_end": u(200, 400), "lowpass": u(1200, 2000),
                           "env": _env(0, 0.008, u(0.04, 0.07), 0, 0, 0.02), "volume": 0.9},
                          {"wave": "sine", "freq": u(110, 160), "freq_end": 60, "env": _env(0, 0.005, 0.04, 0, 0, 0.01), "volume": 0.5}]}
    elif c == "death":
        f = u(380, 520)
        rec = {"layers": [{"wave": "square", "freq": f, "freq_end": f * u(0.12, 0.2), "vibrato": {"rate": u(8, 14), "depth": 0.06},
                           "env": _env(0, 0.1, u(0.6, 0.9), 0, 0, 0.2), "volume": 0.8}],
               "bitcrush": 6, "echo": {"delay": 0.14, "feedback": 0.3, "mix": 0.2}, "reverb": {"time": 1.0, "mix": 0.25}}
    elif c == "whoosh":
        rec = {"layers": [{"wave": "noise", "freq": 9000, "lowpass": u(400, 700), "lowpass_end": u(3500, 5000),
                           "env": _env(u(0.06, 0.1), 0.03, u(0.12, 0.2), 0, 0, 0.05), "volume": 1.0}]}
    else:  # blip
        rec = {"layers": [{"wave": "pulse", "freq": u(500, 900), "duty": u(0.15, 0.5), "env": _env(0, 0.02, 0.03, 0, 0, 0.01),
                           "volume": 0.6}]}
    for ly in rec["layers"]:   # kare/testere dalgaların cızırtılı üst harmoniklerini yumuşat (sık çalınan sesler yormasın)
        if ly["wave"] in ("square", "pulse", "saw") and "lowpass" not in ly:
            ly["lowpass"] = 5500
    rec["name"] = name or "%s %d" % (c, seed)
    rec["category"] = c
    for ly in rec["layers"]:
        for k, v in list(ly.items()):
            if isinstance(v, float):
                ly[k] = round(v, 3)
        if "jumps" in ly:
            ly["jumps"] = [[round(a, 3), round(b, 3)] for a, b in ly["jumps"]]
        ly["env"] = {k: round(v, 3) for k, v in ly["env"].items()}
    return rec


def mutate(recipe: dict, amount: float = 0.15, seed: int = 1) -> dict:
    """Benzer ama farklı bir varyant: frekanslar, süreler ve seviyeler ±amount oranında oynar."""
    R = random.Random(seed)
    r = copy.deepcopy(recipe)

    def j(x, lo=None, hi=None):
        y = x * (1 + R.uniform(-amount, amount))
        if lo is not None:
            y = max(lo, y)
        if hi is not None:
            y = min(hi, y)
        return round(y, 4)
    for ly in r.get("layers", []):
        shift = 1 + R.uniform(-amount, amount)  # perde bütün katmanda birlikte kayar (karakter korunur)
        for k in ("freq", "freq_end", "lowpass", "lowpass_end"):
            if k in ly:
                ly[k] = round(min(12000 if "freq" in k else 20000, max(20, ly[k] * shift)), 2)
        if "duty" in ly:
            ly["duty"] = j(ly["duty"], 0.05, 0.5)
        for k in ("hold", "decay", "release", "sustain_time"):
            if k in ly.get("env", {}):
                ly["env"][k] = j(ly["env"][k], 0, 3)
        if "vibrato" in ly:
            ly["vibrato"]["rate"] = j(ly["vibrato"]["rate"], 0, 60)
    return r
