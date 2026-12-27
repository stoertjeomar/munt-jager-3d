"""Skelet van het robotje en de loopbeweging (alleen wiskunde, geen Blender nodig)."""
import math
import numpy as np
from kern import *
from terrein import hoogte


def fk(p):
    """p: dict met de houding -> alle matrices"""
    g = lambda k, d: p.get(k, d)
    root = T(*g('pos', (0, 0, 0))) @ Rz(math.radians(g('yaw', 0.0)))
    sq = g('squash', 1.0)
    body = root @ T(0, 0, 0.225) @ T(*g('off', (0, 0, 0))) @ euler(*g('lean', (0, 0, 0))) @ T(0, 0, 0.175 * sq) @ S(1 / math.sqrt(sq), 1 / math.sqrt(sq), sq)
    nk = body @ T(0, 0, 0.215) @ S(math.sqrt(sq), math.sqrt(sq), 1 / sq)
    hs = g('headsq', 1.0)
    head = nk @ T(*g('headoff', (0, 0, 0))) @ euler(*g('head', (0, 0, 0))) @ T(0, 0, 0.215) @ S(1 / math.sqrt(hs), 1 / math.sqrt(hs), hs)
    r = dict(root=root, body=body, head=head, world=np.eye(4))
    for i, sx in enumerate((-1, 1)):
        key = 'hl' if i == 0 else 'hr'
        base = r[g(key + 'space', 'root')]
        r[key] = base @ T(*g(key, (sx * 0.285, -0.02, 0.30))) @ euler(*g(key + 'r', (0, 0, -sx * 8)))
        k2 = 'fl' if i == 0 else 'fr'
        base = r[g(k2 + 'space', 'root')]
        r[k2] = base @ T(*g(k2, (sx * 0.105, 0, 0))) @ euler(*g(k2 + 'r', (0, 0, 0)))
    return r


class Loop:
    """Lopen over een pad. s(t) = afgelegde weg. De voeten staan echt stil op de grond en laten afdrukken achter."""

    def __init__(self, pad, s, L=0.29, lift=0.085, breed=0.105, zak=0.035, stand=0.62, bob=0.020, zwaai=1.0, h=hoogte):
        self.pad, self.s, self.L, self.lift, self.breed, self.zak, self.stand = pad, s, L, lift, breed, zak, stand
        self.bob, self.zwaai, self.h = bob, zwaai, h

    def _p(self, s):
        x, y = self.pad(s)
        x2, y2 = self.pad(s + 0.02)
        x1, y1 = self.pad(s - 0.02)
        yaw = math.degrees(math.atan2(x2 - x1, -(y2 - y1)))       # 0 = kijkt naar -y
        return x, y, yaw

    def _plant(self, i, n):
        """plek van voet i (0 = links) bij stap n"""
        off = 0.0 if i == 0 else 0.5
        s = (n + self.stand / 2 - off) * 2 * self.L
        x, y, yaw = self._p(s)
        sx = -1 if i == 0 else 1
        a = math.radians(yaw)
        x += math.cos(a) * sx * self.breed
        y += math.sin(a) * sx * self.breed
        return np.array([x, y, float(self.h(x, y)) - self.zak]), yaw, s

    def __call__(self, t):
        s = self.s(t)
        x, y, yaw = self._p(s)
        ph = s / (2 * self.L)
        out = dict(yaw=yaw, flspace='world', frspace='world')
        hz = []
        for i, k in enumerate(('fl', 'fr')):
            c = ph + (0.0 if i == 0 else 0.5)
            n = math.floor(c)
            f = c - n
            a, ya, _ = self._plant(i, n)
            if f < self.stand:
                p, yw, pit = a, ya, 0.0
                e = f / self.stand
                if e > 0.80:
                    pit = 16 * ((e - 0.80) / 0.20) ** 2
            else:
                b, yb, _ = self._plant(i, n + 1)
                u = (f - self.stand) / (1 - self.stand)
                e = _io(u)
                p = a + (b - a) * e
                p[2] += self.lift * math.sin(math.pi * u) ** 0.9 + 0.02 * math.sin(math.pi * u)
                yw = ya + (yb - ya) * e
                pit = 16 * (1 - u) ** 2 + 30 * math.sin(math.pi * u) * (1 - u) - 16 * math.sin(math.pi * u) * u
            out[k] = tuple(p)
            out[k + 'r'] = (pit, yw, 0)
            hz.append(p[2])
        w = 2 * math.pi * ph
        z = float(self.h(x, y)) - self.zak
        out['pos'] = (x, y, z)
        # links staat op de grond rond f = stand/2
        st = math.cos(w - math.pi * self.stand)
        out['off'] = (-0.022 * st, 0, self.bob * math.cos(2 * (w - math.pi * self.stand)) - 0.004)
        out['lean'] = (4, 5 * math.sin(w - math.pi * self.stand), -3.0 * st)
        out['head'] = (-2, -4 * math.sin(w - math.pi * self.stand), 2.2 * st + 1.2 * math.sin(2 * w))
        sw = math.sin(w - math.pi * self.stand + 0.25) * self.zwaai
        for i, k in enumerate(('hl', 'hr')):
            sx = -1 if i == 0 else 1
            q = sw * (1 if i == 0 else -1)
            out[k] = (sx * (0.285 - 0.02 * abs(q)), -0.02 - 0.12 * q, 0.305 + 0.035 * q * q + 0.02 * q)
            out[k + 'r'] = (-32 * q, 0, -sx * 9)
        return out

    def afdrukken(self, t0, t1, achter=24):
        """[(x, y, yaw, tijd)] van alle stappen; oude stappen hebben een tijd ver voor t0"""
        ts = np.linspace(t0, t1, 600)
        ss = np.array([self.s(t) for t in ts])
        res = []
        for i in (0, 1):
            off = 0.0 if i == 0 else 0.5
            c0 = ss[0] / (2 * self.L) + off
            c1 = ss[-1] / (2 * self.L) + off
            for n in range(math.floor(c0) - achter, math.floor(c1) + 1):
                p, yaw, _ = self._plant(i, n)
                sp = (n - off) * 2 * self.L         # weg op het moment van neerzetten
                t = -99.0 if sp <= ss[0] else float(np.interp(sp, ss, ts))
                res.append((p[0], p[1], yaw, t))
        return res


def _io(x):
    return x * x * (3 - 2 * x)


def stopweg(n, L=0.29):
    """afstand waarbij beide voeten netjes op de grond staan"""
    return (n * 0.5 + 0.06) * 2 * L


def zit(p=None):
    """zithouding: billen in de sneeuw, benen naar voren"""
    q = dict(off=(0, 0.02, -0.165), lean=(-9, 0, 0), fl=(-0.150, -0.330, 0.012), fr=(0.155, -0.320, 0.012),
             flr=(-30, -24, 0), frr=(-27, 26, 0), hl=(-0.275, -0.10, 0.115), hr=(0.275, -0.10, 0.115), head=(7, 0, 0))
    q.update(p or {})
    return q


def meng(a, b, w):
    """twee houdingen mengen"""
    if w <= 0:
        return dict(a)
    if w >= 1:
        return dict(b)
    std = dict(pos=(0, 0, 0), yaw=0.0, off=(0, 0, 0), lean=(0, 0, 0), head=(0, 0, 0), headoff=(0, 0, 0), squash=1.0, headsq=1.0,
               hl=(-0.285, -0.02, 0.30), hr=(0.285, -0.02, 0.30), hlr=(0, 0, 8), hrr=(0, 0, -8), fl=(-0.105, 0, 0), fr=(0.105, 0, 0), flr=(0, 0, 0), frr=(0, 0, 0),
               hlelb=(-0.4, 0.35, -0.8), hrelb=(0.4, 0.35, -0.8))
    out = {}
    for k in set(a) | set(b):
        if k.endswith('space'):
            out[k] = a.get(k) if k in a else b[k]
            continue
        va, vb = a.get(k, std.get(k)), b.get(k, std.get(k))
        va, vb = np.asarray(va, float), np.asarray(vb, float)
        r = va + (vb - va) * w
        out[k] = float(r) if r.ndim == 0 else tuple(r)
    return out
