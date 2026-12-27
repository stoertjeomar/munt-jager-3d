"""De vorm van het landschap (alleen wiskunde, geen Blender nodig)."""
import numpy as np

_r = np.random.default_rng(42).uniform(-1, 1, (256, 256))
HEUVEL = (0.0, 38.0)        # hier staat de laadpaal
TOP = 9.5
TERRAS = None


def vn(x, y, seed=0):
    x, y = np.asarray(x, float) + seed * 17.3, np.asarray(y, float) + seed * 31.7
    i, j = np.floor(x).astype(int), np.floor(y).astype(int)
    u, v = x - i, y - j
    u = u * u * u * (u * (u * 6 - 15) + 10)
    v = v * v * v * (v * (v * 6 - 15) + 10)
    a, b = _r[i & 255, j & 255], _r[(i + 1) & 255, j & 255]
    c, d = _r[i & 255, (j + 1) & 255], _r[(i + 1) & 255, (j + 1) & 255]
    return (a + (b - a) * u) * (1 - v) + (c + (d - c) * u) * v


def _ss(x):
    x = np.clip(x, 0, 1)
    return x * x * x * (x * (x * 6 - 15) + 10)


def hoogte(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    d = np.hypot(x - HEUVEL[0], y - HEUVEL[1])
    h = TOP * _ss(1 - np.clip((d - 3.2) / 35.0, 0, 1))
    pad = np.exp(-(x / 1.7) ** 2) * np.clip(1 - np.abs(y - 12) / 60, 0, 1)
    top = np.exp(-(d / 4.2) ** 4)
    rust = 1 - 0.80 * np.maximum(pad, top)
    h = h + (0.62 * vn(x / 9.0, y / 9.0, 1) + 0.24 * vn(x / 3.7, y / 3.7, 2)) * rust
    h = h + 0.040 * vn(x / 1.15, y / 1.15, 3) * (0.45 + 0.55 * rust) + 0.013 * vn(x / 0.42, y / 0.42, 4)
    # vlak terras waar de ster inslaat
    w = np.exp(-(np.hypot(x * 0.8, y - 8.7) / 2.7) ** 4)
    if TERRAS is not None:
        h = h * (1 - w) + (TERRAS + 0.050 * vn(x / 1.3, y / 1.3, 3) + 0.013 * vn(x / 0.42, y / 0.42, 4)) * w
    ver = np.hypot(x, y - 10)
    berg = _ss((ver - 75) / 90)
    h = h + berg * (13 * (0.55 + 0.45 * vn(x / 38, y / 38, 5)) + 7 * np.abs(vn(x / 17, y / 17, 6)) + 2 * vn(x / 6, y / 6, 7))
    return h


def krater(x, y, c, r=0.62, diep=0.30):
    """verschil in hoogte door een inslag op c"""
    x, y = np.asarray(x, float), np.asarray(y, float)
    dx, dy = x - c[0], y - c[1]
    a = np.arctan2(dy, dx)
    d = np.hypot(dx, dy) / (r * (1 + 0.07 * np.sin(5 * a + 1) + 0.05 * np.sin(9 * a)))
    kom = -diep * np.clip(1 - d ** 2.2, 0, None) ** 0.9
    rand = 0.42 * diep * np.exp(-((d - 1.12) / 0.20) ** 2) * (1 + 0.35 * np.sin(7 * a + 2) + 0.2 * np.sin(13 * a))
    straal = 0.05 * diep * np.exp(-((d - 1.8) / 0.7) ** 2) * np.maximum(0, np.sin(17 * a)) * 2
    return kom + rand + straal


def warp(n, r0, rmax, a=0.62):
    """roosterlijnen: fijn in het midden, steeds grover naar buiten"""
    u = np.linspace(-1, 1, n)
    s = np.abs(u)
    lo, hi = 0.01, 40.0
    f = lambda k: r0 * (1 - a) / (a * k) * (np.exp(k) - 1) - (rmax - r0)
    for _ in range(80):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if f(m) < 0 else (lo, m)
    k = (lo + hi) / 2
    c = r0 * (1 - a) / (a * k)
    w = np.where(s < a, r0 * s / a, r0 + c * (np.exp(k * np.clip((s - a) / (1 - a), 0, 1)) - 1))
    return np.sign(u) * w


TERRAS = float(hoogte(0.0, 8.3))
