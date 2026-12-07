"""Ses kalite kontrolü: Claude sesi duyamaz, bu yüzden ölçer (süre, tepe, ses yüksekliği, atak, perde yönü, parlaklık,
döngü dikişi) ve dalga + spektrogram görüntüsü çizer. Rapor HATA / UYARI / NOT satırlarıdır (görsel kontrolle aynı dil)."""
from __future__ import annotations

import math

from PIL import Image, ImageDraw

from . import dsp
from .synth import SR

ERROR, WARN, NOTE = "HATA", "UYARI", "NOT"

# kategori -> (min sn, max sn, perde yönü, en uzun atak ms, en yüksek parlaklık Hz)
EXPECT = {
    "shoot": (0.06, 0.6, "down", 15, None), "laser": (0.1, 0.9, "down", 20, None), "explosion": (0.35, 2.5, None, 120, 2600),
    "hit": (0.03, 0.4, None, 15, None), "hurt": (0.08, 0.6, "down", 20, None), "pickup": (0.08, 0.6, "up", 20, None),
    "coin": (0.1, 0.7, "up", 15, None), "powerup": (0.3, 1.6, "up", 60, None), "jump": (0.08, 0.5, "up", 20, None),
    "ui_click": (0.01, 0.15, None, 8, None), "ui_confirm": (0.05, 0.45, "up", 15, None), "ui_back": (0.05, 0.45, "down", 15, None),
    "magic": (0.3, 2.5, None, 250, None), "heal": (0.3, 2.0, "up", 250, None), "footstep": (0.03, 0.25, None, 15, 3000),
    "death": (0.3, 2.2, "down", 200, None), "whoosh": (0.1, 0.7, None, 200, None), "blip": (0.02, 0.12, None, 8, None),
}


def mono(x):
    return dsp.mono(x)


def db(v: float) -> float:
    return 20 * math.log10(max(v, 1e-9))


def _dominant(seg, sr: int) -> float | None:
    """Bölümün temel frekansı (harmonik değil): genliği tepenin yarısını geçen en alçak yerel tepe."""
    seg = seg[:16384]
    if len(seg) < 256 or dsp.peak(seg) < 1e-4:
        return None
    n = dsp.next_pow2(max(4096, len(seg)))
    sp = dsp.rfft_mag(dsp.windowed(seg, 0, len(seg)), n)
    k0, k1 = int(40 * n / sr) + 1, min(len(sp) - 1, int(8000 * n / sr))
    if k1 <= k0:
        return None
    top = max(sp[k0:k1 + 1])

    def exact(k):   # tepenin iki komşusuyla parabol: kutu aralığından çok daha hassas frekans
        if 0 < k < len(sp) - 1:
            a, b, c = sp[k - 1], sp[k], sp[k + 1]
            den = a - 2 * b + c
            if den < 0:
                return (k + 0.5 * (a - c) / den) * sr / n
        return k * sr / n
    for k in range(k0, k1 + 1):
        v = sp[k]
        if v > 0.5 * top and v >= sp[k - 1] and v >= sp[k + 1 if k + 1 < len(sp) else k]:
            return exact(k)
    return exact(max(range(k0, k1 + 1), key=sp.__getitem__))


def _centroid(m, sr: int) -> float:
    """Spektral ağırlık merkezi (parlaklık). Kısa seste tek FFT, uzunda 32 çerçevenin ortalaması."""
    n = len(m)
    if n <= 16:
        return 0.0
    if n <= 32768:
        N = dsp.next_pow2(n)
        sp = dsp.rfft_mag(dsp.windowed(m, 0, n), N)
    else:
        N = 4096
        sp = [0.0] * (N // 2 + 1)
        for j in range(16):
            s0 = (n - N) * (2 * j) // 31
            s1 = (n - N) * (2 * j + 1) // 31
            A, B = dsp.rfft_mag_pair(dsp.windowed(m, s0, N), dsp.windowed(m, s1, N), N)
            sp = [p + q + r for p, q, r in zip(sp, A, B)]
    tot = sum(sp)
    return sum(v * k for k, v in enumerate(sp)) * sr / N / tot if tot > 0 else 0.0


def analyze(x, sr: int = SR) -> dict:
    m = mono(x)
    n = len(m)
    peak = dsp.peak(m)
    rms = dsp.rms(m)
    thr = max(peak * 0.02, 1e-4)
    first = next((i for i, v in enumerate(m) if v > thr or v < -thr), None)
    last = next((i for i in range(n - 1, -1, -1) if m[i] > thr or m[i] < -thr), None) if first is not None else None
    lead = (first / sr) if first is not None else n / sr
    attack_ms = 0.0
    if n and first is not None:
        win = max(1, int(0.005 * sr))
        if n <= 5 * sr:                      # efekt: tüm sinyalin 5 ms'lik güç zarfı
            env = dsp.box_smooth([v * v for v in m], win)
            epk = max(env)
        else:                                # uzun müzik: atak ilk 0.6 sn'de aranır, tepe blok gücünden
            env = dsp.box_smooth([v * v for v in m[:first + int(0.6 * sr)]], win)
            epk = max(max(env), _block_peak_power(m, win))
        reach = next((i for i, v in enumerate(env) if v >= 0.81 * epk), None)   # güç: 0.9² genlik
        if reach is not None:
            attack_ms = max(0.0, (reach / sr - lead) * 1000)
    active = m[first:last + 1] if first is not None else m
    k = max(256, len(active) // 4)
    f_start = _dominant(active[:k], sr)
    f_end = _dominant(active[-k:], sr) if len(active) > k else None
    e = int(0.003 * sr)
    end_level = sum(map(abs, m[-e:])) / e if n > e else 0.0
    return {"duration": n / sr, "peak_db": db(peak), "rms_db": db(rms), "lead_ms": lead * 1000, "attack_ms": attack_ms,
            "centroid": _centroid(m, sr), "f_start": f_start, "f_end": f_end,
            "clipped": sum(1 for v in m if v >= 0.999 or v <= -0.999), "dc": sum(m) / n if n else 0.0,
            "end_level": end_level, "silent": peak < 1e-3}


def _block_peak_power(m, win: int) -> float:
    """Uzun seste en güçlü 5 ms'lik bölümün ortalama gücü (tüm sinyali kaydırmadan)."""
    best = 0.0
    for s in range(0, len(m), win):
        b = m[s:s + win]
        p = sum(v * v for v in b) / len(b)
        if p > best:
            best = p
    return best


def pitch_dir(a: dict) -> str | None:
    if not a["f_start"] or not a["f_end"]:
        return None
    r = a["f_end"] / a["f_start"]
    return "up" if r > 1.12 else "down" if r < 0.89 else "flat"


def check_sfx(x, category: str, sr: int = SR) -> tuple[list[tuple[str, str, str]], dict]:
    a = analyze(x, sr)
    issues: list[tuple[str, str, str]] = []
    if a["silent"]:
        return [(ERROR, "sessiz", "ses neredeyse sessiz: katman seviyelerini ve zarfları kontrol et")], a
    if a["clipped"]:
        issues.append((ERROR, "kırpılma", "%d örnek tam ölçekte (bozulma); drive ya da seviyeyi düşür" % a["clipped"]))
    if abs(a["dc"]) > 0.02:
        issues.append((WARN, "dc", "DC kayması %.3f: dalga bir yana yaslanmış" % a["dc"]))
    if a["lead_ms"] > 20:
        issues.append((WARN, "gecikme", "ses %.0f ms sonra başlıyor: oyunda gecikmeli hissettirir (katman start / attack)" % a["lead_ms"]))
    if a["end_level"] > 0.03:
        issues.append((WARN, "tık", "ses sonunda aniden kesiliyor (tık sesi): release'i uzat"))
    exp = EXPECT.get(category)
    if exp:
        lo, hi, pdir, att, bright = exp
        if a["duration"] < lo:
            issues.append((WARN, "süre", "%.2f sn çok kısa; %s için %.2f-%.2f sn" % (a["duration"], category, lo, hi)))
        elif a["duration"] > hi:
            issues.append((WARN, "süre", "%.2f sn çok uzun; %s için %.2f-%.2f sn (tekrar tekrar çalınınca yorar)" % (a["duration"], category, lo, hi)))
        if a["attack_ms"] > att:
            issues.append((WARN, "atak", "tepeye %.0f ms'de ulaşıyor; %s için en fazla %d ms (vuruş hissi zayıf)" % (a["attack_ms"], category, att)))
        got = pitch_dir(a)
        if pdir and got and got != pdir:
            issues.append((WARN, "perde", "perde %s gidiyor; %s sesinde %s gitmeli" % ({"up": "yukarı", "down": "aşağı", "flat": "düz"}[got],
                                                                                         category, {"up": "yukarı", "down": "aşağı"}[pdir])))
        if bright and a["centroid"] > bright:
            issues.append((WARN, "parlaklık", "çok tiz/cızırtılı (parlaklık %.0f Hz > %d): lowpass ekle ya da düşür" % (a["centroid"], bright)))
    if a["rms_db"] < -30:
        issues.append((WARN, "kısık", "ortalama seviye %.1f dBFS: diğer seslerin yanında duyulmaz" % a["rms_db"]))
    if a["centroid"] > 6000:
        issues.append((NOTE, "tiz", "parlaklık %.0f Hz: kulak yorabilir" % a["centroid"]))
    return issues, a


def check_music(x, info: dict, sr: int = SR) -> tuple[list[tuple[str, str, str]], dict]:
    a = analyze(x, sr)
    issues: list[tuple[str, str, str]] = []
    for w in info.get("warnings", []):
        issues.append((WARN, "tarif", w))
    if a["silent"]:
        return [(ERROR, "sessiz", "şarkı sessiz")] + issues, a
    if a["clipped"]:
        issues.append((ERROR, "kırpılma", "%d örnek tam ölçekte" % a["clipped"]))
    if a["rms_db"] < -24:
        issues.append((WARN, "kısık", "ortalama seviye %.1f dBFS: oyunda çok kısık kalır" % a["rms_db"]))
    elif a["rms_db"] > -8:
        issues.append((WARN, "yüksek", "ortalama seviye %.1f dBFS: efektleri bastırır" % a["rms_db"]))
    if info.get("loop"):
        m = mono(x)
        k = int(0.004 * sr)
        jump = abs(m[-1] - m[0])
        e0 = dsp.rms(m[:k * 10])
        e1 = dsp.rms(m[-k * 10:])
        a["loop_jump"] = jump
        if jump > 0.25:
            issues.append((WARN, "döngü", "döngü noktasında %.2f sıçrama: başa dönerken tık duyulabilir" % jump))
        if e0 > 1e-4 and e1 > 1e-4 and abs(db(e0) - db(e1)) > 12:
            issues.append((NOTE, "döngü", "son ve baş arasında %.0f dB fark: döngü belli olur" % abs(db(e0) - db(e1))))
    song = info.get("song") or {}
    lead = next((t for t in song.get("tracks", []) if "notes" in t), None)
    if lead:
        from .music import SCALES, PC, parse_notes
        pcs = {(PC[song["key"].upper()] + s) % 12 for s in SCALES[song["scale"]]}
        ms = [m for txt in lead["notes"].values() for m, _b in parse_notes(txt)[0] if m is not None]
        if ms:
            out = sum(1 for m in ms if m % 12 not in pcs)
            if out > len(ms) * 0.2:
                issues.append((NOTE, "dizi dışı", "%d/%d melodi notası %s %s dizisinin dışında" % (out, len(ms), song["key"], song["scale"])))
            if max(ms) - min(ms) > 24:
                issues.append((NOTE, "aralık", "melodi %d yarım ton açılıyor: söylenebilir bir melodi için 2 oktavı aşmasın" % (max(ms) - min(ms))))
            if max(ms) > 96:
                issues.append((WARN, "tiz", "melodide çok tiz notalar var (%s üstü)" % "C7"))
    if a["duration"] < 4 and info.get("loop"):
        issues.append((WARN, "süre", "döngü %.1f sn: çok çabuk tekrar eder" % a["duration"]))
    return issues, a


def metrics_text(a: dict) -> str:
    parts = ["süre %.2f sn" % a["duration"], "tepe %.1f dBFS" % a["peak_db"], "ortalama %.1f dBFS" % a["rms_db"],
             "atak %.0f ms" % a["attack_ms"], "parlaklık %.0f Hz" % a["centroid"]]
    if a.get("f_start") and a.get("f_end"):
        parts.append("perde %.0f -> %.0f Hz (%s)" % (a["f_start"], a["f_end"], pitch_dir(a)))
    return ", ".join(parts)


def report_text(issues: list[tuple[str, str, str]], a: dict, name: str, music: bool = False) -> str:
    head = "SES KALİTE KONTROLÜ: %s" % name if not music else "MÜZİK KALİTE KONTROLÜ: %s" % name
    lines = [head, "Ölçüm: " + metrics_text(a)]
    if not issues:
        lines.append("Sorun yok.")
    for lvl, code, msg in issues:
        lines.append("%s [%s] %s" % (lvl, code, msg))
    lines.append("GÖZ KONTROLÜ (görüntüye bak): dalga başta hemen yükseliyor mu? spektrogramdaki perde çizgisi istenen yöne gidiyor mu? "
                 "sonda sessizce sönüyor mu?" if not music else
                 "GÖZ KONTROLÜ (görüntüye bak): bölümler arasında ses seviyesi dengeli mi? davul vuruşları düzenli dikey çizgiler mi? "
                 "melodi bandı bas bandından ayrı mı?")
    return "\n".join(lines)


# --- Görüntü -------------------------------------------------------------------------------------------------------

BG = (20, 24, 35)
GRID = (38, 45, 62)
WAVE = (124, 156, 255)
TEXT = (200, 206, 220)


def _lut() -> list[tuple[int, int, int]]:
    """0..255 -> koyu mavi, mor, turuncu, açık sarı."""
    stops = [(20, 24, 35), (48, 52, 109), (133, 76, 140), (208, 70, 72), (210, 125, 44), (218, 212, 94), (240, 240, 220)]
    out = []
    for i in range(256):
        pos = i / 255 * (len(stops) - 1)
        j = min(int(pos), len(stops) - 2)
        f = pos - j
        out.append(tuple(int(stops[j][c] * (1 - f) + stops[j + 1][c] * f) for c in range(3)))
    return out


_LUT = _lut()


def waveform(x, w: int = 600, h: int = 120, color=WAVE, bg=BG) -> Image.Image:
    m = mono(x)
    img = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(img)
    d.line([(0, h // 2), (w, h // 2)], fill=GRID)
    n = len(m)
    if not n:
        return img
    for i in range(w):
        c = m[i * n // w:max((i + 1) * n // w, i * n // w + 1)]
        if len(c):
            lo, hi = min(c), max(c)
            d.line([(i, h / 2 - hi * h * 0.46), (i, h / 2 - lo * h * 0.46)], fill=color)
    return img


def spectrogram(x, sr: int = SR, w: int = 600, h: int = 160) -> Image.Image:
    """Log-frekans spektrogram (kendi FFT'miz; en fazla 256 sütun hesaplanır, sonra genişliğe ölçeklenir)."""
    m = mono(x)
    nfft = 1024
    n = len(m)
    cols = max(1, min(w, 256, (n - nfft) // 64 + 1 if n > nfft else 1))
    starts = [((n - nfft) * c // max(1, cols - 1)) if n > nfft and cols > 1 else 0 for c in range(cols)]
    frames = []
    for i in range(0, cols, 2):
        a = dsp.windowed(m, starts[i], nfft)
        b = dsp.windowed(m, starts[i + 1], nfft) if i + 1 < cols else [0.0] * nfft
        A, B = dsp.rfft_mag_pair(a, b, nfft)
        frames.append(A)
        if i + 1 < cols:
            frames.append(B)
    ys = [50 * (12000 / 50) ** (1 - r / (h - 1)) for r in range(h)]          # log frekans ekseni (üst = tiz)
    bins = [min(nfft // 2, int(math.ceil(f * nfft / sr))) for f in ys]
    S = [[20 * math.log10(fr[k] + 1e-6) for fr in frames] for k in bins]       # satır = frekans, sütun = zaman
    top = max(max(row) for row in S)
    floor = max(top, -40) - 70                                                 # sessizlik karanlık kalsın
    img = Image.new("RGB", (len(frames), h))
    img.putdata([_LUT[min(255, max(0, int((v - floor) / 70 * 255)))] for row in S for v in row])
    return img.resize((w, h), Image.BILINEAR)


_FONT = None


def _font():
    """Türkçe harfleri (ı, ş, ğ, ü) çizebilen yazı tipi; bulunamazsa Pillow'un kendi yazı tipi."""
    global _FONT
    if _FONT is None:
        from PIL import ImageFont
        for name in ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"):
            try:
                _FONT = ImageFont.truetype(name, 12)
                break
            except OSError:
                continue
        else:
            try:
                _FONT = ImageFont.load_default(size=12)
            except TypeError:
                _FONT = ImageFont.load_default()
    return _FONT


def review_image(x, sr: int = SR, title: str = "", sections: list | None = None) -> Image.Image:
    """Claude'un 'görerek' kontrol ettiği görüntü: üstte dalga, altta log-frekans spektrogram, süre işaretleri."""
    W, wh, sh, pad = 720, 130, 200, 26
    img = Image.new("RGB", (W, pad + wh + 6 + sh + 22), BG)
    d = ImageDraw.Draw(img)
    d.text((8, 7), title, fill=TEXT, font=_font())
    img.paste(waveform(x, W, wh), (0, pad))
    img.paste(spectrogram(x, sr, W, sh), (0, pad + wh + 6))
    dur = dsp.frames(x) / sr
    step = next(s for s in (0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60) if dur / s <= 12)
    ybase = pad + wh + 6 + sh
    t = 0.0
    while t <= dur + 1e-9:
        xx = int(t / dur * (W - 1)) if dur else 0
        d.line([(xx, ybase), (xx, ybase + 4)], fill=TEXT)
        d.text((xx + 2, ybase + 5), ("%.2fs" % t) if step < 1 else ("%ds" % t), fill=TEXT, font=_font())
        t += step
    for label, hz in (("100Hz", 100), ("1k", 1000), ("5k", 5000)):
        y = pad + wh + 6 + int((1 - math.log(hz / 50) / math.log(12000 / 50)) * (sh - 1))
        d.text((W - 40, y - 6), label, fill=TEXT, font=_font())
    for name, at in sections or []:
        xx = int(at / dur * (W - 1)) if dur else 0
        d.line([(xx, pad), (xx, ybase)], fill=(232, 182, 76))
        d.text((xx + 3, pad + 2), name, fill=(232, 182, 76), font=_font())
    return img.convert("RGBA")
