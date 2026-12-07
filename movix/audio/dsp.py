"""Saf Python ses işleme yardımcıları: harici kütüphane yok (numpy/scipy kullanılmaz).

Sinyal biçimi: mono = float listesi (ya da array('d')), stereo = (sol, sağ) demeti. Ağır döngüler Python'un kendi
C hızındaki araçlarıyla (map, itertools.accumulate, liste üreteçleri, array) yapılır; FFT burada yazılmıştır.
"""
from __future__ import annotations

import cmath
import math
import operator
from array import array
from itertools import accumulate

TAU = 2 * math.pi


# --- Temel -----------------------------------------------------------------------------------------------------------

def is_stereo(x) -> bool:
    return isinstance(x, tuple)


def frames(x) -> int:
    """Örnek (kare) sayısı; stereo için kanal başına."""
    return len(x[0]) if is_stereo(x) else len(x)


def mono(x):
    if is_stereo(x):
        L, R = x
        return [(a + b) * 0.5 for a, b in zip(L, R)]
    return x


def zeros(n: int) -> array:
    return array("d", bytes(8 * max(0, n)))


def peak(x) -> float:
    if is_stereo(x):
        return max(peak(x[0]), peak(x[1]))
    return max(max(x), -min(x)) if len(x) else 0.0


def rms(x) -> float:
    if is_stereo(x):
        n = len(x[0]) * 2
        return math.sqrt((sum(map(operator.mul, x[0], x[0])) + sum(map(operator.mul, x[1], x[1]))) / n) if n else 0.0
    return math.sqrt(sum(map(operator.mul, x, x)) / len(x)) if len(x) else 0.0


def scale(x, g: float):
    if is_stereo(x):
        return scale(x[0], g), scale(x[1], g)
    return [v * g for v in x]


def add_into(buf, x, at: int, gain: float = 1.0) -> None:
    """buf[at:] += x * gain (buf'un sonunu aşan kısım atılır). buf liste ya da array('d')."""
    n = len(buf)
    if at >= n or not len(x):
        return
    if at < 0:
        x, at = x[-at:], 0
    j = min(n, at + len(x))
    seg = x[:j - at]
    if gain != 1.0:
        seg = map(float(gain).__mul__, seg)
    mixed = map(operator.add, buf[at:j], seg)
    buf[at:j] = array("d", mixed) if isinstance(buf, array) else list(mixed)


def weighted_sum(bufs: list, gains: list[float]) -> array:
    """Σ gains[k]·bufs[k] tek geçişte. Toplama işlevi bu kazançlar için kurulur (bir örnek başına tek çağrı):
    kaynak yalnızca float sayılardan oluşur, dışarıdan metin girmez."""
    if not bufs:
        return array("d")
    names = ["b%d" % i for i in range(len(bufs))]
    body = " + ".join("%r * %s" % (float(g), nm) for g, nm in zip(gains, names))
    fn = eval("lambda %s: %s" % (", ".join(names), body), {"__builtins__": {}})   # noqa: S307 (yalnız sayılar)
    return array("d", map(fn, *bufs))


def normalize(x, target: float = 0.89):
    m = peak(x)
    return scale(x, target / m) if m > 1e-9 else x


def fade(x, sr: int, fin: float = 0.002, fout: float = 0.006):
    """Baş/son kısa yumuşatma (tık olmasın)."""
    x = list(x)
    n = len(x)
    a, b = min(n, int(fin * sr)), min(n, int(fout * sr))
    if a > 1:
        for i in range(a):
            x[i] *= i / (a - 1)
    if b > 1:
        for k in range(b):
            x[n - b + k] *= 1 - k / (b - 1)
    return x


# --- Eğriler ve filtreler ------------------------------------------------------------------------------------------

def curve(points: list[tuple[float, float]], n: int, sr: int) -> list[float]:
    """Noktalar arası doğrusal eğri (zaman sn, değer); son noktadan sonra son değer kalır."""
    out: list[float] = []
    for (t0, v0), (t1, v1) in zip(points, points[1:]):
        i0, i1 = len(out), min(n, int(math.ceil(t1 * sr - 1e-9)))
        if i1 <= i0:
            continue
        if t1 - t0 <= 1e-12:
            out.extend([v1] * (i1 - i0))
            continue
        k = (v1 - v0) / ((t1 - t0) * sr)
        base = v0 - k * t0 * sr
        out.extend([base + k * i for i in range(i0, i1)])
    if len(out) < n:
        out.extend([points[-1][1]] * (n - len(out)))
    return out[:n]


def linspace(a: float, b: float, n: int) -> list[float]:
    if n <= 1:
        return [a] * n
    k = (b - a) / (n - 1)
    return [a + k * i for i in range(n)]


def lowpass(x, sr: int, cut0: float, cut1: float | None = None) -> list[float]:
    """Tek kutuplu alçak geçiren; cut1 verilirse kesim frekansı baştan sona kayar."""
    n = len(x)
    out = [0.0] * n
    acc = 0.0
    nyq = sr / 2

    def coef(c):
        return 1 - math.exp(-TAU * min(max(c, 20.0), nyq) / sr)
    if cut1 is None or cut1 == cut0:
        a = coef(cut0)
        for i, v in enumerate(x):
            acc += a * (v - acc)
            out[i] = acc
        return out
    block = 32                       # katsayı 32 örnekte bir güncellenir (duyulmaz, çok daha hızlı)
    for s in range(0, n, block):
        a = coef(cut0 + (cut1 - cut0) * (s / max(1, n - 1)))
        for i in range(s, min(n, s + block)):
            acc += a * (x[i] - acc)
            out[i] = acc
    return out


def highpass(x, sr: int, cut: float) -> list[float]:
    return list(map(operator.sub, x, lowpass(x, sr, cut)))


def box_smooth(x, k: int) -> list[float]:
    """Kayan ortalama (merkezli, uzunluk korunur)."""
    n = len(x)
    if k <= 1 or n == 0:
        return list(x)
    P = [0.0]
    P.extend(accumulate(x))
    lo, hi = k // 2, (k - 1) // 2 + 1
    inv = 1.0 / k
    if n < lo + hi:
        return [(P[min(n, i + hi)] - P[max(0, i - lo)]) * inv for i in range(n)]
    head = [(P[i + hi] - P[0]) * inv for i in range(lo)]
    mid = [d * inv for d in map(operator.sub, P[lo + hi:n + 1], P[0:n + 1 - hi - lo])]
    tail = [(P[n] - P[i - lo]) * inv for i in range(n - hi + 1, n)]
    return head + mid + tail


def phases(incs) -> list[float]:
    """Frekans/sr adımlarından 0..1 faz (birikimli)."""
    return [p % 1.0 for p in accumulate(incs)]


# --- FFT -------------------------------------------------------------------------------------------------------------

_TW: dict[int, list[complex]] = {}
_HANN: dict[int, list[float]] = {}


def _tw(n: int) -> list[complex]:
    t = _TW.get(n)
    if t is None:
        t = _TW[n] = [cmath.exp(-2j * math.pi * k / n) for k in range(n // 2)]
    return t


def fft(x: list[complex]) -> list[complex]:
    """Radix-2 hızlı Fourier dönüşümü (uzunluk 2'nin kuvveti)."""
    n = len(x)
    if n == 1:
        return list(x)
    if n == 2:
        a, b = x
        return [a + b, a - b]
    even, odd = fft(x[0::2]), fft(x[1::2])
    t = list(map(operator.mul, _tw(n), odd))
    return list(map(operator.add, even, t)) + list(map(operator.sub, even, t))


def next_pow2(n: int) -> int:
    p = 1
    while p < n:
        p *= 2
    return p


def hann(n: int) -> list[float]:
    w = _HANN.get(n)
    if w is None:
        w = _HANN[n] = [0.5 - 0.5 * math.cos(TAU * i / (n - 1)) for i in range(n)] if n > 1 else [1.0]
    return w


def rfft_mag(x, n: int | None = None) -> list[float]:
    """Gerçel sinyalin genlik spektrumu (0..n/2). x n'e sıfırla tamamlanır ya da kesilir."""
    n = n or next_pow2(len(x))
    z = [complex(v) for v in x[:n]]
    z.extend([0j] * (n - len(z)))
    return [abs(c) for c in fft(z)[:n // 2 + 1]]


def rfft_mag_pair(a, b, n: int) -> tuple[list[float], list[float]]:
    """İki gerçel çerçeveyi tek karmaşık FFT ile birlikte dönüştürür (iki kat hızlı)."""
    z = list(map(complex, a[:n], b[:n]))
    z.extend([0j] * (n - len(z)))
    Z = fft(z)
    A, B = [], []
    for k in range(n // 2 + 1):
        zk, zc = Z[k], Z[-k % n].conjugate()
        A.append(abs(zk + zc) * 0.5)
        B.append(abs(zk - zc) * 0.5)
    return A, B


def windowed(x, start: int, n: int) -> list[float]:
    """x[start:start+n] * Hann (eksik kısım sıfır)."""
    seg = x[start:start + n]
    w = hann(n)
    out = list(map(operator.mul, seg, w))
    out.extend([0.0] * (n - len(out)))
    return out


# --- Reverb (yankı odası) ----------------------------------------------------------------------------------------------
# Schroeder tipi: 4 paralel tarak (comb) + 2 seri tümgeçiren (allpass). Geri besleme gecikmesi D örnekse, D'lik bloklar
# birbirinden bağımsız hesaplanır: her blok tek bir map/üreteç geçişi (örnek örnek Python döngüsü yok).

def _comb(x, D: int, g: float) -> list[float]:
    """y[n] = x[n] + g·y[n-D]"""
    n = len(x)
    y = list(x[:D])
    for s in range(D, n, D):
        seg = x[s:s + D]
        y.extend(map(operator.add, seg, map(g.__mul__, y[s - D:s - D + len(seg)])))
    return y


def _allpass(x, D: int, g: float) -> list[float]:
    """y[n] = -g·x[n] + x[n-D] + g·y[n-D]"""
    n = len(x)
    y = [-g * v for v in x[:D]]
    for s in range(D, n, D):
        e = min(n, s + D)
        y.extend([-g * a + b + g * c for a, b, c in zip(x[s:e], x[s - D:e - D], y[s - D:e - D])])
    return y


def reverb(x, sr: int, time: float = 1.6, damp: float = 5000.0, width: float = 1.0, predelay: float = 0.012):
    """Mono giriş -> (sol, sağ) yalnız yankı (ıslak) sinyali, giriş uzunluğunda. time: sönme süresi (RT60, sn).
    Hız için yarım örnek hızında hesaplanır (yankı kuyruğu zaten koyu), sonra geri yükseltilir."""
    n = len(x)
    if n < 4:
        return [0.0] * n, [0.0] * n
    h = sr // 2
    half = list(map(operator.add, x[0:n - 1:2], x[1:n:2]))
    half = [v * 0.5 for v in half]
    half = [0.0] * int(predelay * h) + highpass(lowpass(half, h, damp), h, 160)   # bas yankıya girmez (çamur olmasın)
    acc = [0.0] * len(half)
    for d44 in (1116, 1277, 1422, 1617):          # Freeverb tarak gecikmeleri (44.1 kHz'e göre)
        D = max(8, int(d44 * h / 44100 * 1.6))
        g = 10 ** (-3 * D / (time * h))
        acc = list(map(operator.add, acc, _comb(half, D, g)))
    acc = [v * 0.25 for v in acc]
    outs = []
    for side, (a1, a2) in enumerate(((556, 441), (579, 464))):
        D1, D2 = (max(4, int(d * h / 44100 * (1 + 0.04 * side * width))) for d in (a1, a2))
        outs.append(_allpass(_allpass(acc, D1, 0.5), D2, 0.5))
    if width < 1:
        mid = [(a + b) * 0.5 for a, b in zip(*outs)]
        outs = [[m + (v - m) * width for m, v in zip(mid, o)] for o in outs]
    res = []
    for y in outs:                                  # doğrusal ara değerle tam hıza dön
        up = [0.0] * n
        m = min(len(y), (n + 1) // 2)
        up[0:2 * m:2] = y[:m]
        nxt = y[1:m] + [y[m - 1] if m else 0.0]
        up[1:2 * m:2] = [(a + b) * 0.5 for a, b in zip(y[:m], nxt)][:len(up[1:2 * m:2])]
        res.append(up)
    return res[0], res[1]
