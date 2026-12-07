"""Gerçekçi enstrümanlar: piyano, gitarlar, bas gitar, yaylılar, kornolar, koro, arp, pizzicato, taiko, timpani.

Hiç kayıt (sample) ve harici kütüphane kullanılmaz; sesler bu bilgisayarda hesaplanır:
  * "ks"  telli çalgılar (gitar, bas gitar, arp, pizzicato): Karplus-Strong fiziksel modeli. Gürültüyle "çekilen" tel,
          bir periyotluk gecikme hattında dolaşıp yumuşayarak söner. Gecikme hattı periyot uzunluğunda bloklarla hesaplanır.
  * "wt"  sürekli çalgılar (piyano, keman, çello, korno, koro): her nota için harmonik tablosu kurulur. Harmonik
          genlikleri çalgının gövde/ağız rezonanslarından (formant) gelir; parlak tablodan koyu tabloya geçiş, topluluk
          (birkaç çalıcı, hafif akort farkı), gecikmeli vibrato, çekiç/yay/nefes gürültüsü eklenir.
  * "membrane" davullar (taiko, timpani): zarın uyumsuz titreşim kipleri + vuruş gürültüsü.
"""
from __future__ import annotations

import cmath
import math
import operator
import random
from itertools import accumulate

from . import dsp

TS = 2048          # dalga tablosu uzunluğu
_TABLES: dict[tuple, list[float]] = {}


def hz(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def _geo(k: float, n: int) -> list[float]:
    return list(accumulate([1.0] + [k] * (n - 1), operator.mul)) if n > 0 else []


# --- Harmonik tabloları ------------------------------------------------------------------------------------------------

def harmonic_table(f: float, sr: int, tilt: float = 1.0, formants=(), even: float = 1.0, notch: float = 0.0,
                   top: float = 9000.0) -> list[float]:
    """f frekanslı notanın bir periyodu (TS örnek). Genlik(h) = h^-tilt · formant kazancı; tablo kendi FFT'mizle kurulur."""
    key = (round(f, 2), sr, tilt, tuple(formants), even, notch, top)
    t = _TABLES.get(key)
    if t is not None:
        return t
    H = max(1, min(TS // 2 - 1, int(min(sr * 0.45, top) / f)))
    X = [0j] * TS
    for h in range(1, H + 1):
        a = h ** -tilt
        if h % 2 == 0:
            a *= even
        if notch:
            a *= 0.15 + 0.85 * min(1.0, 2.2 * abs(math.sin(math.pi * h / notch)))   # çekiç konumu bazı harmonikleri kısar
        fh = h * f
        g = 1.0
        for F, bw, gain in formants:
            g += gain * math.exp(-((fh - F) / bw) ** 2)
        if fh > top * 0.7:
            g *= max(0.0, (top - fh) / (top * 0.3))           # tepeye yaklaşınca yumuşak kesim
        X[TS - h] = a * g * cmath.exp(1j * (h * h * 0.73))     # dağınık fazlar: tepe değeri düşük, dolgun ses
    tab = [c.imag for c in dsp.fft(X)]
    pk = max(map(abs, tab)) or 1.0
    t = _TABLES[key] = [v / pk for v in tab]
    if len(_TABLES) > 600:
        _TABLES.clear()
    return t


# Formantlar: (merkez Hz, genişlik Hz, kazanç)
VIOLIN_BODY = ((290, 90, 2.0), (460, 120, 1.2), (1100, 300, 0.8), (2700, 700, 2.2), (4500, 900, 0.6))
CELLO_BODY = ((120, 50, 1.5), (220, 80, 2.0), (600, 200, 1.0), (1500, 500, 1.4), (3000, 800, 0.5))
HORN = ((450, 180, 2.5), (1100, 400, 1.0), (2600, 700, 0.3))
TRUMPET = ((1200, 400, 2.0), (2400, 600, 1.4))
CHOIR_AH = ((730, 120, 3.0), (1090, 130, 2.0), (2440, 180, 1.2), (3300, 250, 0.6))
CHOIR_OO = ((300, 90, 3.0), (870, 130, 1.4), (2240, 200, 0.4))
FLUTE = ((800, 500, 0.6),)
PIANO = ((250, 150, 0.8), (1000, 600, 0.4))


# --- Çalgı tanımları ---------------------------------------------------------------------------------------------------
# wt: bright/dark = tablo ayarı, morph = parlaktan koyuya geçiş süresi (sn; 0 = yok; eksi = koyudan parlağa "üfleme" açılışı)
#     voices = akort farkları (cent), vib = (Hz, derinlik, gecikme sn), env = (attack, decay, sustain, release),
#     decay = genel sönme (sn, "piano" = perdeye göre), noise = (seviye, lowpass Hz, sönme sn; 0 = zarfla sürer)
# ks: bright = çekiş parlaklığı (Hz), t60 = sönme süresi (sn), pick = pena konumu (0-0.5), release = bırakınca susma (sn),
#     drive = distorsiyon, cab = amfi kabini lowpass (Hz), body = gövde lowpass (Hz)
REAL = {
    "piano":        {"engine": "piano", "level": 0.9},
    "piano_wt":     {"engine": "wt", "bright": {"tilt": 0.75, "notch": 7.3, "formants": PIANO}, "dark": {"tilt": 1.9, "notch": 7.3},
                     "morph": "piano", "voices": (-1.2, 1.2), "env": (0.002, 0.0, 1.0, 0.22), "decay": "piano",
                     "noise": (0.05, 2200, 0.02), "level": 1.0},
    "violin":       {"engine": "wt", "bright": {"tilt": 1.0, "formants": VIOLIN_BODY}, "voices": (0,), "vib": (5.6, 0.0065, 0.18),
                     "env": (0.09, 0.1, 0.9, 0.25), "noise": (0.012, 5000, 0), "level": 0.9},
    "violins":      {"engine": "wt", "bright": {"tilt": 1.05, "formants": VIOLIN_BODY}, "voices": (-7, 0, 6),
                     "vib": (5.4, 0.005, 0.25), "env": (0.14, 0.2, 0.9, 0.35), "noise": (0.01, 5000, 0), "level": 0.85},
    "violas":       {"engine": "wt", "bright": {"tilt": 1.15, "formants": VIOLIN_BODY}, "voices": (-6, 5), "vib": (5.2, 0.005, 0.25),
                     "env": (0.15, 0.2, 0.9, 0.35), "level": 0.85},
    "cellos":       {"engine": "wt", "bright": {"tilt": 1.1, "formants": CELLO_BODY}, "voices": (-6, 0, 5), "vib": (5.0, 0.005, 0.3),
                     "env": (0.12, 0.2, 0.9, 0.35), "noise": (0.01, 3000, 0), "level": 0.9},
    "contrabasses": {"engine": "wt", "bright": {"tilt": 1.2, "formants": CELLO_BODY, "top": 4000}, "voices": (-5, 5),
                     "vib": (4.8, 0.004, 0.35), "env": (0.1, 0.2, 0.9, 0.3), "level": 1.0},
    "strings_staccato": {"engine": "wt", "bright": {"tilt": 1.0, "formants": VIOLIN_BODY}, "voices": (-6, 0, 6),
                     "env": (0.008, 0.12, 0.35, 0.08), "noise": (0.03, 6000, 0.03), "level": 0.95},
    "horns":        {"engine": "wt", "bright": {"tilt": 1.3, "formants": HORN, "top": 5000}, "dark": {"tilt": 2.6, "formants": HORN},
                     "morph": -0.12, "voices": (-4, 4), "vib": (4.8, 0.004, 0.35), "env": (0.07, 0.2, 0.85, 0.25),
                     "noise": (0.008, 1500, 0), "level": 0.9},
    "trumpet":      {"engine": "wt", "bright": {"tilt": 0.9, "formants": TRUMPET}, "dark": {"tilt": 2.0, "formants": TRUMPET},
                     "morph": -0.06, "voices": (0,), "vib": (5.5, 0.006, 0.25), "env": (0.03, 0.15, 0.85, 0.15), "level": 0.8},
    "low_brass":    {"engine": "wt", "bright": {"tilt": 1.0, "formants": HORN, "top": 4000}, "dark": {"tilt": 2.4, "formants": HORN},
                     "morph": -0.18, "voices": (-5, 0, 5), "env": (0.06, 0.3, 0.85, 0.3), "drive": 1.6, "level": 1.0},
    "choir":        {"engine": "wt", "bright": {"tilt": 1.6, "formants": CHOIR_AH, "top": 6000}, "voices": (-9, -3, 4, 10),
                     "vib": (5.0, 0.007, 0.2), "env": (0.25, 0.3, 0.9, 0.5), "noise": (0.006, 4000, 0), "level": 0.9},
    "choir_oo":     {"engine": "wt", "bright": {"tilt": 1.8, "formants": CHOIR_OO, "top": 4000}, "voices": (-8, 0, 9),
                     "vib": (4.8, 0.006, 0.25), "env": (0.3, 0.3, 0.9, 0.5), "level": 0.9},
    "flute_real":   {"engine": "wt", "bright": {"tilt": 2.2, "formants": FLUTE, "even": 0.6}, "voices": (0,), "vib": (5.0, 0.008, 0.2),
                     "env": (0.05, 0.1, 0.85, 0.15), "noise": (0.03, 7000, 0), "level": 0.85},
    "guitar_nylon": {"engine": "ks", "bright": 2600, "t60": 2.4, "pick": 0.18, "release": 0.35, "body": 5000, "level": 1.0},
    "guitar_steel": {"engine": "ks", "bright": 6000, "t60": 3.2, "pick": 0.12, "release": 0.4, "body": 9000, "level": 0.9},
    "guitar_electric": {"engine": "ks", "bright": 5000, "t60": 4.0, "pick": 0.15, "release": 0.12, "drive": 7.0, "cab": 3600,
                     "level": 0.6},
    "guitar_clean": {"engine": "ks", "bright": 4200, "t60": 3.0, "pick": 0.2, "release": 0.25, "body": 6000, "level": 0.9},
    "bass_guitar":  {"engine": "ks", "bright": 1500, "t60": 2.0, "pick": 0.25, "release": 0.08, "body": 2200, "level": 1.2},
    "harp":         {"engine": "ks", "bright": 3800, "t60": 3.5, "pick": 0.5, "release": 2.0, "body": 7000, "level": 0.9},
    "pizzicato":    {"engine": "ks", "bright": 2200, "t60": 0.5, "pick": 0.3, "release": 0.15, "body": 4000, "level": 1.1},
}


# --- Karplus-Strong tel modeli -------------------------------------------------------------------------------------------

def ks_note(spec: dict, midi: float, dur: float, sr: int) -> list[float]:
    f = hz(midi)
    N = sr / f
    P = max(3, int(round(N)))
    t = min(1.0, max(0.0, N - P + 0.5))
    w0, w1, w2 = (1 - t) * 0.5, 0.5, t * 0.5             # kesirli gecikme: akort doğru kalsın
    rel = spec.get("release", 0.2)
    n = max(P + 4, int((dur + rel) * sr))
    rng = random.Random(int(midi * 1000))
    L = P + 2
    pk_at = max(1, int(L * max(0.08, spec.get("pick", 0.15))))
    shape = [i / pk_at if i < pk_at else (L - i) / (L - pk_at) for i in range(L)]   # telin çekildiği üçgen biçim
    exc = [0.7 * sv + 0.45 * (rng.random() * 2 - 1) for sv in shape]
    exc = dsp.lowpass(exc, sr, spec.get("bright", 4000))
    q = int(spec.get("pick", 0.15) * P)
    if q:
        exc = [exc[i] - (exc[i - q] if i >= q else 0.0) for i in range(len(exc))]
    m = sum(exc) / len(exc)
    exc = [v - m for v in exc]
    g = 10 ** (-3 * N / (spec.get("t60", 2.5) * sr))     # periyot başına kayıp
    y = exc
    B = P - 1
    s = len(y)
    while s < n:
        e = min(n, s + B)
        y.extend([g * (w0 * a + w1 * b + w2 * c) for a, b, c in zip(y[s - P + 1:e - P + 1], y[s - P:e - P], y[s - P - 1:e - P - 1])])
        s = e
    y = y[:n]
    off = int(dur * sr)                                    # bırakınca (parmak teli susturur) hızlı sönme
    if off < n:
        k = math.exp(-1.0 / (max(0.01, rel / 4) * sr))
        y[off:] = list(map(operator.mul, y[off:], _geo(k, n - off)))
    if spec.get("body"):
        y = dsp.lowpass(y, sr, spec["body"])
    pk = dsp.peak(y) or 1.0
    return [v / pk for v in y]


# --- Dalga tablosu çalgıları ---------------------------------------------------------------------------------------------

def wt_note(spec: dict, midi: float, dur: float, sr: int) -> list[float]:
    f = hz(midi)
    a, d, s, r = spec["env"]
    n = max(1, int((dur + r) * sr))
    inv = 1.0 / sr
    bright = harmonic_table(f, sr, **spec["bright"])
    dark = harmonic_table(f, sr, **spec["dark"]) if spec.get("dark") else None
    morph = None
    if dark is not None:
        mt = spec.get("morph", 0.3)
        if mt == "piano":
            mt = 0.45 * 2 ** (-(midi - 60) / 24)
        if mt > 0:      # parlak -> koyu
            morph = [1 - v for v in _geo(math.exp(-inv / mt), n)]
        elif mt < 0:    # koyu -> parlak (üflemeli açılış)
            morph = _geo(math.exp(inv / mt), n)
    vib = spec.get("vib")
    voices = spec.get("voices", (0,))
    lfo = None
    if vib:   # tek vibrato dalgası; her çalıcı onu farklı bir andan okur (ayrı ayrı sin hesaplanmaz)
        rate, depth, delay = vib
        ramp = dsp.curve([(0.0, 0.0), (delay, 0.0), (delay + 0.3, 1.0)], n, sr)
        w = dsp.TAU * rate * inv
        shift = int(sr / rate / max(2, len(voices)))
        lfo = [depth * math.sin(w * i) for i in range(n + shift * len(voices))]
    x = [0.0] * n
    for vi, cents in enumerate(voices):
        step = f * 2 ** (cents / 1200) * inv
        if lfo:
            o = vi * shift
            incs = [step + step * l * g for l, g in zip(lfo[o:o + n], ramp)]
        else:
            incs = [step] * n
        start = vi * 0.07          # çalıcılar neredeyse aynı fazda başlar; akort farkıyla zamanla açılır (koro etkisi)
        ph = accumulate(incs, initial=start)
        next(ph)
        if morph is None:
            x = [a + bright[int((p % 1.0) * TS)] for a, p in zip(x, ph)]
        else:
            x = [a + bright[i] + (dark[i] - bright[i]) * m
                 for a, i, m in zip(x, (int((p % 1.0) * TS) for p in ph), morph)]
    g = 1 / math.sqrt(len(voices))
    x = [v * g for v in x]
    # zarf
    if dur >= a + d:
        pts = [(0, 0.0), (a, 1.0), (a + d, s), (dur, s), (dur + r, 0.0)]
    else:
        lvl = (dur / a if a else 1.0) if dur < a else 1.0 + (s - 1.0) * ((dur - a) / d if d else 1.0)
        pts = [(0, 0.0), (min(a, dur), min(1.0, dur / a) if a else 1.0), (dur, lvl), (dur + r, 0.0)]
    env = dsp.curve(pts, n, sr)
    dec = spec.get("decay")
    if dec:
        tau = 2.6 * 2 ** (-(midi - 60) / 28) if dec == "piano" else dec
        env = list(map(operator.mul, env, _geo(math.exp(-inv / tau), n)))
    x = list(map(operator.mul, x, env))
    nz = spec.get("noise")
    if nz:
        lvl, cut, tau = nz
        rng = random.Random(int(midi * 31))
        m = n if not tau else min(n, int(tau * 6 * sr))
        noise = dsp.lowpass([rng.random() * 2 - 1 for _ in range(m)], sr, cut)
        shape = _geo(math.exp(-inv / tau), m) if tau else env[:m]
        dsp.add_into(x, list(map(operator.mul, noise, shape)), 0, lvl * 3)
    if spec.get("drive"):
        k = spec["drive"]
        x = [math.tanh(v * k) / math.tanh(k) for v in x]
    return x


# --- Zar davullar ---------------------------------------------------------------------------------------------------------

def membrane(f0: float, modes, decay: float, slap: float, sr: int, length: float, drop: float = 0.0, seed: int = 3) -> list[float]:
    """Zar: uyumsuz kipler (f0·oran), her kip daha çabuk söner; perde vuruşta hafifçe düşer; vuruş gürültüsü."""
    n = int(length * sr)
    inv = 1.0 / sr
    x = [0.0] * n
    pitch = _geo(math.exp(-inv / 0.08), n) if drop else None
    for j, (ratio, amp) in enumerate(modes):
        f = f0 * ratio
        tau = decay / (1 + 0.7 * j)
        m = min(n, int(tau * 7 * sr))
        if pitch:
            ph = accumulate([(f * (1 + drop * p)) * inv for p in pitch[:m]])
            w = [math.sin(dsp.TAU * p) for p in ph]
        else:
            w = [math.sin(dsp.TAU * f * i * inv) for i in range(m)]
        dsp.add_into(x, list(map(operator.mul, w, _geo(math.exp(-inv / tau), m))), 0, amp)
    rng = random.Random(seed)
    m = int(0.05 * sr)
    hit = dsp.lowpass([rng.random() * 2 - 1 for _ in range(m)], sr, 2500)
    dsp.add_into(x, list(map(operator.mul, hit, _geo(math.exp(-inv / 0.008), m))), 0, slap)
    return x


def taiko(sr: int) -> list[float]:
    return dsp.normalize(membrane(58, ((1, 1.0), (1.59, 0.5), (2.14, 0.3), (2.3, 0.2), (2.65, 0.12)), 0.45, 0.6, sr, 1.6, 0.35))


def timpani(sr: int) -> list[float]:
    return dsp.scale(dsp.normalize(membrane(87, ((1, 1.0), (1.5, 0.6), (1.99, 0.4), (2.44, 0.2), (2.9, 0.1)), 1.1, 0.25, sr, 2.2,
                                            0.06, 5)), 0.8)


def note(name: str, midi: float, dur: float, sr: int) -> list[float]:
    spec = REAL[name]
    eng = spec["engine"]
    x = ks_note(spec, midi, dur, sr) if eng == "ks" else piano_note(midi, dur, sr) if eng == "piano" else wt_note(spec, midi, dur, sr)
    lv = spec.get("level", 1.0)
    return [v * lv for v in x] if lv != 1.0 else x


def finish_chord(name: str, x: list[float], sr: int) -> list[float]:
    """Akor toplamına çalgıya özgü son işlem (elektro gitar: distorsiyon + amfi kabini)."""
    spec = REAL.get(name, {})
    if spec.get("engine") == "ks" and spec.get("drive"):
        k = spec["drive"]
        x = [math.tanh(v * k) / math.tanh(k) for v in x]
        x = dsp.lowpass(dsp.lowpass(x, sr, spec.get("cab", 3600)), sr, spec.get("cab", 3600) * 1.4)
        x = dsp.highpass(x, sr, 90)
    return x


# --- Piyano: fiziksel (toplamsal) model ------------------------------------------------------------------------------------
# Gerçek piyanoyu "piyano" yapan üç şey burada hesaplanır:
#   1) Uyumsuzluk: kalın, sert tel yüzünden üst kısmi sesler tam katlardan biraz tizdir: f_h = h·f0·√(1 + B·h²)
#   2) Her kısmi ses kendi hızıyla söner (tizler çabuk); iki aşamalı sönme: hızlı "ilk ses" + uzun "çınlama"
#   3) Bir tuşta 2-3 tel vardır, birbirinden çok az akortsuzdur: ses yavaşça "nefes alır" (vuru)
# Her kısmi ses, karmaşık sayı dönüşüyle (z = r·e^{iω}) üretilir: sin hesaplanmaz, sönme kendiliğinden gelir.
# Tuş başına "serbest çınlama" bir kez hesaplanır (önbellek); nota bırakılınca damper (keçe) teli susturur.

_PIANO: dict[int, dict] = {}


def _piano_partials(midi: int, sr: int) -> list[tuple]:
    """Tuşun kısmi sesleri: [(başlangıç karmaşık genliği, dönüş z, toplam uzunluk), ...] (iki tel ayrı satır)."""
    f0 = hz(midi)
    rng = random.Random(midi * 7919)
    B = min(0.004, max(0.00008, 0.00025 * 2 ** ((midi - 60) / 16)))      # uyumsuzluk katsayısı (tizde artar)
    p = 0.9 + 0.9 * min(1.0, max(0.0, (midi - 36) / 60))                   # kalında zengin, tizde sade tını
    fc = 2600 + 9 * (midi - 60)                                            # çekiç keçesinin yumuşatması
    T0 = 5.0 * 2 ** (-(midi - 60) / 20)                                    # uzun çınlama (genlik 1/e süresi, sn)
    out = []
    amax = 0.0
    for h in range(1, 25):
        fh = h * f0 * math.sqrt(1 + B * h * h)
        if fh > min(8000, sr * 0.45):
            break
        a = h ** -p * math.exp(-fh / fc) * (0.12 + abs(math.sin(math.pi * h / 7.5)))   # çekiç 1/7.5 noktasına vurur
        if h == 1 and midi < 48:
            a *= 0.6                                                        # kalın notalarda temel ses zayıftır
        amax = max(amax, a)
        if a < amax * 0.002:
            continue                                                        # duyulmayacak kadar zayıf kısmi ses
        slow = T0 / (1 + (fh / 1800) ** 1.6)
        fast = max(0.05, slow * 0.18)
        L = int(slow * math.log(max(2.0, a / (amax * 3e-4))) * sr) + 1       # kendi sönümü duyulmaz olunca biter
        w = dsp.TAU * fh / sr
        ph = rng.random() * dsp.TAU
        if h <= 6:      # iki tel: biri hızlı söner (ilk ses), biri uzun çınlar; arada küçük akort farkı (vuru)
            dw = w * (2 ** ((0.4 + 1.2 * rng.random()) / 1200) - 1)
            out.append((0.62 * a * cmath.exp(1j * ph), cmath.exp(complex(-1 / (fast * sr), w - dw / 2)), min(L, int(fast * 9 * sr))))
            out.append((0.38 * a * cmath.exp(1j * ph), cmath.exp(complex(-1 / (slow * sr), w + dw / 2)), L))
        else:
            out.append((a * cmath.exp(1j * ph), cmath.exp(complex(-1 / (((fast + slow) * 0.5) * sr), w)), L))
    return out


def _piano_ring(midi: int, n: int, sr: int):
    """Tuşun serbest çınlaması; daha uzunu gerekince kaldığı yerden devam eder (kısmi ses c·zᵏ olduğundan yeniden hesap yok)."""
    from array import array
    from itertools import repeat
    st = _PIANO.get(midi)
    if st is None:
        st = _PIANO[midi] = {"parts": _piano_partials(midi, sr), "x": array("d"), "scale": None}
        if len(_PIANO) > 96:
            _PIANO.clear()
            _PIANO[midi] = st
    x = st["x"]
    have = len(x)
    if have >= n:
        return x
    n = max(n, have + int(1.0 * sr), int(2.0 * sr))
    seg = [0.0] * (n - have)
    for c0, z, L in st["parts"]:
        e = min(n, L)
        if e <= have:
            continue
        c = c0 * z ** have
        part = [v.imag for v in accumulate(repeat(z, e - have - 1), operator.mul, initial=c)]
        seg[:len(part)] = map(operator.add, seg[:len(part)], part)
    if have == 0:
        rng = random.Random(midi * 31)
        m = int(0.012 * sr)            # çekiç vuruşu: kısa keçe "tok" sesi + tahta gövde gümlemesi
        knock = dsp.lowpass([rng.random() * 2 - 1 for _ in range(m)], sr, 1800 + 6 * (midi - 60))
        dsp.add_into(seg, list(map(operator.mul, knock, _geo(math.exp(-1 / (0.0025 * sr)), m))), 0, 0.05)
        thump = [math.sin(dsp.TAU * 95 * i / sr) * e for i, e in enumerate(_geo(math.exp(-1 / (0.025 * sr)), int(0.1 * sr)))]
        dsp.add_into(seg, thump, 0, 0.03)
        a = int(0.0015 * sr)           # 1.5 ms açılış: tık olmasın
        for i in range(a):
            seg[i] *= i / a
        st["scale"] = 1.0 / (dsp.peak(seg[:int(0.2 * sr)]) or 1.0)
    k = st["scale"]
    x.extend([v * k for v in seg])
    return x


def piano_note(midi: float, dur: float, sr: int, release: float = 0.12) -> list[float]:
    """Tuşa basılı kalma süresi 'dur'; bırakınca keçe ~release saniyede susturur (alçak teller biraz daha geç)."""
    key = int(round(midi))
    rel = release * (1.6 if key < 48 else 1.0)
    n = int((dur + rel * 6) * sr)
    ring = _piano_ring(key, n, sr)
    x = list(ring[:n])
    off = int(dur * sr)
    if off < n:
        x[off:] = map(operator.mul, x[off:], _geo(math.exp(-1 / (rel * sr)), n - off))
    if key != midi:   # küçük akort kayması (genişlik kopyası vb.): oranla yeniden örnekle
        r = 2 ** ((midi - key) / 12)
        x = [x[min(len(x) - 1, int(i * r))] for i in range(int(len(x) / r))]
    return x


def clear_cache() -> None:
    _PIANO.clear()
