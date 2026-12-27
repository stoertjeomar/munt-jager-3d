"""Het verhaal: elk shot met camera, spel, licht en effecten. Alleen wiskunde (geen Blender)."""
import math
import os
import cv2
import numpy as np
from kern import *
from terrein import hoogte, krater, HEUVEL
from houding import fk, Loop, stopweg, zit, meng

ROOD, GROEN, GOUD = (255, 38, 30), (70, 255, 135), (255, 196, 60)
WARM = (1.0, 0.56, 0.20)
NEON = (0.14, 1.0, 0.42)
PAAL_Z = float(hoogte(*HEUVEL)) - 0.06
BORD = np.array([HEUVEL[0], HEUVEL[1] - 0.45, PAAL_Z + 2.95])

# plekken van de stilgevallen robots: (soort, x, y, draaiing, kantel)
VRIENDEN = [(0, 1.55, 2.3, 150, (0, 0)), (1, -2.05, 5.2, 205, (-4, 3)), (2, 3.1, 8.2, 170, (3, 0)), (0, -3.6, 10.5, 215, (0, -5)),
            (1, 4.9, 14.0, 165, (0, 4)), (2, -5.4, 16.5, 200, (4, 0)), (0, 2.4, -3.0, 160, (0, 3)), (1, -2.9, -2.4, 215, (3, 0)),
            (2, 5.8, 4.2, 180, (0, 0)), (0, -6.3, 5.6, 170, (0, 6)), (1, 6.9, 20.0, 190, (0, 0)), (0, -7.8, 22.0, 185, (2, -3))]


def grond_z(x, y):
    return float(hoogte(x, y)) - 0.035


def knipper(t, tijden, duur=0.16):
    """oogknippers op vaste tijden"""
    k = 0.0
    for a in tijden:
        u = (t - a) / duur
        if 0 < u < 1:
            k = max(k, math.sin(math.pi * u) ** 0.6)
    return k


def puls(t, tijden, duur=0.22):
    k = 0.0
    for a in tijden:
        if 0 <= t - a < duur:
            k = max(k, 1 - (t - a) / duur)
    return k


class Shot:
    naam, duur, t_offset = '', 2.0, 0.0
    sjaal_robot, sjaal_ster, sneeuw_robot = True, False, 0.0
    robot_kleur, paal_lamp, glans = 'teal', 1.0, 1.0

    @property
    def frames(self):
        return int(round(self.duur * FPS))

    def robot(self, t): return None
    def ster(self, t): return None
    def paal(self, t): return None
    def stekker(self, t): return None
    def paalbeeld(self, t): return dict(txt='100%', vul=1.0, kleur=GROEN)
    def gezicht(self, t): return {}
    def batterij(self, t): return dict(txt='3%', vul=0.03, kleur=ROOD)
    def lampje(self, t): return 0.35 + 2.2 * (0.5 + 0.5 * math.sin(t * 7.0)) ** 3
    def grond(self): return dict()
    def lampen(self): return []
    def bouw(self, ctx, W, M): pass
    def wind(self, t): return np.array([0.30, 0.10, 0.0]) * (1 + 0.5 * noise1(t * 1.3, 5))
    def lichten(self, t): return []
    def sprites(self, t): return []
    def sneeuw(self, t): return dict(n=900)
    def achter(self, img, mask, cam, t): pass
    def tekst(self, o, t, taal): return o

    def stemming(self, t):
        return dict(horizon=(0.024, 0.052, 0.120), zenit=(0.004, 0.011, 0.040), amb=1.25, maan=0.55, maanrichting=(0.45, 0.75, 0.55),
                    zichtafstand=80.0, sterren=dict(licht=1.0))

    def kleur(self, t):
        return dict(ev=1.1, gloed=0.10)

    # hulpjes
    def ster_licht(self, t, halo=0.34):
        s = self.ster(t)
        if s is None:
            return []
        return [(pt(s['m'], (0, -0.02, 0)), WARM, s.get('kracht', 1.0) * 1.0, halo)]

    def paal_licht(self, t, halo=0.9):
        p = self.paal(t)
        return [] if p is None else [(BORD, NEON, 2.2 * p, halo)]


# ------------------------------------------------------------------ tekst
_tf = {}


def tekstlaag(o, regels, a=1.0, y=0.17, grootte=84, font='Montserrat-Black', schaal=1.0, kleur=(1, 1, 1), accent=None):
    """vette TikTok-tekst met zachte schaduw. regels: lijst van [(woord, kleur), ...]"""
    from PIL import Image, ImageDraw
    import gezicht as G
    if a <= 0.003:
        return o
    H, W = o.shape[:2]
    k = H / 1920 * schaal
    f = G.font(font, max(8, int(round(grootte * k))))
    im = Image.new('L', (W, H), 0)
    kl = Image.new('RGB', (W, H), (255, 255, 255))
    d, dk = ImageDraw.Draw(im), ImageDraw.Draw(kl)
    yy = y * H
    for r in regels:
        r = r if isinstance(r, list) else [(r, None)]
        w = sum(d.textlength(s, font=f) for s, _ in r)
        x = (W - w) / 2
        for s, c in r:
            c = c or kleur
            d.text((x, yy), s, font=f, fill=255)
            dk.text((x, yy), s, font=f, fill=tuple(int(v * 255) for v in c), stroke_width=int(3 * k), stroke_fill=tuple(int(v * 255) for v in c))
            x += d.textlength(s, font=f)
        yy += grootte * 1.16 * k
    m = np.asarray(im, 'f') / 255
    c = np.asarray(kl, 'f') / 255
    sh = cv2.GaussianBlur(np.roll(m, int(5 * k), 0), (0, 0), 9 * k)
    sh = np.maximum(sh * 0.95, cv2.GaussianBlur(cv2.dilate(m, np.ones((int(7 * k) | 1,) * 2)), (0, 0), 2.2 * k) * 0.80)
    o = o * (1 - np.clip(sh, 0, 1)[..., None] * a)
    return o * (1 - m[..., None] * a) + c * m[..., None] * a


# =================================================================== 1. nog 3 procent
class S01(Shot):
    """HOOK: rood knipperende batterij, dan omhoog naar zijn vermoeide gezicht. Hij ziet iets."""
    naam, duur = 'S01', 2.7
    piep = (0.10, 0.52, 0.94)

    def robot(self, t):
        z = grond_z(0, -1)
        adem = math.sin(t * 5.2)
        ril = 0.6 * math.sin(t * 43) * K((0, 0.6), (1.4, 1.0), (1.9, 0))(t)
        hp = K((0, 14), (1.35, 13), (1.75, 9), (2.05, -13, 'back'), (2.7, -11))(t)
        return dict(pos=(0, -1, z), yaw=180, off=(0, 0, -0.006 + 0.004 * adem), lean=(5 - 7 * EASE['io'](clamp((t - 1.75) / 0.3)), 0, ril * 0.6),
                    head=(hp, ril * 0.9, 4 - 4 * EASE['io'](clamp((t - 1.7) / 0.3)) + ril), squash=1 + 0.006 * adem + 0.03 * puls(t, (1.85,), 0.3),
                    hl=(-0.262, -0.06, 0.285), hr=(0.262, -0.06, 0.285))

    def gezicht(self, t):
        moe = K((0, 0.52), (1.5, 0.50), (1.72, 0.62), (1.95, 0.0, 'out'))(t)
        return dict(moe=moe, knip=knipper(t, (1.52, 2.26)), groot=K((0, 0.96), (1.8, 0.94), (2.02, 1.24, 'back'), (2.7, 1.18))(t),
                    look=(0, K((0, -0.25), (1.7, -0.25), (2.0, 0.34, 'back'), (2.7, 0.36))(t)))

    def batterij(self, t):
        b = puls(t, self.piep, 0.40)
        return dict(txt='3%', vul=0.03, kleur=ROOD, aan=0.42 + 0.95 * b if t < 1.3 else 0.8)

    def grond(self):
        l = Loop(lambda s: (0, s - 1.0), lambda t: 0.0)
        return dict(midden=(0, -1.6), r=(1.6, 2.2), n=(420, 460), stappen=[(x, y, w, -99) for x, y, w, _ in l.afdrukken(0, 1, 26)])

    def camera(self, t):
        z = grond_z(0, -1)
        u = EASE['io2'](clamp((t - 0.98) / 0.52))
        a = np.array([0.035 - 0.02 * t, -0.26 - 0.035 * t, z + 0.425])
        b = np.array([0.05 - 0.05 * (t - 1.5), 0.64 - 0.10 * (t - 1.5), z + 0.83])
        d = np.array([0.0, -0.83, z + 0.412])
        g = np.array([0.0, -0.80, z + 0.872])
        h = handheld(t, 0.006, 0.9, 3)
        return dict(oog=a + (b - a) * u + h, doel=d + (g - d) * u + h * 0.4, lens=48, f=lerp(5.0, 3.2, u), scherp=(0, -0.79, z + 0.6), rol=lerp(-2.0, 0, u))

    def lampen(self):
        z = grond_z(0, -1)
        return [('sleutel', 'AREA', 1.2, (0.62, 0.78, 1.0), lambda t: ((-1.5, 0.5, z + 1.9), (0, -1, z + 0.6), 15.0)),
                ('groen', 'AREA', 0.8, (0.25, 1.0, 0.52), lambda t: ((0.7, 1.3, z + 2.0), (0, -1, z + 0.8), 11.0 * EASE['io'](clamp((t - 1.70) / 0.35)))),
                ('rood', 'POINT', 0.06, (1.0, 0.10, 0.06), lambda t: ((0, -0.72, z + 0.40), None, 0.22 * (0.3 + self.batterij(t)['aan']) * (t < 1.5)))]

    def sneeuw(self, t):
        return dict(n=700, r=0.0042, doos=(4, 6, 4), val=0.55, ver=6)

    def kleur(self, t):
        return dict(ev=1.35, gloed=0.12)

    def tekst(self, o, t, taal):
        a = clamp((2.62 - t) / 0.12)
        p = EASE['back'](clamp((t + 0.05) / 0.24))
        r = {'nl': ["Hij heeft nog maar", [("3%", (1, 0.20, 0.16)), (" batterij...", None)]],
             'en': ["He only has", [("3%", (1, 0.20, 0.16)), (" battery left...", None)]]}[taal]
        return tekstlaag(o, r, a, 0.134, 76, schaal=0.90 + 0.10 * p)


# =================================================================== 2. daar is de lader!
class S02(Shot):
    """Van achteren: ver boven op de heuvel staat het laatste licht. Sprongetje van blijdschap, en gaan!"""
    naam, duur = 'S02', 2.75

    def __init__(self):
        self.loop = Loop(lambda s: (0, s - 1.0), lambda t: stopweg(0) + 0.78 * max(0.0, t - 1.30) ** 1.25)

    def robot(self, t):
        p = self.loop(t)
        z = grond_z(0, -1)
        # hupje: door de knieen, omhoog, landen
        y = K((0, 0), (0.16, 0), (0.34, -0.065, 'io'), (0.56, 0.17, 'out'), (0.76, 0.0, 'in'), (0.86, -0.05, 'out'), (1.05, 0, 'io'))(t)
        sq = K((0, 1), (0.16, 1), (0.34, 0.86), (0.50, 1.13), (0.66, 1.0), (0.80, 0.86), (1.05, 1.03), (1.2, 1))(t)
        arm = K((0, 0), (0.22, -0.12), (0.60, 1, 'zacht'), (1.12, 1), (1.42, 0, 'io'))(t)
        hup = max(0, y)
        if t < 1.30:
            p = dict(p)
            for k in ('fl', 'fr'):
                f = p[k]
                p[k] = (f[0], f[1], f[2] + hup * 0.95)
                p[k + 'r'] = (22 * clamp(hup / 0.1), 180, 0)
        p['pos'] = (p['pos'][0], p['pos'][1], p['pos'][2] + y)
        p['squash'] = sq
        for i, k in enumerate(('hl', 'hr')):
            sx = -1 if i == 0 else 1
            w = 0.03 * math.sin(t * 26 + i) * clamp(arm)
            up = np.array([sx * 0.34 + w, -0.05, 0.80])
            p[k] = tuple(np.array(p[k]) * (1 - arm) + up * arm)
            p[k + 'r'] = tuple(np.array(p[k + 'r']) * (1 - arm) + np.array([0, 0, sx * 165]) * arm)
            p[k + 'elb'] = (sx * 1.0, 0.1, -0.35)
        h = K((0, -9), (0.34, -4), (0.56, -17), (1.2, -12), (1.6, -5))(t)
        p['head'] = (h, p['head'][1], p['head'][2] + 3 * math.sin(t * 9) * arm)
        return p

    def batterij(self, t): return dict(txt='3%', vul=0.03, kleur=ROOD)
    def paal(self, t): return 1.0 + 0.10 * math.sin(t * 31) * (noise1(t * 7, 3) > 0.45)

    def grond(self):
        return dict(midden=(0, -1.3), r=(1.7, 3.6), n=(420, 640), stappen=[(x, y, w, -99 if q < 0 else 1 + q * FPS) for x, y, w, q in self.loop.afdrukken(0, self.duur, 30)])

    def bouw(self, ctx, W, M):
        ms = W.bevroren(ctx.work)
        for i, (k, x, y, r, kt) in enumerate(VRIENDEN):
            if y > 0:
                W.zet(ms[k], f'vr{i}', x, y, r, kt)

    def camera(self, t):
        z = grond_z(0, -1)
        u = EASE['io'](clamp(t / self.duur))
        h = handheld(t, 0.022, 0.5, 9)
        oog = np.array([-0.52 + 0.16 * u, -4.55 + 0.35 * u, z + 0.98 + 0.42 * u]) + h
        return dict(oog=oog, doel=np.array([0.05, 12, z + 1.62 + 0.55 * u]) + h, lens=33, f=4.0, scherp=(0, -0.7, z + 0.7))

    def stemming(self, t):
        s = super().stemming(t)
        s.update(zichtafstand=95.0, maanrichting=(-0.55, 0.65, 0.50), maan=0.62)
        return s

    def lampen(self):
        z = grond_z(0, -1)
        return [('sleutel', 'AREA', 1.6, (0.60, 0.76, 1.0), lambda t: ((2.0, -3.2, z + 2.2), (0, -0.6, z + 0.6), 16.0)),
                ('groenrand', 'AREA', 1.4, (0.20, 1.0, 0.48), lambda t: ((-0.4, 4.2, z + 3.6), (0, -0.7, z + 0.7), 24.0))]

    def lichten(self, t): return self.paal_licht(t, 1.5)
    def kleur(self, t): return dict(ev=1.35, gloed=0.13)
    def sneeuw(self, t): return dict(n=1500, r=0.0075, doos=(10, 16, 10), val=0.8, ver=16)


# ------------------------------------------------------------------ spelhulpjes
def lok(p, w):
    """wereldpunt -> root-coordinaten van houding p"""
    return (np.linalg.inv(fk(p)['root']) @ np.array([*w, 1.0]))[:3]


def vast(p, C, w=1.0, breed=0.175, laag=-0.045, diep=0.03, pols=-76):
    """handen aan weerszijden van punt C (wereld)"""
    if w <= 0:
        return p
    R = fk(p)['root'][:3, :3]
    for i, k in enumerate(('hl', 'hr')):
        sx = -1 if i == 0 else 1
        doel = lok(p, np.asarray(C) + R @ np.array([sx * breed, diep, laag]))
        nu = np.asarray(p.get(k, (sx * 0.285, -0.02, 0.30)), float)
        p[k] = tuple(nu + (doel - nu) * w)
        r0 = np.asarray(p.get(k + 'r', (0, 0, -sx * 8)), float)
        p[k + 'r'] = tuple(r0 + (np.array([pols, -sx * 22, 0]) - r0) * w)
        p[k + 'elb'] = (sx * 0.9, 0.25, -0.6)
    return p


def schok(t, t0, amp, duur=0.5, seed=1):
    """camerabeving"""
    u = t - t0
    if u < 0:
        return np.zeros(3)
    a = amp * math.exp(-u / (duur * 0.36))
    return a * np.array([noise1(t * 21, seed), noise1(t * 23, seed + 1), noise1(t * 25, seed + 2)])


def ei(t, a, b, e='io'):
    """0..1 tussen tijd a en b"""
    return EASE[e](clamp((t - a) / (b - a)))


_rg = np.random.default_rng(77)
KRAT = (-0.05, 8.95)
KZ = float(hoogte(*KRAT))
SZ = float(hoogte(0, 37.26)) - 0.035          # grond waar hij gaat zitten
ZIT = (0.0, 37.24, SZ)
FAKKEL = (1.0, 0.62, 0.24)


def zitten(t, extra=None):
    p = zit(dict(pos=ZIT, yaw=0.0))
    p['lean'] = (-7 + 0.5 * math.sin(t * 1.9), 0, 0)
    p.update(extra or {})
    return p


def lijn_deeltjes(kop, richting, L, n, r0, r1, kleur, sterk):
    """lichtstaart achter een vallende ster. Hoe dunner de staart, hoe dichter de deeltjes op elkaar:
    zo vloeien ze altijd in elkaar over. De helderheid is die van n gelijk verdeelde deeltjes."""
    stap = 0.30                                         # afstand tussen deeltjes, in keer de straal
    m = max(n, int(L * math.log(r0 / r1) / (r0 - r1) / stap))
    r = r0 * (r1 / r0) ** np.linspace(0, 1, m)          # meetkundige rij: afstand evenredig met de straal
    u = (r0 - r) / (r0 - r1)
    p = np.asarray(kop)[None] - np.asarray(richting)[None] * (u[:, None] * L)
    w = np.gradient(u) * n
    return p, r, np.asarray(kleur, 'f')[None] * (sterk * (1 - u) ** 2.2 * w)[:, None]


# =================================================================== 3. stilgevallen
class S03(Shot):
    """Naast het pad staat een robot die het niet haalde: 0%. Dan piept zijn eigen batterij: 2%."""
    naam, duur = 'S03', 3.05
    D = stopweg(4)
    PIEP = 1.86

    def __init__(self):
        D = self.D
        self.loop = Loop(lambda s: (-0.40, 1.02 + s), lambda t: 0.50 + (D - 0.50) * EASE['out'](clamp(t / 0.92)) + 1.35 * max(0.0, t - 2.42) ** 1.35)

    def robot(self, t):
        p = self.loop(t)
        stil = ei(t, 0.75, 1.0) * (1 - ei(t, 2.40, 2.55))
        for k in ('lean', 'head', 'off'):
            p[k] = tuple(np.array(p[k]) * (1 - stil))
        hy = K((0, 0), (0.55, 0), (0.88, -46, 'back'), (1.80, -44), (2.0, 0, 'out3'), (3, 0))(t)
        hp = K((0, -3), (0.88, -7), (1.30, -2), (1.82, -4), (2.0, 30, 'out3'), (2.24, 30), (2.40, -10, 'back'), (3, -6))(t)
        hr = K((0, 0), (0.95, 0), (1.20, 9), (1.55, -7), (1.82, 0))(t)
        p['head'] = (p['head'][0] + hp, p['head'][1] + hy, p['head'][2] + hr)
        p['lean'] = (p['lean'][0] + K((0, 0), (1.0, 0), (1.25, 4), (1.85, 2), (2.0, 7, 'out'), (2.4, 0), (2.7, 9))(t), p['lean'][1] - 10 * ei(t, 0.85, 1.15) * (1 - ei(t, 1.85, 2.0)), p['lean'][2])
        # tikt hem voorzichtig aan: tok tok
        a = K((0, 0), (1.02, 0), (1.24, 1, 'back'), (1.76, 1), (1.98, 0))(t)
        tik = 0.055 * (abs(math.sin((t - 1.28) * 13.5)) if 1.28 < t < 1.75 else 0)
        nu = np.array(p['hl'])
        p['hl'] = tuple(nu + (np.array([-0.40 - tik, -0.10, 0.585]) - nu) * a)
        p['hlr'] = tuple(np.array(p['hlr']) * (1 - a) + np.array([0, 0, 118]) * a)
        p['hlelb'] = (-0.3, 0.5, -0.9)
        sch = puls(t, (self.PIEP,), 0.34)
        p['squash'] = 1 + 0.07 * sch
        # handen omhoog van schrik
        s = ei(t, 1.90, 2.05, 'back') * (1 - ei(t, 2.40, 2.55))
        for k, sx in (('hl', -1), ('hr', 1)):
            nu = np.array(p[k])
            p[k] = tuple(nu + (np.array([sx * 0.31, -0.13, 0.40]) - nu) * s)
        return p

    def gezicht(self, t):
        return dict(look=(K((0, 0), (0.6, 0), (0.82, -0.85), (1.82, -0.8), (1.98, 0), (3, 0))(t), K((0, 0.1), (1.0, 0.0), (1.86, 0), (2.0, -0.75), (2.24, -0.75), (2.42, 0.35), (3, 0.3))(t)),
                    sip=ei(t, 0.95, 1.2) * 0.75 * (1 - ei(t, 1.86, 1.95)), groot=K((0, 1), (1.86, 1), (2.0, 1.30, 'back'), (3, 1.18))(t), knip=knipper(t, (0.70, 1.52, 2.30)))

    def batterij(self, t):
        b = puls(t, (self.PIEP, self.PIEP + 0.30, self.PIEP + 0.60), 0.27)
        return dict(txt='3%' if t < self.PIEP else '2%', vul=0.03, kleur=ROOD, aan=0.75 + 0.75 * b)

    def grond(self):
        eigen = [(x, y, w, -99 if q < 0 else 1 + q * FPS) for x, y, w, q in self.loop.afdrukken(0, self.duur, 22)]
        l2 = Loop(lambda s: (0.46, 2.52 + s), lambda t: 0.0)
        return dict(midden=(0, 2.6), r=(2.2, 2.6), n=(480, 540), stappen=eigen + [(x, y, w, -99) for x, y, w, _ in l2.afdrukken(0, 1, 18)])

    def bouw(self, ctx, W, M):
        import gezicht as G
        d = M.Robot('Dood', 'oranje', scarf=False, sneeuw=1.15)
        G.schrijf(ctx.work + '/df.png', G.teken_gezicht(dict(aan=0.0)))
        G.schrijf(ctx.work + '/db.png', G.teken_batterij('0%', 0.0, (150, 60, 55), aan=0.42))
        G.koppel(d.scr, ctx.work, 'd', 0, 0) if False else None
        import bpy
        d.scr.node_tree.nodes['beeld'].image = bpy.data.images.load(ctx.work + '/df.png')
        d.dsp.node_tree.nodes['beeld'].image = bpy.data.images.load(ctx.work + '/db.png')
        d.bulbmat.node_tree.nodes['sterkte'].outputs[0].default_value = 0.0
        z = grond_z(0.46, 2.52)

        def ps(t):
            w = 0.0
            for q in (1.36, 1.60):
                u = t - q
                if u > 0:
                    w += 2.6 * math.exp(-u * 7) * math.sin(u * 26)
            return dict(pos=(0.46, 2.52, z), yaw=170, head=(21, 5, 6 + w), lean=(7, 0, 2 + 0.3 * w), hl=(-0.27, -0.05, 0.27), hr=(0.27, -0.06, 0.27))
        d.bake(ctx.bk, ps, 0.0, ctx.F0, ctx.F1, lambda t: np.array([0.05, 0, 0]))
        ms = W.bevroren(ctx.work)
        for i, (k, x, y, r, kt) in enumerate(VRIENDEN):
            if y < 1.9:
                W.zet(ms[k], f'vr{i}', x, y, r, kt)
        W.zet(ms[1], 'vrx', -1.7, -4.6, 185, (2, 0))
        W.zet(ms[2], 'vry', 1.25, -7.5, 172, (0, 3))

    def camera(self, t):
        z = grond_z(0, 3)
        h = handheld(t, 0.016, 0.6, 21)
        u = ei(t, 0, self.duur)
        return dict(oog=np.array([-0.06 - 0.05 * u, 5.86 - 0.34 * u, z + 0.82]) + h, doel=np.array([0.02 - 0.04 * u, 2.3, z + 0.62]) + h * 0.6, lens=41, f=2.4, scherp=(0, 2.45, z + 0.7))

    def lampen(self):
        z = grond_z(0, 3)
        return [('sleutel', 'AREA', 1.4, (0.62, 0.78, 1.0), lambda t: ((-2.1, 4.6, z + 2.1), (0, 2.4, z + 0.6), 24.0)),
                ('groen', 'AREA', 1.6, (0.20, 1.0, 0.48), lambda t: ((1.3, 6.8, z + 3.0), (0, 2.4, z + 0.6), 16.0))]

    def kleur(self, t): return dict(ev=1.25, gloed=0.11)
    def sneeuw(self, t): return dict(n=1100, r=0.0060, doos=(6, 9, 6), val=0.7, ver=10)


# =================================================================== 4. de inslag
class S04(Shot):
    """Opeens valt er iets uit de lucht. BOEM. Hij vliegt achterover."""
    naam, duur = 'S04', 2.75
    TI = 1.22
    A = np.array([-2.6, 4.3, 8.6]) + np.array([0, 0, KZ])
    C = np.array([KRAT[0], KRAT[1], KZ + 0.02])

    def __init__(self):
        self.D = D = stopweg(5)
        self.loop = Loop(lambda s: (0, 6.10 + s), lambda t: D - 0.45 + 0.45 * EASE['out'](clamp(t / 0.80)))

    def _kop(self, t):
        u = (t - (self.TI - 0.30)) / 0.30
        return u, self.A + (self.C - self.A) * clamp(u, 0, 1)

    def robot(self, t):
        TI = self.TI
        y0 = 6.10 + self.D
        if t < TI:
            p = self.loop(t)
            k = ei(t, 0.50, 0.78, 'back')
            p['head'] = (p['head'][0] - 27 * k, p['head'][1] * (1 - k) + 14 * k, p['head'][2] * (1 - k))
            p['lean'] = (p['lean'][0] * (1 - k) - 5 * k, p['lean'][1] * (1 - k), p['lean'][2] * (1 - k))
            # bukken, vlak voor de klap
            b = ei(t, TI - 0.16, TI)
            p['squash'] = 1 - 0.10 * b
            for q, sx in (('hl', -1), ('hr', 1)):
                nu = np.array(p[q])
                p[q] = tuple(nu + (np.array([sx * 0.27, -0.20, 0.62]) - nu) * b)
            return p
        u = t - TI
        w = EASE['out'](clamp(u / 0.36))
        ys = y0 - 0.46 * w
        z = grond_z(0, ys)
        staan = dict(fl=(-0.105, 0, 0), fr=(0.105, 0, 0), hl=(-0.27, -0.20, 0.62), hr=(0.27, -0.20, 0.62), squash=0.90, head=(-20, 14, 0))
        zt = zit(dict(head=(2, 0, 0)))
        p = meng(staan, zt, w)
        hop = 0.27 * math.sin(math.pi * clamp(u / 0.40)) if u < 0.40 else 0.045 * abs(math.sin(math.pi * clamp((u - 0.40) / 0.20)))
        p['pos'] = (0, ys, z + hop)
        p['yaw'] = 180
        ln = K((0, 0), (0.18, -34, 'out'), (0.40, -17), (0.55, -3), (0.75, -9), (2, -8))(u)
        p['lean'] = (ln, 5 * math.exp(-u * 3) * math.sin(u * 11), 7 * math.exp(-u * 3.2) * math.sin(u * 13))
        p['squash'] = K((0, 0.9), (0.15, 1.12), (0.40, 1.0), (0.47, 0.80, 'out'), (0.68, 1.05), (0.85, 1))(u)
        # benen in de lucht
        bn = math.sin(math.pi * clamp(u / 0.52)) * 0.20
        for q, sx in (('fl', -1), ('fr', 1)):
            f = p[q]
            p[q] = (f[0], f[1], f[2] + bn * (1 + 0.15 * sx))
        ar = K((0, 0), (0.16, 1, 'out'), (0.42, 0.5), (0.60, 0))(u)
        for q, sx in (('hl', -1), ('hr', 1)):
            nu = np.array(p[q])
            p[q] = tuple(nu + (np.array([sx * 0.40, -0.06, 0.55]) - nu) * ar)
        plof = 0.86
        hp = K((0, -20), (0.20, 14), (0.42, -10), (0.50, 15, 'out'), (0.70, 0), (plof, 0), (plof + 0.05, 13, 'out'), (plof + 0.25, 5), (1.15, -4), (2, -5))(u)
        p['head'] = (hp, K((0, 14), (0.4, 0), (2, 0))(u), 8 * math.exp(-u * 3) * math.sin(u * 15))
        p['headsq'] = K((0, 1), (plof, 1), (plof + 0.05, 0.84, 'out'), (plof + 0.22, 1.05), (plof + 0.36, 1))(u)
        return p

    def gezicht(self, t):
        u = t - self.TI
        if u < 0:
            k = ei(t, 0.50, 0.70)
            return dict(groot=1 + 0.38 * k, look=(0.25 * k, 0.75 * k), knip=knipper(t, (0.30,)))
        dicht = 1.0 if u < 0.62 else 0.0
        return dict(knip=max(dicht, knipper(u, (0.86, 1.18, 1.36), 0.14)), blij=0.0, kwaad=0.0, groot=K((0, 1.1), (0.62, 1.0), (0.85, 1.15), (1.1, 1.0), (1.25, 1.32, 'back'))(u), scheef=6 if dicht else 0)

    def batterij(self, t): return dict(txt='2%', vul=0.02, kleur=ROOD)

    def grond(self):
        st = [(x, y, w, -99 if q < 0 else 1 + q * FPS) for x, y, w, q in self.loop.afdrukken(0, 1.0, 18)]
        g = dict(midden=(0, 7.9), r=(1.9, 2.4), n=(420, 520))
        return [dict(g, stappen=st, toon=lambda t: t < self.TI - 0.001, naam='voor'), dict(g, krat=KRAT, stappen=st, toon=lambda t: t >= self.TI - 0.001, naam='na')]

    def bouw(self, ctx, W, M):
        b = W.Brokken(120, (KRAT[0], KRAT[1], KZ + 0.05), self.TI, 3, 0.92)
        for f in range(ctx.F0 - 1, ctx.F1 + 2):
            b.bake(ctx.bk, f, max(0, (f - 1) / FPS))
        # sneeuwklodder valt op zijn hoofd
        kl = M.snow_cap('klodder', M.HEAD, 0, 0.11, M.bpy.data.materials['sneeuw'], 0.62, 5)
        T0 = self.TI + 0.86
        for f in range(ctx.F0 - 1, ctx.F1 + 2):
            t = max(0, (f - 1) / FPS)
            H = fk(self.robot(max(t, T0)))['head']
            m = H @ T(-0.03, 0.01, 0.004) if t >= T0 else T(0, 0, 0.5 * 9.0 * (T0 - t) ** 2 + 1.0 * (T0 - t)) @ H
            if T0 - t > 0.55:
                m = m @ S(0.001)
            ctx.bk.matrix(kl, f, m)
        ms = W.bevroren(ctx.work)
        W.zet(ms[1], 'vr1', -2.6, 5.9, 188, (0, 3))
        W.zet(ms[2], 'vr2', -4.4, 9.4, 175, (3, 0))

    def camera(self, t):
        z = grond_z(0, 7.6)
        s = schok(t, self.TI, 0.17, 0.75)
        h = handheld(t, 0.018, 0.7, 31)
        u = ei(t, 0.5, 1.1)
        return dict(oog=np.array([4.45, 7.70, z + 0.80]) + h + s * 0.6, doel=np.array([0, 7.98, z + 1.05 + 0.10 * u]) + h + s, lens=36, f=3.2, scherp=(0, 7.4, z + 0.6), rol=float(s[0] * 14))

    def lampen(self):
        z = grond_z(0, 7.6)

        def ins(t):
            u, k = self._kop(t)
            if u <= 1:
                e = 420 * clamp(u + 0.9, 0, 2) ** 3 / 8 * 2.2
                return (tuple(k + np.array([0.3, 0, 0.5])), None, e)
            v = t - self.TI
            return ((KRAT[0], KRAT[1], KZ + 0.42), None, 900 * math.exp(-v / 0.085) + 20 * (1 + 0.25 * noise1(t * 11, 2)))

        def hemel(t):
            # de lucht licht op als hij aankomt
            v = ei(t, 0.42, self.TI, 'in') * (1 if t < self.TI else math.exp(-(t - self.TI) / 0.12))
            return ((-1.5, 6.0, z + 5.5), (0, 7.4, z), 900.0 * v)
        return [('sleutel', 'AREA', 1.6, (0.62, 0.78, 1.0), lambda t: ((3.4, 5.2, z + 2.6), (0, 7.5, z + 0.5), 40.0)),
                ('inslag', 'POINT', 0.20, WARM, ins), ('hemel', 'AREA', 2.2, FAKKEL, hemel)]

    def lichten(self, t):
        u, k = self._kop(t)
        if u < 0:
            return []
        if u <= 1:
            return [(k, WARM, 5.0, 0.30)]
        v = t - self.TI
        return [((KRAT[0], KRAT[1], KZ + 0.30), WARM, 22 * math.exp(-v / 0.13) + 1.7, 0.50)]

    def sprites(self, t):
        out = []
        u, k = self._kop(t)
        d = (self.C - self.A) / np.linalg.norm(self.C - self.A)
        if -0.05 < u and t < self.TI + 0.30:
            f = 1.0 if u < 1 else math.exp(-(t - self.TI) / 0.09)
            p, r, c = lijn_deeltjes(k, d, 5.2 * clamp(u * 1.3, 0.1, 1), 90, 0.085, 0.008, (1.0, 0.66, 0.30), 5.0 * f)
            out.append(dict(p=p, r=r, kleur=c, dof=False, diep=True))
            if u < 1:
                out.append(dict(p=k[None], r=0.13, kleur=(9, 7.0, 4.2), dof=False))
        v = t - self.TI
        if v > 0:
            rg = np.random.default_rng(5)
            n = 150
            a = rg.uniform(0, 6.283, n)
            sp = rg.uniform(1.2, 6.5, n)
            el = rg.uniform(0.25, 1.45, n)
            vv = np.stack([np.cos(a) * np.cos(el), np.sin(a) * np.cos(el), np.sin(el)], 1) * sp[:, None]
            dr = 2.2

            def pos(q):
                return self.C + vv * (1 - np.exp(-dr * q)) / dr + np.array([0, 0, -1.6]) * q * q
            lev = rg.uniform(0.35, 1.3, n)
            fd = np.clip(1 - v / lev, 0, 1) ** 1.3 * (0.75 + 0.25 * np.sin(v * 40 + a * 7))
            out.append(dict(p=pos(v), p0=pos(max(0, v - 0.02)), r=0.011, kleur=np.array([[5.2, 2.7, 0.8]]) * fd[:, None], min_px=1.1, kruis=7, kruislicht=0.35))
            # stuifsneeuw
            n = 80
            a = rg.uniform(0, 6.283, n)
            q = rg.uniform(0.2, 1, n)
            R = 0.25 + 1.9 * q * (1 - math.exp(-v * 3.2))
            pz = KZ + 0.10 + (0.35 + 1.25 * (1 - q) * rg.uniform(0.3, 1, n)) * (1 - math.exp(-v * 3.0)) - 0.10 * v
            pp = np.stack([KRAT[0] + np.cos(a) * R, KRAT[1] + np.sin(a) * R, pz], 1)
            warm = math.exp(-v / 0.35)
            c = (np.array([0.10, 0.135, 0.21]) * 0.55 + np.array([1.2, 0.72, 0.32]) * warm * 0.42) * math.exp(-v / 0.85) * min(1, v / 0.05)
            out.append(dict(p=pp, r=0.16 + 0.55 * (1 - math.exp(-v * 2.4)) * (0.5 + 0.5 * q), kleur=np.tile(c, (n, 1)) * 0.30, zacht=1.9, dof=False, diep=False))
        return out

    def kleur(self, t):
        v = t - self.TI
        return dict(ev=1.15, gloed=0.13, flits=0.0 if v < -0.001 else 2.6 * math.exp(-v / 0.075))

    def sneeuw(self, t): return dict(n=1000, r=0.0068, doos=(8, 9, 8), val=0.7, ver=12)


# =================================================================== 5. twee oogjes
class S05(Shot):
    """In de krater ligt een babysterretje. Het robotje gluurt over de rand."""
    naam, duur = 'S05', 3.2
    STER = np.array([KRAT[0], KRAT[1] + 0.02, KZ - 0.30 + 0.175])
    SCH = 1.80

    def ster(self, t):
        s = self.SCH
        op = ei(t, 0.72, 0.92)
        kan = K((0, -30), (1.42, -30), (1.66, -50, 'back'), (s, -50), (s + 0.12, -22, 'out'), (3.2, -26))(t)
        hop = 0.10 * math.sin(math.pi * clamp((t - s) / 0.26)) if t > s else 0
        ril = 1.6 * math.sin(t * 47) * (1 if t < s else 0.5)
        sq = K((0, 1), (s - 0.08, 1), (s, 0.86), (s + 0.10, 1.14), (s + 0.28, 0.93), (s + 0.42, 1))(t)
        m = T(*self.STER) @ T(0, 0, hop) @ euler(kan, 180 + 8 * math.sin(t * 1.7), 9 + ril) @ S(1 / math.sqrt(sq), 1 / math.sqrt(sq), sq)
        k = 0.62 + 0.16 * noise1(t * 9, 4) + 0.35 * puls(t, (s,), 0.5)
        return dict(m=m, kracht=k, licht=30, hang=0.45 * (1 - ei(t, s - 0.1, s)) + 0.25 * ei(t, s + 0.4, s + 0.9), juich=puls(t, (s,), 0.6), ogen='dicht' if t < 0.76 else 'open',
                    knip=max(1 - op, knipper(t, (1.12, 1.30, 2.62))), oog=1.0 + 0.16 * ei(t, s, s + 0.1), blik=(0.1, K((0, 0), (1.35, 0), (1.55, 1.3), (s, 1.4), (s + 0.2, 0.9), (3.2, 0.9))(t)),
                    mond='open' if s <= t < s + 0.42 else 'lach' if t > s + 0.42 else '-', open=1.0)

    def robot(self, t):
        s = self.SCH
        z = grond_z(0, 7.98)
        d = K((0, -0.92), (0.35, -0.92), (0.78, -0.40, 'out'), (1.30, -0.30, 'io'), (s + 0.05, -0.30), (s + 0.19, -0.66, 'out'), (2.30, -0.64), (2.72, -0.30, 'io'), (3.2, -0.29))(t)
        ach = 0.19 * (1 - ei(t, 0.33, 0.50))         # wacht eerst iets verder achter de rand (anders steekt zijn hoofd door de sneeuw)
        return dict(pos=(-0.03, 7.98 - ach, z + d), yaw=180, lean=(9, 0, 0), head=(K((0, 6), (1.2, 10), (s, 14), (s + 0.12, -8, 'out'), (2.4, 4), (3.2, 12))(t), 0, K((0, 0), (1.36, 0), (1.62, 11, 'back'), (s, 11), (s + 0.12, 0), (2.7, 0), (3.0, -10, 'back'))(t)),
                    hl=(-0.25, -0.20, 0.50), hr=(0.25, -0.20, 0.50), squash=1 + 0.05 * math.sin(t * 5))

    def gezicht(self, t):
        s = self.SCH
        return dict(groot=K((0, 1.15), (1.3, 1.20), (s, 1.18), (s + 0.08, 1.42, 'out'), (2.4, 1.1), (3.2, 1.16))(t), look=(0, -0.55), knip=knipper(t, (1.02, 2.50, 2.86)))

    def batterij(self, t): return dict(txt='2%', vul=0.02, kleur=ROOD)
    def grond(self): return dict(midden=(KRAT[0], KRAT[1]), r=(1.5, 1.7), n=(520, 560), krat=KRAT)

    def camera(self, t):
        u = ei(t, 0, self.duur)
        h = handheld(t, 0.010, 0.6, 41)
        s = schok(t, self.SCH, 0.012, 0.3)
        return dict(oog=np.array([0.10 - 0.10 * u, KRAT[1] + 1.32 - 0.12 * u, KZ + 0.43]) + h + s, doel=np.array([-0.03, KRAT[1] - 0.42, KZ + 0.17]) + h * 0.4, lens=40, f=4.0,
                    scherp=tuple(self.STER + (np.array([0, 7.95, KZ + 0.4]) - self.STER) * K((0, 0.10), (0.5, 0.35), (1.0, 0.45), (3.2, 0.40))(t)))

    def lampen(self):
        z = KZ
        return [('sleutel', 'AREA', 1.2, (0.60, 0.77, 1.0), lambda t: ((-1.9, 9.6, z + 2.3), (0, 8.4, z + 0.2), 17.0)),
                ('rand', 'AREA', 1.2, (0.45, 0.70, 1.0), lambda t: ((1.4, 6.5, z + 2.0), (0, 8.0, z + 0.4), 22.0))]

    def lichten(self, t): return self.ster_licht(t, 0.26)

    def sprites(self, t):
        # damp uit de krater en laatste vonkjes
        rg = np.random.default_rng(9)
        n = 34
        ph = (rg.uniform(0, 1, n) + t * rg.uniform(0.22, 0.42, n)) % 1.0
        a = rg.uniform(0, 6.28, n)
        R = rg.uniform(0.05, 0.42, n)
        p = np.stack([KRAT[0] + np.cos(a) * R + 0.12 * ph * np.sin(a * 3 + t), KRAT[1] + np.sin(a) * R, KZ - 0.20 + ph * 0.95], 1)
        k = np.sin(np.pi * ph) ** 1.5
        vv = (rg.uniform(0, 1, 26) + t * 0.5) % 1
        b = rg.uniform(0, 6.28, 26)
        q = np.stack([KRAT[0] + np.cos(b) * (0.12 + 0.35 * vv), KRAT[1] + np.sin(b) * (0.12 + 0.35 * vv), KZ - 0.15 + vv * 0.8], 1)
        return [dict(p=p, r=0.10 + 0.13 * ph, kleur=np.array([[0.62, 0.42, 0.26]]) * (0.016 * k)[:, None], zacht=1.9, dof=False, diep=False),
                dict(p=q, r=0.0035, kleur=np.array([[4.0, 2.0, 0.6]]) * (np.sin(np.pi * vv) ** 2 * (1 - 0.6 * ei(t, 0, 2.5)))[:, None], min_px=0.9)]

    def kleur(self, t): return dict(ev=1.15, gloed=0.12)
    def sneeuw(self, t): return dict(n=600, r=0.0042, doos=(4, 6, 4), val=0.5, ver=6)


# =================================================================== 6a. het dooft
class S06(Shot):
    """Het sterretje rilt en dooft langzaam uit."""
    naam, duur = 'S06', 1.75
    STER = np.array([KRAT[0], KRAT[1], KZ - 0.30 + 0.175])

    def ster(self, t):
        ril = 2.6 * math.sin(t * 52) + 1.2 * math.sin(t * 31)
        fl = noise1(t * 10, 12)
        k = K((0, 0.66), (0.35, 0.60), (0.55, 0.26, 'out'), (0.72, 0.52), (1.0, 0.20, 'out'), (1.15, 0.36), (1.45, 0.10, 'out'), (1.75, 0.12))(t) + 0.05 * fl
        m = T(*self.STER) @ euler(-24, 6, 8 + ril) @ S(1 + 0.012 * math.sin(t * 52), 1, 1 - 0.02 * math.sin(t * 52))
        return dict(m=m, kracht=k, licht=24, hang=ei(t, 0.2, 1.4), knip=K((0, 0.15), (0.7, 0.35), (1.2, 0.55), (1.75, 0.62))(t), mond='sip', blik=(0, 0.6), oog=1.05)

    def grond(self): return dict(midden=KRAT, r=(1.2, 1.2), n=(480, 480), krat=KRAT)

    def camera(self, t):
        h = handheld(t, 0.008, 0.7, 51)
        return dict(oog=np.array([-0.10, KRAT[1] - 0.98 + 0.10 * t, KZ + 0.42 - 0.03 * t]) + h, doel=np.array([KRAT[0], KRAT[1], KZ - 0.09]) + h * 0.3, lens=52, f=3.5, scherp=(KRAT[0], KRAT[1] - 0.10, KZ - 0.10))

    def lampen(self):
        return [('sleutel', 'AREA', 1.0, (0.55, 0.74, 1.0), lambda t: ((-1.4, 7.9, KZ + 1.8), (*KRAT, KZ), 11.0))]

    def lichten(self, t): return self.ster_licht(t, 0.22)
    def kleur(self, t): return dict(ev=1.25, gloed=0.12)
    def sneeuw(self, t): return dict(n=420, r=0.0036, doos=(3, 4, 3), val=0.45, ver=5)


# =================================================================== 6b. twijfel
class S07(Shot):
    """Zijn batterij, de lader, het sterretje. Hij kiest."""
    naam, duur = 'S07', 2.55

    def robot(self, t):
        z = grond_z(0, 8.02)
        hp = K((0, 20), (0.42, 20), (0.60, 33, 'out3'), (0.95, 33), (1.22, -15, 'back'), (1.62, -14), (1.88, 19, 'io'), (2.6, 17))(t)
        hy = K((0, 0), (0.95, 0), (1.22, 16), (1.62, 16), (1.88, 0))(t)
        p = dict(pos=(-0.03, 8.02, z - 0.10), yaw=180, off=(0, 0, 0.004 * math.sin(t * 5)), lean=(12, 0, 0), head=(hp, hy, K((0, 5), (1.7, 0), (2.05, -8, 'back'))(t)), hl=(-0.27, -0.17, 0.27), hr=(0.27, -0.17, 0.27))
        # pakt zijn sjaal vast
        g = ei(t, 1.98, 2.25, 'back')
        for k, sx in (('hl', -1), ('hr', 1)):
            nu = np.array(p[k])
            p[k] = tuple(nu + (np.array([sx * 0.155, -0.235, 0.585 + 0.03 * ei(t, 2.25, 2.5)]) - nu) * g)
            p[k + 'r'] = tuple(np.array([0, 0, -sx * 8.0]) * (1 - g) + np.array([-55, -sx * 25, 0]) * g)
            p[k + 'elb'] = (sx * 1.0, 0.2, -0.5)
        return p

    def gezicht(self, t):
        return dict(sip=K((0, 0.8), (0.44, 0.8), (0.52, 0), (1.2, 0), (1.7, 0.25), (1.9, 0.7), (2.1, 0.0))(t), groot=K((0, 1.05), (0.44, 1.05), (0.56, 1.26, 'back'), (1.2, 1.2), (1.9, 1.05))(t),
                    look=(K((0, 0), (0.95, 0), (1.15, 0.35), (1.62, 0.35), (1.85, 0))(t), K((0, -0.6), (0.95, -0.8), (1.2, 0.6), (1.62, 0.6), (1.86, -0.6))(t)), knip=knipper(t, (0.98, 1.72)), blij=ei(t, 2.10, 2.35) * 0.85, blos=ei(t, 2.1, 2.4) * 0.6)

    def batterij(self, t):
        b = puls(t, (0.42, 0.70, 0.98), 0.25)
        return dict(txt='2%', vul=0.02, kleur=ROOD, aan=0.75 + 0.8 * b)

    def grond(self): return dict(midden=(KRAT[0], KRAT[1] - 0.5), r=(1.3, 1.5), n=(460, 480), krat=KRAT)

    def camera(self, t):
        h = handheld(t, 0.009, 0.7, 61)
        u = ei(t, 0, self.duur)
        return dict(oog=np.array([0.16, KRAT[1] + 0.72 - 0.10 * u, KZ + 0.44]) + h, doel=np.array([-0.02, 8.0, KZ + 0.545]) + h * 0.4, lens=39, f=2.8, scherp=(0, 7.80, KZ + 0.6))

    def lampen(self):
        z = KZ

        def groen(t): return ((1.1, 10.0, z + 2.3), (0, 8.0, z + 0.7), 24.0 * ei(t, 1.05, 1.25) * (1 - 0.7 * ei(t, 1.66, 1.9)))
        return [('sleutel', 'AREA', 1.2, (0.60, 0.77, 1.0), lambda t: ((-1.7, 9.4, z + 1.9), (0, 8.0, z + 0.6), 14.0)), ('groen', 'AREA', 0.9, (0.20, 1.0, 0.48), groen),
                ('ster', 'POINT', 0.14, WARM, lambda t: ((KRAT[0], KRAT[1] - 0.02, KZ - 0.02), None, 4.2 + 1.6 * noise1(t * 9, 3)))]

    def lichten(self, t): return []
    def kleur(self, t): return dict(ev=1.2, gloed=0.12)
    def sneeuw(self, t): return dict(n=500, r=0.0040, doos=(3.5, 5, 3.5), val=0.5, ver=5)


# =================================================================== 6c. warm ingepakt
class S08(Shot):
    """Hij geeft zijn sjaal weg. Het sterretje gloeit weer een beetje."""
    naam, duur = 'S08', 2.1
    sjaal_robot, sjaal_ster = False, True

    def _basis(self, t):
        z = grond_z(0, 7.7)
        return dict(pos=(0, 7.7, z), yaw=180, off=(0, 0, 0.004 * math.sin(t * 5)), lean=(-2, 0, 1.5 * math.sin(t * 2.4)), head=(K((0, 17), (0.9, 17), (1.3, 11, 'back'), (2.1, 12))(t), 4, K((0, 6), (0.95, 6), (1.25, -9, 'back'), (2.1, -7))(t)))

    def ster(self, t):
        B = fk(self._basis(t))['body']
        op = K((0, -0.10), (0.42, 0.0, 'back'), (2.1, 0.015))(t)
        ril = 1.5 * math.sin(t * 50) * (1 - ei(t, 0.5, 0.9))
        wieg = 4 * math.sin(t * 2.4 + 0.5)
        m = B @ T(0.0, -0.330, 0.115 + op) @ euler(-5 - 7 * ei(t, 0.75, 1.0), 0, wieg + ril) @ S(0.98)
        k = K((0, 0.16), (0.55, 0.18), (1.05, 0.72, 'back'), (2.1, 0.80))(t) + 0.03 * noise1(t * 8, 2)
        return dict(m=m, kracht=k, licht=20, hang=0.75 * (1 - ei(t, 0.6, 1.0)), juich=0.6 * ei(t, 1.05, 1.3), knip=max(0.50 * (1 - ei(t, 0.62, 0.82)), knipper(t, (0.98,))), ogen='open' if t < 1.38 else 'blij',
                    mond='sip' if t < 0.72 else 'lach', blik=(0, K((0, 0.2), (0.7, 1.2), (2.1, 1.2))(t)), oog=1.06)

    def robot(self, t):
        p = self._basis(t)
        C = self.ster(t)['m'][:3, 3]
        return vast(p, C, 1.0, 0.158, -0.075, -0.02)

    def gezicht(self, t):
        b = ei(t, 1.02, 1.28)
        return dict(look=(0, -0.65 * (1 - b)), blij=b, blos=0.75 * b, sip=0.5 * (1 - ei(t, 0.5, 0.9)), knip=knipper(t, (0.45,)), groot=1.05)

    def batterij(self, t): return dict(txt='2%', vul=0.02, kleur=ROOD)
    def grond(self): return dict(midden=(0, 7.4), r=(1.4, 1.8), n=(360, 400), krat=None)

    def bouw(self, ctx, W, M):
        ms = W.bevroren(ctx.work)
        W.zet(ms[1], 'vr1', 1.5, 3.2, 175, (2, 0))
        W.zet(ms[0], 'vr0', -1.35, 1.4, 190, (0, 3))

    def camera(self, t):
        z = grond_z(0, 7.7)
        h = handheld(t, 0.010, 0.6, 71)
        u = ei(t, 0, self.duur)
        return dict(oog=np.array([-0.22 + 0.14 * u, 9.86 - 0.22 * u, z + 0.74]) + h, doel=np.array([0, 7.6, z + 0.655]) + h * 0.4, lens=52, f=2.4, scherp=(0, 7.98, z + 0.6))

    def lampen(self):
        z = grond_z(0, 7.7)
        return [('sleutel', 'AREA', 1.2, (0.60, 0.77, 1.0), lambda t: ((-1.7, 9.4, z + 1.9), (0, 7.7, z + 0.6), 13.0)), ('groen', 'AREA', 1.4, (0.20, 1.0, 0.48), lambda t: ((1.5, 10.2, z + 2.6), (0, 7.7, z + 0.6), 11.0))]

    def lichten(self, t): return self.ster_licht(t, 0.24)
    def kleur(self, t): return dict(ev=1.15, gloed=0.12)
    def sneeuw(self, t): return dict(n=700, r=0.0046, doos=(4, 7, 4), val=0.5, ver=7)


# =================================================================== 7. samen op pad
class S09(Shot):
    """Vrolijk: ster op zijn hoofd, met de sjaal om."""
    naam, duur = 'S09', 2.75
    sjaal_robot, sjaal_ster = False, True

    def __init__(self):
        self.loop = Loop(lambda s: (0.10 * math.sin(s * 0.9), 13.0 + s), lambda t: 0.35 + 0.72 * t, L=0.30, bob=0.030, zwaai=1.35, lift=0.11)

    def robot(self, t):
        p = self.loop(t)
        p['head'] = (p['head'][0] - 7, p['head'][1], p['head'][2] * 1.8)
        return p

    def ster(self, t):
        H = fk(self.robot(t))['head']
        T_ = 0.60 / 0.72 / 2
        ph = (0.35 + 0.72 * t) / 0.30 * math.pi
        hop = abs(math.sin(ph + 0.5))
        sq = 1 - 0.10 * math.cos(2 * ph + 1.0)
        m = H @ T(-0.055, 0.0, 0.225 + 0.128 + 0.030 * hop) @ euler(-6, 0, 9 * math.sin(ph) + 4) @ S(1 / math.sqrt(sq), 1 / math.sqrt(sq), sq)
        return dict(m=m, kracht=0.95 + 0.07 * math.sin(t * 9), juich=0.5 + 0.5 * math.sin(ph * 2 + 0.6), ogen='blij' if 1.1 < t < 2.2 else 'open', knip=knipper(t, (0.5, 2.55)),
                    mond='open', open=0.75 + 0.25 * math.sin(t * 11), blik=(0.2 * math.sin(t * 2), 0.2))

    def gezicht(self, t):
        b = K((0, 0.0), (0.55, 0.0), (0.75, 1.0), (2.05, 1.0), (2.25, 0.0))(t)
        return dict(blij=b, look=(-0.18, 0.55 * (1 - b)), blos=0.75, groot=1.06, knip=knipper(t, (0.3,)))

    def batterij(self, t): return dict(txt='2%', vul=0.02, kleur=ROOD)

    def grond(self):
        return dict(midden=(0, 13.6), r=(2.0, 2.6), n=(460, 520), stappen=[(x, y, w, -99 if q < 0 else 1 + q * FPS) for x, y, w, q in self.loop.afdrukken(0, self.duur, 22)])

    def camera(self, t):
        p = self.robot(t)['pos']
        py = 13.0 + 0.35 + 0.72 * t
        z = grond_z(0, py)
        h = handheld(t, 0.018, 0.7, 4)
        oog = np.array([0.55 - 0.10 * t, py + 2.45, z + 1.50]) + h
        d = np.array([0.0, py, z + 0.72])
        return dict(oog=oog, doel=d + h * 0.5, lens=54, f=2.4, scherp=(0, py + 0.2, z + 0.9), rol=1.5 * math.sin(t * 1.3))

    def lampen(self):
        def k(t):
            py = 13.35 + 0.72 * t
            z = grond_z(0, py)
            return ((-1.9, py + 1.7, z + 1.9), (0, py, z + 0.6), 12.0)
        return [('sleutel', 'AREA', 1.5, (0.62, 0.78, 1.0), k)]

    def lichten(self, t): return self.ster_licht(t)
    def kleur(self, t): return dict(ev=1.05, gloed=0.12)
    def sneeuw(self, t): return dict(n=1100, r=0.0060, doos=(6, 9, 6), val=0.6, ver=9)


# =================================================================== 8. storm
class S10(Shot):
    """Sneeuwstorm. Hij beschermt het sterretje met zijn lijf. 1%."""
    naam, duur = 'S10', 2.9
    sjaal_robot, sjaal_ster = False, True
    PIEP = 0.55

    def __init__(self):
        self.loop = Loop(lambda s: (0.0, 23.4 + s), lambda t: 0.3 + 0.40 * t - 0.17 * EASE['io'](clamp((t - 1.25) / 0.6)), L=0.19, lift=0.075, bob=0.022, zwaai=0.2, zak=0.07)

    def robot(self, t):
        p = self.loop(t)
        st = math.sin(math.pi * clamp((t - 1.28) / 0.75))
        w = noise1(t * 3.1, 8)
        p['lean'] = (p['lean'][0] + 15 + 15 * st + 2.5 * w, p['lean'][1], p['lean'][2] * 1.4 + 3 + 3 * w)
        p['off'] = (p['off'][0], p['off'][1], p['off'][2] - 0.055 * st)
        p['head'] = (5 + 8 * st - 11 * ei(t, 2.0, 2.35), -7, 6 + 2.5 * noise1(t * 7, 3))
        p['squash'] = 1 - 0.05 * st
        C = self._c(p, t)
        return vast(p, C, 1.0, 0.165, -0.06, -0.02)

    def _c(self, p, t):
        return pt(fk(p)['body'], (-0.205, -0.255, 0.165))

    def ster(self, t):
        q = dict(self.robot(t))
        B = fk(q)['body']
        m = B @ T(-0.205, -0.255, 0.165) @ euler(-10, 10, -10 + 2.5 * math.sin(t * 40))
        return dict(m=m, kracht=K((0, 0.62), (1.2, 0.48), (1.5, 0.30), (2.9, 0.34))(t) + 0.10 * noise1(t * 12, 6), licht=24, hang=0.55, knip=0.45 + 0.3 * clamp(noise1(t * 3, 9)), mond='sip', blik=(0, -0.2))

    def gezicht(self, t):
        return dict(moe=0.40, sip=0.25, look=(-0.1, -0.2 + 0.5 * ei(t, 2.05, 2.3)), knip=knipper(t, (0.3, 1.45, 1.62)), groot=1.0)

    def batterij(self, t):
        b = puls(t, (self.PIEP, self.PIEP + 0.24, self.PIEP + 0.48), 0.22)
        return dict(txt='2%' if t < self.PIEP else '1%', vul=0.02, kleur=ROOD, aan=0.75 + 0.85 * b)

    def wind(self, t): return np.array([-2.3, -1.6, 0.25]) * (1 + 0.35 * noise1(t * 2.2, 5))

    def grond(self):
        return dict(midden=(0, 24.2), r=(1.7, 2.0), n=(420, 460), stappen=[(x, y, w, -99 if q < 0 else 1 + q * FPS) for x, y, w, q in self.loop.afdrukken(0, self.duur, 16)])

    def camera(self, t):
        y = 23.7 + 0.40 * t - 0.17 * EASE['io'](clamp((t - 1.25) / 0.6))
        z = grond_z(0, y)
        h = handheld(t, 0.050, 1.6, 81)
        return dict(oog=np.array([-0.62, y + 2.55, z + 1.16]) + h, doel=np.array([0.045, y + 0.20, z + 0.63]) + h * 0.5, lens=47, f=3.2, scherp=(0.05, y + 0.25, z + 0.6), rol=2.2 * noise1(t * 1.4, 4) - 2)

    def lampen(self):
        def k(t):
            y = 23.7 + 0.32 * t
            z = grond_z(0, y)
            return ((1.6, y + 1.8, z + 2.0), (0, y, z + 0.6), 15.0)

        def g(t):
            y = 23.7 + 0.32 * t
            z = grond_z(0, y)
            return ((-0.6, y + 3.6, z + 3.2), (0, y, z + 0.6), 14.0 + 22 * ei(t, 2.0, 2.4))
        return [('sleutel', 'AREA', 1.6, (0.64, 0.78, 1.0), k), ('groen', 'AREA', 1.4, (0.20, 1.0, 0.48), g)]

    def stemming(self, t):
        s = super().stemming(t)
        s.update(horizon=(0.040, 0.066, 0.115), zenit=(0.020, 0.036, 0.070), zichtafstand=9.0, amb=1.3, maan=0.18, sterren=None)
        return s

    def lichten(self, t): return self.ster_licht(t, 0.30)

    def sneeuw(self, t):
        return dict(n=3000, r=0.0060, doos=(7, 9, 6), weg=lambda q: np.array([-7.2, -4.0, -1.9]) * q + np.array([0.5, 0.2, 0.25]) * math.sin(q * 2.1), ver=6, dwarrel=1.6, kleur=(0.25, 0.34, 0.52))

    def kleur(self, t): return dict(ev=1.2, gloed=0.12, sat=1.12)


# =================================================================== 9. gehaald!
class S11(Shot):
    """De lader! Hij tilt het sterretje trots omhoog: we zijn er!"""
    naam, duur = 'S11', 2.6
    sjaal_robot, sjaal_ster = False, True

    def __init__(self):
        self.D = D = stopweg(6)
        self.loop = Loop(lambda s: (0, 33.75 + s), lambda t: D - 0.95 + 0.95 * EASE['out'](clamp(t / 1.18)))

    def _p(self, t):
        p = self.loop(t)
        h = ei(t, 1.22, 1.62, 'back')
        p['head'] = (p['head'][0] - 12 - 6 * h, p['head'][1] * (1 - h), p['head'][2] * (1 - h) + 3 * math.sin(t * 8) * h)
        p['squash'] = K((0, 1), (1.08, 1), (1.24, 0.90), (1.46, 1.09, 'back'), (1.70, 1.0), (2.6, 1))(t)
        return p

    def _lok(self, t):
        h = ei(t, 1.14, 1.72, 'zacht')
        a, b = np.array([0.03, -0.30, 0.545]), np.array([0.0, -0.08, 1.365 + 0.022 * math.sin(t * 9)])
        c = a + (b - a) * h
        c[1] -= 0.26 * math.sin(math.pi * clamp(h))
        return c, h

    def ster(self, t):
        c, h = self._lok(t)
        R = fk(self._p(t))['root']
        m = R @ T(*c) @ euler(-10 + 14 * h, 180 * ei(t, 1.24, 1.62), 7 * math.sin(t * 8) * h)
        return dict(m=m, kracht=0.36 + 0.22 * h + 0.05 * noise1(t * 9, 3), licht=20, juich=h, hang=0.4 * (1 - h), ogen='blij' if t > 1.72 else 'open', mond='open' if t > 1.5 else 'lach', open=0.9, knip=0.3 * (1 - h))

    def robot(self, t):
        p = self._p(t)
        c, h = self._lok(t)
        C = (fk(p)['root'] @ np.array([*c, 1]))[:3]
        p = vast(p, C, 1.0, 0.150, -0.055, 0.0, pols=-76 + 250 * h)
        for k, sx in (('hl', -1), ('hr', 1)):
            r = p[k + 'r']
            p[k + 'r'] = (r[0] * (1 - h), r[1] * (1 - h), sx * 170 * h)
        p['boog'] = 0.30 * h
        return p

    def batterij(self, t): return dict(txt='1%', vul=0.01, kleur=ROOD)
    def paal(self, t): return 1.0 + 0.05 * math.sin(t * 20)
    def paalbeeld(self, t): return dict(txt='1%', vul=0.02, kleur=ROOD, aan=0.8 + 0.2 * math.sin(t * 9))

    def grond(self):
        return dict(midden=(0, 35.2), r=(2.2, 3.4), n=(440, 560), stappen=[(x, y, w, -99 if q < 0 else 1 + q * FPS) for x, y, w, q in self.loop.afdrukken(0, self.duur, 14)])

    def camera(self, t):
        u = ei(t, 0, self.duur)
        h = handheld(t, 0.020, 0.6, 91)
        return dict(oog=np.array([-0.62 + 0.22 * u, 32.15 + 0.35 * u, SZ + 0.34]) + h, doel=np.array([0.04, 36.9, PAAL_Z + 1.62 + 0.12 * u]) + h * 0.5, lens=30, f=4.5, scherp=(0, 35.2, SZ + 0.8))

    def lampen(self):
        return [('sleutel', 'AREA', 1.8, (0.60, 0.77, 1.0), lambda t: ((-2.6, 32.6, SZ + 2.8), (0, 35.3, SZ + 0.6), 34.0))]

    def lichten(self, t): return self.ster_licht(t, 0.20) + self.paal_licht(t, 1.0)
    def kleur(self, t): return dict(ev=0.95, gloed=0.13)
    def sneeuw(self, t): return dict(n=1100, r=0.0062, doos=(8, 11, 8), val=0.65, ver=12)


FLIKKER = K((0, 1.0), (0.16, 1.0), (0.17, 0.05), (0.24, 0.05), (0.25, 1.15), (0.34, 1.0), (0.35, 0.02), (0.42, 0.02), (0.43, 0.75), (0.50, 0.6), (0.51, 0.0), (0.60, 0.0), (0.61, 0.38), (0.67, 0.30), (0.68, 0.0), (9, 0.0))


# =================================================================== 10a. nee...
class S12(Shot):
    """Het laatste licht flikkert... en gaat uit."""
    naam, duur = 'S12', 1.2

    def paal(self, t): return FLIKKER(t)
    def paalbeeld(self, t): return dict(txt='0%', vul=0.0, kleur=ROOD, aan=0.8)
    def grond(self): return dict(midden=(0, 37.0), r=(2.0, 2.0), n=(200, 200))

    def camera(self, t):
        h = handheld(t, 0.010, 0.8, 95)
        return dict(oog=np.array([0.42, 35.95 - 0.05 * t, PAAL_Z + 2.02]) + h, doel=np.array([0.0, 37.9, PAAL_Z + 2.90]) + h * 0.4, lens=33, f=3.5, scherp=(0, 37.85, PAAL_Z + 2.95))

    def lampen(self):
        return [('sleutel', 'AREA', 1.6, (0.55, 0.74, 1.0), lambda t: ((-1.8, 36.0, PAAL_Z + 4.3), (0, 37.9, PAAL_Z + 2.9), 10.0))]

    def lichten(self, t): return self.paal_licht(t, 1.0)

    def sprites(self, t):
        v = t - 0.50
        if v < 0:
            return []
        rg = np.random.default_rng(2)
        n = 26
        a = rg.uniform(0, 6.28, n)
        vv = np.stack([np.cos(a) * rg.uniform(0.1, 0.9, n), -np.abs(np.sin(a)) * rg.uniform(0.1, 0.6, n), rg.uniform(-0.2, 1.4, n)], 1)
        b = BORD + np.array([0.05, -0.02, -0.2])
        pos = lambda q: b + vv * q + np.array([0, 0, -4.2]) * q * q
        f = np.clip(1 - v / rg.uniform(0.25, 0.6, n), 0, 1)
        return [dict(p=pos(v), p0=pos(max(0, v - 0.02)), r=0.004, kleur=np.array([[3.0, 5.5, 2.4]]) * f[:, None], min_px=1.2)]

    def kleur(self, t): return dict(ev=0.95, gloed=0.16)
    def sneeuw(self, t): return dict(n=600, r=0.0050, doos=(5, 6, 5), val=0.6, ver=8)


# =================================================================== 10b. zijn gezicht
class S13(Shot):
    """Zijn blije gezicht zakt langzaam in."""
    naam, duur = 'S13', 1.95
    sjaal_robot, sjaal_ster = False, True
    P0 = (0, 35.62)

    def _b(self, t):
        z = grond_z(*self.P0)
        return dict(pos=(*self.P0, z), yaw=180, off=(0, 0, 0.003 * math.sin(t * 5)), lean=(K((0, -4), (0.7, -4), (1.6, 5))(t), 0, 0), squash=K((0, 1), (1.0, 1), (1.65, 0.955))(t),
                    head=(K((0, -14), (0.45, -14), (0.62, -17, 'out'), (1.02, -15), (1.60, 14, 'io2'), (2, 15))(t), 0, K((0, 4), (0.5, 3), (1.1, 0), (1.7, 5))(t)))

    def ster(self, t):
        B = fk(self._b(t))['body']
        m = B @ T(0.02, -0.300, 0.075) @ euler(-8, 0, 5 + 1.5 * math.sin(t * 38))
        return dict(m=m, kracht=K((0, 0.46), (0.6, 0.40), (1.9, 0.20))(t) + 0.05 * noise1(t * 11, 5), licht=18, hang=K((0, 0.1), (1.6, 0.75))(t), knip=K((0, 0), (0.8, 0.1), (1.7, 0.5))(t), mond='lach' if t < 0.45 else 'sip', blik=(0, K((0, 0.4), (0.8, 1.2), (1.9, 0.4))(t)))

    def robot(self, t):
        return vast(self._b(t), self.ster(t)['m'][:3, 3], 1.0, 0.160, -0.065, -0.02)

    def gezicht(self, t):
        return dict(blij=1 - ei(t, 0.30, 0.46), groot=K((0, 1), (0.40, 1), (0.56, 1.34, 'back'), (1.0, 1.26), (1.4, 1.02))(t), sip=ei(t, 1.02, 1.42) * 0.95, look=(0, K((0, 0.4), (1.0, 0.45), (1.5, -0.55))(t)), knip=knipper(t, (0.94,), 0.2), blos=0.6 * (1 - ei(t, 0.3, 0.5)))

    def batterij(self, t): return dict(txt='1%', vul=0.01, kleur=ROOD, aan=0.9)
    def grond(self): return dict(midden=(0, 35.0), r=(1.6, 2.0), n=(340, 380))

    def bouw(self, ctx, W, M):
        ms = W.bevroren(ctx.work)
        W.zet(ms[2], 'vr2', 2.0, 27.5, 176, (3, 0))
        W.zet(ms[0], 'vr0', -2.4, 24.0, 190, (0, 3))

    def camera(self, t):
        u = ei(t, 0, self.duur)
        h = handheld(t, 0.008, 0.6, 97)
        return dict(oog=np.array([0.10, 37.62 - 0.22 * u, SZ + 0.74]) + h, doel=np.array([-0.038 * ei(t, 1.0, 1.5), 35.5, SZ + 0.70]) + h * 0.4, lens=52, f=2.2, scherp=(0, 35.86, SZ + 0.75))

    def lampen(self):
        return [('sleutel', 'AREA', 1.3, (0.55, 0.74, 1.0), lambda t: ((-1.8, 37.3, SZ + 2.0), (0, 35.6, SZ + 0.6), 11.0)),
                ('rest', 'AREA', 1.0, (0.20, 1.0, 0.48), lambda t: ((0.3, 37.6, SZ + 2.6), (0, 35.6, SZ + 0.7), 26.0 * K((0, 0.9), (0.05, 0.9), (0.06, 0.1), (0.12, 0.1), (0.13, 0.5), (0.18, 0.4), (0.19, 0), (9, 0))(t)))]

    def lichten(self, t): return self.ster_licht(t, 0.24)
    def kleur(self, t): return dict(ev=1.2, gloed=0.12)
    def sneeuw(self, t): return dict(n=700, r=0.0048, doos=(4, 7, 4), val=0.5, ver=7)


# =================================================================== 11. alleen
class Zit(Shot):
    """gemeenschappelijk: robot zit tegen de dode lader"""
    sjaal_robot, sjaal_ster = False, True
    def paal(self, t): return 0.0
    def paalbeeld(self, t): return dict(txt='0%', vul=0.0, kleur=(150, 60, 55), aan=0.10)
    def grond(self): return dict(midden=(0, 36.6), r=(1.9, 1.9), n=(380, 380))
    def lichten(self, t): return self.ster_licht(t, 0.24)
    def sneeuw(self, t): return dict(n=700, r=0.0048, doos=(4, 7, 4), val=0.45, ver=8)
    def batterij(self, t): return dict(txt='1%', vul=0.01, kleur=ROOD, aan=0.85)

    def stemming(self, t):
        s = super().stemming(t)
        s.update(maanrichting=(-0.62, -0.50, 0.62), maan=0.42, amb=1.05)
        return s


class S14(Zit):
    """Met zijn rug tegen de dode lader. Het sterretje is bijna uit."""
    naam, duur = 'S14', 2.2
    def paalbeeld(self, t): return dict(txt='0%', vul=0.0, kleur=(190, 60, 50), aan=0.45)

    def ster(self, t):
        z = zitten(t)
        R = fk(z)['root']
        m = R @ T(0.02, -0.335, 0.165) @ euler(-44, 0, 5 + 1.6 * math.sin(t * 44))
        return dict(m=m, kracht=K((0, 0.24), (0.7, 0.13), (0.9, 0.22), (1.4, 0.09), (2.2, 0.10))(t) + 0.03 * noise1(t * 10, 5), licht=20, hang=0.95, knip=K((0, 0.55), (2.2, 0.72))(t), mond='sip', blik=(0, 0.3))

    def robot(self, t):
        zu = math.sin(math.pi * clamp((t - 0.95) / 0.9))
        p = zitten(t, dict(head=(K((0, 14), (0.3, 14), (0.75, -13, 'io'), (1.15, -13), (1.75, 17, 'io2'), (2.2, 17))(t), K((0, 0), (0.5, 0), (0.75, -9), (1.2, -9), (1.7, 0))(t), -3)))
        p['squash'] = 1 + 0.035 * zu - 0.045 * ei(t, 1.35, 1.85)
        return vast(p, self.ster(t)['m'][:3, 3], 1.0, 0.180, -0.03, 0.02, pols=-62)

    def gezicht(self, t):
        return dict(sip=0.95, look=(0, K((0, -0.5), (0.4, -0.5), (0.8, 0.5), (1.2, 0.5), (1.7, -0.6))(t)), knip=knipper(t, (0.42, 1.30)), moe=0.2)

    def camera(self, t):
        u = ei(t, 0, self.duur)
        h = handheld(t, 0.010, 0.5, 101)
        return dict(oog=np.array([-0.80 + 0.12 * u, 34.35 + 0.30 * u, SZ + 0.92]) + h, doel=np.array([0.03, 37.3, SZ + 0.70]) + h * 0.4, lens=41, f=2.8, scherp=(0, 37.05, SZ + 0.6))

    def lampen(self):
        return [('sleutel', 'AREA', 1.8, (0.55, 0.74, 1.0), lambda t: ((-2.3, 35.0, SZ + 2.6), (0, 37.2, SZ + 0.6), 20.0))]

    def kleur(self, t): return dict(ev=1.25, gloed=0.12)


class S15(Zit):
    """Hij kijkt naar zijn 1%. Naar het sterretje. En hij weet het."""
    naam, duur = 'S15', 2.6

    def ster(self, t):
        R = fk(zitten(t))['root']
        m = R @ T(0.02, -0.345, 0.150) @ euler(-50, 0, 6 + 1.2 * math.sin(t * 44))
        return dict(m=m, kracht=K((0, 0.13), (0.9, 0.08), (1.1, 0.13), (2.6, 0.055))(t) + 0.02 * noise1(t * 10, 7), licht=20, hang=1.0, knip=K((0, 0.62), (1.4, 0.72), (2.2, 0.93))(t), mond='sip', blik=(0, 0.2))

    def robot(self, t):
        p = zitten(t, dict(head=(K((0, 13), (0.40, 13), (0.72, 27, 'io'), (1.08, 27), (1.42, 19), (2.6, 17))(t), K((0, -6), (0.40, -6), (0.72, 0), (1.42, 5), (2.6, 5))(t), K((0, -4), (1.2, 0), (1.75, -8, 'back'), (2.6, -7))(t))))
        return vast(p, self.ster(t)['m'][:3, 3], 1.0, 0.180, -0.03, 0.02, pols=-62)

    def gezicht(self, t):
        b = ei(t, 1.92, 2.22)
        return dict(sip=0.95 * (1 - ei(t, 1.62, 1.95)), look=(K((0, 0.1), (1.4, 0.15))(t) * (1 - b), K((0, -0.4), (0.42, -0.4), (0.7, -0.85), (1.1, -0.85), (1.4, -0.45))(t) * (1 - b)), knip=knipper(t, (0.66, 1.55), 0.18), blij=b * 0.92, blos=0.55 * b)

    def batterij(self, t):
        b = puls(t, (0.42, 0.72), 0.27)
        return dict(txt='1%', vul=0.01, kleur=ROOD, aan=0.80 + 0.7 * b)

    def camera(self, t):
        u = ei(t, 0, self.duur)
        h = handheld(t, 0.006, 0.5, 111)
        return dict(oog=np.array([-0.30 + 0.08 * u, 35.42 + 0.12 * u, SZ + 0.98]) + h, doel=np.array([0.0, 37.10, SZ + 0.425]) + h * 0.4, lens=46, f=2.8, scherp=(0, 36.96, SZ + 0.55))

    def lampen(self):
        return [('sleutel', 'AREA', 1.4, (0.55, 0.74, 1.0), lambda t: ((-1.9, 35.6, SZ + 2.1), (0, 37.1, SZ + 0.6), 11.0))]

    def kleur(self, t): return dict(ev=1.35, gloed=0.12)


# =================================================================== 12. zijn laatste procent
class S16(Zit):
    """De knuffel. Zijn laatste 1% stroomt naar het sterretje."""
    naam, duur = 'S16', 4.1
    OP = 3.05          # 1% wordt 0%

    def _c(self, t):
        h = ei(t, 0.10, 0.95, 'io2')
        a, b = np.array([0.02, -0.345, 0.150]), np.array([0.168, -0.262, 0.462])
        c = a + (b - a) * h
        c[1] -= 0.07 * math.sin(math.pi * h)
        return c, h

    def _basis(self, t):
        h = ei(t, 0.2, 1.0)
        z = zitten(t, dict(head=(K((0, 17), (0.95, 13), (2.8, 15), (4.1, 14))(t), K((0, 5), (0.95, -5))(t), K((0, -7), (1.0, -17, 'io'), (4.1, -15))(t))))
        z['lean'] = (-7 + 3 * h, 0, 1.3 * math.sin(t * 1.7) * h)
        z['squash'] = 1 + 0.012 * math.sin(t * 2.2)
        return z

    def kr(self, t):
        return K((0, 0.055), (1.25, 0.055), (2.0, 0.22, 'in'), (3.0, 0.66), (3.35, 0.78), (4.1, 1.05))(t)

    def ster(self, t):
        c, h = self._c(t)
        R = fk(self._basis(t))['root']
        m = R @ T(*c) @ euler(-50 + 42 * h, -8 * h, 6 + 6 * h + 1.0 * math.sin(t * 44) * (1 - ei(t, 1.4, 2.2)))
        k = self.kr(t) + 0.05 * max(0, math.sin(t * 7.5)) * ei(t, 1.3, 1.8)
        return dict(m=m, kracht=k, licht=22, hang=1.0 - 0.85 * ei(t, 1.8, 3.2), knip=max(0.95 * (1 - ei(t, 2.72, 3.0)), knipper(t, (3.28, 3.44))), ogen='dicht' if 0.3 < t < 2.70 else 'open', mond='sip' if t < 1.9 else 'lach' if t < 3.0 else 'open', open=0.55, oog=1.0 + 0.10 * ei(t, 3.0, 3.2),
                    blik=(-0.2, K((0, 0.2), (2.9, 0.2), (3.3, 1.2))(t)))

    def robot(self, t):
        p = self._basis(t)
        c, h = self._c(t)
        C = (fk(p)['root'] @ np.array([*c, 1]))[:3]
        return vast(p, C, 1.0, 0.180 - 0.028 * h, -0.03 - 0.02 * h, 0.02 - 0.05 * h, pols=-62)

    def gezicht(self, t):
        return dict(blij=1.0, blos=0.6 + 0.35 * ei(t, 1, 2), look=(0.1, -0.1), aan=1.0 - 0.28 * ei(t, 1.6, 3.2) - 0.25 * (noise1(t * 14, 3) > 0.35) * ei(t, 2.6, 3.4))

    def batterij(self, t):
        fl = 1.0 if t < 1.4 else 0.75 + 0.35 * math.sin(t * 17) * ei(t, 1.4, 2.4)
        if t < self.OP:
            return dict(txt='1%', vul=0.01, kleur=ROOD, aan=fl)
        return dict(txt='0%', vul=0.0, kleur=ROOD, aan=(1.5 if (t - self.OP) % 0.34 < 0.17 else 0.35) * (1 - 0.6 * ei(t, 3.7, 4.1)))

    def lampje(self, t): return (0.35 + 2.2 * (0.5 + 0.5 * math.sin(t * 7.0)) ** 3) * (1 - ei(t, 2.0, 3.4))

    def camera(self, t):
        u = ei(t, 0, self.duur)
        h = handheld(t, 0.005, 0.45, 121)
        return dict(oog=np.array([-0.24 + 0.18 * u, 35.36 + 0.22 * u, SZ + 0.90 - 0.22 * ei(t, 0, 2.2)]) + h, doel=np.array([0.01 + 0.045 * ei(t, 0, 1.2), 37.15, SZ + 0.45 + 0.09 * ei(t, 0, 2.0)]) + h * 0.4, lens=44.5, f=2.4, scherp=(0.02, 36.93, SZ + 0.6))

    def lampen(self):
        return [('sleutel', 'AREA', 1.4, (0.55, 0.74, 1.0), lambda t: ((-1.9, 35.6, SZ + 2.1), (0, 37.1, SZ + 0.6), 11.0))]

    def sprites(self, t):
        # lichtdeeltjes van zijn hart (batterij) naar het sterretje
        if t < 1.15:
            return []
        rg = np.random.default_rng(21)
        n = 70
        t0 = 1.15 + 1.95 * np.sort(rg.uniform(0, 1, n)) ** 0.8
        d = rg.uniform(0.55, 0.95, n)
        F = fk(self._basis(t))
        A = pt(F['body'], (0, -0.205, 0.012))
        c, _ = self._c(t)
        B = (F['root'] @ np.array([*c, 1]))[:3] + np.array([0, -0.06, -0.02])
        of = rg.normal(0, 1, (n, 3)) * np.array([0.075, 0.03, 0.04])
        zij = rg.uniform(-1, 1, (n, 1)) * np.array([[0.13, -0.03, 0.0]]) + np.array([[0, -0.10, 0.03]])

        def pos(q):
            u = np.clip((q - t0) / d, 0, 1)[:, None]
            e = u * u * (3 - 2 * u)
            return A + of * (1 - e) + (B - A) * e + zij * np.sin(np.pi * u)
        u = (t - t0) / d
        z = np.where((u > 0) & (u < 1), np.sin(np.pi * np.clip(u, 0, 1)) ** 0.7, 0)
        m = np.clip(u, 0, 1)[:, None]
        kl = np.array([[4.5, 0.75, 0.35]]) * (1 - m) + np.array([[5.5, 3.3, 1.1]]) * m
        return [dict(p=pos(t), p0=pos(t - 0.02), r=0.0040, kleur=kl * z[:, None], min_px=1.3, kruis=9, kruislicht=0.30, dof=False)]

    def kleur(self, t): return dict(ev=1.35 - 0.30 * ei(t, 2.0, 4.0), gloed=0.13)


# =================================================================== 13. uit
class S17(Zit):
    """Het sterretje straalt! En het robotje... gaat uit."""
    naam, duur = 'S17', 3.6

    def _baan(self, t):
        return KS((0, (0.168, -0.262, 0.462)), (0.22, (0.165, -0.30, 0.440)), (0.55, (0.30, -0.42, 0.95)), (0.95, (0.05, -0.48, 1.27)), (1.35, (-0.29, -0.42, 1.18)), (1.75, (-0.08, -0.44, 1.34)), (2.15, (0.22, -0.46, 1.20)), (2.6, (0.31, -0.52, 0.95)), (3.0, (0.285, -0.55, 0.87)), (3.6, (0.28, -0.55, 0.88)))(t)

    def ster(self, t):
        R = fk(zitten(t))['root']
        c = self._baan(t)
        dr = K((0, 0), (0.35, 0), (0.95, 360, 'io'), (1.35, 360), (2.15, 720, 'io'), (3.6, 720))(t)
        sq = K((0, 1), (0.10, 1.0), (0.24, 0.84), (0.42, 1.16, 'out'), (0.65, 1), (2.75, 1), (3.0, 0.94), (3.6, 1))(t)
        kijk = ei(t, 2.45, 2.85)
        m = R @ T(*c) @ euler(-6 + 6 * kijk, -8 * (1 - ei(t, 0, .3)) + dr - 50 * kijk, 12 * math.sin(t * 5.2) * (1 - kijk) + 14 * ei(t, 2.9, 3.2)) @ S(1 / math.sqrt(sq), 1 / math.sqrt(sq), sq)
        return dict(m=m, kracht=K((0, 1.05), (0.2, 1.0), (0.42, 1.55, 'out'), (1.0, 1.18), (3.6, 1.05))(t), licht=20, juich=0.5 + 0.5 * math.sin(t * 13) if t < 2.4 else 0.5 * (1 - ei(t, 2.4, 2.8)), hang=0.35 * ei(t, 2.9, 3.4),
                    ogen='blij' if 0.42 < t < 2.3 else 'open', mond='open' if t < 2.7 else '-', open=0.95, knip=knipper(t, (2.62,)), oog=1.05)

    def robot(self, t):
        u = t
        val = 1.72                 # hoofd valt
        hp = K((0, 14), (0.35, 8), (0.9, -6, 'io'), (1.30, -7), (val, -4), (val + 0.26, 27, 'in'), (val + 0.44, 20, 'out'), (val + 0.62, 25, 'in'), (3.6, 25.5))(u)
        hr = K((0, -15), (0.5, -4), (1.3, 3), (val, 3), (val + 0.3, 8), (3.6, 9))(u)
        hy = K((0, -5), (0.6, 10), (1.3, -10), (val, -4), (val + 0.3, 0))(u)
        p = zitten(0, dict(head=(hp, hy, hr)))
        p['lean'] = (K((0, -4), (0.9, -8), (val, -8), (val + 0.35, -3, 'in'), (3.6, -3))(u), 0, 0)
        p['squash'] = K((0, 1), (val, 1.0), (val + 0.35, 0.95), (3.6, 0.95))(u)
        # armen: eerst open, dan slap omlaag
        c = self._baan(min(t, 0.3))
        los = ei(u, 0.26, 0.60, 'back')
        op = {'hl': np.array([-0.27, -0.26, 0.42]), 'hr': np.array([0.27, -0.26, 0.42])}
        neer = {'hl': np.array([-0.285, -0.10, 0.070]), 'hr': np.array([0.285, -0.10, 0.070])}
        w = ei(u, 1.50, 1.78, 'in')
        bn = 0.03 * abs(math.sin(math.pi * clamp((u - 1.78) / 0.22))) if u > 1.78 else 0
        for k, sx in (('hl', -1), ('hr', 1)):
            a = np.array([c[0] + sx * 0.152, c[1] - 0.03, c[2] - 0.05])
            q = a + (op[k] - a) * los
            q = q + (neer[k] - q) * w + np.array([0, 0, bn])
            p[k] = tuple(q)
            p[k + 'r'] = tuple(np.array([-62, -sx * 22, 0]) * (1 - w) + np.array([-20, 0, -sx * 10]) * w)
            p[k + 'elb'] = (sx * 0.9, 0.25, -0.6)
        return p

    def gezicht(self, t):
        fl = 1.0
        for a, b, v in ((1.02, 1.08, 0.25), (1.16, 1.20, 0.1), (1.30, 1.36, 0.2)):
            if a <= t < b:
                fl = v
        uit = ei(t, 1.42, 1.92, 'lin')
        bl = 1 - ei(t, 0.12, 0.30) + ei(t, 0.55, 0.80)
        return dict(blij=min(1, bl) if t < 1.42 else 0.0, blos=0.7 * (1 - ei(t, 1.0, 1.3)), look=(K((0, 0.1), (0.5, 0.4), (1.3, -0.5))(t), 0.35), groot=1.05, aan=fl * (0.72 + 0.28 * ei(t, 0, 0.3)) * (1 - ei(t, 1.90, 1.98)), uit=uit, knip=0.55 * ei(t, 1.36, 1.42))

    def batterij(self, t):
        return dict(txt='0%', vul=0.0, kleur=ROOD if t < 1.4 else (150, 60, 55), aan=(1.2 if (t % 0.5) < 0.25 else 0.4) if t < 1.4 else 0.42)

    def lampje(self, t): return 0.0

    def camera(self, t):
        u = ei(t, 0, self.duur)
        h = handheld(t, 0.007, 0.5, 131)
        mee = ei(t, 1.85, 2.55, 'io2')          # draait een beetje met het sterretje mee
        return dict(oog=np.array([-0.08 + 0.04 * mee, 34.92 + 0.16 * u, SZ + 0.78]) + h, doel=np.array([0.01 + 0.145 * mee, 37.1, SZ + 0.745]) + h * 0.4, lens=38.5, f=2.8, scherp=(0, 36.95, SZ + 0.7))

    def lampen(self):
        return [('sleutel', 'AREA', 1.4, (0.55, 0.74, 1.0), lambda t: ((-1.9, 35.4, SZ + 2.1), (0, 37.1, SZ + 0.6), 11.0))]

    def sprites(self, t):
        # vonken als ze opvliegt
        v = t - 0.36
        if v < 0:
            return []
        rg = np.random.default_rng(31)
        n = 110
        R = fk(zitten(0.36))['root']
        out = []
        t0 = 0.36 + np.concatenate([np.zeros(50), rg.uniform(0, 2.0, 60)])
        a = rg.uniform(0, 6.28, n)
        el = rg.uniform(-0.6, 1.4, n)
        sp = np.concatenate([rg.uniform(0.6, 2.3, 50), rg.uniform(0.05, 0.35, 60)])
        vv = np.stack([np.cos(a) * np.cos(el), np.sin(a) * np.cos(el), np.sin(el)], 1) * sp[:, None]
        bron = np.array([(R @ np.array([*self._baan(q), 1]))[:3] for q in t0])

        def pos(q):
            u = np.maximum(q - t0, 0)[:, None]
            return bron + vv * (1 - np.exp(-2.6 * u)) / 2.6 + np.array([0, 0, -0.32]) * u * u
        u = t - t0
        f = np.where(u > 0, np.clip(1 - u / rg.uniform(0.6, 1.3, n), 0, 1) ** 1.2, 0) * (0.7 + 0.3 * np.sin(t * 30 + a * 9))
        return [dict(p=pos(t), p0=pos(t - 0.02), r=0.0038, kleur=np.array([[5.5, 3.1, 1.0]]) * f[:, None], min_px=1.2, kruis=9, kruislicht=0.35)]

    def kleur(self, t): return dict(ev=1.05, gloed=0.13, flits=0.55 * math.exp(-((t - 0.40) / 0.10) ** 2))


# =================================================================== 14. word wakker...
class S18(Zit):
    """Het sterretje probeert hem wakker te maken. Tikje. Nog een tikje. Niets."""
    naam, duur = 'S18', 4.0
    T1, T2 = 0.92, 1.62

    def _baan(self, t):
        a, b = self.T1, self.T2
        kop = (0.105, -0.445, 0.780)
        return KS((0, (0.29, -0.55, 0.87)), (0.35, (0.29, -0.62, 0.83)), (0.70, (0.27, -0.66, 0.84)), (a, kop), (a + 0.24, (0.24, -0.64, 0.86)), (b - 0.22, (0.23, -0.67, 0.84)), (b, kop), (b + 0.28, (0.23, -0.62, 0.84)),
                  (2.15, (0.22, -0.60, 0.80)), (2.62, (0.150, -0.455, 0.685)), (3.18, (0.150, -0.450, 0.675)), (3.48, (0.25, -0.62, 0.86)), (3.66, (0.25, -0.62, 0.815)), (3.80, (0.23, -0.60, 1.10)), (4.0, (0.10, -0.55, 2.7)))(t)

    def ster(self, t):
        R = fk(dood())['root']
        c = self._baan(t)
        kn = ei(t, 2.2, 2.62) * (1 - ei(t, 3.18, 3.42))
        # kijkt naar het robotje (van opzij, zodat wij het gezicht zien)
        yaw = K((0, -52), (2.2, -58), (2.62, -34), (3.18, -34), (3.45, -8), (4, 0))(t)
        rol = K((0, 0), (0.30, 13, 'back'), (0.62, 13), (0.75, 0), (1.95, 0), (2.62, -16), (3.18, -16), (3.45, 0))(t)
        kan = K((0, 4), (2.2, 10), (3.18, 10), (3.48, -30, 'io'), (4, -20))(t)
        sq = 1 - 0.13 * puls(t, (self.T1, self.T2), 0.20)
        sq *= K((0, 1), (3.48, 1), (3.66, 0.78), (3.78, 1.25), (4.0, 1.15))(t)
        m = R @ T(*c) @ euler(kan, yaw, rol) @ S(1 / math.sqrt(sq), 1 / math.sqrt(sq), sq)
        return dict(m=m, kracht=K((0, 1.0), (1.7, 1.0), (2.4, 0.62), (3.2, 0.58), (3.5, 0.95), (3.7, 1.5), (4, 1.6))(t), licht=20, hang=K((0, 0.15), (1.8, 0.2), (2.4, 0.85), (3.2, 0.85), (3.5, 0.0))(t), juich=ei(t, 3.6, 3.75),
                    knip=knipper(t, (0.16, 1.30, 2.02), 0.15), ogen='dicht' if 2.52 < t < 3.24 else 'open', mond='lach' if t < 0.2 else ('open' if t < 0.62 or self.T1 - 0.1 < t < self.T1 + 0.25 or self.T2 - 0.1 < t < self.T2 + 0.3 else 'sip') if t < 3.3 else '-', open=0.6, oog=1.08, blik=(-0.8, 0.1) if t < 3.2 else (0, 1.2))

    def robot(self, t):
        w = 0.0
        for q, a in ((self.T1, 6.5), (self.T2, 8.5)):
            u = t - q
            if u > 0:
                w += a * math.exp(-u * 4.2) * math.sin(u * 13)
        zak = 5 * ei(t, self.T2 + 0.25, self.T2 + 0.75, 'in')
        return dood(dict(head=(25.5 - 0.7 * w, 0.4 * w, 9 + w + zak)))

    def gezicht(self, t): return dict(aan=0.0)
    def batterij(self, t): return dict(txt='0%', vul=0.0, kleur=(150, 60, 55), aan=0.42)
    def lampje(self, t): return 0.0

    def camera(self, t):
        u = ei(t, 0, self.duur)
        h = handheld(t, 0.006, 0.45, 141)
        return dict(oog=np.array([-0.45 + 0.08 * u, 35.02 + 0.14 * u, SZ + 0.80]) + h, doel=np.array([0.180, 37.0, SZ + 0.655]) + h * 0.4, lens=39, f=2.8, scherp=(0.05, 36.75, SZ + 0.7))

    def lampen(self):
        return [('sleutel', 'AREA', 1.4, (0.55, 0.74, 1.0), lambda t: ((-1.9, 35.4, SZ + 2.1), (0, 37.1, SZ + 0.6), 11.0))]

    def sprites(self, t):
        R = fk(dood())['root']
        out = []
        # traantje van licht
        for q in (2.74, 3.02):
            v = t - q
            if 0 < v < 0.62:
                b = (R @ np.array([*(self._baan(q) + np.array([-0.055, -0.125, -0.02])), 1]))[:3]
                p = b + np.array([0, -0.02 * v, -0.18 * v - 1.3 * v * v])
                out.append(dict(p=p[None], p0=(p + np.array([0, 0, 0.012 + 0.02 * v]))[None], r=0.0075, kleur=np.array([[1.6, 3.2, 5.5]]), kruis=6, kruislicht=0.35, dof=False))
        if t > 3.62:
            c = (R @ np.array([*self._baan(t), 1]))[:3]
            v = self._baan(t) - self._baan(t - 0.02)
            L = min(1.4, np.linalg.norm(v) / 0.02 * 0.16)
            if L > 0.05:
                p, r, k = lijn_deeltjes(c, v / np.linalg.norm(v), L, 50, 0.055, 0.006, (1.0, 0.66, 0.28), 1.5)
                out.append(dict(p=p, r=r, kleur=k, dof=False))
        return out

    def kleur(self, t): return dict(ev=1.08 + 0.12 * ei(t, 2.0, 2.6), gloed=0.13)


def dood(extra=None):
    """stilgevallen: precies zoals S17 eindigt"""
    p = zitten(0, dict(head=(25.5, 0, 9), hl=(-0.285, -0.10, 0.070), hr=(0.285, -0.10, 0.070), hlr=(-20, 0, 10), hrr=(-20, 0, -10), squash=0.95))
    p['lean'] = (-3, 0, 0)
    p['hlelb'], p['hrelb'] = (-0.9, 0.25, -0.6), (0.9, 0.25, -0.6)
    p.update(extra or {})
    return p


# =================================================================== 15. stilte
class S19(Zit):
    """Het licht vliegt weg. Hij blijft alleen achter in het donker."""
    naam, duur = 'S19', 3.3
    sneeuw_robot = 0.75

    def _baan(self, t):
        b = np.array([0.1, 36.7, SZ + 1.6])
        r = np.array([-0.16, 0.42, 1.0])
        return b + r * (9 * t + 62 * t * t)

    def ster(self, t):
        c = self._baan(min(t, 0.9))
        return dict(m=T(*c) @ euler(0, 0, 0) @ S(1.0 if t < 0.8 else 0.001), kracht=1.5 if t < 0.8 else 0.0, licht=30 if t < 0.8 else 0)

    def robot(self, t): return dood()
    def gezicht(self, t): return dict(aan=0.0)
    def batterij(self, t): return dict(txt='0%', vul=0.0, kleur=(150, 60, 55), aan=0.42)
    def lampje(self, t): return 0.0
    def paalbeeld(self, t): return dict(txt='0%', vul=0.0, kleur=(150, 60, 55), aan=0.0)
    def grond(self): return dict(midden=(0, 35.6), r=(3.0, 3.6), n=(420, 460))

    def camera(self, t):
        u = ei(t, 0.2, self.duur)
        h = handheld(t, 0.008, 0.35, 151)
        k = ei(t, 0, 0.5, 'out') * (1 - ei(t, 0.75, 1.5, 'io2'))
        return dict(oog=np.array([-0.75, 32.7 - 0.40 * u, SZ + 0.86]) + h, doel=np.array([0.06, 37.4, SZ + 1.30 + 0.70 * k]) + h * 0.4, lens=36, f=3.5, scherp=(0, 37.0, SZ + 0.6))

    def lampen(self):
        return [('sleutel', 'AREA', 2.0, (0.50, 0.70, 1.0), lambda t: ((-2.6, 34.6, SZ + 3.4), (0, 37.2, SZ + 0.6), 15.0))]

    def lichten(self, t): return self.ster_licht(t, 0.4) if t < 0.8 else []

    def sprites(self, t):
        out = []
        if t < 1.2:
            f = 1 if t < 0.75 else max(0, 1 - (t - 0.75) / 0.45)
            c = self._baan(t)
            d = self._baan(t) - self._baan(t - 0.01)
            p, r, k = lijn_deeltjes(c, d / np.linalg.norm(d), min(11, 0.5 + 22 * t), 80, 0.10, 0.01, (1.0, 0.68, 0.30), 3.0 * f)
            out.append(dict(p=p, r=r, kleur=k, dof=False))
        return out

    def stemming(self, t):
        s = super().stemming(t)
        d = ei(t, 0.5, 1.5)
        s.update(maan=0.42 - 0.10 * d, amb=1.05 - 0.25 * d, zicht=1 - 0.25 * d)
        return s

    def kleur(self, t): return dict(ev=1.15 - 0.10 * ei(t, 0.5, 1.6), gloed=0.12, vignet=0.62 + 0.25 * ei(t, 0.5, 2.0), sat=1.22 - 0.22 * ei(t, 0.5, 1.8))
    def sneeuw(self, t): return dict(n=1300, r=0.0062, doos=(8, 11, 8), val=0.55, ver=13)


# =================================================================== de zwerm
class Zwerm:
    """Een rivier van sterren die uit de hemel naar het robotje kolkt en om hem heen blijft draaien."""

    def __init__(self, n=900, seed=4, t0=0.8, t1=3.2, midden=(0, 37.0, SZ), rmin=0.75, rmax=2.6, hoog=2.7, kant=1):
        rg = np.random.default_rng(seed)
        self.n, self.kant = n, kant
        self.t0 = t0 + (t1 - t0) * np.sort(rg.uniform(0, 1, n)) ** 0.60
        self.d = rg.uniform(1.15, 1.60, n)
        self.a = rg.uniform(0, 6.283, n)
        self.R0 = 3 + 25 * rg.uniform(0, 1, n) ** 0.7
        self.r = rmin + (rmax - rmin) * rg.uniform(0, 1, n) ** 0.8
        self.h = 0.05 + hoog * rg.uniform(0, 1, n) ** 1.35
        self.w = rg.uniform(1.5, 2.8, n) * (1.1 / (0.5 + self.r))
        self.mid = np.array(midden, float)
        self.gr = rg.uniform(0.55, 1.6, n) ** 1.5
        self.tint = rg.uniform(0, 1, n)
        self.ph = rg.uniform(0, 6.28, n)

    def draai(self, t, stijg=0.0, wijd=1.0):
        a = self.a + self.w * t
        r = self.r * wijd * (1 + 0.10 * np.sin(self.ph + t * 1.7))
        h = self.h + 0.14 * np.sin(self.ph * 2 + t * 2.1) + stijg * (0.4 + self.gr * 0.5)
        return self.mid + np.stack([np.cos(a) * r, np.sin(a) * r * 0.92, h], 1)

    def voortgang(self, t):
        u = np.clip((t - self.t0) / self.d, 0, 1)
        return u * u * (3 - 2 * u) * 0.75 + 0.25 * u

    def pos(self, t):
        e = self.voortgang(t)[:, None]
        P = [np.array(q, float) * np.array([1, self.kant, 1]) for q in ((-7, 66, 50), (15, 36, 37), (-7, 7, 15), (0, 0, 0.0))]
        as_ = self.mid + P[0] * (1 - e) ** 3 + 3 * P[1] * e * (1 - e) ** 2 + 3 * P[2] * e * e * (1 - e) + P[3] * e ** 3
        a = (self.a + self.w * t)[:, None] + 3.4 * (1 - e)
        r = self.R0[:, None] * (1 - e) ** 1.7 + self.r[:, None] * (1 + 0.10 * np.sin(self.ph + t * 1.7))[:, None] * e
        s2, c2 = np.sin(a) * r, np.cos(a) * r
        h = (self.h + 0.14 * np.sin(self.ph * 2 + t * 2.1))[:, None] * e
        return as_ + np.concatenate([c2, s2 * 0.92 * e, s2 * (1 - e) + h], 1)

    def kleur(self, t, sterk=1.0):
        c = np.array([[5.4, 3.0, 0.95]]) * (1 - self.tint[:, None]) + np.array([[5.2, 4.3, 2.8]]) * self.tint[:, None]
        tw = 0.72 + 0.28 * np.sin(self.ph + t * 11)
        return c * (sterk * tw * self.gr)[:, None]


# =================================================================== 16. de sterren vallen
class S20(Zit):
    """Dan... beweegt er iets aan de hemel. Eentje. Tien. Honderden."""
    naam, duur = 'S20', 4.0
    sneeuw_robot = 0.75
    Z = Zwerm(820, 4, 0.95, 2.75)

    def _kop(self, t):
        return KS((0.35, (-5.5, 70, SZ + 40)), (1.4, (-3.6, 52, SZ + 21)), (2.2, (0.9, 41.0, SZ + 6.0)), (2.75, (1.05, 36.2, SZ + 2.0)), (3.2, (0.35, 35.95, SZ + 1.15)), (4.0, (-0.32, 36.25, SZ + 0.92)))(t)

    def ster(self, t):
        c = self._kop(t)
        v = self._kop(t + 0.03) - c
        rol = clamp(v[0] * 60, -28, 28)
        return dict(m=T(*c) @ euler(-8, K((2.6, -20), (4, -28))(t), rol) @ S(1.0 if t > 0.5 else 0.001), kracht=1.45, licht=22 if t > 1.6 else 0, juich=0.6 + 0.4 * math.sin(t * 9), mond='open', ogen='open', oog=1.05)

    def robot(self, t): return dood()
    def gezicht(self, t): return dict(aan=0.0)
    def batterij(self, t): return dict(txt='0%', vul=0.0, kleur=(150, 60, 55), aan=0.42)
    def lampje(self, t): return 0.0
    def paalbeeld(self, t): return dict(txt='0%', vul=0.0, kleur=(150, 60, 55), aan=0.0)
    def grond(self): return dict(midden=(0, 35.6), r=(3.0, 3.6), n=(420, 460))

    def camera(self, t):
        h = handheld(t, 0.012, 0.5, 161)
        z = K((0, 1.75), (0.5, 1.9), (1.5, 4.0, 'io2'), (2.1, 3.9), (3.3, 1.55, 'io2'), (4.0, 1.42))(t)
        u = ei(t, 2.0, 4.0)
        return dict(oog=np.array([-0.70 + 0.35 * u, 32.35 + 0.55 * u, SZ + 0.62]) + h, doel=np.array([0.05, 37.4, SZ + z]) + h * 0.4, lens=31, f=4.0, scherp=(0, 37.0, SZ + 0.7))

    def _g(self, t): return ei(t, 1.7, 3.4, 'in')

    def lampen(self):
        def boven(t): return ((0.4, 36.0, SZ + 6.0), (0, 37.0, SZ), 270.0 * self._g(t))
        def voor(t): return ((1.6, 34.6, SZ + 1.6), (0, 37.0, SZ + 0.6), 34.0 * self._g(t))
        return [('sleutel', 'AREA', 2.0, (0.50, 0.70, 1.0), lambda t: ((-2.6, 34.6, SZ + 3.4), (0, 37.2, SZ + 0.6), 15.0)),
                ('boven', 'AREA', 5.0, (1.0, 0.70, 0.34), boven), ('voor', 'AREA', 1.6, (1.0, 0.62, 0.26), voor)]

    def lichten(self, t):
        g = self._g(t)
        return (self.ster_licht(t, 0.34) if t > 0.45 else []) + [((0, 37.0, SZ + 1.2), WARM, 2.6 * g, 0.6 * g)]

    def sprites(self, t):
        Z = self.Z
        e = Z.voortgang(t)[:, None]
        k = Z.kleur(t) * np.clip((t - Z.t0 + 0.15) / 0.2, 0, 1)[:, None]
        g = clamp(1 - 0.6 * self._g(t))
        # hoofdje met staart; geland = klein en zacht
        out = [dict(p=Z.pos(t), p0=Z.pos(t - (0.030 - 0.018 * e[:, 0])), r=0.0062, zacht=1.3, kleur=k * (0.95 - 0.50 * e), min_px=1.30, kruis=6, kruislicht=0.30, uitsmeer=False, camblur=False, max_coc=14, nabij=(1.0, 2.6)),
               dict(p=Z.pos(t - 0.028), p0=Z.pos(t - 0.10), r=0.0050, kleur=k * 0.20 * (1 - e) * (0.4 + 0.6 * g), min_px=1.0, uitsmeer=False, camblur=False, max_coc=14, nabij=(1.0, 2.6))]
        if t > 0.38:
            f = ei(t, 0.38, 0.8)
            c = self._kop(t)
            d = c - self._kop(t - 0.02)
            L = min(9.0, np.linalg.norm(d) / 0.02 * 0.30)
            p, r, kk = lijn_deeltjes(c, d / (np.linalg.norm(d) + 1e-9), L, 70, 0.085, 0.008, (1.0, 0.70, 0.32), 2.6 * f)
            out.append(dict(p=p, r=r, kleur=kk, dof=False, min_px=1.1))
            if t < 2.0:
                out.append(dict(p=c[None], r=0.10, kleur=np.array([[9, 6.5, 3.4]]) * f, dof=False, min_px=2.6, kruis=12, kruislicht=0.6))
        return out

    def stemming(self, t):
        s = super().stemming(t)
        g = self._g(t)
        s.update(maan=0.32, amb=0.80 + 0.5 * g, zicht=0.75 + 0.35 * g, horizon=tuple(np.array((0.024, 0.052, 0.120)) * (1 - g) + np.array((0.090, 0.075, 0.120)) * g))
        return s

    def kleur(self, t):
        g = self._g(t)
        return dict(ev=1.05 - 0.15 * g, gloed=0.12 + 0.03 * g, vignet=0.87 - 0.30 * g, sat=1.0 + 0.22 * ei(t, 1.0, 2.5))

    def sneeuw(self, t): return dict(n=900, r=0.0060, doos=(8, 11, 8), val=0.5, ver=13)


# =================================================================== 17. 100%
class S21(Zit):
    """0%... 1%... 100%. En dan gaan zijn oogjes open."""
    naam, duur = 'S21', 4.35
    Z = Zwerm(330, 9, 0, 0.01, rmin=0.62, rmax=1.9, hoog=1.9)
    TIK, VOL, OOG = 0.42, 2.25, 2.92

    def _pct(self, t):
        u = clamp((t - self.TIK) / (self.VOL - self.TIK))
        return 0 if t < self.TIK else max(1, int(round(100 * u ** 2.3)))

    def ster(self, t):
        R = fk(dood())['root']
        c = KS((0, (0.36, -0.52, 0.42)), (0.30, (0.215, -0.40, 0.31)), (0.42, (0.205, -0.385, 0.305)), (0.62, (0.25, -0.44, 0.36)), (1.3, (0.42, -0.42, 0.62)), (2.4, (0.40, -0.30, 1.00)), (3.4, (0.355, -0.32, 0.99)), (4.35, (0.33, -0.36, 0.93)))(t)
        c = c + np.array([0, 0, 0.018 * math.sin(t * 5)])
        rol = K((0, 0), (0.42, 14), (0.7, 0), (4.3, 0))(t) + 6 * math.sin(t * 3.4) * ei(t, 0.7, 1.2)
        return dict(m=R @ T(*c) @ euler(-4, K((0, -30), (0.42, -42), (1.0, -10), (2.8, -14), (4.3, -26))(t), rol), kracht=K((0, 1.0), (0.42, 1.45, 'out'), (0.9, 1.0), (4.3, 1.05))(t), licht=13, juich=ei(t, 3.2, 3.5) * (0.6 + 0.4 * math.sin(t * 12)), ogen='open' if t < 3.55 else 'blij',
                    knip=knipper(t, (0.9, 2.5)), mond='-' if t < 0.5 else 'lach' if t < 3.1 else 'open', blik=(-0.7, -0.1), oog=1.08)

    def robot(self, t):
        o = self.OOG
        hp = K((0, 25.5), (o - 0.12, 25.5), (o + 0.05, 23), (o + 0.42, -7, 'back'), (o + 0.8, -3), (4.35, -4))(t)
        hr = K((0, 9), (o, 9), (o + 0.42, 0), (4.35, 3))(t)
        hy = K((0, 0), (o + 0.55, 0), (o + 0.80, 13, 'io'), (4.35, 14))(t)
        p = dood(dict(head=(hp, hy, hr)))
        p['squash'] = K((0, 0.95), (o - 0.05, 0.95), (o + 0.30, 1.06, 'back'), (o + 0.55, 1.0), (4.35, 1))(t)
        a = ei(t, o + 0.55, o + 1.0, 'back')
        for k, sx in (('hl', -1), ('hr', 1)):
            nu = np.array(p[k])
            p[k] = tuple(nu + (np.array([sx * 0.27, -0.24, 0.40]) - nu) * a)
        return p

    def gezicht(self, t):
        o = self.OOG
        if t < o:
            fl = 0.0
            if o - 0.42 < t < o - 0.36 or o - 0.22 < t < o - 0.16:
                fl = 0.5
            return dict(aan=fl, uit=0.46)
        uit = 0.46 * (1 - ei(t, o, o + 0.16))
        return dict(uit=uit if uit > 0.01 else 0, knip=max(0.86 * (1 - ei(t, o + 0.12, o + 0.36, 'out')), knipper(t, (o + 0.50, o + 0.72), 0.15)), groot=K((0, 0.95), (o + 0.2, 0.95), (o + 0.42, 1.28, 'back'), (o + 1.0, 1.2))(t),
                    look=(K((0, 0), (o + 0.55, 0), (o + 0.75, 0.55), (4.35, 0.55))(t), K((0, 0), (o + 0.3, 0.3), (4.35, 0.2))(t)), blij=ei(t, o + 1.12, o + 1.34), blos=0.9 * ei(t, o + 1.0, o + 1.3), aan=1.0 + 0.5 * math.exp(-(t - o) / 0.12))

    def batterij(self, t):
        n = self._pct(t)
        if n == 0:
            return dict(txt='0%', vul=0.0, kleur=(150, 60, 55), aan=0.45)
        u = n / 100
        c = np.array(ROOD) * (1 - clamp(u / 0.30)) + np.array((255, 190, 40)) * clamp(u / 0.30)
        c = c * (1 - clamp((u - 0.35) / 0.35)) + np.array(GROEN) * clamp((u - 0.35) / 0.35)
        return dict(txt=f'{n}%', vul=u, kleur=tuple(c), aan=1.0 + 0.8 * math.exp(-(t - self.TIK) / 0.12) + 0.7 * puls(t, (self.VOL,), 0.5), bliksem=0.0 if n < 3 else 0.9 if n < 100 else 0.0)

    def lampje(self, t): return 0.0 if t < self.OOG else 2.4

    def camera(self, t):
        F = fk(dood())
        D = pt(F['body'], (0, -0.18, 0.012))
        H = pt(F['head'], (0, -0.20, 0.02))
        H2 = np.array([0.085, H[1], SZ + 0.72])
        u = ei(t, 2.28, 2.80, 'io2')
        h = handheld(t, 0.006, 0.7, 171)
        a = D + np.array([-0.10 + 0.03 * t, -0.80 + 0.03 * t, 0.10])
        K2 = H2 + np.array([0.058, 0, 0])      # allebei de gezichtjes helemaal in beeld
        b = K2 + np.array([-0.20 + 0.05 * (t - 2.5), -1.50 + 0.05 * (t - 2.5), 0.02])
        return dict(oog=a + (b - a) * u + h, doel=D + (K2 - D) * u + h * 0.4, lens=lerp(47, 39.5, u), f=lerp(4.5, 2.8, u), scherp=tuple(D + (H2 + np.array([0, 0.02, 0]) - D) * u))

    def lampen(self):
        def g(t): return 0.35 + 0.65 * ei(t, 0.5, 2.2)
        return [('sleutel', 'AREA', 1.4, (0.55, 0.72, 1.0), lambda t: ((-1.9, 35.4, SZ + 2.1), (0, 37.1, SZ + 0.6), 7.0)),
                ('boven', 'AREA', 3.0, (1.0, 0.70, 0.34), lambda t: ((0.5, 36.0, SZ + 3.6), (0, 37.0, SZ), 90.0 * g(t))),
                ('voor', 'AREA', 1.0, (1.0, 0.62, 0.26), lambda t: ((-1.2 + 0.5 * math.sin(t * 2), 35.3, SZ + 0.9), (0, 37.0, SZ + 0.5), 13.0 * g(t))),
                ('groen', 'POINT', 0.10, (0.25, 1.0, 0.5), lambda t: (tuple(pt(fk(dood())['body'], (0, -0.36, 0.0))), None, 1.6 * ei(t, 1.4, 2.25)))]

    def lichten(self, t): return self.ster_licht(t, 0.20) + [((0, 37.0, SZ + 1.0), WARM, 3.0, 0.0)]

    def sprites(self, t):
        Z = self.Z
        q = t * 1.0
        return [dict(p=Z.draai(q), p0=Z.draai(q - 0.012), r=0.0066, zacht=1.3, kleur=Z.kleur(t, 0.95), min_px=1.4, kruis=7, kruislicht=0.35, max_coc=42, nabij=(0.35, 0.9))]

    def stemming(self, t):
        s = super().stemming(t)
        s.update(maan=0.30, amb=1.3, horizon=(0.080, 0.075, 0.120))
        return s

    def kleur(self, t): return dict(ev=0.95, gloed=0.14, flits=0.16 * math.exp(-max(0, t - self.TIK) / 0.09) * (t >= self.TIK) + 0.20 * math.exp(-max(0, t - self.VOL) / 0.10) * (t >= self.VOL))
    def sneeuw(self, t): return dict(n=350, r=0.0040, doos=(4, 6, 4), val=0.4, ver=6)


# =================================================================== 18. omhelzing
class S22(Zit):
    """In zijn armen. En achter hen springt het licht weer aan."""
    naam, duur = 'S22', 3.4
    paal_lamp, glans = 0.42, 0.35
    Z = Zwerm(700, 12, 0, 0.01, rmin=0.70, rmax=2.8, hoog=2.4)
    AAN = 1.25

    def _c(self, t):
        return KS((0, (0.33, -0.40, 0.93)), (0.18, (0.31, -0.46, 0.95)), (0.42, (0.13, -0.34, 0.52)), (0.58, (0.115, -0.275, 0.415)), (0.85, (0.118, -0.270, 0.420)), (3.7, (0.118, -0.270, 0.420)))(t)

    def _basis(self, t):
        w = ei(t, 0.42, 0.75)
        wieg = math.sin((t - 0.6) * 3.6) * w
        p = zitten(t, dict(head=(K((0, -4), (0.45, 2), (0.7, 10), (2.1, 9), (2.6, -5), (3.7, -7))(t), K((0, 14), (0.6, 6), (3.7, 4))(t), 3 - 15 * w + 3 * wieg)))
        p['lean'] = (-6 + 5 * math.exp(-((t - 0.55) / 0.12) ** 2) * -1.0, 0, 3.0 * wieg)
        p['squash'] = 1 - 0.07 * puls(t, (0.52,), 0.35) + 0.01 * math.sin(t * 3)
        return p

    def ster(self, t):
        F = fk(self._basis(t))
        R = F['root'] if t < 0.0 else F['root']
        w = ei(t, 0.42, 0.75)
        wieg = math.sin((t - 0.6) * 3.6) * w
        c = self._c(t)
        m = R @ T(*c) @ euler(-6, K((0, -26), (0.5, -10), (3.7, -8))(t), 12 * w + 5 * wieg + 10 * math.sin(t * 9) * (1 - w))
        return dict(m=m, kracht=1.02, licht=15, juich=1 - w, ogen='blij', mond='open' if t < 0.9 else 'lach', open=0.9)

    def robot(self, t):
        p = self._basis(t)
        c = self._c(t)
        w = ei(t, 0.16, 0.52, 'io')
        for k, sx in (('hl', -1), ('hr', 1)):
            a = np.array([sx * 0.27, -0.24, 0.40])
            b = np.array([sx * 0.33, -0.34, 0.60])
            k0 = a + (b - a) * ei(t, 0.0, 0.22)
            doel = np.array([c[0] + sx * 0.140, c[1] - 0.075, c[2] - 0.055])
            p[k] = tuple(k0 + (doel - k0) * w)
            p[k + 'r'] = tuple(np.array([-30, 0, -sx * 20]) * (1 - w) + np.array([-70, -sx * 34, 0]) * w)
            p[k + 'elb'] = (sx * 1.0, 0.2, -0.6)
        return p

    def gezicht(self, t): return dict(blij=1.0, blos=1.0, look=(0.1, 0.1))
    def batterij(self, t): return dict(txt='100%', vul=1.0, kleur=GROEN, aan=1.0)
    def lampje(self, t): return 2.4

    def paal(self, t):
        a = self.AAN
        return K((0, 0), (a, 0), (a + .01, 0.7), (a + .06, 0.6), (a + .07, 0.05), (a + .15, 0.05), (a + .16, 0.9), (a + .21, 0.8), (a + .22, 0.2), (a + .27, 0.2), (a + .30, 1.25, 'out'), (a + .7, 1.0), (9, 1.0))(t)

    def paalbeeld(self, t): return dict(txt='0%', vul=0.0, kleur=(150, 60, 55), aan=0.1) if t < self.AAN else dict(txt='100%', vul=1.0, kleur=GROEN, aan=1.0)
    def grond(self): return dict(midden=(0, 36.0), r=(2.6, 2.8), n=(420, 440))

    def camera(self, t):
        u = ei(t, 0.75, self.duur, 'io')
        h = handheld(t, 0.008, 0.6, 181)
        a, b = np.array([-0.12, 35.25, SZ + 0.74]), np.array([-0.95, 33.05, SZ + 0.78])
        return dict(oog=a + (b - a) * u + h, doel=np.array([lerp(0.07, 0.02, u), 37.1, SZ + lerp(0.68, 1.36, u)]) + h * 0.4, lens=lerp(41, 33.5, u), f=2.8, scherp=(0, 36.95, SZ + 0.6))

    def lampen(self):
        return [('sleutel', 'AREA', 1.4, (0.55, 0.72, 1.0), lambda t: ((-2.1, 35.0, SZ + 2.3), (0, 37.1, SZ + 0.6), 9.0)),
                ('boven', 'AREA', 4.0, (1.0, 0.70, 0.34), lambda t: ((0.5, 36.0, SZ + 4.4), (0, 37.0, SZ), 150.0 - 80 * ei(t, self.AAN, self.AAN + 0.5))),
                ('voor', 'AREA', 1.4, (1.0, 0.62, 0.26), lambda t: ((1.5, 34.8, SZ + 1.2), (0, 37.0, SZ + 0.5), 24.0))]

    def lichten(self, t): return self.ster_licht(t, 0.22) + [((0, 37.0, SZ + 1.2), WARM, 3.5, 0.0)] + self.paal_licht(t, 0.55)

    def sprites(self, t):
        Z = self.Z
        st = 0.9 * max(0, t - 1.2) ** 1.7
        wd = 1 + 0.22 * max(0, t - 1.2)
        q = 4.35 + t
        return [dict(p=Z.draai(q, st, wd), p0=Z.draai(q - 0.012, st - 0.008, wd), r=0.0068, zacht=1.3, kleur=Z.kleur(t, 1.0), min_px=1.4, kruis=7, kruislicht=0.35, max_coc=30, nabij=(0.6, 1.8))]

    def stemming(self, t):
        s = super().stemming(t)
        s.update(maan=0.30, amb=1.35, horizon=(0.085, 0.078, 0.125))
        return s

    def kleur(self, t): return dict(ev=0.92 - 0.22 * ei(t, self.AAN, self.AAN + 0.5), gloed=0.13)
    def sneeuw(self, t): return dict(n=700, r=0.0052, doos=(6, 9, 6), val=0.4, ver=9)


# =================================================================== 19. zijn vriend
class S23(Shot):
    """De robot die het niet haalde (shot 3)... ook zijn batterij loopt vol."""
    naam, duur = 'S23', 2.75
    sjaal_robot = False
    robot_kleur = 'oranje'
    sneeuw_robot = 1.15
    X, Y = 0.46, 2.52
    TIK, VOL, OOG = 0.34, 0.98, 1.10
    Z = Zwerm(230, 23, -1.05, 0.55, midden=(0.46, 2.52, grond_z(0.46, 2.52)), rmin=0.62, rmax=1.9, hoog=2.0, kant=-1)

    def _z(self): return grond_z(self.X, self.Y)

    def robot(self, t):
        o = self.OOG
        w = ei(t, o + 0.08, o + 0.40, 'back')
        blij = ei(t, 1.70, 2.10, 'zacht')
        hop = 0.10 * abs(math.sin((t - 1.95) * 9.5)) if 1.95 < t < 2.61 else 0
        ril = 1.2 * math.sin(t * 60) * ei(t, 0.5, 0.9) * (1 - ei(t, o, o + 0.1))
        hy = K((0, 5), (o + 0.3, 2), (1.55, 0), (1.72, 30, 'io'), (1.95, 26), (2.12, -4, 'io'))(t)
        p = dict(pos=(self.X, self.Y, self._z()), yaw=170, off=(0, 0, hop), head=(21 - 28 * w + ril * 0.5, hy, 6 - 6 * w + ril + 5 * math.sin((t - 1.95) * 9.5) * blij), lean=(7 - 9 * w, 0, 2 - 2 * w),
                 squash=1 + 0.06 * puls(t, (o + 0.12,), 0.4) - 0.05 * puls(t, (1.90,), 0.15))
        for k, sx in (('hl', -1), ('hr', 1)):
            a = np.array([sx * 0.27, -0.055, 0.27])
            b = np.array([sx * 0.44, -0.10, 0.80 + 0.03 * math.sin(t * 19 + sx)])
            p[k] = tuple(a + (b - a) * blij)
            p[k + 'r'] = (0, 0, sx * (-8 + 168 * blij))
        p['fl'], p['fr'] = (-0.105, 0.0, hop), (0.105, 0.0, hop)
        return p

    def gezicht(self, t):
        o = self.OOG
        if t < o:
            return dict(aan=0.0, uit=0.46)
        uit = 0.46 * (1 - ei(t, o, o + 0.12))
        return dict(uit=uit if uit > 0.01 else 0, knip=max(0.86 * (1 - ei(t, o + 0.08, o + 0.26, 'out')), knipper(t, (o + 0.40,), 0.14)), groot=K((0, 0.95), (o + 0.1, 0.95), (o + 0.30, 1.28, 'back'), (3, 1.2))(t),
                    look=(K((0, 0), (1.52, 0), (1.66, 0.8), (1.98, 0.7), (2.1, 0))(t), 0.15), blij=ei(t, 2.02, 2.18), blos=0.9 * ei(t, 1.95, 2.2), aan=1.0 + 0.5 * math.exp(-(t - o) / 0.12))

    def _pct(self, t):
        u = clamp((t - self.TIK) / (self.VOL - self.TIK))
        return 0 if t < self.TIK else max(1, int(round(100 * u ** 1.7)))

    def batterij(self, t):
        n = self._pct(t)
        if n == 0:
            return dict(txt='0%', vul=0.0, kleur=(150, 60, 55), aan=0.45)
        u = n / 100
        c = np.array(ROOD) * (1 - clamp(u / 0.30)) + np.array((255, 190, 40)) * clamp(u / 0.30)
        c = c * (1 - clamp((u - 0.35) / 0.35)) + np.array(GROEN) * clamp((u - 0.35) / 0.35)
        return dict(txt=f'{n}%', vul=u, kleur=tuple(c), aan=1.0 + 0.8 * math.exp(-(t - self.TIK) / 0.12) + 0.6 * puls(t, (self.VOL,), 0.4), bliksem=0.9 if 3 <= n < 100 else 0.0)

    def lampje(self, t): return 0.0 if t < self.VOL else 2.4

    def grond(self):
        l2 = Loop(lambda s: (0.46, 2.52 + s), lambda t: 0.0)
        return dict(midden=(0.4, 2.7), r=(2.2, 2.5), n=(480, 520), stappen=[(x, y, w, -99) for x, y, w, _ in l2.afdrukken(0, 1, 18)])

    def bouw(self, ctx, W, M):
        # de sneeuwmuts vliegt van zijn hoofd
        T0 = self.OOG + 0.16
        for i, c in enumerate(ctx.rob.caps):
            b = np.array(c.matrix_basis)
            for f in range(ctx.F0 - 1, ctx.F1 + 2):
                u = max(0.0, (f - 1) / FPS - T0)
                v = (0.35, 1.0, 2.5) if i == 0 else ((-1) ** i * 0.9, 0.5, 1.4)
                q = np.array(v) * u + np.array([0, 0, -4.9 * u * u])
                ctx.bk.matrix(c, f, T(*q) @ b @ euler(-150 * u, 0, 60 * u) @ S(max(0.01, 1 - 1.9 * u)))
        ms = W.bevroren(ctx.work)
        plek = [(k, x, y, r, kt) for (k, x, y, r, kt) in VRIENDEN if y < 1.9] + [(1, -1.55, -2.6, 182, (2, 0)), (2, 1.75, -5.0, 176, (0, 3)), (1, -0.55, -5.6, 184, (0, -2)), (0, 0.10, -9.5, 178, (2, 2)), (2, -2.9, -8.0, 186, (1, 0)), (0, 3.4, -9.0, 172, (0, 0))]
        for i, (k, x, y, r, kt) in enumerate(plek):
            o = W.zet(ms[k], f'vr{i}', x, y, r, kt)
            a = 1.42 + 0.075 * math.hypot(x - self.X, y - self.Y) + 0.04 * (i % 3)
            for f in range(ctx.F0 - 1, ctx.F1 + 2):
                ctx.bk.rec(o, 'color', f, (aan_flits(max(0, (f - 1) / FPS), a), 0, 0, 1))

    def camera(self, t):
        z = grond_z(0, 3)
        h = handheld(t, 0.012, 0.6, 201)
        u = ei(t, 0, self.duur)
        return dict(oog=np.array([0.16 + 0.05 * u, 5.42 - 0.42 * u, z + 0.74]) + h, doel=np.array([0.36, 2.3, z + 0.70 + 0.05 * u]) + h * 0.5, lens=41, f=2.4, scherp=(0.46, 2.72, z + 0.7))

    def _g(self, t): return ei(t, 0.0, 1.2)

    def lampen(self):
        z = grond_z(0, 3)
        return [('sleutel', 'AREA', 1.4, (0.62, 0.78, 1.0), lambda t: ((-1.7, 4.6, z + 2.1), (0.4, 2.4, z + 0.6), 20.0)),
                ('boven', 'AREA', 2.6, (1.0, 0.70, 0.34), lambda t: ((0.9, 3.6, z + 3.4), (0.46, 2.5, z), 12 + 95.0 * self._g(t))),
                ('achter', 'AREA', 1.6, (1.0, 0.62, 0.26), lambda t: ((1.9, 0.9, z + 1.9), (0.46, 2.5, z + 0.7), 8 + 45.0 * self._g(t)))]

    def lichten(self, t): return [((self.X, self.Y, self._z() + 1.0), WARM, 2.4 * self._g(t), 0.0)]

    def sprites(self, t):
        Z = self.Z
        e = Z.voortgang(t)[:, None]
        k = Z.kleur(t) * np.clip((t - Z.t0 + 0.15) / 0.2, 0, 1)[:, None]
        out = [dict(p=Z.pos(t), p0=Z.pos(t - (0.030 - 0.018 * e[:, 0])), r=0.0062, zacht=1.3, kleur=k * (0.95 - 0.40 * e), min_px=1.30, kruis=7, kruislicht=0.35, uitsmeer=False, camblur=False, max_coc=20, nabij=(0.7, 1.8)),
               dict(p=Z.pos(t - 0.028), p0=Z.pos(t - 0.10), r=0.0050, kleur=k * 0.20 * (1 - e), min_px=1.0, uitsmeer=False, camblur=False, max_coc=20, nabij=(0.7, 1.8))]
        # poedersneeuw als de muts eraf vliegt
        u = t - (self.OOG + 0.16)
        if 0 < u < 1.2:
            rg = np.random.default_rng(5)
            n = 170
            a = rg.uniform(0, 6.283, n)
            st = np.array([self.X, self.Y, self._z() + 1.02]) + np.stack([np.cos(a) * rg.uniform(0, 0.27, n), np.sin(a) * rg.uniform(0, 0.2, n), rg.uniform(0, 0.08, n)], 1)
            vv = np.stack([np.cos(a) * rg.uniform(0.2, 1.3, n), np.sin(a) * rg.uniform(0.2, 1.0, n), rg.uniform(0.4, 2.3, n)], 1)

            def pos(q): return st + vv * (1 - math.exp(-2.2 * max(0, q))) / 2.2 + np.array([0, 0, -1.7]) * max(0, q) ** 2
            out.append(dict(p=pos(u), p0=pos(u - 0.02), r=rg.uniform(0.004, 0.013, n), kleur=np.array([[0.95, 0.85, 0.75]]) * (1 - clamp(u / 1.2)) ** 1.2, zacht=1.2))
        return out

    def stemming(self, t):
        s = super().stemming(t)
        g = self._g(t)
        s.update(amb=1.0 + 0.3 * g, maan=0.45, horizon=tuple(np.array((0.040, 0.062, 0.125)) * (1 - g) + np.array((0.095, 0.080, 0.125)) * g))
        return s

    def kleur(self, t): return dict(ev=1.12 - 0.10 * self._g(t), gloed=0.13, flits=0.09 * math.exp(-max(0, t - self.VOL) / 0.10) * (t >= self.VOL))
    def sneeuw(self, t): return dict(n=600, r=0.0056, doos=(6, 9, 6), val=0.5, ver=10)


def aan_flits(t, a):
    """een scherm dat aanspringt: flits, flakker, aan"""
    return K((0, 0), (a, 0), (a + 0.05, 1.2), (a + 0.09, 0.2), (a + 0.16, 1.5, 'out'), (a + 0.5, 1.0), (99, 1.0))(t)


# =================================================================== 20. het hele dal
def _dal():
    rg = np.random.default_rng(14)
    # dichtbij op de helling: met de hand gezet, zodat je ze goed ziet wakker worden
    out = [(2.95, 30.9, 0, 186, 2, 0.0), (0.02, 30.2, 1, 172, -2, 0.10), (3.95, 28.0, 1, 190, 0, 0.06), (1.72, 27.6, 2, 181, 3, 0.02),
           (-1.05, 27.2, 0, 170, 1, 0.12), (2.85, 25.4, 2, 187, -2, 0.0), (0.45, 24.6, 0, 176, 2, 0.08), (4.75, 24.4, 0, 192, 2, 0.10),
           (-2.0, 23.6, 2, 168, 0, 0.0), (1.75, 22.6, 1, 182, 2, 0.12), (3.7, 22.2, 1, 188, -3, 0.04)]
    while len(out) < 88:
        y = 16 - 66 * rg.uniform(0, 1) ** 0.85
        x = 0.8 + rg.uniform(-1, 1) * (3.5 + (33 - y) * 0.36)
        if all(math.hypot(x - q[0], y - q[1]) > 1.7 for q in out):
            out.append((x, y, int(rg.integers(0, 3)), 180 + rg.uniform(-22, 22), rg.uniform(-3, 3), rg.uniform(-0.12, 0.12)))
    return out


DAL = _dal()


class S24(Shot):
    """Samen onder een sjaal. En in het dal gaan een voor een alle lichtjes weer aan."""
    naam, duur = 'S24', 5.2
    sjaal_robot, sjaal_ster = True, True
    Q = (1.35, 35.15)

    def _z(self): return grond_z(*self.Q)
    def _aan(self, x, y, j): return 0.55 + 0.036 * math.hypot(x - 1.3, y - 35) + j

    def robot(self, t):
        w = ei(t, 1.6, 2.3)
        wijs = K((0, 0), (0.42, 0), (0.95, 1, 'zacht'), (1.75, 1), (2.2, 0))(t)
        p = zit(dict(pos=(*self.Q, self._z()), yaw=2))
        p['head'] = (K((0, -3), (1.6, -5), (2.3, 0), (5.3, -4))(t), K((0, 8), (0.8, -4), (1.6, 0), (2.4, 10))(t), -13 * w + 1.5 * math.sin(t * 1.6))
        p['lean'] = (-5, 0, -5 * w + 0.8 * math.sin(t * 1.6))
        nu = np.array(p['hl'])
        p['hl'] = tuple(nu + (np.array([-0.40, -0.42, 0.62]) - nu) * wijs)
        p['hlr'] = tuple(np.array(p.get('hlr', (0, 0, 8.0)), float) * (1 - wijs) + np.array([-105, 20, 0]) * wijs)
        p['hr'] = (0.31, -0.02, 0.20)
        return p

    def ster(self, t):
        z = self._z()
        hop = 0.10 * abs(math.sin((t - 0.7) * 8.5)) * (1 if 0.7 < t < 1.81 else 0)
        w = ei(t, 1.8, 2.4)
        sq = 1 - 0.10 * math.cos((t - 0.7) * 17) * (1 if 0.7 < t < 1.81 else 0)
        m = T(self.Q[0] + 0.485 - 0.05 * w, self.Q[1] - 0.07, z + 0.215 + hop) @ euler(-6, 4, 10 * w + 2 * math.sin(t * 1.6)) @ S(1 / math.sqrt(sq), 1 / math.sqrt(sq), sq)
        return dict(m=m, kracht=1.0 + 0.05 * math.sin(t * 3), licht=15, juich=0.7 * (0.7 < t < 1.9))

    def gezicht(self, t): return dict(blij=1.0, blos=1.0)
    def batterij(self, t): return dict(txt='100%', vul=1.0, kleur=GROEN)
    def lampje(self, t): return 2.2
    def grond(self): return dict(midden=(1.4, 35.2), r=(1.8, 1.8), n=(560, 620))

    def bouw(self, ctx, W, M):
        ms = W.bevroren(ctx.work)
        for i, (x, y, k, yaw, kt, j) in enumerate(DAL):
            o = W.zet(ms[k], f'd{i}', x, y, yaw, (kt, kt * 0.5))
            a = self._aan(x, y, j)
            z0 = float(hoogte(x, y)) - 0.05
            B = T(x, y, z0) @ Rz(math.radians(yaw)) @ Rx(math.radians(kt)) @ Ry(math.radians(kt * 0.5))
            for f in range(ctx.F0 - 1, ctx.F1 + 2):
                t = (f - 1) / FPS
                ctx.bk.rec(o, 'color', f, (aan_flits(t, a), 0, 0, 1))
                if y > 20:       # sprongetje van blijdschap
                    u = t - a - 0.42 - 0.5 * abs(j)
                    n = 3 + int(100 * abs(j)) % 3
                    h = abs(math.sin(u * 8.2)) if 0 < u < n * math.pi / 8.2 else 0.0
                    sq = 1 - 0.07 * (math.cos(u * 16.4) if 0 < u < n * math.pi / 8.2 else 0.0)
                    ctx.bk.matrix(o, f, T(0, 0, 0.17 * h) @ B @ S(1 / math.sqrt(sq), 1 / math.sqrt(sq), sq))
        ob, m = W.stad((8, -118), 170, 170)
        for f in range(ctx.F0 - 1, ctx.F1 + 2):
            ctx.bk.rec(m.node_tree, 'nodes["aan"].outputs[0].default_value', f, ei((f - 1) / FPS, 1.7, 4.0, 'lin'))
        # een sjaal voor twee
        import bpy
        lint = M.Ribbon("samen", 7, 0.041, 0.014, bpy.data.materials['sjaal'], 0.0)
        for f in range(ctx.F0 - 1, ctx.F1 + 2):
            t = max(0, (f - 1) / FPS)
            A = pt(fk(self.robot(t))['body'], (0.115, 0.110, 0.195))
            B = pt(self.ster(t)['m'], (-0.030, 0.098, -0.086))
            pts = [A + (B - A) * u + np.array([0, 0.045 * math.sin(math.pi * u), -0.050 * math.sin(math.pi * u)]) for u in np.linspace(0, 1, 7)]
            lint.set(ctx.bk, f, pts, math.pi / 2)

    def camera(self, t):
        z = self._z()
        u = ei(t, 0, self.duur, 'io')
        h = handheld(t, 0.008, 0.35, 191)
        return dict(oog=np.array([1.72 - 0.08 * u, 37.75 + 0.85 * u, z + 1.10 + 0.62 * u]) + h, doel=np.array([1.60, 26.0, z + 0.35 + 0.42 * u]) + h * 0.3, lens=37 - 3.0 * u, f=5.0, scherp=(1.5, 34.9, z + 0.5))

    def lampen(self):
        z = self._z()
        return [('sleutel', 'AREA', 1.6, (0.55, 0.74, 1.0), lambda t: ((-0.6, 37.0, z + 2.4), (*self.Q, z + 0.5), 12.0)),
                ('groen', 'AREA', 1.2, (0.20, 1.0, 0.48), lambda t: ((0.2, 37.7, z + 3.0), (*self.Q, z + 0.5), 26.0)),
                ('goud', 'AREA', 3.0, (1.0, 0.70, 0.34), lambda t: ((2.8, 33.6, z + 3.4), (*self.Q, z + 0.3), 44.0))]

    def lichten(self, t): return self.ster_licht(t, 0.24)

    def sprites(self, t):
        # oogjes van de robots gloeien op in de verte, en opstijgende sterretjes
        p, k, r = [], [], []
        for (x, y, _, yaw, kt, j) in DAL:
            a = self._aan(x, y, j)
            v = K((0, 0), (a, 0), (a + 0.05, 1.6), (a + 0.09, 0.2), (a + 0.16, 2.6, 'out'), (a + 0.6, 1.0), (99, 1.0))(t)
            if v > 0.01:
                p.append((x, y + 0.34, float(hoogte(x, y)) + 0.86))
                k.append(np.array([0.55, 2.2, 2.6]) * v * 0.55)
                r.append(0.075)
        out = []
        if p:
            out.append(dict(p=np.array(p), r=np.array(r), kleur=np.array(k), min_px=2.0, kruis=5, kruislicht=0.30, dof=False, zacht=1.6))
        rg = np.random.default_rng(17)
        n = 260
        x, y = rg.uniform(-22, 26, n), rg.uniform(-40, 31, n)
        h0 = rg.uniform(0.3, 9, n)
        sp = rg.uniform(0.35, 1.5, n)
        ph = rg.uniform(0, 6.28, n)
        gz = hoogte(x, y)

        def pos(q): return np.stack([x + 0.5 * np.sin(ph + q), y + 0.5 * np.cos(ph * 2 + q * 0.8), gz + h0 + sp * q + 0.12 * q * q], 1)
        c = np.array([[4.6, 2.7, 0.95]]) * (0.6 + 0.4 * np.sin(ph + t * 8))[:, None]
        out.append(dict(p=pos(t), p0=pos(t - 0.03), r=0.034, kleur=c, min_px=1.3, kruis=5, kruislicht=0.3, max_coc=9))
        return out

    def achter(self, img, mask, cam, t):
        noorderlicht(img, mask, cam, t, 0.35 + 0.65 * ei(t, 0.4, 3.0))

    def stemming(self, t):
        s = super().stemming(t)
        g = ei(t, 0.8, 4.5)
        s.update(maan=0.45, amb=1.3, zichtafstand=230.0, maanrichting=(-0.5, 0.4, 0.6), horizon=tuple(np.array((0.050, 0.070, 0.130)) * (1 - g) + np.array((0.200, 0.120, 0.120)) * g), zenit=(0.006, 0.016, 0.056))
        return s

    def kleur(self, t): return dict(ev=1.10, gloed=0.14)
    def sneeuw(self, t): return dict(n=700, r=0.0052, doos=(8, 11, 8), val=0.35, ver=12)

    def tekst(self, o, t, taal):
        a = ei(t, 2.55, 2.85)
        r = {'nl': ["Wat zou jij doen met", [("jouw laatste ", None), ("1%", (1.0, 0.80, 0.25)), ("?", None)]],
             'en': ["What would you do", [("with your last ", None), ("1%", (1.0, 0.80, 0.25)), ("?", None)]]}[taal]
        return tekstlaag(o, r, a, 0.140 + 0.012 * (1 - ei(t, 2.55, 3.0, 'out')), 74)


def noorderlicht(img, mask, cam, t, sterk):
    H, W = img.shape[:2]
    h, w = H // 4, W // 4
    X, Y = np.meshgrid((np.arange(w) + 0.5) * 4, (np.arange(h) + 0.5) * 4)
    d = np.stack([(X - W / 2) / cam.fpx, -(Y - H / 2) / cam.fpx, -np.ones_like(X)], -1)
    d /= np.linalg.norm(d, axis=-1, keepdims=True)
    d = d @ cam.m[:3, :3].T
    az = np.arctan2(d[..., 0], -d[..., 1])
    el = np.arcsin(np.clip(d[..., 2], -1, 1))
    az_l = np.linspace(-3.2, 3.2, 2400)

    def ln(f, s, sp):
        return np.array([noise1(a * f + t * sp + 50, s) for a in az_l[::4]]).repeat(4)
    acc = np.zeros((h, w, 3), 'f')
    for i, (e0, hg, st, seed) in enumerate(((0.20, 0.16, 1.0, 1), (0.34, 0.20, 0.75, 5), (0.52, 0.22, 0.5, 9))):
        lijn = e0 + 0.055 * np.sin(az_l * 3.1 + i * 2 + t * 0.18) + 0.045 * ln(2.6, seed, 0.12)
        stralen = 0.55 + 0.45 * ln(24, seed + 1, 0.5) + 0.25 * ln(60, seed + 2, 0.9)
        dek = np.clip(0.55 + 0.9 * ln(1.7, seed + 3, 0.10), 0, 1.3)
        L = np.interp(az, az_l, lijn)
        R = np.interp(az, az_l, np.clip(stralen, 0.05, None) * dek)
        q = el - L
        v = np.where(q > 0, np.exp(-q / hg * 2.2), np.exp(-(q / 0.018) ** 2)) * R * st
        m = np.clip(q / (hg * 1.1), 0, 1)[..., None]
        acc += (v[..., None] * (np.array([0.05, 0.85, 0.42]) * (1 - m) + np.array([0.42, 0.16, 0.85]) * m)).astype('f')
    acc = cv2.GaussianBlur(acc, (0, 0), 1.2)
    acc = cv2.resize(acc, (W, H), interpolation=cv2.INTER_CUBIC)
    img += np.maximum(acc, 0) * mask[..., None] * 0.20 * sterk


ALLES = [S01, S02, S03, S04, S05, S06, S07, S08, S09, S10, S11, S12, S13, S14, S15, S16, S17, S18, S19, S20, S21, S22, S23, S24]


def maak(naam):
    c = {k.__name__: k for k in ALLES}[naam]
    s = c()
    tt = 0.0
    for k in ALLES:
        if k is c:
            break
        tt += k.duur
    s.t_offset = 40 + tt
    return s
