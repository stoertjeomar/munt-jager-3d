"""Eindmix: muziek + effecten, stroomuitval, galm, en op volume brengen (-14 LUFS, piek onder -1 dBTP)."""
import json
import math
import os
import sys

import numpy as np
import pyloudnorm as pyln
import soundfile as sf
from scipy import ndimage, signal

import muziek as M
import shots as SH
from effecten import BEGIN, T, TOTAAL, effecten
from geluid import SR, db, filt, galm, n_

MUZIEK, EFFECT = -3.0, -2.5                                    # busvolumes in dB

# schuiven per scene (tijd, dB): klein blijft klein, de climax wordt groots
RIT_MUZIEK = [(0, 2), (T('S02'), 0.5), (T('S02', 0.7), -2), (T('S03', 0.8), -2), (T('S03', 1.0), 3.5), (T('S04'), 1), (T('S04', 1.1), 0), (T('S04', 1.3), -1.5), (T('S05'), 0.5), (T('S06'), 2), (T('S07', 0.9), 3), (T('S08'), 1.5), (T('S09'), 0), (T('S10'), -0.5),
              (T('S11'), -2.5), (T('S11', 1.5), -3), (T('S12'), -5), (T('S13', 0.3), -4), (T('S13', 0.6), 5), (T('S15'), 4.5), (T('S16'), -1.5), (T('S16', 2.9), -2.5), (T('S17', 0.3), -1), (T('S17', 1.6), 1), (T('S17', 2.2), 4), (T('S18', 2.0), 3), (T('S18', 3.5), 0),
              (T('S19', 0.4), 1), (T('S20'), 1), (T('S20', 3.0), -1.5), (T('S21'), -3.5), (T('S21', 2.20), -3.5), (T('S21', 2.25), -1.5), (T('S21', 2.9), -1), (T('S21', 4.0), -2), (T('S22', 1.0), -4), (T('S23'), -4), (T('S24', 1.5), -4), (T('S24', 3.0), -3.5), (TOTAAL, -5)]
RIT_EFFECT = [(0, 0), (T('S03'), -1), (T('S04', 1.1), 0), (T('S05'), -0.5), (T('S06'), -1.5), (T('S07'), -1.5), (T('S08'), -1), (T('S10'), -3), (T('S11'), -1.5), (T('S13', 0.2), 0), (T('S13', 0.6), -4), (T('S14'), -4), (T('S15'), -4), (T('S15', 1.0), -4), (T('S16'), -2),
              (T('S17'), -1), (T('S17', 1.8), -3), (T('S18'), -3), (T('S18', 3.0), -1.5), (T('S19', 0.6), -2), (T('S20'), -2), (T('S20', 1.0), 0), (TOTAAL, 0)]


def rit(punten, n):
    a = np.array(punten, float)
    q = np.interp(np.arange(0, n, 48) / SR, a[:, 0], a[:, 1])
    return db(np.interp(np.arange(n), np.arange(0, n, 48), ndimage.gaussian_filter1d(q, 30)))[:, None]


def stroomuitval(x):
    """De muziek hangt aan dezelfde stekker als de lader: hij hapert mee met het licht en zakt dan weg."""
    t0, t1 = T('S12', 0.10), T('S13', 0.35)
    a, b = n_(t0), n_(t1)
    u = np.arange(b - a) / SR
    f = np.array([SH.FLIKKER(q + 0.10) for q in u[::48]])
    f = np.clip(np.interp(u, u[::48], f), 0, 1)
    na = np.clip(1 - (u + 0.10 - 0.68) / 0.55, 0, 1)            # na de laatste klap: uitlopende bandstop
    f = np.where(u + 0.10 >= 0.68, na, np.maximum(f, 0.0))
    snel = ndimage.gaussian_filter1d(f, 0.016 * SR)              # afspeelsnelheid (toonhoogte zakt mee)
    snel = np.where(u + 0.10 >= 0.68, na ** 1.1, np.maximum(snel, 0.10))
    hard = ndimage.gaussian_filter1d(np.where(u + 0.10 >= 0.68, na ** 0.55, 0.10 + 0.90 * f), 0.004 * SR)
    p = a + np.cumsum(snel)
    y = x.copy()
    for c in range(x.shape[1]):
        y[a:b, c] = np.interp(p, np.arange(len(x)), x[:, c]) * hard
    e = n_(0.15)                                               # daarna weer gewoon verder
    y[b:b + e] *= np.linspace(0, 1, e)[:, None]
    return y


def zaal(x, breuk):
    """galm waarbij de staart van het vorige akkoord snel wegvalt op de grote slagen (anders klinkt de slag troebel)"""
    uit, vorig = np.zeros_like(x), 0
    for t in list(breuk) + [TOTAAL]:
        e = min(len(x), n_(t))
        deel = np.zeros_like(x)
        deel[vorig:e] = x[vorig:e]
        g = galm(deel, 2.7, 0.42, 0.022, 2)
        u = np.maximum(0, np.arange(len(x)) - e) / SR
        uit += g * np.exp(-u / 0.10)[:, None] if e < len(x) else g
        vorig = e
    return uit


def lucht(x, f=5200, winst=4.0):
    """hoge tonen iets op (helderheid)"""
    return x + (db(winst) - 1) * filt(x, f, None, 1)


def env(x, op, af):
    """volger met snelle op- en trage neergang (op 1/64 snelheid, genoeg voor volumesturing)"""
    q = np.abs(x).max(1) if x.ndim > 1 else np.abs(x)
    k = 64
    q = q[:len(q) // k * k].reshape(-1, k).max(1)
    a, b = math.exp(-k / (op * SR)), math.exp(-k / (af * SR))
    y = np.empty_like(q)
    s = 0.0
    for i, v in enumerate(q):
        s = v + (s - v) * (a if v > s else b)
        y[i] = s
    return np.interp(np.arange(len(x)), np.arange(len(y)) * k + k / 2, y)


def begrens(x, plafond):
    """limiter die vooruitkijkt en op 4x snelheid meet (true peak)"""
    pk = np.abs(signal.resample_poly(x, 4, 1, axis=0)).max(1)
    pk = pk[:len(x) * 4].reshape(-1, 4).max(1)
    g = np.minimum(1.0, plafond / np.maximum(pk, 1e-9))
    L = n_(0.004)
    g = ndimage.minimum_filter1d(g, 2 * L + 1)
    g = ndimage.uniform_filter1d(g, 2 * L + 1)
    # trage terugkeer
    k = 32
    gg = g[:len(g) // k * k].reshape(-1, k).min(1)
    r = 1 - math.exp(-k / (0.09 * SR))
    y = np.empty_like(gg)
    s = 1.0
    for i, v in enumerate(gg):
        s = v if v < s else s + (v - s) * r
        y[i] = s
    traag = np.interp(np.arange(len(g)), np.arange(len(y)) * k + k / 2, y)
    return x * np.minimum(g, ndimage.minimum_filter1d(traag, k + 1))[:, None]


def true_peak(x): return 20 * math.log10(np.abs(signal.resample_poly(x, 4, 1, axis=0)).max() + 1e-12)


def mix(doel, muziekmap, stil=False):
    # effecten
    s = effecten()
    fx = s.droog + galm(s.nat, 1.9, 0.5) * 0.85 + galm(s.ver, 3.6, 0.35, 0.05, 3) * 0.75
    # muziek
    z = np.load(os.path.join(muziekmap, 'muziek.npz'))
    md, mn = stroomuitval(z['droog'].astype(float)), stroomuitval(z['nat'].astype(float))
    mu = lucht(md + zaal(mn, (T('S11', 1.74), T('S21', 2.235))) * 0.80)
    mu = filt(mu, 30, None) * rit(RIT_MUZIEK, len(mu))
    fx = fx * rit(RIT_EFFECT, len(fx))
    # muziek maakt even plaats voor stemmetjes en klappen
    stemband = filt(fx, 350, 5000)
    e = env(stemband, 0.010, 0.22)
    ruimte = 1 - 0.36 * np.clip((e - 0.07) / 0.30, 0, 1)
    mu = mu * ruimte[:, None]
    x = mu * db(MUZIEK) + fx * db(EFFECT)
    x = filt(x, 28, None)
    # heel lichte lijm-compressie
    e = 20 * np.log10(env(filt(x, 120, None), 0.020, 0.30) + 1e-6)
    drempel, ratio = -13.0, 1.7
    g = ndimage.gaussian_filter1d(np.minimum(0, (drempel - e) * (1 - 1 / ratio)), 0.012 * SR)
    x = x * db(g)[:, None]
    print('compressie: gemiddeld %.1f dB, meest %.1f dB' % (g.mean(), g.min()))
    # randen: heel kort, zodat de lus naadloos klinkt
    a = n_(0.006)
    x[:a] *= np.linspace(0, 1, a)[:, None]
    a = n_(0.10)
    x[-a:] *= np.linspace(1, 0, a)[:, None] ** 1.2
    # op -14 LUFS
    meter = pyln.Meter(SR)
    v = 0.0
    for _ in range(5):
        y = begrens(x * db(v), db(-1.25))
        l = meter.integrated_loudness(y)
        if abs(l + 14.0) < 0.05:
            break
        v += -14.0 - l
    print('luidheid %.2f LUFS, true peak %.2f dBTP, versterking %.1f dB' % (l, true_peak(y), v))
    sf.write(doel, y, SR, subtype='PCM_24')
    basis = os.path.splitext(doel)[0]
    sf.write(basis + '_muziek.wav', mu * db(MUZIEK + v), SR, subtype='FLOAT')
    sf.write(basis + '_effecten.wav', fx * db(EFFECT + v), SR, subtype='FLOAT')
    return y


if __name__ == '__main__':
    mix(sys.argv[1], sys.argv[2])
