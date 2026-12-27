"""Nabewerking: sneeuwval, sterrenhemel, gloed, filmkleuren en tekst. Leest EXR, schrijft PNG."""
import argparse
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cv2
import numpy as np
from kern import *
import shots as SH

cv2.setNumThreads(1)
HV = 36.0       # sensor (mm) langs de hoogte


def lees(p, vol=0):
    import OpenEXR
    with OpenEXR.File(p, separate_channels=True) as f:
        ch = {}
        for part in f.parts:
            if 'Noisy' in part.header.get('name', ''):
                continue
            ch.update(part.channels)
        g = lambda s: [np.array(ch[k].pixels, 'f') for k in ch if k.endswith(s)][0]
        rgb = np.stack([g('Combined.R'), g('Combined.G'), g('Combined.B')], -1)
        z = g('Depth.Z')
    rgb = np.nan_to_num(rgb, nan=0, posinf=50, neginf=0)
    if vol and rgb.shape[0] != vol:          # scherp opschalen (in logruimte, dus zonder randjes om felle lampjes)
        B = round(rgb.shape[1] * vol / rgb.shape[0])
        q = cv2.resize(np.log1p(np.maximum(rgb, 0) * 8), (B, vol), interpolation=cv2.INTER_LANCZOS4)
        rgb = np.maximum(np.expm1(q) / 8, 0)
        z = cv2.resize(z, (B, vol), interpolation=cv2.INTER_NEAREST)
    return rgb, z


# ------------------------------------------------------------ sprites
class Cam:
    def __init__(self, c, W, H):
        self.m = look_at(c['oog'], c['doel'], c.get('rol', 0.0))
        self.W, self.H = W, H
        self.fpx = c.get('lens', 50) / HV * H
        fd = c.get('scherp', c['doel'])
        if hasattr(fd, '__len__'):
            fd = float(np.dot(np.asarray(fd, float) - self.m[:3, 3], -self.m[:3, 2]))
        self.fd = max(0.05, fd)
        self.A = c.get('lens', 50) * 1e-3 / c.get('f', 2.8)
        self.fl = c.get('lens', 50) * 1e-3

    def proj(self, p):
        q = (np.asarray(p, float) - self.m[:3, 3]) @ self.m[:3, :3]
        d = -q[..., 2]
        dd = np.where(d > 0.03, d, np.nan)
        return self.W / 2 + q[..., 0] / dd * self.fpx, self.H / 2 - q[..., 1] / dd * self.fpx, d

    def coc(self, d):
        """straal van de onscherpte in pixels"""
        return 0.5 * self.A * np.abs(d - self.fd) / np.maximum(d, 0.03) * self.fpx / self.fd


def splat(img, x0, y0, x1, y1, r, col, zacht=0.35, zbuf=None, d=None, alpha=None):
    """capsules (met beweging) optellen bij het beeld; r in pixels"""
    H, W = img.shape[:2]
    for i in range(len(x0)):
        ax, ay, bx, by, rr = x0[i], y0[i], x1[i], y1[i], r[i]
        if not (np.isfinite(ax) and np.isfinite(bx)):
            continue
        w = max(0.75, rr * zacht)
        pad = rr + w * 0.5 + 1.5
        xa, xb = int(max(0, math.floor(min(ax, bx) - pad))), int(min(W, math.ceil(max(ax, bx) + pad) + 1))
        ya, yb = int(max(0, math.floor(min(ay, by) - pad))), int(min(H, math.ceil(max(ay, by) + pad) + 1))
        if xa >= xb or ya >= yb or (xb - xa) * (yb - ya) > 1.2e6:
            continue
        X = np.arange(xa, xb, dtype='f') - ax
        Y = np.arange(ya, yb, dtype='f')[:, None] - ay
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        if L2 > 0.25:
            u = np.clip((X * dx + Y * dy) / L2, 0, 1)
            D = np.hypot(X - u * dx, Y - u * dy)
        else:
            D = np.hypot(X, Y)
        g = np.clip((rr + w * 0.5 - D) / w, 0, 1)
        g = g * g * (3 - 2 * g)
        if zbuf is not None:
            zz = zbuf[ya:yb, xa:xb]
            g = g * (zz > d[i] - 0.02)
        if alpha is not None:
            k = (g * alpha[i])[..., None]
            img[ya:yb, xa:xb] = img[ya:yb, xa:xb] * (1 - k) + k * col[i]
        else:
            img[ya:yb, xa:xb] += g[..., None] * col[i]


def schitter(img, x, y, r, col):
    """vierpuntige schittering"""
    H, W = img.shape[:2]
    for i in range(len(x)):
        R = float(r[i])
        if not np.isfinite(x[i]) or R < 1.5:
            continue
        R = min(R, 150)
        xa, xb = int(max(0, x[i] - R)), int(min(W, x[i] + R + 1))
        ya, yb = int(max(0, y[i] - R)), int(min(H, y[i] + R + 1))
        if xa >= xb or ya >= yb:
            continue
        X = np.abs(np.arange(xa, xb, dtype='f') - x[i]) / R
        Y = np.abs(np.arange(ya, yb, dtype='f')[:, None] - y[i]) / R
        w = max(0.9 / R, 0.030)
        a = np.exp(-(Y / w) ** 2) * np.clip(1 - X, 0, 1) ** 2.5
        b = np.exp(-(X / w) ** 2) * np.clip(1 - Y, 0, 1) ** 2.5
        img[ya:yb, xa:xb] += (a + b)[..., None] * col[i]


def gloeibol(img, x, y, r, col, zb=None, d=0, p=1.35):
    """grote zachte halo (nevel om een lichtbron)"""
    H, W = img.shape[:2]
    R = r * 9
    xa, xb = int(max(0, x - R)), int(min(W, x + R))
    ya, yb = int(max(0, y - R)), int(min(H, y + R))
    if xa >= xb or ya >= yb:
        return
    s = max(1, int(r // 14))
    X = np.arange(xa, xb, s, dtype='f') - x
    Y = np.arange(ya, yb, s, dtype='f')[:, None] - y
    D2 = (X * X + Y * Y) / (r * r)
    g = 1 / (1 + D2) ** p
    e = np.clip(1 - np.sqrt(D2) / 9, 0, 1)
    g = g * e * e
    if s > 1:
        g = cv2.resize(g, (xb - xa, yb - ya), interpolation=cv2.INTER_LINEAR)
    img[ya:yb, xa:xb] += g[..., None] * np.asarray(col, 'f')


_vl = {}


def sneeuwval(img, zb, cam, cam0, t, dt, s, lichten, schaal):
    """s: dict(n, wind, val, r, doos)"""
    n = s.get('n', 900)
    if n <= 0:
        return
    k = (n, s.get('seed', 0))
    if k not in _vl:
        rg = np.random.default_rng(100 + k[1])
        _vl[k] = (rg.uniform(0, 1, (n, 3)), rg.uniform(0, 6.28, (n, 3)), rg.uniform(0.7, 1.35, n), rg.uniform(0, 1, n))
    u, ph, sp, q = _vl[k]
    B = np.asarray(s.get('doos', (9.0, 13.0, 9.0)), float)
    v = np.asarray(s.get('wind', (0.25, 0.05, 0)), float) + np.array([0, 0, -s.get('val', 0.75)])
    c = cam.m[:3, 3] - cam.m[:3, 2] * B[1] * 0.42

    def pos(tt, cc):
        weg = s['weg'](tt) if 'weg' in s else v * tt
        p = u * B + weg * sp[:, None]
        p = p + 0.10 * np.sin(ph + tt * (1.3 + 0.8 * ph / 6.28)) * s.get('dwarrel', 1.0)
        return np.mod(p - cc, B) + cc - B / 2

    p1 = pos(t, c)
    p0 = p1 - (v if 'weg' not in s else (s['weg'](t) - s['weg'](t - dt)) / dt) * sp[:, None] * dt
    x1, y1, d = cam.proj(p1)
    x0, y0, _ = cam0.proj(p0)
    rad = s.get('r', 0.0062) * (0.55 + 0.9 * q)
    d_ = np.maximum(d, 0.05)
    rp = rad * cam.fpx / d_
    co = cam.coc(d_)
    R = np.hypot(rp, co)
    ok = (d > 0.35) & (x1 > -150) & (x1 < cam.W + 150) & (y1 > -150) & (y1 < cam.H + 150) & (R < 170 * schaal)
    xi, yi = np.clip(np.nan_to_num(x1), 0, cam.W - 1).astype(int), np.clip(np.nan_to_num(y1), 0, cam.H - 1).astype(int)
    ok &= zb[yi, xi] > d
    L = np.hypot(x1 - x0, y1 - y0)
    dek = np.clip((np.maximum(rp, 0.55) / np.maximum(R, 0.55)) ** 2 * (np.pi * np.maximum(R, .7) / (np.pi * np.maximum(R, .7) + 2 * L)), 0, 1)
    col = np.tile(np.asarray(s.get('kleur', (0.20, 0.30, 0.55)), 'f'), (n, 1)) * s.get('licht', 1.0)
    for (lp, lc, ls) in lichten:
        dd = ((p1 - np.asarray(lp)) ** 2).sum(1)
        col = col + np.asarray(lc, 'f') * (ls / (dd + 0.03))[:, None]
    col = np.minimum(col, 9.0)
    ver = np.exp(-d_ / s.get('ver', 14.0))
    al = np.clip(dek * 0.80 * ver ** 0.35, 0, 1)
    i = np.nonzero(ok & (al > 0.004))[0]
    i = i[np.argsort(-d[i])]
    splat(img, x0[i], y0[i], x1[i], y1[i], np.maximum(R[i], 0.6), col[i].astype('f'), 0.95, None, None, al[i])


_st = None


def sterrenhemel(img, mask, cam, t, s):
    """sterren op de hemelkoepel. s: dict(n, licht, twinkel)"""
    global _st
    if _st is None:
        rg = np.random.default_rng(8)
        n = 5200
        z = rg.uniform(-0.08, 1, n)
        a = rg.uniform(0, 2 * np.pi, n)
        # dichtere band (melkweg)
        nb = 3600
        th = rg.uniform(0, 2 * np.pi, nb)
        wv = rg.normal(0, 0.13, nb)
        ax = np.array([0.55, -0.32, 0.77])
        ax /= np.linalg.norm(ax)
        e1 = np.cross(ax, [0, 0, 1.0]); e1 /= np.linalg.norm(e1)
        e2 = np.cross(ax, e1)
        band = np.cos(th)[:, None] * e1 + np.sin(th)[:, None] * e2 + wv[:, None] * ax
        band /= np.linalg.norm(band, axis=1, keepdims=True)
        r = np.sqrt(1 - z * z)
        d = np.concatenate([np.stack([r * np.cos(a), r * np.sin(a), z], 1), band])
        mag = np.concatenate([rg.pareto(1.9, n) + 0.25, (rg.pareto(2.6, nb) + 0.15) * 0.55])
        tint = rg.uniform(0, 1, n + nb)
        c = np.stack([0.72 + 0.5 * tint, 0.80 + 0.12 * tint, 1.25 - 0.45 * tint], 1)
        _st = (d, np.minimum(mag, 9), c, rg.uniform(0, 6.28, n + nb), rg.uniform(1.5, 5, n + nb), rg.uniform(0, 1, n + nb))
    d, mag, c, ph, sp, u = _st
    q = d @ cam.m[:3, :3]
    dep = -q[:, 2]
    ok = dep > 0.05
    x = cam.W / 2 + q[:, 0] / np.where(ok, dep, 1) * cam.fpx
    y = cam.H / 2 - q[:, 1] / np.where(ok, dep, 1) * cam.fpx
    ok &= (x > 1) & (x < cam.W - 2) & (y > 1) & (y < cam.H - 2) & (u < s.get('deel', 1.0))
    i = np.nonzero(ok)[0]
    sc = cam.H / 1920
    tw = 1 + s.get('twinkel', 0.45) * np.sin(ph[i] + t * sp[i])
    lum = mag[i] * tw * s.get('licht', 1.0)
    # onscherpe achtergrond: sterren worden bolletjes
    R = np.hypot(np.clip(0.55 + 0.42 * np.sqrt(mag[i]), 0.6, 2.2) * sc, min(cam.coc(np.array([500.0]))[0], 26 * sc))
    lum = lum * (sc / np.maximum(R, 0.6)) ** 2 * 1.5
    laag = np.zeros_like(img)
    hz = np.clip(d[i][:, 2] / 0.16, 0, 1) ** 1.2 * 0.9 + 0.1
    splat(laag, x[i], y[i], x[i], y[i], np.maximum(R, 0.62), (c[i] * (lum * hz)[:, None] * 0.55).astype('f'), 0.8)
    img += laag * mask[..., None]


# ------------------------------------------------------------ film
_AM = np.array([[0.842479062253094, 0.0784335999999992, 0.0792237451477643],
                [0.0423282422610123, 0.878468636469772, 0.0791661274605434],
                [0.0423756549057051, 0.0784336, 0.879142973793104]], 'f')
_AI = np.linalg.inv(_AM).astype('f')


def _curve(x):
    x2 = x * x
    x4 = x2 * x2
    return 15.5 * x4 * x2 - 40.14 * x4 * x + 31.96 * x4 - 6.868 * x2 * x + 0.4298 * x2 + 0.1191 * x - 0.00232


def film(c, ev=0.0, contrast=1.26, sat=1.22, mengsel=0.42):
    """AgX-achtige filmcurve, gemengd met een per-kanaal curve zodat goud en rood verzadigd blijven."""
    c = np.maximum(c, 0) * (2 ** ev)
    lw = np.array([0.2126, 0.7152, 0.0722], 'f')

    def agx(v):
        v = np.log2(np.maximum(v, 1e-10))
        v = np.clip((v + 12.47393) / 16.5, 0, 1)
        return _curve(v)

    a = np.maximum(agx(np.maximum(c @ _AM.T, 0)) @ _AI.T, 0)
    b = np.clip(agx(c), 0, 1)
    o = a * (1 - mengsel) + b * mengsel
    o = np.maximum(o, 0) ** contrast
    l = (o @ lw)[..., None]
    return np.clip(l + (o - l) * sat, 0, 1)


def gloed(img, sterk=0.10, straal=1.0):
    """bloom: vloeiende gloed rond alles wat fel is"""
    H, W = img.shape[:2]
    src = np.minimum(img, 14.0)
    lum = src.max(-1, keepdims=True)
    src = src * np.clip((lum - 0.35) / 1.0, 0.04, 1)
    acc = np.zeros_like(img)
    cur = cv2.resize(src, (W // 2, H // 2), interpolation=cv2.INTER_AREA)
    gew = [0.11, 0.13, 0.18, 0.21, 0.20, 0.16]
    for g in gew:
        b = cv2.GaussianBlur(cur, (0, 0), 2.6 * straal)
        acc += cv2.resize(b, (W, H), interpolation=cv2.INTER_LINEAR) * g
        if min(cur.shape[:2]) < 24:
            break
        cur = cv2.resize(b, (max(1, cur.shape[1] // 2), max(1, cur.shape[0] // 2)), interpolation=cv2.INTER_AREA)
    return img + acc * sterk * 4.0


def verwerk(naam, src, f, uit, tekst=True, taal='nl', vol=0):
    sh = SH.maak(naam)
    t = f / FPS
    img, z = lees(f'{src}/{f:04d}.exr', vol)
    H, W = img.shape[:2]
    sc = H / 1920
    dt = 0.45 / FPS
    cam, cam0 = Cam(sh.camera(t), W, H), Cam(sh.camera(max(0, t - dt)), W, H)
    zb = np.where((z <= 0) | (z > 1e5), 1e6, z)
    lucht = (zb > 9e5).astype('f')
    if lucht.any():
        lucht = cv2.GaussianBlur(cv2.erode(lucht, np.ones((3, 3))), (0, 0), 0.8 * sc + 0.3)
    zs = cv2.medianBlur(np.minimum(zb, 1e6).astype('f'), 5)
    st = sh.stemming(t)
    sh.achter(img, lucht, cam, t)
    if st.get('sterren'):
        sterrenhemel(img, lucht, cam, t, st['sterren'])
    lichten = sh.lichten(t)          # [(plek, kleur, sterkte, halo)]
    for (p, c, s, halo) in lichten:
        if halo > 0:
            x, y, d = cam.proj(np.array([p]))
            if d[0] > 0.1 and np.isfinite(x[0]):
                xi, yi = int(np.clip(x[0], 0, W - 1)), int(np.clip(y[0], 0, H - 1))
                vis = 1.0 if zs[yi, xi] > d[0] - 0.45 else 0.35
                gloeibol(img, x[0], y[0], max(6.0 * sc, halo * cam.fpx / d[0]), np.asarray(c, 'f') * s * 0.055 * vis)
    for sp in sh.sprites(t):
        _sprites(img, zs, cam, cam0, sp, sc)
    sn = sh.sneeuw(t)
    if sn:
        sneeuwval(img, zs, cam, cam0, t + sh.t_offset, dt, sn, [(p, c, s * 0.05) for (p, c, s, h) in lichten], sc)
    g = sh.kleur(t)
    img = gloed(img, g.get('gloed', 0.10))
    fl = g.get('flits', 0.0)
    if fl > 0:
        img = img + np.array(g.get('flitskleur', (1.0, 0.86, 0.62)), 'f') * fl
    # vignet
    Y, X = np.mgrid[0:H, 0:W].astype('f')
    r2 = ((X / W - 0.5) * 1.05) ** 2 + ((Y / H - 0.5) * 1.10) ** 2
    img = img * (1 - g.get('vignet', 0.62) * np.clip(r2 * 1.9, 0, 1) ** 1.15)[..., None]
    wb = np.array(g.get('wb', (1, 1, 1)), 'f')
    o = film(img * wb, g.get('ev', 0.0), g.get('contrast', 1.26), g.get('sat', 1.22), g.get('mengsel', 0.42))
    zw = g.get('zwart', 0.0)
    if zw > 0:
        o = o * (1 - zw)
    # heel licht verscherpen + korrel
    b = cv2.GaussianBlur(o, (0, 0), 1.1 * sc + 0.2)
    o = o + (o - b) * g.get('scherp', 0.28)
    rg = np.random.default_rng(f * 7919 + hash(naam) % 1000 if False else f * 7919)
    kr = rg.normal(0, 1, (H, W)).astype('f')
    kr = cv2.GaussianBlur(kr, (0, 0), 0.6) * 1.6
    o = o + (kr * g.get('korrel', 0.0085))[..., None] * (1 - 0.5 * o)
    o = np.clip(o, 0, 1)
    if tekst:
        o = sh.tekst(o, t, taal)
    cv2.imwrite(uit, (np.clip(o, 0, 1)[..., ::-1] * 255 + 0.5).astype('uint8'), [cv2.IMWRITE_PNG_COMPRESSION, 1])
    return f


def _sprites(img, zs, cam, cam0, sp, sc):
    """sp: dict(p (n,3), p0 (n,3) vorige plek, kleur (n,3) of (3,), r (m), zacht, diep=True, min_px)"""
    p = np.asarray(sp['p'], float)
    if not len(p):
        return
    p0 = np.asarray(sp.get('p0', p), float)
    x1, y1, d = cam.proj(p)
    x0, y0, d0 = (cam0.proj(p0) if sp.get('camblur', True) else cam.proj(p0))
    r = np.broadcast_to(np.asarray(sp.get('r', 0.01), float), (len(p),))
    d_ = np.maximum(d, 0.05)
    rp = np.maximum(r * cam.fpx / d_, sp.get('min_px', 0.6) * sc)
    co = np.minimum(cam.coc(d_), sp.get('max_coc', 60) * sc) if sp.get('dof', True) else 0 * d_
    R = np.hypot(rp, co)
    col = np.broadcast_to(np.asarray(sp['kleur'], 'f'), (len(p), 3)).copy()
    L = np.hypot(np.nan_to_num(x1 - x0), np.nan_to_num(y1 - y0))
    k = (rp / R) ** 2
    if sp.get('uitsmeer', True):
        k = k * np.pi * R / (np.pi * R + 2 * L)
    col *= k[:, None]
    if sp.get('nabij'):          # vlak voor de lens vervagen
        a, b = sp['nabij']
        col *= np.clip((d - a) / (b - a), 0, 1)[:, None] ** 1.5
    ok = (d > 0.06) & np.isfinite(x0) & (R < 260 * sc) & (col.max(1) > 0.002) & (d0 > 0.05)
    if sp.get('diep', True):
        xi, yi = np.clip(np.nan_to_num(x1), 0, cam.W - 1).astype(int), np.clip(np.nan_to_num(y1), 0, cam.H - 1).astype(int)
        inb = (x1 >= 0) & (x1 < cam.W) & (y1 >= 0) & (y1 < cam.H)
        ok &= ~inb | (zs[yi, xi] > d - 0.03)
    i = np.nonzero(ok)[0]
    splat(img, x0[i], y0[i], x1[i], y1[i], R[i], col[i], sp.get('zacht', 0.9))
    if sp.get('kruis', 0) > 0:
        j = i[(co[i] < 5 * sc)]
        schitter(img, x1[j], y1[j], np.maximum(rp[j], 1.0) * sp['kruis'], col[j] * sp.get('kruislicht', 0.5))


def _w(a):
    try:
        return verwerk(*a)
    except Exception as e:
        import traceback
        traceback.print_exc()
        return None


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('shot')
    ap.add_argument('--bron', required=True)
    ap.add_argument('--uit', required=True)
    ap.add_argument('--p', type=int, default=4)
    ap.add_argument('--taal', default='nl')
    ap.add_argument('--geentekst', action='store_true')
    ap.add_argument('--stap', type=int, default=1)
    ap.add_argument('--vol', type=int, default=0, help='hoogte waarnaar wordt opgeschaald (1920)')
    ap.add_argument('--alleen', default='', help='alleen deze beelden, bijv. 0,24,48')
    a = ap.parse_args()
    src = f'{a.bron}/{a.shot}'
    os.makedirs(f'{a.uit}/{a.shot}', exist_ok=True)
    fr = sorted(int(x[:4]) for x in os.listdir(src) if x.endswith('.exr') and x[:4].isdigit())
    fr = [f for f in fr if f % a.stap == 0 and (not a.alleen or str(f) in a.alleen.split(','))]
    jobs = [(a.shot, src, f, f'{a.uit}/{a.shot}/{f:04d}.png', not a.geentekst, a.taal, a.vol) for f in fr]
    if a.p > 1 and len(jobs) > 1:
        with ProcessPoolExecutor(a.p) as ex:
            r = list(ex.map(_w, jobs, chunksize=2))
    else:
        r = [_w(j) for j in jobs]
    print(a.shot, 'post klaar:', sum(x is not None for x in r), 'van', len(jobs))
