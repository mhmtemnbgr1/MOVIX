"""Oyun müziği besteleyici (chiptune tarzı). Şarkı tarifi JSON'dur; compose() bir ruh halinden tam bir tarif yazar,
Claude notaları ya da akorları değiştirip yeniden çizdirebilir.

Tarif:
  {"name": "ana menü", "bpm": 92, "key": "A", "scale": "minor", "time": 4, "loop": true,
   "sections": {"A": {"bars": 4, "chords": ["i", "VI", "III", "VII"]}, "B": {...}},
   "order": ["A", "A", "B", "A"],
   "tracks": [
     {"name": "lead", "instrument": "flute", "notes": {"A": "E5:1 D5:0.5 C5:0.5 ... | ...", "B": "..."}, "volume": 0.6, "pan": 0, "echo": true},
     {"name": "bass", "instrument": "bass_triangle", "pattern": "root_half", "octave": 2},
     {"name": "arp", "instrument": "arp_square", "pattern": "arp_up_8ths", "octave": 4},
     {"name": "pad", "instrument": "pad", "pattern": "chord_whole", "octave": 4},
     {"name": "drums", "instrument": "drums", "pattern": "light"}]}
Notalar: "E5:1" (nota+oktav : vuruş), "R:0.5" sus, "|" ölçü ayırıcı (okunurluk için). Akorlar Roma rakamı: büyük harf majör,
küçük harf minör, "b"/"#" ön eki yarım ton kaydırır (bVII), sona "7" eklenebilir. Bir bölümde ölçü sayısının 2 katı akor yazılırsa
her akor yarım ölçü sürer.
"""
from __future__ import annotations

import math
import operator
import random
import re
from array import array

from . import dsp, instruments
from .synth import SR

PC = {"C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3, "E": 4, "F": 5, "F#": 6, "GB": 6, "G": 7, "G#": 8, "AB": 8, "A": 9,
      "A#": 10, "BB": 10, "B": 11}
NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
SCALES = {"major": [0, 2, 4, 5, 7, 9, 11], "minor": [0, 2, 3, 5, 7, 8, 10], "harmonic_minor": [0, 2, 3, 5, 7, 8, 11],
          "dorian": [0, 2, 3, 5, 7, 9, 10], "phrygian": [0, 1, 3, 5, 7, 8, 10], "mixolydian": [0, 2, 4, 5, 7, 9, 10],
          "lydian": [0, 2, 4, 6, 7, 9, 11]}
ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII"]

# --- Enstrümanlar --------------------------------------------------------------------------------------------------
# parts: (dalga, frekans oranı, seviye, detune); env: attack, decay, sustain, release; smooth: yumuşatma (örnek sayısı)
INSTRUMENTS = {
    "lead_square":   {"parts": [("pulse25", 1, 1, 0)], "env": (0.005, 0.08, 0.7, 0.06), "vib": (5.5, 0.012, 0.18)},
    "lead_pulse":    {"parts": [("pulse12", 1, 1, 0)], "env": (0.004, 0.06, 0.65, 0.05), "vib": (6, 0.01, 0.2)},
    "lead_saw":      {"parts": [("saw", 1, 0.7, 0.003), ("saw", 1, 0.7, -0.003)], "env": (0.01, 0.1, 0.65, 0.1), "smooth": 3,
                      "vib": (5, 0.012, 0.2)},
    "lead_triangle": {"parts": [("triangle", 1, 1, 0)], "env": (0.01, 0.1, 0.8, 0.08), "vib": (5, 0.01, 0.15)},
    "flute":         {"parts": [("sine", 1, 1, 0), ("triangle", 2, 0.15, 0)], "env": (0.04, 0.1, 0.85, 0.12), "vib": (5, 0.015, 0.12)},
    "bell":          {"parts": [("sine", 1, 1, 0), ("sine", 2.76, 0.4, 0), ("sine", 5.4, 0.15, 0)], "env": (0.002, 0.3, 0.0, 0.6),
                      "decay": 0.5},
    "pluck":         {"parts": [("pulse25", 1, 1, 0)], "env": (0.002, 0.2, 0.0, 0.05), "decay": 0.18, "smooth": 2},
    "organ":         {"parts": [("sine", 1, 1, 0), ("sine", 2, 0.5, 0), ("sine", 3, 0.25, 0)], "env": (0.01, 0.05, 0.9, 0.08)},
    "strings":       {"parts": [("saw", 1, 0.6, 0.004), ("saw", 1, 0.6, -0.004), ("triangle", 0.5, 0.4, 0)],
                      "env": (0.18, 0.2, 0.8, 0.35), "smooth": 7, "vib": (4.5, 0.008, 0.3)},
    "pad":           {"parts": [("saw", 1, 0.5, 0.005), ("saw", 1, 0.5, -0.005), ("triangle", 1, 0.6, 0)],
                      "env": (0.3, 0.3, 0.8, 0.45), "smooth": 11},
    "arp_square":    {"parts": [("pulse25", 1, 1, 0)], "env": (0.002, 0.07, 0.25, 0.03)},
    "arp_triangle":  {"parts": [("triangle", 1, 1, 0)], "env": (0.002, 0.08, 0.3, 0.03)},
    "bass_triangle": {"parts": [("triangle", 1, 1, 0)], "env": (0.004, 0.06, 0.9, 0.04)},
    "bass_pulse":    {"parts": [("pulse50", 1, 1, 0)], "env": (0.003, 0.08, 0.7, 0.03), "smooth": 4},
    "bass_saw":      {"parts": [("saw", 1, 1, 0), ("pulse50", 0.5, 0.5, 0)], "env": (0.003, 0.1, 0.65, 0.04), "smooth": 5},
    # FM (frekans modülasyonu): fm = [(modülatör oranı, indeks, indeksin sönme süresi sn; 0 = sabit), ...] "fm" parçalarıyla sırayla
    "epiano":        {"parts": [("fm", 1, 1, 0), ("fm", 1, 0.3, 0.0015)], "fm": [(1, 1.8, 0.5), (14, 0.9, 0.04)],
                      "env": (0.002, 0.9, 0.3, 0.3), "decay": 1.6},
    "fm_bell":       {"parts": [("fm", 1, 1, 0)], "fm": [(3.5, 2.6, 1.0)], "env": (0.002, 0.3, 0.0, 0.9), "decay": 1.1},
    "fm_bass":       {"parts": [("fm", 1, 1, 0)], "fm": [(1, 2.4, 0.14)], "env": (0.003, 0.12, 0.75, 0.05)},
    "brass":         {"parts": [("fm", 1, 1, 0)], "fm": [(1, 1.5, 0)], "env": (0.035, 0.15, 0.8, 0.1), "vib": (5, 0.01, 0.25),
                      "smooth": 2},
    # PWM: darbe genişliği yavaşça salınır (chiptune'un sıcak, canlı lead sesi); pwm = (hız Hz, derinlik)
    "lead_pwm":      {"parts": [("pwm", 1, 1, 0)], "pwm": (3.5, 0.32), "env": (0.006, 0.08, 0.7, 0.08), "vib": (5.5, 0.012, 0.18),
                      "smooth": 2},
    "pad_pwm":       {"parts": [("pwm", 1, 0.7, 0.004), ("pwm", 1, 0.7, -0.004)], "pwm": (0.8, 0.3), "env": (0.25, 0.3, 0.8, 0.5),
                      "smooth": 9},
}
# izlerin varsayılan reverb gönderimi ve stereo genişliği (şarkı tarifinde "reverb" / "width" ile değiştirilebilir)
SEND = {"lead_square": 0.2, "lead_pulse": 0.2, "lead_saw": 0.22, "lead_triangle": 0.25, "lead_pwm": 0.22, "flute": 0.32, "bell": 0.35,
        "fm_bell": 0.38, "epiano": 0.3, "pluck": 0.25, "organ": 0.25, "brass": 0.22, "strings": 0.4, "pad": 0.42, "pad_pwm": 0.42,
        "arp_square": 0.25, "arp_triangle": 0.28, "drums": 0.1}
WIDTH = {"strings": 0.7, "pad": 0.75, "pad_pwm": 0.75, "organ": 0.4}
REAL = instruments.REAL
SEND.update({"piano": 0.3, "violin": 0.35, "violins": 0.42, "violas": 0.4, "cellos": 0.35, "contrabasses": 0.25, "strings_staccato": 0.3,
             "horns": 0.38, "trumpet": 0.3, "low_brass": 0.3, "choir": 0.5, "choir_oo": 0.5, "flute_real": 0.35, "guitar_nylon": 0.25,
             "guitar_steel": 0.22, "guitar_electric": 0.18, "guitar_clean": 0.25, "bass_guitar": 0.05, "harp": 0.4, "pizzicato": 0.3})
WIDTH.update({"violins": 0.6, "violas": 0.5, "cellos": 0.4, "choir": 0.7, "choir_oo": 0.7, "strings_staccato": 0.5, "horns": 0.3,
              "low_brass": 0.3, "guitar_electric": 0.7, "piano": 0.25})
ALL_INSTRUMENTS = tuple(INSTRUMENTS) + tuple(REAL)
MELODIC = ALL_INSTRUMENTS
BASS_PATTERNS = ("root_whole", "root_half", "root_quarters", "root_8ths", "root_fifth", "octave_8ths", "walk", "gallop")
ARP_PATTERNS = ("arp_up_8ths", "arp_up_16ths", "arp_updown_16ths", "arp_broken_8ths")
CHORD_PATTERNS = ("chord_whole", "chord_half", "stabs")
DRUM_PATTERNS = {
    "none": {},
    "light":    {"K": "x.......x.......", "h": "....x.......x..."},
    "basic":    {"K": "x.......x.......", "S": "....x.......x...", "h": "x.x.x.x.x.x.x.x."},
    "rock":     {"K": "x.....x.x.......", "S": "....x.......x...", "h": "x.x.x.x.x.x.x.x."},
    "four":     {"K": "x...x...x...x...", "S": "....x.......x...", "h": "..x...x...x...x."},
    "march":    {"K": "x.......x.......", "S": "....x..x....x.xx", "h": "x.x.x.x.x.x.x.x."},
    "battle":   {"K": "x.x...x.x.x...x.", "S": "....x.......x...", "h": "xxxxxxxxxxxxxxxx"},
    "halftime": {"K": "x...............", "S": "........x.......", "h": "x...x...x...x..."},
    "waltz":    {"K": "x...........", "S": "....x...x...", "h": "x.x.x.x.x.x."},
    "acoustic": {"K": "x.......x.......", "S": "....x.......x...", "h": "..x...x...x...x."},
    "epic":     {"D": "x.......x.....x.", "T": "....x.......x..."},
    "epic_battle": {"D": "x..x..x.x..x..x.", "S": "....x.......x...", "T": "x.......x.......", "h": "x.x.x.x.x.x.x.x."},
    "taiko":    {"D": "x.x...x.x.x...xx", "u": "....x.......x..."},
    "fanfare":  {"T": "x.......x...xxxx", "D": "x..............."},
}
# K: davul, S: trampet, h/o: kapalı/açık zil, c: crash, t/u: alçak/yüksek tom, D: taiko, T: timpani
GUITAR_PATTERNS = ("strum_8ths", "strum_quarters", "strum_whole", "fingerpick", "power_8ths", "power_whole")
KEYS_PATTERNS = ("piano_arp", "piano_chords")
ORCH_PATTERNS = ("ostinato_8ths", "ostinato_16ths", "sustain", "octaves")
PATTERNS = BASS_PATTERNS + ARP_PATTERNS + CHORD_PATTERNS + GUITAR_PATTERNS + KEYS_PATTERNS + ORCH_PATTERNS


_DUTY = {"pulse12": 0.125, "pulse25": 0.25, "pulse50": 0.5}


def _wave(kind: str, ph: list[float]) -> list[float]:
    if kind == "sine":
        return [math.sin(dsp.TAU * p) for p in ph]
    if kind == "triangle":
        return [1 - 4 * abs(p - 0.5) for p in ph]
    if kind == "saw":
        return [2 * p - 1 for p in ph]
    duty = _DUTY.get(kind, 0.5)
    return [1.0 if p < duty else -1.0 for p in ph]


def midi_hz(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


_NOTE_CACHE: dict[tuple, list[float]] = {}


def play_note(instr: str, midi: float, dur: float, vel: float = 1.0, sr: int = SR) -> list[float]:
    """Tek nota (enstrüman zarfı, vibrato, yumuşatma dahil). Aynı nota bir kez hesaplanır, sonra önbellekten gelir."""
    key = (instr, midi, int(dur * sr), sr)
    x = _NOTE_CACHE.get(key)
    if x is None:
        x = _NOTE_CACHE[key] = _render_note(instr, midi, dur, sr)
        if len(_NOTE_CACHE) > 4000:
            _NOTE_CACHE.clear()
    return x if vel == 1.0 else dsp.scale(x, vel)


def _render_note(instr: str, midi: float, dur: float, sr: int) -> list[float]:
    if instr in REAL:
        return instruments.note(instr, midi, dur, sr)
    spec = INSTRUMENTS.get(instr, INSTRUMENTS["lead_square"])
    a, d, s, r = spec["env"]
    n = max(1, int((dur + r) * sr))
    inv = 1.0 / sr
    f = midi_hz(midi)
    fm = None
    if spec.get("vib"):
        rate, depth, delay = spec["vib"]
        w = dsp.TAU * rate * inv
        ramp = dsp.curve([(0.0, 0.0), (delay, 0.0), (delay + 0.2, 1.0)], n, sr)   # vibrato gecikmeyle girer
        fm = [1 + depth * math.sin(w * i) * g for i, g in enumerate(ramp)]
    x = [0.0] * n
    fm_specs = iter(spec.get("fm", []))
    for kind, ratio, level, det in spec["parts"]:
        step = f * ratio * (1 + det) * inv
        incs = map(step.__mul__, fm) if fm else [step] * n
        if kind == "fm":
            mr, idx, tau = next(fm_specs, (1, 1.0, 0))
            acc = list(dsp.accumulate(incs))
            T = dsp.TAU
            if tau > 0:
                k = math.exp(-inv / tau)
                w = [math.sin(T * a + idx * e * math.sin(T * mr * a)) for a, e in zip(acc, accumulate_geo(k, n))]
            else:
                w = [math.sin(T * a + idx * math.sin(T * mr * a)) for a in acc]
        elif kind == "pwm":
            rate, depth = spec.get("pwm", (3.0, 0.3))
            wr = dsp.TAU * rate * inv
            w = [1.0 if p < 0.5 + depth * math.sin(wr * i) else -1.0 for i, p in enumerate(dsp.phases(incs))]
        else:
            w = _wave(kind, dsp.phases(incs))
        x = list(map(operator.add, x, map(float(level).__mul__, w)))
    # ADSR, nota bırakılınca o anki seviyeden söner
    if dur >= a + d:
        pts = [(0, 0.0), (a, 1.0), (a + d, s), (max(a + d, dur), s), (dur + r, 0.0)]
    else:
        if dur < a:
            lvl = dur / a if a else 1.0
        else:
            lvl = 1.0 + (s - 1.0) * ((dur - a) / d if d else 1.0)
        pts = [(0, 0.0), (min(a, dur), min(1.0, dur / a) if a else 1.0), (dur, lvl), (dur + r, 0.0)]
    env = dsp.curve(pts, n, sr)
    if spec.get("decay"):
        k = math.exp(-inv / spec["decay"])
        env = list(map(operator.mul, env, accumulate_geo(k, n)))
    x = list(map(operator.mul, x, env))
    if spec.get("smooth"):
        x = dsp.box_smooth(x, spec["smooth"])
    return dsp.scale(x, 1.0 / max(1.0, sum(p[2] for p in spec["parts"])))


def _chord(instr: str, ms: list[float], dur: float, sr: int, strum: int = 0) -> list[float]:
    """Akorun notaları önceden toplanır ve önbelleğe girer (her tekrarında tek ekleme).
    strum: +1 aşağı (kalından inceye), -1 yukarı tarama; teller arası ~12 ms."""
    key = (instr, tuple(ms), int(dur * sr), sr, "chord", strum)
    x = _NOTE_CACHE.get(key)
    if x is None:
        if len(ms) == 1 and not (instr in REAL and REAL[instr].get("drive")):
            return play_note(instr, ms[0], dur, 1.0, sr)
        g = 1.0 / math.sqrt(len(ms))
        gap = int(0.012 * sr) if strum else 0
        order = list(ms) if strum >= 0 else list(reversed(ms))
        x = [0.0] * (max(len(play_note(instr, m, dur, 1.0, sr)) for m in ms) + gap * len(ms))
        for i, m in enumerate(order):
            dsp.add_into(x, play_note(instr, m, max(0.02, dur - i * gap / sr), 1.0, sr), i * gap, g)
        if instr in REAL:
            x = instruments.finish_chord(instr, x, sr)
        _NOTE_CACHE[key] = x
    return x


def accumulate_geo(k: float, n: int) -> list[float]:
    """[1, k, k², ...] (üstel sönüm)."""
    if n <= 0:
        return []
    return list(dsp.accumulate([1.0] + [k] * (n - 1), operator.mul))


def _noise(n: int, rng: random.Random) -> list[float]:
    return [rng.random() * 2 - 1 for _ in range(n)]


def _hp(x: list[float], k: int) -> list[float]:
    return list(map(operator.sub, x, dsp.box_smooth(x, k)))


def _decay(n: int, tau: float, sr: int) -> list[float]:
    return accumulate_geo(math.exp(-1.0 / (tau * sr)), n)


def _sweep_sine(n: int, sr: int, f_lo: float, f_add: float, tau: float) -> list[float]:
    """Frekansı f_lo + f_add * e^(-t/tau) olan sinüs (davul gövdesi)."""
    g = _decay(n, tau, sr)
    ph = dsp.accumulate((f_lo + f_add * e) / sr for e in g)
    return [math.sin(dsp.TAU * p) for p in ph]


def drum(kind: str, sr: int = SR, rng: random.Random | None = None) -> list[float]:
    rng = rng or random.Random(7)
    if kind == "K":
        n = int(0.3 * sr)
        x = list(map(operator.mul, _sweep_sine(n, sr, 45, 110, 0.03), _decay(n, 0.12, sr)))
        dsp.add_into(x, _noise(int(0.003 * sr), rng), 0, 0.4)
        return x
    if kind == "S":
        n = int(0.22 * sr)
        body = [math.sin(dsp.TAU * 185 * i / sr) * e for i, e in enumerate(_decay(n, 0.05, sr))]
        nz = list(map(operator.mul, _hp(_noise(n, rng), 3), _decay(n, 0.07, sr)))
        return [(a * 0.8 + b * 0.5) * 0.8 for a, b in zip(nz, body)]
    if kind in ("h", "o"):
        n = int((0.06 if kind == "h" else 0.3) * sr)
        return [v * e * 0.35 for v, e in zip(_hp(_noise(n, rng), 2), _decay(n, 0.015 if kind == "h" else 0.09, sr))]
    if kind == "c":
        n = int(1.2 * sr)
        return [v * e * 0.35 for v, e in zip(_hp(_noise(n, rng), 2), _decay(n, 0.35, sr))]
    if kind in ("t", "u"):
        n = int(0.3 * sr)
        base = 90 if kind == "t" else 140
        return [v * e * 0.8 for v, e in zip(_sweep_sine(n, sr, base, base * 0.66, 0.05), _decay(n, 0.15, sr))]
    if kind == "D":
        return instruments.taiko(sr)
    if kind == "T":
        return instruments.timpani(sr)
    return [0.0]


# --- Armoni --------------------------------------------------------------------------------------------------------

_RN = re.compile(r"^(b|#)?(VII|VI|V|IV|III|II|I|vii|vi|v|iv|iii|ii|i)(7|dim|sus2|sus4)?$")


def chord_pcs(numeral: str, key: str, scale: str) -> list[int] | None:
    """Roma rakamı -> anahtara göre perde sınıfları (kök ilk)."""
    m = _RN.match(numeral.strip())
    if not m:
        return None
    acc, rn, ext = m.groups()
    deg = ROMAN.index(rn.upper())
    sc = SCALES[scale]
    root = sc[deg] + (-1 if acc == "b" else 1 if acc == "#" else 0)
    if acc:   # kaydırılmış akor (bVII gibi): kalite harf büyüklüğünden
        third, fifth, seventh = (4 if rn.isupper() else 3), 7, 10
    else:
        third = (sc[(deg + 2) % 7] - sc[deg]) % 12
        fifth = (sc[(deg + 4) % 7] - sc[deg]) % 12
        seventh = (sc[(deg + 6) % 7] - sc[deg]) % 12
        if rn.isupper():
            third, fifth = 4, 7             # büyük harf majör ister (minörde V gibi)
        elif third == 4:
            third = 3                       # küçük harf minör ister
    if ext == "dim":
        third, fifth = 3, 6
    tones = [0, third, fifth]
    if ext == "sus2":
        tones = [0, 2, 7]
    elif ext == "sus4":
        tones = [0, 5, 7]
    elif ext == "7":
        tones.append(seventh)
    k = PC[key.upper()]
    return [(k + root + x) % 12 for x in tones]


def parse_notes(text: str) -> tuple[list[tuple[int | None, float]], list[str]]:
    """'E5:1 R:0.5 C#4:0.25' -> [(midi|None, vuruş), ...]"""
    out, warn = [], []
    for tok in str(text).replace("|", " ").split():
        name, _, beats = tok.partition(":")
        try:
            b = float(beats) if beats else 1.0
        except ValueError:
            warn.append("bad length in %r" % tok)
            continue
        if not (0.0625 <= b <= 16):
            warn.append("length %s in %r out of range" % (b, tok))
            continue
        if name.upper() in ("R", "-", "REST"):
            out.append((None, b))
            continue
        m = re.match(r"^([A-Ga-g])([#b]?)(-?\d)$", name)
        if not m:
            warn.append("bad note %r (use like E5, C#4, Bb3 or R)" % tok)
            continue
        pc = PC[(m.group(1) + m.group(2)).upper()]
        out.append((12 * (int(m.group(3)) + 1) + pc, b))
    return out, warn


def note_name(m: int) -> str:
    return "%s%d" % (NAMES[m % 12], m // 12 - 1)


# --- Doğrulama ----------------------------------------------------------------------------------------------------

def validate(song: dict) -> tuple[dict, list[str]]:
    warn: list[str] = []
    if not isinstance(song, dict):
        raise ValueError("song must be an object")
    bpm = song.get("bpm", 100)
    try:
        bpm = float(bpm)
    except (TypeError, ValueError):
        bpm = 100.0
    if not 40 <= bpm <= 220:
        warn.append("bpm clamped to 40..220")
        bpm = min(220.0, max(40.0, bpm))
    key = str(song.get("key", "C")).strip()
    if key.upper() not in PC:
        warn.append("unknown key %r, using C" % key)
        key = "C"
    scale = str(song.get("scale", "minor"))
    if scale not in SCALES:
        warn.append("unknown scale %r (%s), using minor" % (scale, ", ".join(SCALES)))
        scale = "minor"
    time_sig = 3 if int(song.get("time") or 4) == 3 else 4
    sections = {}
    for nm, sec in (song.get("sections") or {}).items():
        if not isinstance(sec, dict):
            continue
        bars = int(min(16, max(1, int(sec.get("bars") or 4))))
        chords = [str(c) for c in (sec.get("chords") or ["i" if "minor" in scale else "I"])]
        good = []
        for c in chords:
            if chord_pcs(c, key, scale) is None:
                warn.append("section %s: chord %r not understood, using tonic" % (nm, c))
                c = "i" if scale in ("minor", "harmonic_minor", "dorian", "phrygian") else "I"
            good.append(c)
        sections[str(nm)] = {"bars": bars, "chords": good}
    if not sections:
        raise ValueError("song needs 'sections', e.g. {\"A\": {\"bars\": 4, \"chords\": [\"i\", \"VI\", \"III\", \"VII\"]}}")
    order = [str(o) for o in (song.get("order") or list(sections)) if str(o) in sections][:24]
    if not order:
        order = list(sections)
    tracks = []
    for i, tr in enumerate((song.get("tracks") or [])[:8]):
        if not isinstance(tr, dict):
            continue
        ins = str(tr.get("instrument", "lead_square"))
        if ins != "drums" and ins not in ALL_INSTRUMENTS:
            warn.append("track %d: instrument %r unknown (%s, drums), using piano" % (i, ins, ", ".join(ALL_INSTRUMENTS)))
            ins = "piano"
        t = {"name": str(tr.get("name") or ins), "instrument": ins,
             "volume": float(min(1, max(0, tr.get("volume", 0.6)))), "pan": float(min(1, max(-1, tr.get("pan", 0)))),
             "octave": int(min(7, max(1, tr.get("octave", 4)))), "echo": bool(tr.get("echo", False)),
             "reverb": float(min(1, max(0, tr.get("reverb", SEND.get(ins, 0.0))))),
             "width": float(min(1, max(0, tr.get("width", WIDTH.get(ins, 0.0)))))}
        if isinstance(tr.get("only"), list):
            t["only"] = [str(o) for o in tr["only"]]
        if ins == "drums":
            pat = str(tr.get("pattern") or "basic")
            if pat not in DRUM_PATTERNS:
                warn.append("drum pattern %r unknown (%s), using basic" % (pat, ", ".join(DRUM_PATTERNS)))
                pat = "basic"
            t["pattern"] = pat
        elif isinstance(tr.get("notes"), dict):
            t["notes"] = {str(k): str(v) for k, v in tr["notes"].items()}
        elif tr.get("pattern"):
            pat = str(tr["pattern"])
            if pat not in PATTERNS:
                warn.append("track %d: pattern %r unknown (%s), using root_half" % (i, pat, ", ".join(PATTERNS)))
                pat = "root_half"
            t["pattern"] = pat
        else:
            warn.append("track %d (%s) has neither notes nor pattern, skipped" % (i, t["name"]))
            continue
        tracks.append(t)
    if not tracks:
        raise ValueError("song needs at least one track")
    try:
        rt = float(song.get("reverb_time", 1.8))
    except (TypeError, ValueError):
        rt = 1.8
    out = {"name": str(song.get("name") or "song")[:60], "mood": str(song.get("mood") or ""), "bpm": bpm, "key": key, "scale": scale,
           "time": time_sig, "sections": sections, "order": order, "tracks": tracks, "loop": bool(song.get("loop", True)),
           "reverb_time": min(4.0, max(0.3, rt))}
    total = sum(sections[o]["bars"] for o in order) * time_sig * 60 / bpm
    if total > 240:
        raise ValueError("song is %.0f s long; keep it under 240 s (fewer bars/sections or faster bpm)" % total)
    return out, warn


# --- Çizim (render) ------------------------------------------------------------------------------------------------

def _chord_timeline(sec: dict, time_sig: int) -> list[tuple[float, float, str]]:
    """[(başlangıç vuruşu, süre, akor), ...] bölüm içinde."""
    bars, chords = sec["bars"], sec["chords"]
    per = 2 if len(chords) == bars * 2 else 1
    step = time_sig / per
    n = bars * per
    return [(i * step, step, chords[i % len(chords)]) for i in range(n)]


def _voice(pcs: list[int], octave: int) -> list[int]:
    root = 12 * (octave + 1) + pcs[0]
    out = [root]
    for p in pcs[1:]:
        m = 12 * (octave + 1) + p
        while m <= out[-1]:
            m += 12
        out.append(m)
    return out


def _guitar_voicing(pcs: list[int], octave: int) -> list[int]:
    """Gitar gibi açık dizilim: kök, beşli, oktav, üçlü, beşli, iki oktav (en kalın tel E2'nin altına inmez)."""
    r = 12 * (octave + 1) + pcs[0]
    while r < 40:
        r += 12
    third = (pcs[1] - pcs[0]) % 12 if len(pcs) > 1 else 4
    return [r, r + 7, r + 12, r + 12 + third, r + 19, r + 24]


def _pattern_notes(pat: str, start: float, dur: float, pcs: list[int], octave: int, time_sig: int) -> list[tuple]:
    """Bir akor süresi için desen notaları: [(vuruş, süre, [midi...], hız 0-1, tarama), ...]"""
    v = _voice(pcs, octave)
    root = v[0]
    third = v[1] - root
    fifth = root + 7
    out: list[tuple] = []

    def add(at, ln, ms, vel=1.0, strum=0):
        out.append((start + at, ln, ms, vel, strum))

    def every(step, picks, gate=0.9, accent=False):
        k, t = 0, 0.0
        while t < dur - 1e-6:
            vel = (1.0 if abs(t - round(t)) < 1e-6 else 0.78) if accent else 1.0
            add(t, min(step, dur - t) * gate, [picks[k % len(picks)]], vel)
            k += 1
            t += step
    if pat == "root_whole":
        add(0, dur * 0.95, [root])
    elif pat == "root_half":
        every(min(2, dur), [root])
    elif pat == "root_quarters":
        every(1, [root], 0.8)
    elif pat == "root_8ths":
        every(0.5, [root], 0.7, True)
    elif pat == "root_fifth":
        every(1, [root, fifth], 0.8)
    elif pat == "octave_8ths":
        every(0.5, [root, root + 12], 0.6)
    elif pat == "walk":
        every(1, [root, v[1], v[2], v[1] + (2 if v[1] - root == 3 else 1)], 0.85)
    elif pat == "gallop":
        t = 0.0
        while t < dur - 1e-6:
            for off, ln in ((0, 0.5), (0.5, 0.25), (0.75, 0.25)):
                if t + off < dur:
                    add(t + off, ln * 0.8, [root], 1.0 if off == 0 else 0.8)
            t += 1
    elif pat == "arp_up_8ths":
        every(0.5, v + [v[0] + 12], 0.8)
    elif pat == "arp_up_16ths":
        every(0.25, v + [v[0] + 12], 0.8)
    elif pat == "arp_updown_16ths":
        up = v + [v[0] + 12]
        every(0.25, up + up[-2:0:-1], 0.8)
    elif pat == "arp_broken_8ths":
        every(0.5, [v[0], v[2], v[1], v[2]], 0.8)
    elif pat in ("chord_whole", "sustain"):
        add(0, dur * 0.98, v)
    elif pat == "chord_half":
        t = 0.0
        while t < dur - 1e-6:
            add(t, min(2, dur - t) * 0.95, v)
            t += 2
    elif pat == "stabs":
        t = 0.5
        while t < dur - 1e-6:
            add(t, 0.25, v)
            t += 1
    elif pat == "octaves":
        add(0, dur * 0.97, [root, root + 12])
    # --- gitar ---
    elif pat in ("strum_8ths", "strum_quarters", "strum_whole"):
        gv = _guitar_voicing(pcs, octave)
        if pat == "strum_whole":
            hits = [(0.0, 1)]
        elif pat == "strum_quarters":
            hits = [(float(b), 1) for b in range(int(math.ceil(dur)))]
        else:   # "D . D U . U D U" (sekizlikler, 2 vuruşta bir döner)
            cell = [(0.0, 1), (1.0, 1), (1.5, -1), (2.5, -1), (3.0, 1), (3.5, -1)]
            hits = [(t0 + c, d) for t0 in range(0, int(math.ceil(dur)), 4) for c, d in cell]
        hits = [(t, d) for t, d in hits if t < dur - 1e-6]
        for i, (t, d) in enumerate(hits):
            nxt = hits[i + 1][0] if i + 1 < len(hits) else dur
            ms = gv if d > 0 else gv[2:]                       # yukarı tarama ince tellere değer
            add(t, max(0.1, nxt - t), ms, (1.0 if abs(t % 2) < 1e-6 else 0.85) if d > 0 else 0.62, d)
    elif pat == "fingerpick":
        gv = _guitar_voicing(pcs, octave)
        cell = [(0.0, gv[0]), (0.5, gv[3]), (1.0, gv[1]), (1.5, gv[4]), (2.0, gv[2]), (2.5, gv[3]), (3.0, gv[1]), (3.5, gv[5])]
        t0 = 0.0
        while t0 < dur - 1e-6:
            for c, m in cell:
                if t0 + c < dur - 1e-6:
                    add(t0 + c, 1.5, [m], 0.95 if c in (0.0, 2.0) else 0.7)
            t0 += 4
    elif pat == "power_8ths":
        t = 0.0
        while t < dur - 1e-6:
            add(t, 0.42, [root, root + 7, root + 12], 1.0 if abs(t - round(t)) < 1e-6 else 0.8)
            t += 0.5
    elif pat == "power_whole":
        add(0, dur * 0.97, [root, root + 7, root + 12])
    # --- piyano ---
    elif pat == "piano_arp":
        seq = [root, root + 7, root + 12, root + 12 + third, root + 19, root + 12 + third, root + 12, root + 7]
        t, k = 0.0, 0
        while t < dur - 1e-6:
            add(t, min(1.6, dur - t + 0.4), [seq[k % len(seq)]], 0.95 if k % 4 == 0 else 0.72)   # pedal: notalar üst üste çınlar
            t += 0.5
            k += 1
    elif pat == "piano_chords":
        add(0, dur * 0.98, [root - 12, root], 0.9)
        t = 0.0
        while t < dur - 1e-6:
            add(t, min(1.9, dur - t), [m + 12 for m in v], 0.8 if t else 0.9)
            t += 2
    # --- orkestra ---
    elif pat == "ostinato_8ths":
        seq = [root, root, root + 12, root]
        t, k = 0.0, 0
        while t < dur - 1e-6:
            add(t, 0.3, [seq[k % 4]], 1.0 if k % 2 == 0 else 0.75)
            t += 0.5
            k += 1
    elif pat == "ostinato_16ths":
        seq = [root, root, root + 12, root, root + 7, root, root + 12, root]
        t, k = 0.0, 0
        while t < dur - 1e-6:
            add(t, 0.16, [seq[k % 8]], 1.0 if k % 4 == 0 else 0.72)
            t += 0.25
            k += 1
    return out


def _harmonize(text: str, key: str, scale: str, steps: int = -2) -> str:
    """Melodiyi dizide 'steps' derece kaydırır (-2 = bir üçlü aşağı): ikinci ses (armoni)."""
    sm = _scale_midis(key, scale, 24, 108)
    out = []
    for tok in text.split():
        if tok == "|":
            out.append(tok)
            continue
        name, _, b = tok.partition(":")
        notes, _w = parse_notes(tok)
        if not notes or notes[0][0] is None:
            out.append(tok)
            continue
        m = notes[0][0]
        i = min(range(len(sm)), key=lambda j: abs(sm[j] - m))
        out.append("%s:%s" % (note_name(sm[max(0, min(len(sm) - 1, i + steps))]), b or "1"))
    return " ".join(out)


def render(song: dict, sr: int = SR, seed: int = 0) -> tuple[tuple[list[float], list[float]], dict]:
    """Şarkı -> stereo (sol, sağ) float listeleri ve bilgi (süre, bölüm başlangıçları, uyarılar, döngü).
    Karışım: her iz pan + reverb gönderimine göre gruplanır; genişliği olan iz iki hafif akortsuz kopya olarak sola/sağa
    açılır; hepsinin gönderimi ortak yankı odasına (reverb) gider; vuruşlara vurgu ve hafif insan payı eklenir."""
    s, warn = validate(song)
    beat = 60.0 / s["bpm"]
    tsig = s["time"]
    total_beats = sum(s["sections"][o]["bars"] for o in s["order"]) * tsig
    length = int(round(total_beats * beat * sr))
    tail = int(3.0 * sr)
    total = length + tail
    rng = random.Random(seed)
    hum = random.Random(seed + 101)
    hits = {k: drum(k, sr, rng) for k in "KShoctuDT"}
    starts, b0 = [], 0.0
    for o in s["order"]:
        starts.append((o, b0))
        b0 += s["sections"][o]["bars"] * tsig
    note_count = 0
    groups: dict[tuple[float, float, float], array] = {}   # (pan, reverb, genişlik) -> tampon

    def group(pan, send, wid):
        key = (round(pan, 3), round(send, 3), round(wid, 3))
        if key not in groups:
            groups[key] = dsp.zeros(total)
        return groups[key]
    for tr in s["tracks"]:
        ins = tr["instrument"]
        real = ins in REAL
        width = tr["width"] if ins != "drums" else 0.0
        echo_buf = dsp.zeros(total) if tr["echo"] else None
        target = echo_buf if echo_buf is not None else group(tr["pan"], tr["reverb"], width)
        gain = tr["volume"]

        def put(make, at_beat, vol=1.0, human=True):
            at = int(round(at_beat * beat * sr))
            if human and real:
                at += hum.randint(-int(0.004 * sr), int(0.004 * sr))     # ±4 ms: makine gibi değil, çalınmış gibi
            v = vol * (1 + hum.uniform(-0.05, 0.05)) if human else vol
            dsp.add_into(target, make(0.0), max(0, at), v * gain)
        for si, (o, sb) in enumerate(starts):
            sec = s["sections"][o]
            if "only" in tr and o not in tr["only"]:
                continue
            if ins == "drums":
                pat = DRUM_PATTERNS[tr["pattern"]]
                steps = tsig * 4
                nxt = starts[si + 1][0] if si + 1 < len(starts) else (starts[0][0] if s["loop"] else None)
                for bar in range(sec["bars"]):
                    fill = bar == sec["bars"] - 1 and nxt is not None and ("S" in pat or "D" in pat) and tsig == 4
                    for k, line in pat.items():
                        line = (line * 2)[:steps]
                        for st, ch in enumerate(line):
                            if ch == "x" and not (fill and st >= 12 and k != "K"):
                                put(lambda d, k=k: hits[k], sb + bar * tsig + st * 0.25, 0.9 if st % 4 == 0 else 0.7, False)
                    if fill:   # bölüm geçişi: son vuruşta dolgu
                        kinds = ["D", "D", "D", "D"] if "D" in pat else ["S", "S", "u", "t"]
                        for j, k in enumerate(kinds):
                            put(lambda d, k=k: hits[k], sb + bar * tsig + 3 + j * 0.25, 0.65 + 0.1 * j, False)
                    if bar == 0 and si > 0 and pat:
                        put(lambda d: hits["c"], sb, 0.8, False)
                continue
            if "notes" in tr:
                text = tr["notes"].get(o)
                if text is None:
                    continue
                notes, w = parse_notes(text)
                warn += ["track %s section %s: %s" % (tr["name"], o, x) for x in w]
                pos = 0.0
                sec_beats = sec["bars"] * tsig
                for m, b in notes:
                    if pos >= sec_beats - 1e-6:
                        warn.append("track %s section %s: notes run past %d beats, cut" % (tr["name"], o, sec_beats))
                        break
                    if m is not None:
                        ln = min(b, sec_beats - pos) * beat * (0.97 if real else 0.92)
                        acc = 1.0 if abs(pos - round(pos)) < 1e-6 else 0.85
                        put(lambda d, m=m, ln=ln: _chord(ins, [m + d], ln, sr), sb + pos, acc)
                        note_count += 1
                    pos += b
                if abs(pos - sec_beats) > 1e-6 and pos < sec_beats:
                    warn.append("track %s section %s: notes fill %.2f of %d beats" % (tr["name"], o, pos, sec_beats))
                continue
            for cs, cd, ch in _chord_timeline(sec, tsig):
                pcs = chord_pcs(ch, s["key"], s["scale"])
                for at, ln, ms, vel, strum in _pattern_notes(tr["pattern"], cs, cd, pcs, tr["octave"], tsig):
                    put(lambda d, ms=ms, ln=ln, strum=strum: _chord(ins, [m + d for m in ms], ln * beat, sr, strum), sb + at, vel)
                    note_count += 1
        if echo_buf is not None:   # 3 yankı tek geçişte: kuru + 0.35·(d önce) + 0.35²·(2d önce) + 0.35³·(3d önce)
            d = int(0.75 * beat * sr)
            src = dsp.zeros(3 * d) + echo_buf
            key = (round(tr["pan"], 3), round(tr["reverb"], 3), round(width, 3))
            gb = group(tr["pan"], tr["reverb"], width)
            groups[key] = array("d", [p + a + 0.35 * b + 0.1225 * c + 0.042875 * e for p, a, b, c, e in
                                      zip(gb, echo_buf, src[2 * d:], src[d:], src)])
    _NOTE_CACHE.clear()
    instruments.clear_cache()
    # genişliği olan grup: sola kendisi, sağa ~11 ms gecikmeli kopyası (Haas etkisi; kopya tek bellek kopyasıyla kurulur)
    haas = int(0.011 * sr)
    srcs, pans, sends = [], [], []
    for (pan, rv, wid), buf in groups.items():
        if wid > 0:
            late = dsp.zeros(haas) + buf[:total - haas]
            for b, pp in ((buf, max(-1.0, pan - wid)), (late, min(1.0, pan + wid))):
                srcs.append(b)
                pans.append(pp)
                sends.append(rv * 0.72)
            continue
        srcs.append(buf)
        pans.append(pan)
        sends.append(rv)
    gains = [0.72 if wid > 0 else 1.0 for (_p, _r, wid) in groups for _ in range(2 if wid > 0 else 1)]
    angs = [(pan + 1) * math.pi / 4 for pan in pans]
    mixL = dsp.weighted_sum(srcs, [g * math.cos(a) for g, a in zip(gains, angs)])
    mixR = dsp.weighted_sum(srcs, [g * math.sin(a) for g, a in zip(gains, angs)])
    wet = [(b, rv) for b, rv in zip(srcs, sends) if rv > 0]
    send = dsp.weighted_sum([b for b, _ in wet], [rv for _, rv in wet]) if wet else None
    if send is not None:   # ortak yankı odası
        wl, wr = dsp.reverb(send, sr, s["reverb_time"])
        mixL = array("d", map(operator.add, mixL, wl))
        mixR = array("d", map(operator.add, mixR, wr))
    del groups, srcs
    if s["loop"]:
        for mix in (mixL, mixR):   # kuyruk başa sarılır: döngü kesintisiz
            dsp.add_into(mix, mix[length:length + tail], 0)
        end = length
    else:
        end = length
        for i in range(total - 1, length - 1, -1):
            if abs(mixL[i]) > 1e-4 or abs(mixR[i]) > 1e-4:
                end = i + 1
                break
    inv = 1 / math.tanh(1.3)
    L = [math.tanh(v * 1.3) * inv for v in mixL[:end]]
    R = [math.tanh(v * 1.3) * inv for v in mixR[:end]]
    pk = dsp.peak((L, R)) or 1.0
    rm = dsp.rms((L, R)) or 1.0
    out = dsp.scale((L, R), min(0.89 / pk, 0.2 / rm))   # tepe -1 dBFS, ortalama en fazla ~-14 dBFS (efektlere yer kalsın)
    if not s["loop"]:
        out = (dsp.fade(out[0], sr, 0.002, 0.05), dsp.fade(out[1], sr, 0.002, 0.05))
    info = {"duration": end / sr, "bars": int(total_beats // tsig), "sections": [(o, round(b * beat, 3)) for o, b in starts],
            "loop": s["loop"], "notes": note_count, "warnings": warn, "song": s, "raw_rms": rm}
    return out, info


# --- Besteleme -----------------------------------------------------------------------------------------------------

MOODS = {
    "menu_calm":  {"bpm": (78, 92), "scales": ["minor", "dorian"], "progs": [["i", "VI", "III", "VII"], ["i", "iv", "VI", "V"],
                                                                         ["i", "VII", "VI", "VII"]],
                   "lead": ["flute", "lead_triangle", "bell"], "bass": ("bass_triangle", "root_half"), "arp": ("arp_triangle", "arp_up_8ths"),
                   "pad": "pad", "drums": "light", "density": "calm", "form": ["A", "A", "B", "A"], "bars": 4},
    "menu_epic":  {"bpm": (100, 116), "scales": ["minor"], "progs": [["i", "VI", "III", "VII"], ["i", "VII", "VI", "VII"],
                                                                     ["VI", "VII", "i", "i"]],
                   "lead": ["lead_saw", "strings"], "bass": ("bass_saw", "octave_8ths"), "arp": ("arp_square", "arp_up_16ths"),
                   "pad": "strings", "drums": "march", "density": "normal", "form": ["A", "B", "A", "B"], "bars": 4},
    "battle":     {"bpm": (140, 158), "scales": ["minor", "phrygian"], "progs": [["i", "i", "VI", "VII"], ["i", "VII", "VI", "V"],
                                                                                 ["i", "II", "i", "VII"]],
                   "lead": ["lead_square", "lead_saw"], "bass": ("bass_pulse", "octave_8ths"), "arp": ("arp_square", "arp_up_16ths"),
                   "pad": None, "drums": "battle", "density": "busy", "form": ["A", "A", "B", "B"], "bars": 4},
    "boss":       {"bpm": (150, 170), "scales": ["harmonic_minor"], "progs": [["i", "i", "VI", "V"], ["i", "iv", "V", "V"],
                                                                              ["i", "VI", "iv", "V"]],
                   "lead": ["lead_saw"], "bass": ("bass_saw", "gallop"), "arp": ("arp_square", "arp_updown_16ths"),
                   "pad": "strings", "drums": "battle", "density": "busy", "form": ["A", "B", "A", "B"], "bars": 4},
    "dungeon":    {"bpm": (66, 80), "scales": ["phrygian", "minor"], "progs": [["i", "II", "i", "VII"], ["i", "i", "VI", "V"]],
                   "lead": ["bell", "flute"], "bass": ("bass_triangle", "root_whole"), "arp": None, "pad": "pad", "drums": "halftime",
                   "density": "calm", "form": ["A", "B", "A", "B"], "bars": 4},
    "town":       {"bpm": (104, 118), "scales": ["major"], "progs": [["I", "V", "vi", "IV"], ["I", "IV", "V", "I"], ["I", "vi", "IV", "V"]],
                   "lead": ["lead_pulse", "pluck", "flute"], "bass": ("bass_triangle", "root_fifth"), "arp": ("arp_square", "arp_broken_8ths"),
                   "pad": None, "drums": "basic", "density": "normal", "form": ["A", "A", "B", "A"], "bars": 4},
    "overworld":  {"bpm": (118, 132), "scales": ["major", "mixolydian"], "progs": [["I", "IV", "I", "V"], ["I", "bVII", "IV", "I"],
                                                                                  ["I", "V", "IV", "IV"]],
                   "lead": ["lead_square", "lead_pulse"], "bass": ("bass_pulse", "octave_8ths"), "arp": ("arp_triangle", "arp_up_8ths"),
                   "pad": None, "drums": "rock", "density": "normal", "form": ["A", "B", "A", "B"], "bars": 4},
    "victory":    {"jingle": "victory", "bpm": (128, 140), "scales": ["major"]},
    "game_over":  {"jingle": "game_over", "bpm": (66, 76), "scales": ["minor"]},
    # --- Gerçek çalgılar (orkestra, piyano, gitar, rock) ---------------------------------------------------------------
    # parts: (çalgı, desen, oktav, ses, pan, yalnız hangi bölümlerde)
    "epic_menu":  {"style": "orchestral", "bpm": (76, 90), "scales": ["minor"], "density": "calm", "form": ["A", "A", "B", "B"],
                   "bars": 4, "reverb": 2.8, "center": 67, "lead": ["horns"], "harmony": "violins",
                   "progs": [["i", "VI", "III", "VII"], ["i", "VII", "VI", "VII"], ["VI", "VII", "i", "i"], ["i", "iv", "VI", "V"]],
                   "parts": [("cellos", "ostinato_8ths", 2, 0.42, -0.3, None), ("contrabasses", "root_whole", 1, 0.4, 0.0, None),
                             ("choir_oo", "sustain", 4, 0.3, 0.2, None), ("piano", "piano_arp", 3, 0.22, 0.25, ["A"]),
                             ("violins", "sustain", 4, 0.26, -0.2, ["B"])],
                   "drums": "epic"},
    "epic_battle": {"style": "orchestral", "bpm": (138, 152), "scales": ["minor", "harmonic_minor"], "density": "busy",
                   "form": ["A", "B", "A", "B"], "bars": 4, "reverb": 2.0, "center": 72, "lead": ["horns", "trumpet"], "harmony": "violins",
                   "progs": [["i", "VI", "VII", "i"], ["i", "iv", "V", "i"], ["i", "VI", "iv", "V"], ["i", "VII", "VI", "V"]],
                   "parts": [("strings_staccato", "ostinato_16ths", 3, 0.42, -0.25, None), ("contrabasses", "root_8ths", 1, 0.45, 0.0, None),
                             ("low_brass", "octaves", 2, 0.35, 0.1, ["B"]), ("choir", "sustain", 4, 0.28, 0.2, None)],
                   "drums": "epic_battle", "drums_vol": 0.5},
    "emotional_piano": {"style": "piano", "bpm": (64, 76), "scales": ["minor", "major"], "density": "calm", "form": ["A", "A", "B", "A"],
                   "bars": 4, "reverb": 2.4, "center": 74, "lead": ["piano"], "harmony": None,
                   "progs": [["i", "VI", "III", "VII"], ["i", "iv", "VI", "V"], ["vi", "IV", "I", "V"], ["I", "V", "vi", "IV"]],
                   "parts": [("piano", "piano_arp", 3, 0.2, 0.0, None), ("violins", "sustain", 4, 0.22, -0.25, ["B"]),
                             ("cellos", "root_whole", 2, 0.26, 0.25, ["B"])], "lead_vol": 1.0,
                   "drums": None},
    "acoustic_town": {"style": "acoustic", "bpm": (96, 112), "scales": ["major", "mixolydian"], "density": "normal",
                   "form": ["A", "A", "B", "A"], "bars": 4, "reverb": 1.4, "center": 76, "lead": ["flute_real", "violin"],
                   "harmony": "guitar_nylon",
                   "progs": [["I", "V", "vi", "IV"], ["I", "IV", "I", "V"], ["I", "vi", "IV", "V"], ["I", "bVII", "IV", "I"]],
                   "parts": [("guitar_steel", "strum_8ths", 2, 0.75, -0.25, None), ("bass_guitar", "root_fifth", 1, 0.5, 0.0, None),
                             ("harp", "fingerpick", 3, 0.45, 0.3, ["B"])], "lead_vol": 0.5, "harmony_vol": 0.45,
                   "drums": "acoustic"},
    "rock_battle": {"style": "rock", "bpm": (148, 166), "scales": ["minor"], "density": "busy", "form": ["A", "A", "B", "B"],
                   "bars": 4, "reverb": 1.1, "center": 69, "lead": ["guitar_electric"], "harmony": None,
                   "progs": [["i", "VI", "VII", "i"], ["i", "VII", "VI", "VII"], ["i", "iv", "VI", "V"]],
                   "parts": [("guitar_electric", "power_8ths", 2, 0.36, 0.0, None), ("bass_guitar", "root_8ths", 1, 0.5, 0.0, None),
                             ("low_brass", "octaves", 2, 0.22, 0.0, ["B"])],
                   "drums": "battle"},
    "victory_epic": {"jingle": "victory", "style": "orchestral", "bpm": (112, 124), "scales": ["major"]},
    "game_over_piano": {"jingle": "game_over", "style": "piano", "bpm": (60, 70), "scales": ["minor"]},
}
STYLES = {"retro": [m for m in ("menu_calm", "menu_epic", "battle", "boss", "dungeon", "town", "overworld", "victory", "game_over")],
          "real": ["epic_menu", "epic_battle", "emotional_piano", "acoustic_town", "rock_battle", "victory_epic", "game_over_piano"]}
REVERB_TIME = {"menu_calm": 2.2, "menu_epic": 2.0, "battle": 1.2, "boss": 1.4, "dungeon": 3.0, "town": 1.3, "overworld": 1.2,
               "victory": 1.5, "game_over": 2.2}
RHYTHMS = {
    "calm":   [[1, 1, 2], [1.5, 0.5, 2], [2, 1, 1], [1, 0.5, 0.5, 2], [3, 1]],
    "normal": [[0.5, 0.5, 1, 1, 1], [1, 0.5, 0.5, 1, 1], [0.75, 0.25, 1, 0.5, 0.5, 1], [1.5, 0.5, 1, 1], [1, 1, 0.5, 0.5, 1]],
    "busy":   [[0.5, 0.5, 0.5, 0.5, 1, 1], [0.25, 0.25, 0.5, 0.5, 0.5, 1, 1], [0.5, 0.25, 0.25, 0.5, 0.5, 2],
               [0.75, 0.25, 0.5, 0.5, 0.75, 0.25, 1]],
}
ENDINGS = {"calm": [[2, 2], [4]], "normal": [[1, 1, 2], [2, 2]], "busy": [[0.5, 0.5, 1, 2], [1, 1, 2]]}


def _scale_midis(key: str, scale: str, lo: int, hi: int) -> list[int]:
    k = PC[key.upper()]
    pcs = {(k + x) % 12 for x in SCALES[scale]}
    return [m for m in range(lo, hi + 1) if m % 12 in pcs]


def _melody(sec: dict, key: str, scale: str, tsig: int, density: str, center: int, R: random.Random) -> str:
    """Motife dayalı melodi: 1. ve 3. ölçü aynı ritim + aynı adım deseni (akora göre kayar), son ölçü kalış."""
    sm = _scale_midis(key, scale, center - 12, center + 14)
    bars = sec["bars"]
    timeline = _chord_timeline(sec, tsig)
    def fit(rh: list[float]) -> list[float]:
        """Ritmi ölçüye (tsig vuruş) oturtur."""
        out, total = [], 0.0
        for b in rh:
            if total + b > tsig + 1e-6:
                b = tsig - total
            if b > 1e-6:
                out.append(b)
                total += b
        if total < tsig - 1e-6:
            out.append(tsig - total)
        return out
    motif_a = fit(R.choice(RHYTHMS[density]))
    motif_b = fit(R.choice(RHYTHMS[density]))
    steps_a = [R.choice([-2, -1, -1, 1, 1, 2, 0]) for _ in motif_a]
    steps_b = [R.choice([-2, -1, 1, 1, 2, 3, -3]) for _ in motif_b]
    out_bars = []
    cur = min(sm, key=lambda m: abs(m - center))

    def chord_at(beat_pos):
        for cs, cd, ch in timeline:
            if cs <= beat_pos < cs + cd:
                return chord_pcs(ch, key, scale)
        return chord_pcs(timeline[-1][2], key, scale)
    for bar in range(bars):
        last = bar == bars - 1
        if last:
            rh = fit(R.choice(ENDINGS[density]))
            steps = [R.choice([-1, 1]) for _ in rh]
        elif bar % 2 == 0:
            rh, steps = motif_a, steps_a
        else:
            rh, steps = motif_b, steps_b
        toks, pos = [], 0.0
        for i, (b, st) in enumerate(zip(rh, steps)):
            gpos = bar * tsig + pos
            pcs = chord_at(gpos)
            strong = abs(pos - round(pos)) < 1e-6 and (round(pos) % 2 == 0 or i == 0)
            if last and i == len(rh) - 1:
                tonic = PC[key.upper()]
                cur = min((m for m in sm if m % 12 == tonic), key=lambda m: abs(m - cur))
            elif strong:
                cands = [m for m in sm if m % 12 in pcs]
                target = cur + st * 2
                cur = min(cands, key=lambda m: (abs(m - target), R.random()))
            else:
                idx = min(range(len(sm)), key=lambda j: abs(sm[j] - cur))
                idx = max(0, min(len(sm) - 1, idx + (st if st else R.choice([-1, 1]))))
                cur = sm[idx]
            if cur > center + 12 or cur < center - 9:   # aralık dışına kaçarsa ters yöne dön
                steps = [-x for x in steps]
                cur = min(sm, key=lambda m: abs(m - center))
            if density == "calm" and not last and i == len(rh) - 1 and b <= 1 and R.random() < 0.35:
                toks.append("R:%g" % b)
            else:
                toks.append("%s:%g" % (note_name(cur), b))
            pos += b
        out_bars.append(" ".join(toks))
    return " | ".join(out_bars)


def _jingle(kind: str, key: str, scale: str) -> tuple[dict, str]:
    sm = _scale_midis(key, scale, 55, 90)
    tonic = PC[key.upper()]
    t5 = min((m for m in sm if m % 12 == tonic and m >= 67), default=72)
    deg = lambda d: sm[sm.index(t5) + d] if 0 <= sm.index(t5) + d < len(sm) else t5
    if kind == "victory":
        seq = [(deg(-7), 0.5), (deg(-5), 0.5), (deg(-3), 0.5), (deg(0), 1.5), (deg(-3), 0.5), (deg(-2), 0.5), (deg(-1), 0.5), (deg(0), 3.5)]
        chords = ["I", "V", "I", "I"]
    else:
        seq = [(deg(2), 1), (deg(1), 1), (deg(0), 1), (deg(-1), 1), (deg(-3), 1), (deg(-2), 1), (deg(-4), 2)]
        chords = ["i", "iv", "V", "i"]
    return {"bars": 2, "chords": chords}, " ".join("%s:%g" % (note_name(m), b) for m, b in seq)


def compose(mood: str = "menu_calm", seed: int = 0, bpm: float | None = None, key: str | None = None, bars: int | None = None,
            name: str | None = None) -> dict:
    """Ruh halinden tam bir şarkı tarifi (notalar yazılı; Claude düzenleyebilir)."""
    m = MOODS.get(mood) or MOODS["menu_calm"]
    mood = mood if mood in MOODS else "menu_calm"
    R = random.Random("%s-%d" % (mood, seed))
    key = key if key and key.upper() in PC else R.choice(["A", "D", "E", "C", "G", "F"])
    scale = R.choice(m["scales"])
    tempo = float(bpm) if bpm else float(R.randint(*m["bpm"]))
    if m.get("jingle"):
        sec, notes = _jingle(m["jingle"], key, scale)
        style = m.get("style")
        if style == "orchestral":
            tracks = [{"name": "lead", "instrument": "horns", "notes": {"A": _shift(notes, -12)}, "volume": 0.7},
                      {"name": "trumpet", "instrument": "trumpet", "notes": {"A": notes}, "volume": 0.4, "pan": 0.2},
                      {"name": "strings", "instrument": "violins", "pattern": "sustain", "octave": 4, "volume": 0.35},
                      {"name": "bass", "instrument": "contrabasses", "pattern": "root_whole", "octave": 1, "volume": 0.5},
                      {"name": "drums", "instrument": "drums", "pattern": "fanfare", "volume": 0.6}]
        elif style == "piano":
            tracks = [{"name": "lead", "instrument": "piano", "notes": {"A": notes}, "volume": 0.7},
                      {"name": "left hand", "instrument": "piano", "pattern": "piano_chords", "octave": 3, "volume": 0.4},
                      {"name": "cellos", "instrument": "cellos", "pattern": "root_whole", "octave": 2, "volume": 0.3}]
        else:
            lead = "lead_square" if m["jingle"] == "victory" else "lead_triangle"
            tracks = [{"name": "lead", "instrument": lead, "notes": {"A": notes}, "volume": 0.7, "echo": True},
                      {"name": "bass", "instrument": "bass_triangle", "pattern": "root_half", "octave": 2, "volume": 0.6},
                      {"name": "pad", "instrument": "pad" if m["jingle"] == "game_over" else "organ", "pattern": "chord_whole",
                       "octave": 4, "volume": 0.3}]
        return {"name": name or mood, "mood": mood, "bpm": tempo, "key": key, "scale": scale, "time": 4, "loop": False,
                "sections": {"A": sec}, "order": ["A"], "tracks": tracks, "reverb_time": 2.4 if style else 1.6}
    if m.get("parts"):
        return _compose_real(m, mood, R, key, scale, tempo, bars, name)
    nb = int(bars or m["bars"])
    prog_a = R.choice(m["progs"])
    prog_b = R.choice([p for p in m["progs"] if p != prog_a] or m["progs"])
    secs = {"A": {"bars": nb, "chords": (prog_a * 4)[:nb]}, "B": {"bars": nb, "chords": (prog_b * 4)[:nb]}}
    order = [x for x in m["form"] if x in secs]
    center = 72 if m["density"] != "busy" else 74
    lead = R.choice(m["lead"])
    tracks = [{"name": "lead", "instrument": lead, "volume": 0.62, "pan": 0.0, "echo": m["density"] == "calm",
               "notes": {"A": _melody(secs["A"], key, scale, 4, m["density"], center, R),
                         "B": _melody(secs["B"], key, scale, 4, m["density"], center + 3, R)}}]
    tracks.append({"name": "bass", "instrument": m["bass"][0], "pattern": m["bass"][1], "octave": 2, "volume": 0.7})
    if m.get("arp"):
        tracks.append({"name": "arp", "instrument": m["arp"][0], "pattern": m["arp"][1], "octave": 4, "volume": 0.28, "pan": -0.35})
    if m.get("pad"):
        tracks.append({"name": "pad", "instrument": m["pad"], "pattern": "chord_whole", "octave": 4, "volume": 0.3, "pan": 0.3})
    if m.get("drums") and m["drums"] != "none":
        tracks.append({"name": "drums", "instrument": "drums", "pattern": m["drums"], "volume": 0.55})
    return {"name": name or mood, "mood": mood, "bpm": tempo, "key": key, "scale": scale, "time": 4, "loop": True,
            "sections": secs, "order": order, "tracks": tracks, "reverb_time": REVERB_TIME.get(mood, 1.6)}


def _shift(text: str, semis: int) -> str:
    out = []
    for tok in text.split():
        notes, _w = parse_notes(tok)
        if notes and notes[0][0] is not None:
            out.append("%s:%s" % (note_name(notes[0][0] + semis), tok.partition(":")[2] or "1"))
        else:
            out.append(tok)
    return " ".join(out)


def _compose_real(m: dict, mood: str, R: random.Random, key: str, scale: str, tempo: float, bars, name) -> dict:
    """Gerçek çalgılı şarkı: melodi + (B bölümünde) armoni + eşlik desenleri + davul/taiko."""
    nb = int(bars or m["bars"])
    progs = [p for p in m["progs"] if all(chord_pcs(c, key, scale) for c in p)] or [["i" if "minor" in scale else "I"] * 4]
    prog_a = R.choice(progs)
    prog_b = R.choice([p for p in progs if p != prog_a] or progs)
    secs = {"A": {"bars": nb, "chords": (prog_a * 4)[:nb]}, "B": {"bars": nb, "chords": (prog_b * 4)[:nb]}}
    order = list(m["form"])
    center = m.get("center", 72)
    lead = R.choice(m["lead"])
    mel_a = _melody(secs["A"], key, scale, 4, m["density"], center, R)
    mel_b = _melody(secs["B"], key, scale, 4, m["density"], center + 3, R)
    tracks = [{"name": "melody", "instrument": lead, "volume": m.get("lead_vol", 0.6), "pan": 0.0, "notes": {"A": mel_a, "B": mel_b}}]
    if m.get("harmony"):
        tracks.append({"name": "harmony", "instrument": m["harmony"], "volume": m.get("harmony_vol", 0.3), "pan": -0.2,
                       "notes": {"B": _harmonize(mel_b, key, scale, -2)}})
    for ins, pat, octv, vol, pan, only in m["parts"]:
        t = {"name": ins, "instrument": ins, "pattern": pat, "octave": octv, "volume": vol, "pan": pan}
        if only:
            t["only"] = list(only)
        tracks.append(t)
    if m.get("drums"):
        tracks.append({"name": "drums", "instrument": "drums", "pattern": m["drums"], "volume": m.get("drums_vol", 0.6)})
    return {"name": name or mood, "mood": mood, "style": m.get("style"), "bpm": tempo, "key": key, "scale": scale, "time": 4,
            "loop": True, "sections": secs, "order": order, "tracks": tracks, "reverb_time": m.get("reverb", 2.0)}
