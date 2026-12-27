"""Alle geluiden van de film, uit formules opgebouwd: wind, sneeuwstappen, piepjes, stemmetjes, inslag, vonken.
   Niets is gedownload of gesampled. Muziek staat in muziek.py, de eindmix in mix.py."""
import math

import numpy as np
from scipy import signal

SR = 48000
rg = np.random.default_rng(2024)


# ------------------------------------------------------------------ basis
def n_(d): return max(1, int(round(d * SR)))
def tt(d): return np.arange(n_(d)) / SR
def ruis(d, seed=None): return (np.random.default_rng(seed) if seed is not None else rg).normal(0, 1, n_(d))


def filt(x, lo=None, hi=None, orde=2):
    ny = SR / 2
    if lo and hi:
        s = signal.butter(orde, [lo / ny, min(0.99, hi / ny)], 'band', output='sos')
    elif lo:
        s = signal.butter(orde, lo / ny, 'high', output='sos')
    else:
        s = signal.butter(orde, min(0.99, hi / ny), 'low', output='sos')
    return signal.sosfilt(s, x, axis=0)


def lijn(d, *pts):
    """omhullende door punten (tijd, waarde)"""
    a = np.array(pts, float)
    return np.interp(tt(d), a[:, 0], a[:, 1])


def rand(x, a=0.004, r=0.02):
    """zachte begin- en eindrand (geen klikjes)"""
    n = len(x)
    x = x.copy()
    na, nr = min(n // 2, n_(a)), min(n // 2, n_(r))
    if na:
        x[:na] *= np.linspace(0, 1, na) ** 1.0
    if nr:
        x[-nr:] *= np.linspace(1, 0, nr) ** 1.5
    return x


def norm(x, p=1.0): return x * (p / (np.abs(x).max() + 1e-9))
def db(v): return 10 ** (v / 20)
def fase(f): return 2 * np.pi * np.cumsum(f) / SR


def kleurruis(d, fc, bw, amp, seed=1, win=1024):
    """ruis met een bewegende band: fc(t) in Hz, bw(t) in octaven, amp(t)"""
    hop = win // 4
    N = n_(d) + win * 2
    r = np.random.default_rng(seed)
    w = np.hanning(win + 1)[:-1]
    fr = np.fft.rfftfreq(win, 1 / SR)
    lf = np.log2(np.maximum(fr, 20))
    M = N // hop
    t = np.arange(M) * hop / SR - win / SR
    out = np.zeros(N + win)
    R = r.normal(size=(M, win)) * w
    F = np.fft.rfft(R, axis=1)
    FC, BW, A = (np.broadcast_to(np.vectorize(g)(np.clip(t, 0, d)) if callable(g) else g, t.shape) for g in (fc, bw, amp))
    G = np.exp(-0.5 * ((lf[None] - np.log2(FC)[:, None]) / BW[:, None]) ** 2) * A[:, None]
    Y = np.fft.irfft(F * G, win, axis=1) * w
    for i in range(M):
        out[i * hop:i * hop + win] += Y[i]
    return out[win:win + n_(d)] / 1.5


# ------------------------------------------------------------------ stemmetjes
KLINKER = {'oe': (330, 760), 'o': (480, 880), 'a': (820, 1350), 'e': (480, 1900), 'ie': (310, 2500), 'm': (260, 620), 'u': (380, 1650)}


def stem(pts, d, klank='o', klank2=None, vib=0.012, ruw=0.05, hoog=1.0, robot=1.0, adem=0.02, vorm=None):
    """Sprekend robotje: toonhoogte volgt pts [(tijd, Hz)...], klinker schuift van klank naar klank2."""
    t = tt(d)
    p = np.array(pts, float)
    f = np.exp(np.interp(t, p[:, 0], np.log(p[:, 1])))
    f = f * (1 + vib * np.sin(2 * np.pi * 7.3 * t) * np.clip(t / 0.15, 0, 1))
    if robot:
        f = f * 2 ** (np.round(np.log2(f / 440) * 24) / 24 * 0.6 + np.log2(f / 440) * 0.4) / (f / 440) * 1.0 / 1.0 if False else f
    ph = fase(f)
    a, b = KLINKER[klank], KLINKER[klank2 or klank]
    m = np.clip(t / d, 0, 1)
    m = m * m * (3 - 2 * m)
    F1, F2 = (a[0] + (b[0] - a[0]) * m) * hoog, (a[1] + (b[1] - a[1]) * m) * hoog
    x = np.zeros_like(t)
    for k in range(1, 15):
        fk = f * k
        g = (np.exp(-0.5 * (np.log2(fk / F1) / 0.42) ** 2) + 0.62 * np.exp(-0.5 * (np.log2(fk / F2) / 0.30) ** 2) + 0.05) / k ** 0.35
        x += np.where(fk < 11000, g, 0) * np.sin(k * ph)
    x = x * (1 + ruw * np.sign(np.sin(2 * np.pi * 47 * t)))          # digitaal randje
    x = x + adem * filt(ruis(d, 5), 1500, 6000) * np.abs(x).mean() * 3
    e = np.interp(t, *zip(*(vorm or [(0, 0), (0.018, 1), (d * 0.6, 0.85), (d, 0)])))
    return norm(rand(np.tanh(1.5 * norm(x)) * e, 0.004, 0.03))


def ster_stem(pts, d, vib=0.03, tril=11.0, vorm=None, bel=0.35):
    """Babysterretje: klokhelder piepstemmetje."""
    t = tt(d)
    p = np.array(pts, float)
    f = np.exp(np.interp(t, p[:, 0], np.log(p[:, 1]))) * (1 + vib * np.sin(2 * np.pi * tril * t) * np.clip(t / 0.08, 0, 1))
    ph = fase(f)
    x = np.sin(ph) + 0.30 * np.sin(2 * ph + 0.6) + 0.12 * np.sin(3 * ph) + bel * np.sin(2.76 * ph) * np.exp(-t / 0.09) + 0.05 * filt(ruis(d, 3), 3000, 9000)
    e = np.interp(t, *zip(*(vorm or [(0, 0), (0.010, 1), (d * 0.55, 0.75), (d, 0)])))
    return norm(rand(x * e, 0.003, 0.03))


def giechel(f=1900, n=4, seed=1):
    r = np.random.default_rng(seed)
    x = np.zeros(n_(0.11 * n + 0.15))
    for i in range(n):
        ff = f * 2 ** ((r.integers(0, 3) * 2 + (i % 2) * 2) / 12)
        y = ster_stem([(0, ff), (0.03, ff * 1.18), (0.085, ff * 0.95)], 0.085, vib=0)
        a = n_(0.105 * i)
        x[a:a + len(y)] += y * (1 - 0.12 * i)
    return norm(x)


# ------------------------------------------------------------------ dingen
def piep(f=1568.0, d=0.10, vol=1.0):
    t = tt(d)
    x = np.sin(2 * np.pi * f * t) + 0.33 * np.sin(4 * np.pi * f * t) + 0.18 * np.sin(6 * np.pi * f * t)
    return rand(np.tanh(1.6 * x) * vol * np.interp(t, [0, 0.003, d * 0.7, d], [0, 1, 0.85, 0]), 0.002, 0.012)


def hart(f0=78, f1=42, d=0.34):
    t = tt(d)
    f = f1 + (f0 - f1) * np.exp(-t / 0.035)
    return norm(rand(np.sin(fase(f)) * np.exp(-t / 0.105) + 0.10 * filt(ruis(d, 2), None, 500) * np.exp(-t / 0.012), 0.002, 0.05))


def sneeuwstap(seed=1, d=0.24, zwaar=1.0):
    """knisperende stap: korrels die breken, met een dof plofje eronder"""
    r = np.random.default_rng(seed)
    n = n_(d)
    t = tt(d)
    e = np.exp(-0.5 * ((t - 0.035) / 0.022) ** 2) + 0.62 * np.exp(-0.5 * ((t - 0.125) / 0.035) ** 2)
    k = np.zeros(n)
    m = int(420 * d / 0.24)
    p = r.uniform(0, n - 1, m).astype(int)
    k[p] = r.normal(0, 1, m) * (0.3 + r.exponential(0.8, m))
    k = signal.fftconvolve(k, np.exp(-np.arange(90) / 14.0) * np.cos(np.arange(90) * 0.55))[:n]
    x = filt(k, 900, 7000) * e + 0.35 * filt(r.normal(0, 1, n), 500, 4200) * e * 0.35
    x = norm(x) + 0.55 * zwaar * np.sin(fase(60 + 55 * np.exp(-t / 0.02))) * np.exp(-t / 0.05)
    return norm(rand(x, 0.002, 0.03))


def servo(f0=170, f1=300, d=0.22, seed=1):
    t = tt(d)
    u = t / d
    f = f0 + (f1 - f0) * (u * u * (3 - 2 * u))
    ph = fase(f)
    x = signal.sawtooth(ph) * 0.6 + 0.5 * signal.sawtooth(2.01 * ph) + 0.25 * np.sin(6.02 * ph) + 0.3 * ruis(d, seed)
    x = filt(x, 420, 3400) * (1 + 0.45 * np.sin(2 * np.pi * 57 * t))
    return norm(rand(x * np.sin(np.pi * np.clip(u, 0, 1)) ** 0.6, 0.01, 0.03))


def bel(f, d=1.2, hard=0.7, seed=0):
    t = tt(d)
    x = np.zeros_like(t)
    for m, a, q in ((1, 1.0, 1.0), (2.0, 0.42, 0.62), (2.76, 0.38 * hard, 0.34), (4.07, 0.20 * hard, 0.22), (5.43, 0.16 * hard, 0.15), (8.2, 0.10 * hard, 0.07)):
        if f * m < 17000:
            x += a * np.sin(2 * np.pi * f * m * t + seed + m) * np.exp(-t / (0.42 * d * q))
    return norm(rand(x, 0.0015, 0.05))


def woesj(d, f0, f1, bw=0.55, piek=0.5, seed=1, scherp=2.0):
    k = lambda t: math.exp(math.log(f0) + (math.log(f1) - math.log(f0)) * min(1, t / d))
    def a(t):
        u = t / d
        return (u / piek) ** scherp if u < piek else max(0.0, (1 - u) / (1 - piek)) ** scherp
    return norm(rand(kleurruis(d, k, bw, a, seed), 0.01, 0.03))


def boem():
    """inslag van de ster"""
    d = 3.0
    t = tt(d)
    sub = np.sin(fase(30 + 75 * np.exp(-t / 0.10))) * np.exp(-t / 0.55)
    knal = filt(ruis(d, 11), None, 2600) * np.exp(-t / 0.055) + 0.9 * filt(ruis(d, 12), None, 420) * np.exp(-t / 0.34)
    krak = filt(ruis(d, 13), 1800, 9000) * np.exp(-t / 0.018)
    puin = np.zeros_like(t)
    r = np.random.default_rng(14)
    for i in range(34):
        a = n_(0.10 + 1.7 * r.beta(1.2, 2.6))
        y = sneeuwstap(100 + i, 0.10 + 0.12 * r.random(), 0.3) * r.uniform(0.05, 0.42) * math.exp(-a / SR / 0.9)
        e = min(len(puin), a + len(y))
        puin[a:e] += y[:e - a]
    x = np.tanh(1.7 * (1.05 * sub + 0.62 * knal / np.abs(knal).max() * 1.0 + 0.30 * krak / np.abs(krak).max())) + 0.55 * puin
    return norm(rand(x, 0.001, 0.3))


def zoem(d, aan, f=100.0, seed=1):
    """elektrisch gezoem van de lader; aan(t) 0..1"""
    t = tt(d)
    A = np.vectorize(aan)(t[::96]).repeat(96)[:len(t)]
    A = np.interp(t, t[::96], A[::96])
    x = sum(a * np.sin(2 * np.pi * f * k * t + k) for k, a in ((1, 0.8), (2, 1.0), (3, 0.35), (4, 0.5), (6, 0.28), (8, 0.18), (12, 0.12)))
    x = np.tanh(1.2 * x) * 0.55 + 0.10 * filt(ruis(d, seed), 2500, 8000) * (0.5 + 0.5 * np.abs(np.sin(2 * np.pi * f * t)))
    return x * A


def vonk(d=0.10, seed=1):
    r = np.random.default_rng(seed)
    t = tt(d)
    e = np.zeros_like(t)
    for _ in range(9):
        a = r.uniform(0, d * 0.7)
        e += (t > a) * np.exp(-np.maximum(t - a, 0) / r.uniform(0.002, 0.010)) * r.uniform(0.3, 1)
    return norm(rand(filt(r.normal(0, 1, len(t)), 2200, 14000) * e + 0.35 * signal.square(2 * np.pi * 120 * t) * e, 0.001, 0.01))


def uit_geluid(d=0.62, f0=1150, f1=46):
    """stroom valt weg"""
    t = tt(d)
    f = f1 + (f0 - f1) * np.exp(-t / (d * 0.26))
    ph = fase(f)
    x = np.sin(ph) + 0.45 * np.sin(2 * ph) + 0.25 * signal.sawtooth(ph * 1.005)
    x = x * (1 + 0.35 * np.sin(fase(26 - 18 * t / d)))
    return norm(rand(filt(x, None, 4200) * (1 - t / d) ** 0.8, 0.004, 0.05))


def aan_geluid(f=1.0, d=0.30):
    """scherm springt aan"""
    t = tt(d)
    q = 260 * f + 1500 * f * (1 - np.exp(-t / 0.035))
    x = np.sin(fase(q)) * np.exp(-t / 0.075) + 0.25 * np.sin(2 * np.pi * 7800 * t) * np.exp(-t / 0.12) * 0.4
    x += 0.5 * filt(ruis(d, 7), 3000, 12000) * np.exp(-t / 0.004)
    return norm(rand(x, 0.001, 0.05))


def poef(d=0.42, lo=180, hi=2600, seed=3):
    t = tt(d)
    return norm(rand(filt(ruis(d, seed), lo, hi) * np.exp(-t / 0.085) * np.clip(t / 0.006, 0, 1), 0.002, 0.05))


def tok(f=640, d=0.10, hol=0.6):
    t = tt(d)
    x = np.sin(2 * np.pi * f * t) * np.exp(-t / 0.018) + hol * np.sin(2 * np.pi * f * 2.31 * t) * np.exp(-t / 0.010) + 0.4 * filt(ruis(d, 9), 800, 5000) * np.exp(-t / 0.004)
    return norm(rand(x, 0.0008, 0.02))


def druppel():
    d = 0.35
    t = tt(d)
    f = 1500 + 1300 * np.clip(t / 0.05, 0, 1) ** 0.6
    return norm(rand(np.sin(fase(f)) * np.exp(-t / 0.05) + 0.4 * np.sin(2 * np.pi * 2780 * t) * np.exp(-t / 0.10), 0.002, 0.05))


def fluitval(d=0.75):
    """fluitende vallende ster, komt steeds dichterbij"""
    t = tt(d)
    u = t / d
    f = 2700 * (1 - u) ** 0.55 + 520
    x = np.sin(fase(f)) * (0.35 + 0.15 * np.sin(2 * np.pi * 23 * t)) + 0.2 * np.sin(fase(f * 1.5))
    w = kleurruis(d, lambda q: 3200 * (1 - q / d) ** 0.7 + 380, 0.7, lambda q: (q / d) ** 2.2, 41)
    return norm(rand(x * u ** 1.6 * 0.6 + norm(w) * 1.0, 0.02, 0.004))


# ------------------------------------------------------------------ galm
_ir = {}


def galm(x, T60=2.2, hoog=0.45, voor=0.018, seed=1):
    """zaal: uitstervende ruis per toonband (hoge tonen sterven sneller)"""
    k = (T60, hoog, voor, seed)
    if k not in _ir:
        d = T60 * 1.25
        t = tt(d)
        r = np.random.default_rng(seed)
        ir = np.zeros((len(t), 2))
        for lo, hi, m in ((90, 250, 1.05), (250, 700, 1.0), (700, 1800, 0.85), (1800, 4500, 0.62), (4500, 12000, hoog * 0.75)):
            z = filt(r.normal(0, 1, (len(t), 2)), lo, hi)
            ir += z / z.std() * np.exp(-6.9 * t / (T60 * m))[:, None] * (1.0 if hi < 5000 else 0.55)
        ir *= np.clip(t / 0.012, 0, 1)[:, None] ** 0.7
        for i in range(9):                       # eerste weerkaatsingen
            a = n_(0.007 + 0.052 * r.random())
            ir[a, r.integers(0, 2)] += 9 * (1 - i / 12) * r.choice([-1, 1])
        ir = np.concatenate([np.zeros((n_(voor), 2)), ir])
        _ir[k] = ir / np.sqrt((ir ** 2).sum(0)).mean()
    ir = _ir[k]
    if x.ndim == 1:
        x = np.stack([x, x], 1)
    return np.stack([signal.oaconvolve(x[:, c], ir[:, c]) for c in (0, 1)], 1)[:len(x)]


# ------------------------------------------------------------------ geluidsspoor
class Spoor:
    def __init__(self, duur):
        self.N = n_(duur)
        self.droog, self.nat, self.ver = (np.zeros((self.N, 2)) for _ in range(3))

    def leg(self, x, t, vol=-12.0, pan=0.0, zaal=0.15, ver=0.0):
        """x op tijd t; vol in dB (piek), pan -1..1 (getal of reeks), zaal/ver = hoeveelheid galm"""
        if x.ndim == 1:
            p = np.clip(np.asarray(pan, float), -1, 1)
            if p.ndim:
                p = np.interp(np.linspace(0, 1, len(x)), np.linspace(0, 1, len(p)), p)
            h = (p + 1) * np.pi / 4
            x = np.stack([x * np.cos(h), x * np.sin(h)], 1) * 1.2
        a = int(round(t * SR))
        if a < 0:
            x, a = x[-a:], 0
        e = min(self.N, a + len(x))
        if e <= a:
            return
        y = x[:e - a] * db(vol)
        self.droog[a:e] += y
        if zaal:
            self.nat[a:e] += y * zaal
        if ver:
            self.ver[a:e] += y * ver
