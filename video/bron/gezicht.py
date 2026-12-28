"""Tekent het schermgezicht en het batterij-scherm van het robotje als losse plaatjes per frame."""
import math
import os
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HIER = os.path.dirname(os.path.abspath(__file__))
FW, FH = 512, 340
BW, BH = 400, 236
_y, _x = np.mgrid[0:FH, 0:FW].astype('f')
_fonts = {}


def font(name, size):
    k = (name, size)
    if k not in _fonts:
        _fonts[k] = ImageFont.truetype(os.path.join(HIER, 'fonts', name + '.ttf'), size)
    return _fonts[k]


def _rbox(px, py, hw, hh, r):
    qx = np.abs(px) - hw + r
    qy = np.abs(py) - hh + r
    return np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r


def _boog(px, py, R, th, ap):
    """afstand tot een boogje (open kant beneden) met ronde uiteinden"""
    a = np.arctan2(np.abs(px), -py)
    ex, ey = R * math.sin(ap), -R * math.cos(ap)
    return np.where(a < ap, np.abs(np.hypot(px, py) - R), np.hypot(np.abs(px) - ex, py - ey)) - th


def _aa(d, w=1.1):
    return np.clip(0.5 - d / (2 * w), 0, 1)


CYAAN = np.array([70, 225, 255], 'f')
KERN = np.array([205, 252, 255], 'f')


def teken_gezicht(p):
    """p: look=(x,y) | knip 0..1 | blij 0..1 | sip 0..1 | moe 0..1 (oogleden) | groot (1.0) | kwaad 0..1
       aan 0..1 (helderheid) | uit 0..1 (scherm klapt dicht als oude tv) | blos 0..1 | traan 0..1 | scheef | kleur"""
    g = p.get
    lx, ly = g('look', (0, 0))
    out = np.zeros((FH, FW, 3), 'f')
    aan = g('aan', 1.0)
    uit = g('uit', 0.0)
    kleur = np.array(g('kleur', CYAAN), 'f')
    kern = np.array(g('kern', KERN), 'f')
    masks = np.zeros((FH, FW), 'f')
    cxs = []
    for i, sx in enumerate((-1, 1)):
        gr = g('groot', 1.0) * (1 + g('grootLR', (0, 0))[i])
        w = 47 * (0.6 + 0.4 * gr) * (1 + 0.05 * lx * sx)
        h = 66 * gr * (1 + 0.05 * lx * sx)
        cx = FW / 2 + sx * 104 + lx * 46
        cy = FH / 2 - 2 - ly * 40
        cxs.append((cx, cy, w, h))
        kn = min(1.0, g('knip', 0.0) + (g('knipLR', (0, 0))[i]))
        hh = h * (1 - 0.93 * kn)
        ww = w * (1 + 0.16 * kn)
        if uit > 0:
            a = min(1, uit / 0.45)
            b = max(0, (uit - 0.45) / 0.55)
            hh = max(2.6, hh * (1 - a) ** 1.6)
            ww = max(0.0, ww * (1 + 0.35 * a) * (1 - b) ** 1.3)
        if ww < 0.8:
            continue
        ang = math.radians(g('scheef', 0.0) * sx)
        px = (_x - cx) * math.cos(ang) + (_y - cy) * math.sin(ang)
        py = -(_x - cx) * math.sin(ang) + (_y - cy) * math.cos(ang)
        d = _rbox(px, py, ww, hh, min(ww, hh) * 0.92)
        bl = g('blij', 0.0)
        if bl > 0.004 and uit <= 0:          # oog vervormt vloeiend naar een blij boogje
            d = d * (1 - bl) + _boog(px, py - ww * 0.50, ww * 1.02, ww * 0.30, 1.25) * bl
        m = _aa(d)
        # bovenooglid
        moe, sip, kwaad = g('moe', 0.0), g('sip', 0.0), g('kwaad', 0.0)
        cut = max(moe * 0.95, sip * 0.42, kwaad * 0.42)
        if cut > 0.004 and uit <= 0:
            slope = (-0.42 * sip + 0.50 * kwaad) * sx
            line = -hh + cut * 2 * hh + slope * px * -1.0
            m = m * _aa(line - py, 1.3)
        masks = np.maximum(masks, m)
    soft = cv2.GaussianBlur(masks, (0, 0), 9)
    soft2 = cv2.GaussianBlur(masks, (0, 0), 26)
    inner = cv2.GaussianBlur(masks, (0, 0), 7) * masks
    inner = np.clip((inner - 0.45) / 0.55, 0, 1)
    out += masks[..., None] * (kleur * (1 - inner[..., None]) + kern * inner[..., None])
    out += (soft[..., None] * 0.20 + soft2[..., None] * 0.12) * kleur * (1 - masks[..., None])
    bs = g('blos', 0.0)
    if bs > 0:
        for sx in (-1, 1):
            cx = FW / 2 + sx * 178 + lx * 40
            cy = FH / 2 + 66 - ly * 30
            d = np.hypot((_x - cx) / 1.6, _y - cy)
            out += (np.exp(-(d / 17) ** 2) * bs)[..., None] * np.array([255, 70, 90], 'f')
    tr = g('traan', 0.0)
    if tr > 0:
        cx, cy, w, h = cxs[1]
        ty = cy + h * 0.75 + tr * 95
        d = np.hypot(_x - (cx + 6), np.where(_y < ty, (_y - ty) * 0.62, _y - ty)) - 13
        t = _aa(d) * min(1, tr * 6) * min(1, (1 - tr) * 5)
        out = out * (1 - t[..., None]) + t[..., None] * np.array([150, 215, 255], 'f')
    ex = g('extra', None)
    if ex is not None:
        out = ex(out)
    # lcd-lijntjes
    scan = 0.90 + 0.10 * np.cos(_y * 2 * math.pi / 5.0)
    out = out * scan[..., None] * aan
    # heel zwakke gloed van het scherm zelf
    out += np.array([3, 9, 13], 'f') * aan * (1 - uit * 0.7)
    return np.clip(out, 0, 255).astype('uint8')


ROOD, GROEN, GOUD = (255, 38, 30), (70, 255, 135), (255, 196, 60)


def teken_batterij(txt, vul=0.03, kleur=ROOD, aan=1.0, bliksem=0.0, tel=0.0):
    """Batterij-icoon links, percentage rechts."""
    sc = 2
    im = Image.new('RGB', (BW * sc, BH * sc), (0, 0, 0))
    d = ImageDraw.Draw(im)
    c = tuple(int(v) for v in kleur)
    x0, y0, x1, y1 = 30, 48, 112, 204
    d.rounded_rectangle([(x0 + 22) * sc, 28 * sc, (x1 - 22) * sc, 56 * sc], 7 * sc, fill=c)
    d.rounded_rectangle([x0 * sc, y0 * sc, x1 * sc, y1 * sc], 17 * sc, fill=(0, 0, 0), outline=c, width=11 * sc)
    if vul > 0:
        ih = (y1 - y0 - 40) * max(0.0, min(1.0, vul))
        ih = max(ih, 13)
        d.rounded_rectangle([(x0 + 20) * sc, (y1 - 20 - ih) * sc, (x1 - 20) * sc, (y1 - 20) * sc], 6 * sc, fill=c)
    n = len(txt)
    size = {1: 170, 2: 158, 3: 124, 4: 96}.get(n, 90)
    f = font('Fredoka-Bold', size * sc)
    bb = d.textbbox((0, 0), txt, font=f)
    cx, cy = 258, 122
    d.text((cx * sc - (bb[0] + bb[2]) / 2, cy * sc - (bb[1] + bb[3]) / 2), txt, font=f, fill=c)
    a = np.asarray(im.resize((BW, BH), Image.LANCZOS)).astype('f')
    if bliksem > 0:
        pts = np.array([(80, 78), (54, 134), (73, 134), (62, 178), (93, 118), (73, 118)], 'f')
        m = np.zeros((BH, BW), 'uint8')
        cv2.fillPoly(m, [(pts * 16).astype('i')], 255, cv2.LINE_AA, 4)
        a = np.maximum(a, m[..., None].astype('f') / 255 * 255 * bliksem)
    g = cv2.GaussianBlur(a, (0, 0), 7)
    a = a + g * 0.35
    y = np.arange(BH)[:, None, None]
    a = a * (0.92 + 0.08 * np.cos(y * 2 * math.pi / 5)) * aan
    a += np.array([5, 4, 5]) * aan
    return np.clip(a, 0, 255).astype('uint8')


def schrijf(pad, arr):
    cv2.imwrite(pad, arr[..., ::-1], [cv2.IMWRITE_PNG_COMPRESSION, 1])


def koppel(mat, map_, prefix, f0, f1):
    """Zet een reeks plaatjes als scherm-textuur op een materiaal."""
    import bpy
    img = bpy.data.images.load(os.path.join(map_, f'{prefix}{f0:04d}.png'))
    n = mat.node_tree.nodes['beeld']
    n.image = img
    if f1 > f0:
        img.source = 'SEQUENCE'
        n.image_user.frame_start = f0
        n.image_user.frame_offset = f0 - 1
        n.image_user.frame_duration = f1 - f0 + 1
        n.image_user.use_auto_refresh = True


if __name__ == '__main__':
    import sys
    rows = []
    tests = [dict(), dict(blij=1.0, blos=1), dict(sip=1), dict(moe=0.45), dict(groot=1.25), dict(knip=1),
             dict(blij=0.5), dict(uit=0.3), dict(uit=0.6), dict(look=(0.8, 0.5)), dict(sip=1, traan=0.4), dict(kwaad=1)]
    ims = [cv2.resize(teken_gezicht(p), (384, 255)) for p in tests]
    b = [teken_batterij('3%'), teken_batterij('1%', .01), teken_batterij('0%', 0), teken_batterij('48%', .48, GROEN, bliksem=1), teken_batterij('100%', 1, GROEN), teken_batterij('100%', 1, GOUD)]
    b = [cv2.resize(x, (384, 226)) for x in b]
    sheet = np.vstack([np.hstack(ims[i:i + 6]) for i in (0, 6)] + [np.hstack(b)])
    cv2.imwrite(sys.argv[1], sheet[..., ::-1])
