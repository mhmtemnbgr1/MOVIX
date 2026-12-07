"""Solfej: notalar <-> Do Re Mi, WAV'dan melodi çıkarma (tek sesli) ve nota kâğıdı çizimi. Saf Python (+ Pillow çizim için).

Nota yazımı Movix'in müzik biçimiyle aynıdır: 'E4:1 D#4:0.5 R:1' (nota+oktav:vuruş, R = sus).
Solfej yazımı: 'Mi Re# Do' ya da süreli 'Mi:1 Re:0.5 Sus:1'; oktav ekleri: Do' (bir oktav yukarı), Do'' , Do, (bir oktav aşağı).
Ayrıca açık oktav da yazılabilir: Do5, Sib3.
"""
from __future__ import annotations

import re

from . import dsp, music

SHARP = ["Do", "Do#", "Re", "Re#", "Mi", "Fa", "Fa#", "Sol", "Sol#", "La", "La#", "Si"]
FLAT = ["Do", "Reb", "Re", "Mib", "Mi", "Fa", "Solb", "Sol", "Lab", "La", "Sib", "Si"]
BASE = {"do": 0, "re": 2, "mi": 4, "fa": 5, "sol": 7, "la": 9, "si": 11, "ti": 11}
REST = ("sus", "r", "-", "rest")
FLAT_KEYS = {"F", "BB", "EB", "AB", "DB", "GB"}
FLAT_MINOR = {"D", "G", "C", "F", "BB", "EB"}
MIDDLE = 4          # ekisiz oktav (Do = C4, orta Do)


def uses_flats(key: str = "C", scale: str = "major") -> bool:
    k = str(key).upper()
    return k in (FLAT_MINOR if scale in ("minor", "harmonic_minor", "dorian", "phrygian") else FLAT_KEYS) or k.endswith("B") and len(k) == 2


def name(midi: int, flats: bool = False, octave: str = "marks") -> str:
    """60 -> 'Do'; 72 -> "Do'"; 58 -> 'Sib,' (flats) . octave: marks | number | none."""
    n = (FLAT if flats else SHARP)[midi % 12]
    o = midi // 12 - 1
    if octave == "number":
        return "%s%d" % (n, o)
    if octave == "none":
        return n
    d = o - MIDDLE
    return n + ("'" * d if d > 0 else "," * (-d))


def beats_text(b: float) -> str:
    return ("%g" % b) if b != int(b) else str(int(b))


def to_solfege(notes, key: str = "C", scale: str = "major", time_sig: int = 4, durations: bool = False, bar_lines: bool = True,
               octave: str = "marks") -> str:
    """Nota yazısı ya da [(midi|None, vuruş)] -> solfej satırı. Ölçü çizgisi '|' her time_sig vuruşta konur."""
    if isinstance(notes, str):
        notes, _ = music.parse_notes(notes)
    flats = uses_flats(key, scale)
    out, t = [], 0.0
    for m, b in notes:
        tok = "Sus" if m is None else name(m, flats, octave)
        if durations:
            tok += ":" + beats_text(b)
        out.append(tok)
        t += b
        if bar_lines and time_sig and abs(t / time_sig - round(t / time_sig)) < 1e-6:
            out.append("|")
    while out and out[-1] == "|":
        out.pop()
    if not durations:                                # ön vuruş dolgusu (baştaki sus) düz yazıda gösterilmez
        while out and out[0] in ("Sus", "|"):
            out.pop(0)
    return " ".join(out)


_TOK = re.compile(r"^([A-Za-zçÇ]+?)(#|b|♯|♭)?(-?\d)?([',]*)$")


def parse_solfege(text: str) -> tuple[list[tuple[int | None, float]], list[str]]:
    """'Mi:1 Re#:0.5 Sus:1 Do\\'' -> [(midi|None, vuruş)]. Süre verilmezse 1 vuruş."""
    out, warn = [], []
    for tok in str(text).replace("|", " ").split():
        nm, _, beats = tok.partition(":")
        try:
            b = float(beats) if beats else 1.0
        except ValueError:
            warn.append("bad length in %r" % tok)
            continue
        if not 0.0625 <= b <= 16:
            warn.append("length %s in %r out of range" % (b, tok))
            continue
        if nm.lower() in REST:
            out.append((None, b))
            continue
        m = _TOK.match(nm)
        base = m and BASE.get(m.group(1).lower())
        if base is None:
            warn.append("bad solfege %r (use Do Re Mi Fa Sol La Si, # / b, ' up , down, or an octave number)" % tok)
            continue
        acc = {"#": 1, "♯": 1, "b": -1, "♭": -1}.get(m.group(2) or "", 0)
        o = int(m.group(3)) if m.group(3) else MIDDLE + m.group(4).count("'") - m.group(4).count(",")
        out.append((12 * (o + 1) + base + acc, b))
    return out, warn


def to_notes(notes: list[tuple[int | None, float]]) -> str:
    return " ".join(("R" if m is None else music.note_name(m)) + ":" + beats_text(b) for m, b in notes)


# --- Bilinen (telif süresi dolmuş / halk) ezgiler ----------------------------------------------------------------
# Yalnızca kamu malı eserler. Ön vuruşlu ezgiler, ölçüler tam olsun diye başta bir susla doldurulur.

LIBRARY = {
    "ode_to_joy": {"title": "Neşeye Övgü (Beethoven, 9. Senfoni)", "bpm": 110, "key": "C", "time": 4, "notes":
                   "E4 E4 F4 G4 | G4 F4 E4 D4 | C4 C4 D4 E4 | E4:1.5 D4:0.5 D4:2 | "
                   "E4 E4 F4 G4 | G4 F4 E4 D4 | C4 C4 D4 E4 | D4:1.5 C4:0.5 C4:2"},
    "twinkle": {"title": "Daha Dün Annemizin (Ah vous dirai-je, maman)", "bpm": 100, "key": "C", "time": 4, "notes":
                "C4 C4 G4 G4 | A4 A4 G4:2 | F4 F4 E4 E4 | D4 D4 C4:2 | G4 G4 F4 F4 | E4 E4 D4:2 | "
                "G4 G4 F4 F4 | E4 E4 D4:2 | C4 C4 G4 G4 | A4 A4 G4:2 | F4 F4 E4 E4 | D4 D4 C4:2"},
    "frere_jacques": {"title": "Tembel Çocuk (Frère Jacques)", "bpm": 110, "key": "C", "time": 4, "notes":
                      "C4 D4 E4 C4 | C4 D4 E4 C4 | E4 F4 G4:2 | E4 F4 G4:2 | "
                      "G4:0.5 A4:0.5 G4:0.5 F4:0.5 E4 C4 | G4:0.5 A4:0.5 G4:0.5 F4:0.5 E4 C4 | C4 G3 C4:2 | C4 G3 C4:2"},
    "fur_elise": {"title": "Für Elise (Beethoven, giriş)", "bpm": 140, "key": "A", "scale": "minor", "time": 3, "notes":
                  "R:2 E5:0.5 D#5:0.5 | E5:0.5 D#5:0.5 E5:0.5 B4:0.5 D5:0.5 C5:0.5 | A4:1 R:0.5 C4:0.5 E4:0.5 A4:0.5 | "
                  "B4:1 R:0.5 E4:0.5 G#4:0.5 B4:0.5 | C5:1 R:0.5 E4:0.5 E5:0.5 D#5:0.5 | "
                  "E5:0.5 D#5:0.5 E5:0.5 B4:0.5 D5:0.5 C5:0.5 | A4:1 R:0.5 C4:0.5 E4:0.5 A4:0.5 | "
                  "B4:1 R:0.5 E4:0.5 C5:0.5 B4:0.5 | A4:3"},
    "happy_birthday": {"title": "İyi ki Doğdun (Happy Birthday)", "bpm": 100, "key": "C", "time": 3, "notes":
                       "R:2 G4:0.75 G4:0.25 | A4 G4 C5 | B4:2 G4:0.75 G4:0.25 | A4 G4 D5 | C5:2 G4:0.75 G4:0.25 | "
                       "G5 E5 C5 | B4 A4 F5:0.75 F5:0.25 | E5 C5 D5 | C5:3"},
    "jingle_bells": {"title": "Jingle Bells (nakarat)", "bpm": 120, "key": "C", "time": 4, "notes":
                     "E4 E4 E4:2 | E4 E4 E4:2 | E4 G4 C4:1.5 D4:0.5 | E4:4 | F4 F4 F4:1.5 F4:0.5 | F4 E4 E4 E4:0.5 E4:0.5 | "
                     "E4 D4 D4 E4 | D4:2 G4:2 | E4 E4 E4:2 | E4 E4 E4:2 | E4 G4 C4:1.5 D4:0.5 | E4:4 | "
                     "F4 F4 F4:1.5 F4:0.5 | F4 E4 E4 E4:0.5 E4:0.5 | G4 G4 F4 D4 | C4:4"},
    "mary_lamb": {"title": "Mary Had a Little Lamb", "bpm": 110, "key": "C", "time": 4, "notes":
                  "E4 D4 C4 D4 | E4 E4 E4:2 | D4 D4 D4:2 | E4 G4 G4:2 | E4 D4 C4 D4 | E4 E4 E4 E4 | D4 D4 E4 D4 | C4:4"},
    "brahms_lullaby": {"title": "Ninni (Brahms, Wiegenlied)", "bpm": 80, "key": "C", "time": 3, "notes":
                       "R:2 E4:0.5 E4:0.5 | G4:2 E4:0.5 E4:0.5 | G4:2 E4:0.5 G4:0.5 | C5 B4:1.5 A4:0.5 | A4 G4 D4:0.5 E4:0.5 | "
                       "F4 D4 D4:0.5 E4:0.5 | F4:2 D4:0.5 F4:0.5 | B4:0.5 A4:0.5 G4 B4 | C5:3"},
}


def library_entry(key: str) -> dict | None:
    k = str(key).strip().lower().replace(" ", "_").replace("-", "_")
    if k in LIBRARY:
        return {"id": k, **LIBRARY[k]}
    for kk, v in LIBRARY.items():
        if k and (k in v["title"].lower() or k.replace("_", " ") in v["title"].lower()):
            return {"id": kk, **v}
    return None


# --- Melodiden çalınabilir şarkı ----------------------------------------------------------------------------------

def melody_song(notes: list[tuple[int | None, float]], name: str, bpm: float = 100, key: str = "C", scale: str = "major",
                time_sig: int = 4, instrument: str = "piano") -> dict:
    """Tek sesli melodi -> create_music şarkısı (16 ölçüden uzunsa bölümlere ayrılır, son ölçü susla tamamlanır)."""
    bar = 3 if time_sig == 3 else 4
    total = sum(b for _, b in notes)
    pad = (-total) % bar
    if pad > 1e-6:
        notes = list(notes) + [(None, pad)]
    secs, cur, t, limit = [], [], 0.0, 16 * bar
    for m, b in notes:
        while t + b > limit + 1e-6:          # ölçü sınırında böl (uzun notayı bağsız böl)
            part = limit - t
            if part > 1e-6:
                cur.append((m, part))
            secs.append(cur)
            cur, t, b = [], 0.0, b - part
        cur.append((m, b))
        t += b
        if t >= limit - 1e-6:
            secs.append(cur)
            cur, t = [], 0.0
    if cur:
        secs.append(cur)
    names = [chr(65 + i) for i in range(len(secs))]
    tonic = "i" if scale in ("minor", "harmonic_minor", "dorian", "phrygian") else "I"
    sections = {n: {"bars": max(1, round(sum(b for _, b in s) / bar)), "chords": [tonic]} for n, s in zip(names, secs)}
    return {"name": name, "bpm": bpm, "key": key, "scale": scale, "time": bar, "loop": False, "reverb_time": 1.4,
            "sections": sections, "order": names,
            "tracks": [{"name": "melody", "instrument": instrument, "volume": 0.8, "octave": 4,
                        "notes": {n: to_notes(s) for n, s in zip(names, secs)}}]}


def melody_of(song: dict) -> tuple[list[tuple[int | None, float]], dict]:
    """Şarkının ilk notalı izinin bölüm sırasıyla birleşik melodisi."""
    for tr in song.get("tracks", []):
        if isinstance(tr.get("notes"), dict):
            out = []
            for sec in song.get("order", []):
                n, _ = music.parse_notes(tr["notes"].get(sec, ""))
                out += n
            return out, tr
    return [], {}


# --- WAV'dan melodi (tek sesli) -------------------------------------------------------------------------------------

def _pitch(frame: list[float], sr: int, lo: float = 70.0, hi: float = 1400.0) -> tuple[float, float]:
    """Tek pencerede temel frekans: FFT ile özilinti (Wiener-Khinchin), normalize edilmiş tepe; (Hz, netlik 0-1)."""
    n = len(frame)
    size = dsp.next_pow2(2 * n)
    mean = sum(frame) / n
    spec = dsp.fft([complex(v - mean) for v in frame] + [0j] * (size - n))
    ac = dsp.fft([complex(abs(c) ** 2) for c in spec])
    r = [c.real / size for c in ac[:n]]
    if r[0] <= 1e-9:
        return 0.0, 0.0
    a, b = int(sr / hi), min(n - 2, int(sr / lo))
    # gecikmeye göre normalize edilmiş yerel tepeler; en güçlünün %85'ine ulaşan İLK tepe (alt oktav hatasını önler)
    peaks = []
    for k in range(max(2, a), b):
        if r[k] >= r[k - 1] and r[k] >= r[k + 1] and r[k] > 0:
            peaks.append((k, r[k] / r[0] * n / (n - k)))
    if not peaks:
        return 0.0, 0.0
    top = max(v for _, v in peaks)
    bl, best = next((k, v) for k, v in peaks if v >= 0.93 * top)
    y0, y1, y2 = r[bl - 1], r[bl], r[bl + 1]
    den = y0 - 2 * y1 + y2
    off = 0.5 * (y0 - y2) / den if den else 0.0
    return sr / (bl + off), min(1.0, best)


def transcribe(x, sr: int, bpm: float | None = None, grid: float = 0.25, min_clarity: float = 0.6) -> dict:
    """Tek sesli kayıttan (ıslık, flüt, tek enstrüman, şarkı söyleme) notalar. Çok sesli/davullu karışımlarda güvenilmez.
    Dönüş: {'notes': [(midi|None, vuruş)], 'bpm', 'key', 'scale', 'confidence'}."""
    x = dsp.mono(x)
    if sr > 22050:                                    # hız için yarı örnekleme (melodi aralığı için yeterli)
        x = dsp.lowpass(x, sr, 5000)[::2]
        sr //= 2
    win, hop = 1024, 512
    peak = dsp.peak(x) or 1.0
    track, levels = [], []
    for i in range(0, max(1, len(x) - win), hop):
        fr = x[i:i + win]
        level = (sum(v * v for v in fr[win // 2:]) / (win // 2)) ** 0.5 / peak
        levels.append(level)
        if level < 0.02:
            track.append(None)
            continue
        f, cl = _pitch(list(fr), sr)
        if f <= 0 or cl < min_clarity:
            track.append(None)
            continue
        track.append(_log_midi(f))
    # 3 karelik medyan: tek karelik sıçramaları sil
    sm = []
    for i in range(len(track)):
        w = [v for v in track[max(0, i - 1):i + 2] if v is not None]
        sm.append(sorted(w)[len(w) // 2] if len(w) >= 2 and track[i] is not None else track[i])
    # segmentleme: aynı yuvarlanmış nota ve kesintisiz -> tek nota
    # vuruş (onset): ses gücü yakın geçmişteki en düşük değerin belirgin üstüne sıçrarsa aynı perdede de yeni nota başlar
    onset = [False] * len(levels)
    for i in range(2, len(levels)):
        lo = min(levels[max(0, i - 4):i])
        onset[i] = levels[i] > 1.35 * lo + 0.01 and levels[i] > 1.12 * levels[i - 1] and not onset[i - 1]
    onset.append(False)
    segs, cur, start = [], None, 0
    for i, v in enumerate(sm + [None]):
        m = None if v is None else int(round(v))
        if m != cur or (m is not None and onset[i] and i - start >= 5):
            if cur is not None or i > start:
                segs.append([cur, start, i])
            cur, start = m, i
    dt = hop / sr
    # geçişlerdeki kısa parçalar (kayma, oktav hıçkırığı) ve kısa susları bir sonraki notaya kat
    merged = []
    for s in segs:
        short = (s[2] - s[1]) * dt < (0.08 if s[0] is None else 0.1)
        if short and merged:
            merged[-1][2] = s[2]
        elif short:
            continue
        else:
            merged.append(s)
    # oktav hıçkırıkları: kısa (< 0.2 s) ve iki komşusundan da bir oktav ya da daha uzak parça -> sonrakine katılır
    i = 1
    while i < len(merged) - 1:
        a, s, b = merged[i - 1], merged[i], merged[i + 1]
        if s[0] is not None and (s[2] - s[1]) * dt < 0.2 and all(n[0] is None or abs(n[0] - s[0]) >= 11 for n in (a, b)):
            b[1] = s[1]
            del merged[i]
        else:
            i += 1
    while merged and merged[0][0] is None:
        merged.pop(0)
    while merged and merged[-1][0] is None:
        merged.pop()
    if not merged:
        return {"notes": [], "bpm": bpm or 100, "key": "C", "scale": "major", "confidence": 0.0}
    secs = [(m, (b - a) * dt) for m, a, b in merged]
    if not bpm:
        iois = [d for m, d in secs]
        bpm = _guess_bpm(iois)
    beat = 60.0 / bpm
    notes = []
    for m, d in secs:
        q = max(grid, round(d / beat / grid) * grid)
        if notes and notes[-1][0] == m and m is None:
            notes[-1] = (None, notes[-1][1] + q)
        else:
            notes.append((m, q))
    key, scale = guess_key(notes)
    voiced = sum(1 for v in track if v is not None)
    return {"notes": notes, "bpm": round(bpm), "key": key, "scale": scale, "confidence": round(voiced / max(1, len(track)), 2)}


def _log_midi(f: float) -> float:
    import math
    return 69 + 12 * math.log2(f / 440.0)


def _guess_bpm(durs: list[float]) -> float:
    """Nota aralıklarından tempo: en sık aralık bir vuruş sayılır (70-140 aralığına katlanır), sonra ±%8 içinde
    sürelerin yarım vuruş ızgarasına en iyi oturduğu değer seçilir."""
    durs = [d for d in durs if d > 0.08]
    if not durs:
        return 100.0
    s = sorted(durs)
    # en kalabalık kümenin ortası: medyana yakın, birbirine %12 yakın süreler
    typ = max(s, key=lambda c: sum(1 for d in s if abs(d / c - 1) < 0.12))
    bpm0 = 60.0 / typ
    while bpm0 < 70:
        bpm0 *= 2
    while bpm0 > 140:
        bpm0 /= 2
    best, err = bpm0, 1e9
    for k in range(-16, 17):
        bpm = bpm0 * (1 + k * 0.005)
        beat = 60.0 / bpm
        e = sum(abs(d / beat * 2 - round(d / beat * 2)) for d in durs)
        if e < err - 1e-9:
            best, err = bpm, e
    return best


MAJOR_PROFILE = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
MINOR_PROFILE = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]


def guess_key(notes: list[tuple[int | None, float]]) -> tuple[str, str]:
    """Krumhansl-Kessler profilleriyle ton tahmini (süre ağırlıklı perde sınıfı dağılımı)."""
    hist = [0.0] * 12
    for m, b in notes:
        if m is not None:
            hist[m % 12] += b
    if not any(hist):
        return "C", "major"
    mh = sum(hist) / 12
    cands = []
    for scale, prof in (("major", MAJOR_PROFILE), ("minor", MINOR_PROFILE)):
        mp = sum(prof) / 12
        for k in range(12):
            num = sum((hist[(i + k) % 12] - mh) * (prof[i] - mp) for i in range(12))
            den = (sum((h - mh) ** 2 for h in hist) * sum((p - mp) ** 2 for p in prof)) ** 0.5 or 1
            cands.append((num / den + (0.001 if scale == "major" else 0), k, scale))
    cands.sort(reverse=True)
    # yakın adaylar arasında melodinin bittiği notayı tonik yapan ton (ezgiler çoğunlukla tonikte biter)
    last = next((m % 12 for m, _ in reversed(notes) if m is not None), None)
    best = cands[0]
    for c in cands[1:4]:
        if best[0] - c[0] < 0.12 and c[1] == last and best[1] != last:
            best = c
            break
    k, sc = music.NAMES[best[1]], best[2]
    rename = {"A#": "Bb", "D#": "Eb", "G#": "Ab", "C#": "Db"} if sc == "major" else {"A#": "Bb", "D#": "Eb"}
    return rename.get(k, k), sc


# --- Nota kâğıdı -------------------------------------------------------------------------------------------------

STEP = {0: 0, 1: 0, 2: 1, 3: 1, 4: 2, 5: 3, 6: 3, 7: 4, 8: 4, 9: 5, 10: 5, 11: 6}
STEP_FLAT = {0: 0, 1: 1, 2: 1, 3: 2, 4: 2, 5: 3, 6: 4, 7: 4, 8: 5, 9: 5, 10: 6, 11: 6}


def sheet_image(notes: list[tuple[int | None, float]], title: str = "", key: str = "C", scale: str = "major", time_sig: int = 4,
                width: int = 1000):
    """Sol anahtarlı porte: nota başları (süreye göre içi dolu/boş, sap, kanca), ölçü çizgileri, altında solfej adı."""
    from PIL import Image, ImageDraw
    from . import qa
    flats = uses_flats(key, scale)
    font = qa._font()
    gap, left, right_m = 9, 62, 20
    row_h = 140

    def w(b):                                        # nota genişliği: süreyle artar ama orantılı değil (kısa notalar sıkışmaz)
        return 24 + 26 * b ** 0.5

    bars, cur, t = [], [], 0.0                       # notalar başladıkları ölçüye
    for m, b in notes:
        if cur and t >= time_sig * (len(bars) + 1) - 1e-6:
            bars.append(cur)
            cur = []
        cur.append((m, b))
        t += b
    if cur:
        bars.append(cur)
    rows, row, x = [], [], left
    for bar in bars:
        bw = sum(w(b) for _, b in bar) + 12
        if row and x + bw > width - right_m:
            rows.append(row)
            row, x = [], left
        row.append(bar)
        x += bw
    if row:
        rows.append(row)
    h = 44 + row_h * max(1, len(rows))
    img = Image.new("RGBA", (width, h), (250, 248, 242, 255))
    d = ImageDraw.Draw(img)
    ink = (30, 30, 36, 255)
    d.text((16, 12), title or "Solfej", fill=ink, font=font)
    d.text((width - 200, 12), "%s %s · %d/4" % (name(music.PC[key.upper()] + 60, flats, "none"),
                                                   "majör" if scale == "major" else "minör", time_sig), fill=(90, 90, 100, 255), font=font)
    for r, row in enumerate(rows):
        top = 60 + r * row_h
        bottom = top + 4 * gap                       # E4 çizgisi
        placed, x = [], left
        for bi, bar in enumerate(row):
            for m, b in bar:
                placed.append((m, b, x + 8))
                x += w(b)
            x += 12
            if bi < len(row) - 1:
                d.line((x - 8, top, x - 8, bottom), fill=ink, width=1)
        x_end = x - 8 if r < len(rows) - 1 else x - 8
        for i in range(5):
            d.line((16, top + i * gap, x_end, top + i * gap), fill=ink, width=1)
        _clef(d, 22, top, gap, ink)
        d.line((x_end, top, x_end, bottom), fill=ink, width=1 if r < len(rows) - 1 else 3)
        for m, b, x in placed:
            if m is None:
                _rest(d, x + 4, top, gap, b, ink)
                d.text((x - 3, bottom + 3 * gap + 6), "–", fill=(120, 120, 130, 255), font=font)
                continue
            oc = m // 12 - 1
            pc = m % 12
            st = (STEP_FLAT if flats else STEP)[pc] + 7 * oc
            pos = st - (2 + 7 * 4)                   # E4 = 0, her adım yarım aralık
            y = bottom - pos * gap / 2
            k = -2
            while pos <= k:
                yy = bottom - k * gap / 2
                d.line((x - 8, yy, x + 8, yy), fill=ink)
                k -= 2
            k = 10
            while pos >= k:
                yy = bottom - k * gap / 2
                d.line((x - 8, yy, x + 8, yy), fill=ink)
                k += 2
            acc = (FLAT if flats else SHARP)[pc]
            if acc.endswith("#"):
                d.text((x - 17, y - 8), "♯", fill=ink, font=font)
            elif acc.endswith("b"):
                d.text((x - 16, y - 9), "♭", fill=ink, font=font)
            filled = b < 2
            box = (x - 5, y - 3.6, x + 5, y + 3.6)
            if filled:
                d.ellipse(box, fill=ink)
            else:
                d.ellipse(box, outline=ink, width=2)
            if b < 4:
                up = pos < 4
                sx = x + 4.5 if up else x - 4.5
                sy = y - 28 if up else y + 28
                d.line((sx, y, sx, sy), fill=ink, width=1)
                flags = 1 if b <= 0.5 else 0
                flags += 1 if b <= 0.25 else 0
                for f in range(flags):
                    fy = sy + (f * 6 if up else -f * 6)
                    d.line((sx, fy, sx + 7, fy + (9 if up else -9)), fill=ink, width=2)
            if b in (0.375, 0.75, 1.5, 3):
                d.ellipse((x + 8, y - 1.5, x + 11, y + 1.5), fill=ink)
            lab = name(m, flats)
            d.text((x - d.textlength(lab, font=font) / 2, bottom + 3 * gap + 6), lab, fill=(160, 40, 40, 255), font=font)
    return img


def _clef(d, x, top, gap, ink):
    """Basit sol anahtarı çizimi (yazı tipine güvenmeden)."""
    cx, g = x + 8, top + 3 * gap          # G4 çizgisi
    d.arc((cx - 7, g - 7, cx + 7, g + 7), 0, 360, fill=ink, width=2)
    d.line((cx + 3, top - 10, cx + 3, top + 4 * gap + 12), fill=ink, width=2)
    d.arc((cx - 4, top - 14, cx + 10, top + 2 * gap), 180, 330, fill=ink, width=2)
    d.ellipse((cx - 2, top + 4 * gap + 9, cx + 4, top + 4 * gap + 15), fill=ink)


def _rest(d, x, top, gap, b, ink):
    mid = top + 2 * gap
    if b >= 4:
        d.rectangle((x - 6, top + gap, x + 6, top + gap + 4), fill=ink)
    elif b >= 2:
        d.rectangle((x - 6, mid - 4, x + 6, mid), fill=ink)
    elif b >= 1:
        d.line([(x - 2, mid - 12), (x + 3, mid - 5), (x - 2, mid + 1), (x + 3, mid + 8), (x - 2, mid + 10)], fill=ink, width=2)
    else:
        d.line((x + 3, mid - 6, x - 2, mid + 8), fill=ink, width=2)
        d.ellipse((x - 3, mid - 8, x + 1, mid - 4), fill=ink)
