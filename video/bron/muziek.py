"""De filmmuziek, noot voor noot uitgeschreven op de tijdlijn van de film.
   Rode draad: het slaapliedje 'Ah! vous dirai-je, maman' / Twinkle Twinkle (18e eeuw, rechtenvrij).
   Overal breekt het liedje af voor de laatste noot. Pas als het hele dal wakker is, mag het af.
   Instrumenten: FluidR3 GM (MIT-licentie) via FluidSynth, plus eigen synthesizer-lagen in numpy."""
import math
import os
import subprocess
import sys
import tempfile

import mido
import numpy as np
import soundfile as sf
from scipy import signal

import shots as SH
from effecten import BEGIN, TOTAAL, T
from geluid import SR, db, fase, filt, galm, kleurruis, n_, rand, ruis, tt

SF2 = '/usr/share/sounds/sf2/FluidR3_GM.sf2'
NOOT = {n: i for i, n in enumerate(['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'])}
NOOT.update(Bb=10, Eb=3, Ab=8, Db=1, Gb=6)


def m(n):
    """'F#4' -> 66"""
    if isinstance(n, (int, np.integer)):
        return int(n)
    return NOOT[n[:-1]] + 12 * (int(n[-1]) + 1)


# de koorsamples van het soundfont zijn echte stemmen en zitten er tot 30 cent naast: gemeten, en hier rechtgezet
KOOR = {57: -30, 58: -17, 59: -15, 60: -13, 61: -24, 62: -23, 63: -22, 64: -12, 65: -13, 66: -13, 67: 12, 68: 13, 69: 12, 70: 2, 71: 2, 72: 2, 73: -25, 74: -25, 75: -25, 76: -6, 77: -8, 78: -9, 79: -9, 80: -10, 81: -11, 82: -12, 83: -13, 84: -13}


def hz(n): return 440.0 * 2 ** ((m(n) - 69) / 12)


# ------------------------------------------------------------------ partijen
class Partij:
    # trage inzet van strijkers, koor en solisten: hun noten beginnen iets eerder, zodat ze op de tel klinken
    VOOR = {43: 0.085, 48: 0.040, 49: 0.100, 44: 0.060, 42: 0.090, 40: 0.090, 60: 0.030, 57: 0.025, 52: 0.130, 71: 0.025, 73: 0.025}

    def __init__(self, naam, prog, pan=0.0, vol=0.0, zaal=0.35, bank=0, los=0.008, lo=None, hi=None, stem=None):
        self.naam, self.prog, self.pan, self.vol, self.zaal, self.bank, self.los, self.lo, self.hi, self.stem = naam, prog, pan, vol, zaal, bank, los, lo, hi, stem or {}
        self.voor = self.VOOR.get(prog, 0.0)
        self.noten, self.cc = [], []

    def n(self, t, d, *hoogtes, v=80):
        for h in hoogtes:
            self.noten.append((t, d, m(h), v))
        return self

    def rij(self, t, stap, hoogtes, v=80, d=None, dv=0):
        """rij noten na elkaar; None = rust"""
        for i, h in enumerate(hoogtes):
            if h is not None:
                hs = h if isinstance(h, (list, tuple)) else [h]
                self.n(t + i * stap, d or stap * 0.95, *hs, v=v + dv * i)
        return self

    def zwel(self, *pts):
        """expressie (volumepedaal) door punten (t, 0..127)"""
        for (t0, a), (t1, b) in zip(pts[:-1], pts[1:]):
            k = max(1, int((t1 - t0) / 0.025))
            for i in range(k):
                self.cc.append((t0 + (t1 - t0) * i / k, 11, a + (b - a) * i / k))
        self.cc.append((pts[-1][0], 11, pts[-1][1]))
        return self

    def render(self, map_):
        r = np.random.default_rng(sum(map(ord, self.naam)))
        ev = []
        kan = {}                                               # elke stemming (cent) een eigen kanaal
        for _, _, h, _ in self.noten:
            kan.setdefault(self.stem.get(h, 0), [0, 1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12, 13, 14, 15][len(kan)])
        kan = kan or {0: 0}
        for t, d, h, v in self.noten:
            ch = kan[self.stem.get(h, 0)]
            a = max(0.0, t - self.voor + r.normal(0, self.los) * 0.5)
            vv = int(np.clip(v + r.normal(0, 2.5), 1, 127))
            ev.append((a, 1, mido.Message('note_on', channel=ch, note=h, velocity=vv)))
            ev.append((a + max(0.03, d), 0, mido.Message('note_off', channel=ch, note=h, velocity=0)))
        for t, c, w in self.cc:
            for ch in kan.values():
                ev.append((max(0.0, t), -1, mido.Message('control_change', channel=ch, control=c, value=int(np.clip(w, 0, 127)))))
        ev.sort(key=lambda e: (e[0], e[1]))
        mf = mido.MidiFile(ticks_per_beat=500)                 # 1 tik = 1 ms
        tr = mido.MidiTrack()
        mf.tracks.append(tr)
        tr.append(mido.MetaMessage('set_tempo', tempo=500000))
        for ct, ch in kan.items():
            tr.append(mido.Message('control_change', channel=ch, control=0, value=self.bank))
            tr.append(mido.Message('program_change', channel=ch, program=self.prog))
            tr.append(mido.Message('control_change', channel=ch, control=7, value=110))
            tr.append(mido.Message('control_change', channel=ch, control=11, value=int(self.cc[0][2]) if self.cc else 127))
            tr.append(mido.Message('pitchwheel', channel=ch, pitch=int(-ct / 200 * 8192)))
        nu = 0
        for t, _, msg in ev:
            q = int(round(t * 1000))
            tr.append(msg.copy(time=max(0, q - nu)))
            nu = max(nu, q)
        eind = int((TOTAAL + 3.0) * 1000)
        tr.append(mido.Message('control_change', channel=ch, control=1, value=0, time=max(0, eind - nu)))
        mp, wp = os.path.join(map_, self.naam + '.mid'), os.path.join(map_, self.naam + '.wav')
        mf.save(mp)
        subprocess.run(['fluidsynth', '-ni', '-q', '-g', '0.6', '-r', str(SR), '-R', '0', '-C', '0', '-O', 'float', '-T', 'wav', '-F', wp, SF2, mp], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        x, _ = sf.read(wp, dtype='float64')
        N = n_(TOTAAL)
        x = np.pad(x, ((0, max(0, N - len(x))), (0, 0)))[:N]
        if self.lo or self.hi:
            x = filt(x, self.lo, self.hi)
        p = (self.pan + 1) * np.pi / 4
        g = np.array([math.cos(p), math.sin(p)]) * math.sqrt(2)
        return x * g * db(self.vol)


# ------------------------------------------------------------------ eigen synthesizer-lagen
def leg_in(bus, x, t, vol, pan=0.0):
    if x.ndim == 1:
        h = (pan + 1) * np.pi / 4
        x = np.stack([x * math.cos(h), x * math.sin(h)], 1) * 1.2
    a = int(round(t * SR))
    if a < 0:
        x, a = x[-a:], 0
    e = min(len(bus), a + len(x))
    if e > a:
        bus[a:e] += x[:e - a] * db(vol)


def zee(noten, d, aan=0.5, uit=0.6, helder=(700, 1800), seed=1):
    """warme brede synthesizerklank (zeven licht ontstemde stemmen per noot, links/rechts verschillend)"""
    r = np.random.default_rng(seed)
    t = tt(d)
    x = np.zeros((len(t), 2))
    for h in noten:
        f = hz(h)
        for k in range(7):
            q = f * 2 ** ((k - 3) * 0.045 / 12 * 1.6 + r.normal(0, 0.004) / 12)
            s = signal.sawtooth(2 * np.pi * q * t + r.uniform(0, 6.28))
            p = (k / 6) * 0.9 + 0.05
            x[:, 0] += s * math.cos(p * np.pi / 2)
            x[:, 1] += s * math.sin(p * np.pi / 2)
    a = filt(x, 120, helder[0])
    b = filt(x, 120, helder[1])
    u = np.clip(t / d, 0, 1)[:, None]
    x = a * (1 - u) + b * u
    e = np.minimum(np.clip(t / aan, 0, 1) ** 1.3, np.clip((d - t) / uit, 0, 1) ** 1.3)
    return x / (np.abs(x).max() + 1e-9) * e[:, None]


def sub(h, d, aan=0.03, uit=0.25):
    """diepe ronde bas met wat boventonen (zo hoor je hem ook op een telefoon)"""
    t = tt(d)
    f = hz(h)
    x = np.sin(2 * np.pi * f * t) + 0.35 * np.sin(4 * np.pi * f * t) + 0.16 * np.sin(6 * np.pi * f * t) + 0.07 * np.sin(8 * np.pi * f * t)
    return x / 1.4 * np.minimum(np.clip(t / aan, 0, 1), np.clip((d - t) / uit, 0, 1))


def trom(f0=105, f1=48, d=0.9, hard=1.0, seed=1):
    """grote filmtrom"""
    t = tt(d)
    x = np.sin(fase(f1 + (f0 - f1) * np.exp(-t / 0.045))) * np.exp(-t / (0.26 * d / 0.9))
    x += 0.38 * np.sin(fase(2.3 * f1 + 60 * np.exp(-t / 0.03))) * np.exp(-t / 0.09)
    x += 0.55 * hard * filt(ruis(d, seed), 120, 2600) * np.exp(-t / 0.018) + 0.20 * hard * filt(ruis(d, seed + 1), 1500, 7000) * np.exp(-t / 0.007)
    x = np.tanh(1.4 * x)
    return rand(x / np.abs(x).max(), 0.001, 0.06)


def klap(d=0.35, seed=5):
    t = tt(d)
    e = sum(np.exp(-np.maximum(t - q, 0) / 0.006) * (t >= q) for q in (0, 0.011, 0.021)) + 1.2 * np.exp(-np.maximum(t - 0.030, 0) / 0.07) * (t >= 0.030)
    x = filt(ruis(d, seed), 900, 6500) * e
    return rand(x / np.abs(x).max(), 0.001, 0.05)


def bekken(d=2.6, seed=7, aan=0.0):
    """bekkenslag, of (aan > 0) een aanzwellend bekken"""
    t = tt(d)
    x = np.stack([filt(ruis(d, seed + c), 3200, 15000) + 0.5 * filt(ruis(d, seed + c + 9), 900, 4000) * np.exp(-t / 0.25) for c in (0, 1)], 1)
    e = np.clip(t / aan, 0, 1) ** 2.6 * np.clip((d - t) / 0.05, 0, 1) if aan else np.exp(-t / (d * 0.26)) * np.clip(t / 0.002, 0, 1)
    return x / np.abs(x).max() * e[:, None]


# ------------------------------------------------------------------ de partituur
def partituur():
    P = {}

    def p(naam, *a, **k):
        P[naam] = Partij(naam, *a, **k)
        return P[naam]

    bas = p('contrabas', 43, 0.15, 1.0, 0.25)
    cel = p('celli', 48, 0.28, -1.0, 0.35, hi=2600)
    str_ = p('strijkers', 48, -0.12, -2.0, 0.42)
    zach = p('zachte_strijkers', 49, 0.0, -1.0, 0.45)
    hoog = p('hoge_strijkers', 48, -0.35, -4.0, 0.50)
    tril = p('tremolo', 44, -0.1, -3.0, 0.40)
    piz = p('pizzicato', 45, -0.15, 1.5, 0.28)
    solo = p('cello_solo', 42, 0.10, 0.5, 0.45)
    viool = p('viool_solo', 40, -0.18, -3.5, 0.50)
    pia = p('piano', 0, 0.0, 1.0, 0.40)
    doos = p('speeldoos', 10, 0.0, 3.0, 0.42)
    cele = p('celesta', 8, 0.22, 0.0, 0.42)
    klok = p('klokkenspel', 9, 0.30, -7.0, 0.45)
    harp = p('harp', 46, 0.35, 0.0, 0.42)
    git = p('gitaar', 24, -0.30, -1.0, 0.22)
    mar = p('marimba', 12, 0.25, 0.0, 0.25)
    fag = p('fagot', 70, 0.12, -3.0, 0.28)
    kla = p('klarinet', 71, -0.12, -4.5, 0.35)
    flu = p('fluit', 73, -0.22, -4.5, 0.42)
    hoo = p('hoorns', 60, -0.25, -1.0, 0.48)
    tro = p('trompet', 56, 0.25, -6.0, 0.45)
    tbn = p('trombone', 57, 0.30, -4.0, 0.42)
    koor = p('koor', 52, 0.0, -1.0, 0.60, stem=KOOR)
    pau = p('pauken', 47, 0.10, 0.0, 0.35)
    buis = p('buisklok', 14, -0.30, -7.0, 0.55)

    # ================================================================ S01 0.000 - 2.708   nog maar 3%
    bas.n(0.0, 1.88, 'E2', v=72)
    tril.n(0.0, 1.88, 'E3', 'B3', v=62).n(0.95, 0.93, 'E4', 'G4', v=62)
    tril.zwel((0.0, 45), (0.9, 62), (1.88, 122), (1.95, 100))
    cele.rij(0.10, 0.21, ['E5', 'B5', 'G5', 'B5', 'E5', 'B5'], v=48)
    harp.rij(1.36, 0.075, ['E4', 'G4', 'B4', 'E5', 'G5', 'B5', 'D6'], v=52, dv=4)
    piz.n(2.20, 0.2, 'A3', v=70).n(2.38, 0.2, 'C#4', v=74).n(2.56, 0.2, 'E4', v=80)
    mar.n(2.20, 0.2, 'A4', v=52).n(2.38, 0.2, 'C#5', v=56).n(2.56, 0.2, 'E5', v=62)

    # ================================================================ S02 2.708 - 5.458   hup!
    a = BEGIN['S02']
    piz.n(a, 0.25, 'D3', 'A3', 'F#4', v=88)
    mar.n(a, 0.25, 'F#5', 'D5', v=62)
    fag.n(a + 0.10, 0.16, 'D3', v=70).n(a + 0.30, 0.14, 'C#3', v=66)
    harp.rij(a + 0.47, 0.030, ['D4', 'E4', 'F#4', 'A4', 'B4', 'D5', 'E5', 'F#5', 'A5'], v=58, dv=2)
    pau.n(a + 0.76, 0.6, 'D2', v=88)
    piz.n(a + 0.76, 0.3, 'D2', 'D3', v=100)
    mar.n(a + 0.76, 0.3, 'D4', 'A4', v=70)
    kla.n(a + 1.02, 0.13, 'A4', v=74).n(a + 1.18, 0.13, 'B4', v=76).n(a + 1.34, 0.26, 'A4', v=80)
    piz.n(a + 1.02, 0.2, 'A2', v=62).n(a + 1.34, 0.2, 'C#4', 'E4', v=58)
    stap = [a + q for q in (1.71, 2.05, 2.36, 2.64)] + [BEGIN['S03'] + q for q in (0.05, 0.29, 0.71)]
    laag = ['D3', 'A2', 'D3', 'F#3', 'G2', 'D3', 'E2']
    midden = [('A3', 'F#4'), ('A3', 'E4'), ('A3', 'F#4'), ('A3', 'D4'), ('B3', 'D4'), ('B3', 'D4'), None]
    zang = ['D5', 'F#5', 'A5', 'F#5', 'B5', 'A5', 'G5']
    for i, q in enumerate(stap):
        piz.n(q, 0.2, laag[i], v=86 - i)
        fag.n(q, 0.13, laag[i], v=60)
        nx = stap[i + 1] if i + 1 < len(stap) else q + 0.34
        if midden[i]:
            piz.n((q + nx) / 2, 0.12, *midden[i], v=56)
            git.n((q + nx) / 2, 0.10, *midden[i], v=54)
        cele.n(q, 0.3, zang[i], v=70)
        mar.n(q, 0.2, zang[i], v=58)
        if i < 5:
            cele.n((q + nx) / 2, 0.2, ['A5', 'A5', 'D6', 'A5', 'D6'][i], v=48)

    # ================================================================ S03 5.458 - 8.500   de vriend heeft 0%
    a = BEGIN['S03']
    zach.n(a + 0.86, 1.95, 'E3', 'B3', 'G4', v=66).n(a + 1.86, 1.05, 'C3', 'E4', v=62)
    zach.zwel((a + 0.8, 30), (a + 1.5, 78), (a + 2.3, 92), (a + 2.9, 30))
    pia.n(a + 0.95, 1.4, 'E3', 'B3', v=46).n(a + 0.95, 0.9, 'F#5', v=56).n(a + 1.20, 0.8, 'E5', v=46).n(a + 1.86, 1.0, 'C3', 'G3', v=52).n(a + 1.86, 0.8, 'E5', v=56).n(a + 2.16, 0.7, 'D5', v=48).n(a + 2.46, 0.7, 'B4', v=44)
    for q, h in ((2.71, 'E3'), (2.93, 'B2')):
        piz.n(a + q, 0.2, h, v=66)

    # ================================================================ S04 8.500 - 11.250   inslag
    a, ti = BEGIN['S04'], T('S04', 1.22)
    piz.n(a + 0.12, 0.2, 'E3', v=66).n(a + 0.58, 0.2, 'B2', v=62)
    tril.n(a + 0.40, 0.80, 'B3', 'C4', 'F#4', v=72).n(a + 0.72, 0.48, 'F4', 'B4', v=76)
    tril.zwel((a + 0.40, 28), (ti - 0.25, 85), (ti - 0.02, 127), (ti, 0))
    hoog.rij(a + 0.62, 0.058, ['B4', 'C5', 'D5', 'E5', 'F5', 'F#5', 'G#5', 'A5', 'B5', 'C6'], v=78, dv=3, d=0.07)
    pau.rij(ti - 0.48, 0.045, ['B1'] * 10, v=48, dv=6, d=0.06)
    tbn.n(ti, 0.9, 'E2', 'B2', 'E3', v=112)
    bas.n(ti, 1.0, 'E1', v=110)
    pau.n(ti, 1.2, 'E2', v=120)
    hoo.n(ti, 0.55, 'E3', 'G3', 'B3', v=104)
    hoog.n(ti + 0.30, 1.0, 'B5', 'E6', v=40)
    hoog.zwel((a, 110), (ti, 110), (ti + 0.2, 45), (ti + 1.2, 10), (ti + 1.5, 10))
    fag.n(a + 2.08, 0.18, 'E2', v=92)
    piz.n(a + 2.08, 0.2, 'E2', 'A#2', v=86)
    kla.n(a + 2.30, 0.10, 'A#4', v=58).n(a + 2.44, 0.24, 'A4', v=56)

    # ================================================================ S05 11.250 - 14.458   een babyster
    a = BEGIN['S05']
    zach.n(a - 0.05, 1.85, 'G3', 'D4', 'F#4', v=62)
    zach.zwel((a - 0.1, 25), (a + 0.6, 66), (a + 1.6, 78), (a + 1.80, 30), (a + 2.0, 40), (a + 2.7, 92), (a + 3.2, 80), (BEGIN['S06'] + 0.5, 70), (BEGIN['S06'] + 1.6, 28))
    for i, h in enumerate(['A3', 'C#4', 'E4', 'F#4']):
        piz.n(a + 0.33 + 0.135 * i, 0.12, h, v=58 + 3 * i)
    cele.rij(a + 0.76, 0.115, ['D5', 'F#5', 'A5', 'C#6', 'F#6'], v=50, dv=3, d=0.6)
    harp.rij(a + 0.02, 0.21, ['G3', 'D4', 'F#4', 'A4', 'C#5', 'F#5'], v=46, d=0.8)
    kla.n(a + 1.44, 0.26, 'C#5', v=54)
    piz.n(a + 1.80, 0.14, 'E4', 'A#4', 'E5', v=104)
    mar.rij(a + 1.80, 0.045, ['E5', 'A#5', 'E5', 'A#5', 'E5'], v=78, dv=-6, d=0.06)
    zach.n(a + 2.18, 1.10, 'D3', 'A3', 'F#4', v=64)
    flu.n(a + 2.22, 0.22, 'A4', v=64).n(a + 2.44, 0.22, 'D5', v=68).n(a + 2.66, 0.60, 'F#5', v=74)
    pia.n(a + 2.22, 1.0, 'D3', 'A3', v=50).n(a + 2.66, 0.5, 'F#4', 'A4', v=48)

    # ================================================================ S06 14.458 - 16.208   het licht dooft
    a = BEGIN['S06']
    zach.n(a, 0.85, 'E3', 'B3', 'G4', v=62).n(a + 0.82, 1.05, 'F#3', 'B3', 'D4', v=60)
    solo.n(a + 0.05, 0.75, 'G3', v=62).n(a + 0.80, 0.90, 'F#3', v=60)
    solo.zwel((a, 50), (a + 0.4, 95), (a + 0.8, 80), (a + 1.7, 25), (T('S17', 1.0), 25), (T('S18', 0.10), 40), (T('S18', 0.6), 108), (T('S18', 1.3), 92), (T('S18', 2.3), 116), (T('S18', 3.3), 96), (T('S18', 3.75), 60))
    for q, h in ((0.28, ('B5', 'F#6')), (0.78, ('A5', 'E6')), (1.20, ('F#5', 'D6'))):
        cele.n(a + q, 0.9, *h, v=58 - int(q * 12))
    pia.n(a + 0.02, 0.78, 'E2', 'B2', v=50).n(a + 0.82, 1.0, 'B1', 'F#2', v=44)

    # ================================================================ S07 16.208 - 18.750   kiezen
    a = BEGIN['S07']
    for i, q in enumerate((0.0, 0.42, 0.70, 0.98)):
        bas.n(a + q, 0.22, 'E2', v=70 + 4 * i)
        cel.n(a + q, 0.20, 'E3', 'B3', v=58 + 5 * i)
    zach.n(a + 1.10, 0.85, 'C3', 'G3', 'E4', 'B4', v=74)
    zach.zwel((a + 0.9, 30), (a + 1.45, 104), (a + 1.75, 84), (a + 2.0, 60), (BEGIN['S08'] + 0.6, 96), (BEGIN['S08'] + 2.0, 82), (BEGIN['S10'], 70))
    hoo.n(a + 1.20, 0.60, 'E3', 'G3', v=60)
    zach.n(a + 1.95, 0.58, 'A2', 'E3', 'D4', v=66)
    pia.n(a + 1.98, 0.18, 'A3', v=56).n(a + 2.17, 0.18, 'B3', v=58).n(a + 2.35, 0.20, 'C#4', v=62)

    # ================================================================ S08 18.750 - 20.833   de sjaal
    a = BEGIN['S08']
    zach.n(a, 1.02, 'D3', 'A3', 'F#4', v=68).n(a + 1.04, 1.0, 'G2', 'D3', 'B3', 'G4', v=68)
    bas.n(a, 1.0, 'D2', v=58).n(a + 1.04, 0.95, 'G2', v=58)
    pia.n(a, 0.9, 'D4', v=62).rij(a, 0.26, ['D3', 'A3', 'E4', 'F#4', 'G3', 'D4', 'B4', 'D5'], v=48, d=0.7)
    harp.rij(a + 0.56, 0.055, ['D4', 'F#4', 'A4', 'D5', 'E5', 'F#5', 'A5', 'D6'], v=56, dv=2, d=0.8)
    flu.n(a + 1.04, 0.50, 'B4', v=66).n(a + 1.56, 0.24, 'A4', v=62).n(a + 1.80, 0.24, 'C#5', v=62)

    # ================================================================ S09 20.833 - 23.583   samen neurien
    b = 0.4155
    a = T('S09', 0.35)
    mel = [('D5', 0, .5), ('D5', .5, .5), ('A5', 1, .5), ('A5', 1.5, .5), ('B5', 2, .5), ('B5', 2.5, .5), ('A5', 3, 1), ('G5', 4, .5), ('G5', 4.5, .5), ('F#5', 5, .5), ('F#5', 5.5, .45)]
    for h, q, d in mel:
        cele.n(a + q * b, d * b, h, v=76)
        klok.n(a + q * b, d * b, h, v=60)
        mar.n(a + q * b, d * b * 0.8, m(h) - 12, v=48)
    piz.n(a - 0.42, 0.2, 'A2', v=62)
    akk = {0: ('D3', ('A3', 'D4', 'F#4')), 1: ('F#3', ('A3', 'D4', 'F#4')), 2: ('G2', ('B3', 'D4', 'G4')), 3: ('D3', ('A3', 'D4', 'F#4')), 4: ('E3', ('B3', 'D4', 'G4')), 5: ('F#3', ('A3', 'D4', 'F#4'))}
    for k, (l, c) in akk.items():
        piz.n(a + k * b, 0.22, l, v=88)
        fag.n(a + k * b, 0.15, l, v=62)
        if k < 5.5:
            git.n(a + (k + 0.5) * b, 0.14, *c, v=72)
            piz.n(a + (k + 0.5) * b, 0.12, *c[1:], v=52)
    zach.n(a - 0.1, 0.8, 'D3', 'A3', v=50).n(a + 2 * b, 0.8, 'G2', 'D3', 'B3', v=50).n(a + 4 * b, 0.65, 'E3', 'B3', v=50)

    # ================================================================ S10 23.583 - 26.500   storm
    a, s = BEGIN['S10'], 0.2083
    fig = ['E2', 'E2', 'G2', 'E2', 'B2', 'E2', 'G2', 'F#2', 'E2', 'E2']
    for i, h in enumerate(fig):
        cel.n(a + i * s, s * 0.8, h, m(h) + 12, v=100 + (6 if i % 4 == 0 else 0))
        bas.n(a + i * s, s * 0.8, h, v=96)
        cel.n(a + (i + 0.5) * s, s * 0.35, m(h) + 12, v=74)
    tril.n(a, 1.28, 'E4', 'G4', 'B4', v=86).n(a + 1.28, 0.75, 'F4', 'B4', 'D5', v=90)
    tril.zwel((a - 0.02, 118), (a + 0.4, 84), (a + 1.28, 116), (a + 1.55, 127), (a + 2.02, 60), (a + 2.05, 40), (BEGIN['S11'], 118), (T('S11', 1.4), 122), (T('S11', 1.76), 108), (T('S13', 0), 108))
    tbn.n(a, 0.9, 'E2', 'B2', v=96).n(a + 1.28, 0.32, 'F2', 'B2', v=98)
    hoo.n(a + 0.02, 0.5, 'E3', 'G3', v=88)
    pau.n(a, 0.6, 'E2', v=108).n(a + 4 * s, 0.4, 'E2', v=84).n(a + 1.55, 0.8, 'B1', v=118)
    # ... en dan: groen licht
    q = a + 2.05
    zach.n(q, 0.86, 'C3', 'G3', 'E4', v=76)
    tril.n(q, 0.90, 'G4', 'C5', 'E5', v=70)
    hoo.n(q, 0.30, 'G3', 'C4', v=76).n(q + 0.32, 0.30, 'B3', 'E4', v=84).n(q + 0.62, 0.28, 'C4', 'F#4', v=92)
    harp.rij(q, 0.050, ['C4', 'E4', 'G4', 'B4', 'C5', 'E5', 'G5', 'B5'], v=66, d=0.7)
    pau.rij(q + 0.28, 0.052, ['A2'] * 11, v=46, dv=5, d=0.06)

    # ================================================================ S11 26.500 - 29.083   gehaald!
    a, h = BEGIN['S11'], T('S11', 1.76)                       # h = de grote slag (robotje roept ta-daa)
    bas.n(a, h - a - 0.05, 'A1', 'A2', v=92)
    cel.n(a, h - a - 0.05, 'A2', 'E3', v=92)
    tril.n(a, 0.86, 'C#5', 'E5', 'A5', v=86).n(a + 0.88, 0.80, 'D5', 'G5', 'B5', v=90)
    hoo.n(a, 0.42, 'E3', 'A3', v=88).n(a + 0.44, 0.40, 'A3', 'C#4', v=92).n(a + 0.86, 0.42, 'B3', 'E4', v=98).n(a + 1.30, 0.40, 'C#4', 'G4', v=104)
    tl = ['A4', 'B4', 'C#5', 'D5', 'E5', 'F#5', 'G5', 'A5', 'B5', 'C#6', 'D6', 'E6', 'F#6', 'G6', 'A6']
    hoog.zwel((a - 0.05, 80), (h, 118), (T('S13', 0.0), 112), (T('S13', 0.2), 60))
    for i, n in enumerate(tl):
        hoog.n(a + 0.12 + i * (h - a - 0.12) / len(tl), 0.12, n, v=74 + 2 * i)
    tro.rij(h - 0.33, 0.11, ['A4', 'A4', 'A4'], v=98, dv=5, d=0.08)
    pau.rij(h - 0.62, 0.052, ['A2'] * 12, v=60, dv=5, d=0.06)
    e = T('S12', 0.70) - h + 0.5
    bas.n(h, e, 'D1', 'D2', v=112)
    cel.n(h, e, 'D3', 'A3', v=108)
    str_.n(h, e, 'D4', 'F#4', 'A4', v=106)
    str_.zwel((h - 0.1, 122), (h + 0.5, 100), (h + 1.6, 112))
    hoog.n(h, e, 'D5', 'F#5', 'A5', 'D6', v=104)
    tro.n(h, e, 'D5', 'F#5', v=108)
    hoo.n(h, e, 'F#3', 'A3', 'D4', v=108)
    tbn.n(h, e, 'D2', 'A2', 'D3', v=104)
    koor.n(h, e, 'D4', 'F#4', 'A4', 'D5', v=98)
    pau.n(h, 1.0, 'D2', v=122).n(h + 0.42, 0.5, 'A2', v=84).n(h + 0.63, 0.5, 'A2', v=84).n(h + 0.84, 0.7, 'D2', v=108)
    for i, n in enumerate(['D6', 'A5', 'F#6', 'D6', 'A6', 'F#6', 'D7', 'A6']):
        klok.n(h + 0.02 + i * 0.1042, 0.5, n, v=80)

    # ================================================================ S12/S13   stroom weg (bandstop in mix), stilte
    a = BEGIN['S13']
    pia.n(a + 1.02, 2.2, 'B1', 'F#2', v=42).n(a + 1.04, 1.0, 'D4', v=44).n(a + 1.50, 0.8, 'C#4', v=38)

    # ================================================================ S14/S15  32.250 - 37.042   een piano in de sneeuw
    a = BEGIN['S14']
    for t0, lang, laagst, mids in ((0.12, 1.08, ('B1', 'B2'), ('F#3', 'C#4', 'D4')), (1.22, 1.05, ('F#1', 'F#2'), ('C#3', 'A3', 'C#4')), (2.30, 1.05, ('G1', 'G2'), ('D3', 'A3', 'B3')), (3.38, 0.70, ('E2',), ('B2', 'G3', 'D4')), (4.10, 0.68, ('A1', 'A2'), ('E3', 'B3', 'D4'))):
        pia.n(a + t0, lang, *laagst, v=48)
        for i, h_ in enumerate(mids):
            w = 0.27 * (i + 1) * (0.9 if t0 < 3 else 0.72)
            pia.n(a + t0 + w, lang - w, h_, v=38 + i)
    for q, d, n, v in ((0.12, 0.8, 'F#5', 60), (0.93, 0.25, 'E5', 52), (1.22, 0.75, 'C#5', 58), (1.98, 0.3, 'D5', 52), (2.30, 0.8, 'B4', 58), (3.05, 0.3, 'D5', 54), (3.38, 0.7, 'G5', 62), (4.10, 0.35, 'F#5', 56), (4.45, 0.35, 'E5', 52)):
        pia.n(a + q, d, n, v=v)
    c = T('S15', 0.10)
    zach.n(c, 1.05, 'G2', 'D3', 'B3', v=54).n(T('S14', 3.38), 0.75, 'E3', 'B3', 'G4', v=58).n(T('S14', 4.10), 0.80, 'A2', 'E3', 'D4', 'G4', v=62)
    zach.zwel((c - 0.05, 10), (c + 0.8, 52), (T('S15', 1.5), 70), (T('S16', 0.0), 84), (T('S16', 0.25), 72), (T('S16', 1.6), 92), (T('S16', 3.05), 124), (T('S16', 3.9), 84), (T('S17', 0.3), 84), (T('S17', 0.6), 104), (T('S17', 1.35), 92), (T('S17', 2.1), 0),
              (T('S18', 0.05), 0), (T('S18', 0.8), 58), (T('S18', 2.4), 88), (T('S18', 3.2), 80), (T('S18', 3.62), 108), (T('S18', 3.98), 120))

    # ================================================================ S16 37.042 - 41.125   zijn laatste 1%
    nul = T('S16', 3.05)                                       # het moment dat de batterij op 0 springt
    b = 0.47
    a = nul - 6 * b
    for i, n in enumerate(['D5', 'D5', 'A5', 'A5', 'B5', 'B5', 'A5']):
        q = a + i * b
        doos.n(q, 1.2, n, v=92).n(q, 1.2, m(n) + 12, v=58)
        if i >= 2:
            viool.n(q, b * 0.98 if i < 6 else 1.25, n, v=58 + 4 * i)
    viool.zwel((a, 40), (a + 2 * b, 48), (nul, 112), (nul + 0.6, 88), (nul + 1.25, 30), (T('S18', 1.9), 30), (T('S18', 2.6), 100), (T('S18', 3.4), 84), (T('S18', 3.7), 50), (T('S19', 0.0), 60), (T('S19', 1.5), 8))
    for k, (l, mid) in enumerate(((('B1', 'B2'), ('F#3', 'B3', 'D4', 'F#4')), (('A1', 'A2'), ('F#3', 'A3', 'C#4', 'F#4')), (('G1', 'G2'), ('D3', 'B3', 'D4', 'G4')), (('F#1', 'F#2'), ('D3', 'A3', 'D4', 'F#4')))):
        q = a + 2 * k * b
        pia.n(q, 0.9, *l, v=52 + 3 * k)
        pia.rij(q, b / 2, mid, v=42 + 4 * k, d=0.5)
        if k < 3:
            zach.n(q - 0.02, 2 * b + 0.04, l[1], *mid[1:], v=66 + 5 * k)
        else:
            zach.n(q, 1.30, 'F#3', 'A3', 'D4', 'F#4', v=80)
    solo.n(a + 2 * b, 2 * b, 'C#4', v=66).n(a + 4 * b, b, 'D4', v=72).n(a + 5 * b, b, 'E4', v=76).n(nul, 1.0, 'F#4', v=80)
    solo.zwel((a + 2 * b - 0.1, 40), (a + 4 * b, 90), (nul, 118), (nul + 0.5, 80), (nul + 1.0, 20))
    harp.rij(nul + 0.55, 0.062, ['D4', 'E4', 'F#4', 'A4', 'B4', 'D5', 'E5', 'F#5', 'A5', 'B5', 'D6', 'E6', 'F#6'], v=50, dv=2, d=0.9)

    # ================================================================ S17 41.125 - 44.708   de ster straalt - hij gaat uit
    a = BEGIN['S17']
    g = a + 0.40
    zach.n(g - 0.02, 1.9, 'G3', 'D4', 'A4', 'B4', v=80)
    koor.n(g, 1.25, 'B4', 'D5', 'G5', v=78)
    hoog.n(g, 1.2, 'D6', 'A6', v=54)
    hoog.zwel((g - 0.05, 60), (g + 0.4, 96), (g + 1.1, 70), (g + 1.6, 0), (T('S20', 0), 0))
    pau.n(g, 0.9, 'G2', v=66)
    # de speeldoos loopt leeg ... G G Fis Fis E ... (geen D)
    for q, n, v in ((0.40, 'G5', 94), (0.84, 'G5', 88), (1.32, 'F#5', 82), (1.88, 'F#5', 72), (2.55, 'E5', 62)):
        lang = {0.40: 0.46, 0.84: 0.50, 1.32: 0.58, 1.88: 0.70}.get(q, 1.8)
        doos.n(a + q, lang, n, v=v).n(a + q, lang, m(n) + 12, v=v - 34)
    pia.n(a + 2.55, 1.8, 'A1', 'E2', v=34)

    # ================================================================ S18 44.708 - 48.708   word wakker
    a = BEGIN['S18']
    zach.n(a + 0.02, 1.36, 'B2', 'F#3', 'D4', v=62).n(a + 1.38, 0.92, 'G2', 'D3', 'B3', v=64).n(a + 2.30, 0.95, 'E3', 'B3', 'G4', v=68).n(a + 3.25, 0.75, 'A2', 'E3', 'B3', 'D4', v=72)
    for q, d, n, v in ((0.05, 0.80, 'F#4', 80), (0.86, 0.26, 'E4', 72), (1.13, 0.60, 'D4', 78), (1.74, 0.28, 'C#4', 72), (2.02, 0.80, 'B3', 80), (2.84, 0.42, 'D4', 78), (3.27, 0.42, 'E4', 78)):
        solo.n(a + q, d, n, v=v)
    for q, d, n, v in ((2.30, 0.52, 'G5', 72), (2.84, 0.40, 'F#5', 70), (3.26, 0.44, 'E5', 68)):
        viool.n(a + q, d, n, v=v)
    pia.n(a + 0.05, 1.2, 'B1', 'B2', v=44).n(a + 1.38, 0.9, 'G1', 'G2', v=44).n(a + 2.30, 0.9, 'E2', 'E3', v=46).n(a + 3.25, 0.8, 'A1', 'A2', v=48)
    vl = T('S18', 3.66)                                        # de ster schiet weg
    for i, n in enumerate(['E4', 'F#4', 'G4', 'A4', 'B4', 'C#5', 'D5', 'E5', 'F#5', 'G5', 'A5', 'B5']):
        str_.n(vl - 0.10 + i * 0.036, 0.09, n, v=70 + 3 * i)
    harp.rij(vl - 0.06, 0.026, ['A3', 'B3', 'D4', 'E4', 'F#4', 'A4', 'B4', 'D5', 'E5', 'F#5', 'A5', 'B5', 'D6', 'E6', 'F#6', 'A6'], v=74, d=0.7)
    viool.n(T('S18', 3.86), 2.6, 'E6', v=62)

    # ================================================================ S19 48.708 - 52.000   alleen. de piano zoekt de laatste noot
    a = BEGIN['S19']
    for q, n, v in ((1.10, 'F#4', 52), (1.55, 'F#4', 47), (2.08, 'E4', 44), (2.72, 'E4', 38)):
        pia.n(a + q, 1.3, n, v=v)
    pia.n(a + 1.10, 2.0, 'D2', 'A2', v=34).n(a + 2.08, 1.6, 'A1', v=34)

    # ================================================================ S20 52.000 - 56.000   een ster antwoordt: D
    B = 60 / 144
    top = T('S21', SH.S21.VOL)                                 # 100% = de grote slag
    st = lambda k: top - 15 * B + k * B
    for n, v in (('D6', 92), ('D7', 60), ('A6', 40)):
        cele.n(st(1), 1.6, n, v=v)
    klok.n(st(1), 1.6, 'D6', 'D7', v=70)
    doos.n(st(1), 1.6, 'D6', v=92)
    cele.n(st(2), 1.0, 'D6', 'D5', v=70)
    klok.n(st(2.5), 0.8, 'A6', v=48)
    maat = [(3, ('G2', 'G3'), ['D4', 'G4', 'A4', 'B4'], ['B4', 'D5', 'A5', 'D5']), (5, ('A2', 'A3'), ['E4', 'G4', 'A4', 'C#5'], ['C#5', 'E5', 'A5', 'E5']), (7, ('B2', 'B3'), ['D4', 'F#4', 'A4', 'B4'], ['D5', 'F#5', 'B5', 'F#5']), (9, ('G2', 'G3'), ['D4', 'G4', 'B4', 'D5'], ['D5', 'G5', 'B5', 'G5']),
            (11, ('A2', 'A3'), ['E4', 'A4', 'B4', 'D5'], ['E5', 'A5', 'B5', 'A5']), (13, ('A2', 'A3'), ['E4', 'A4', 'C#5', 'E5'], ['E5', 'A5', 'C#6', 'A5'])]
    hoog.zwel((st(2.5), 25), (st(7), 66), (st(10.3), 96), (st(10.6), 60), (st(11), 74), (st(15), 122), (st(16), 78), (st(18.5), 84), (st(21), 118), (st(31), 122), (st(37), 104), (st(40), 88), (TOTAAL - 1.2, 62), (TOTAAL, 0))
    zach.zwel((st(2.5), 20), (st(7), 70), (st(10.3), 100), (st(10.6), 62), (st(11), 78), (st(15), 124), (st(15.8), 78), (st(18.5), 90), (st(21), 122), (st(37), 112), (st(40), 100), (TOTAAL - 1.2, 74), (TOTAAL, 0))
    cel.zwel((0, 127), (st(2), 127), (st(2.6), 60), (st(10), 105), (st(10.5), 80), (st(15), 124), (st(15.6), 70), (st(19), 96), (st(21), 124), (st(37), 110), (TOTAAL - 1.0, 70), (TOTAAL, 0))
    for k, l, c1, arp in maat:
        zach.n(st(k), 2 * B, *l, *c1, v=78)
        if k >= 7:
            bas.n(st(k), 2 * B - 0.05, l[0], v=84 + k)
        for i in range(8):
            q = st(k + i / 4)
            if 10.2 < k + i / 4 < 11:
                continue                                       # adem inhouden: de ster raakt zijn scherm
            hoog.n(q, B / 4 * 0.9, arp[i % 4], v=66 + 2 * k + (8 if i % 4 == 0 else 0))
            if k >= 5:
                cel.n(q, B / 4 * 0.8, m(l[1]) + (0 if i % 2 == 0 else 7), v=62 + 2 * k)
    koor.n(st(5), 4 * B, 'E4', 'A4', v=60).n(st(9), 1.3 * B, 'D4', 'G4', 'B4', v=78).n(st(11), 2 * B, 'D4', 'A4', 'E5', v=88).n(st(13), 2 * B, 'E4', 'A4', 'C#5', 'E5', v=102)
    for k, d, n in ((3, 1, 'B3'), (4, 1, 'D4'), (5, 1, 'E4'), (6, 1, 'C#4'), (7, 1.5, 'F#4'), (8.5, .5, 'E4'), (9, 1.3, 'G4'), (11, 1, 'A4'), (12, 1, 'B4'), (13, 1, 'C#5'), (14, 1, 'E5')):
        hoo.n(st(k), d * B * 0.97, n, v=66 + 3 * k)
        if k >= 11:
            hoo.n(st(k), d * B * 0.97, m(n) - 12, v=60 + 3 * k)
            tro.n(st(k), d * B * 0.97, n, v=52 + 3 * k)
    tbn.n(st(11), 2 * B * 0.97, 'A2', 'E3', v=84).n(st(13), 2 * B * 0.97, 'A2', 'E3', 'A3', v=96)
    pau.rij(st(12), 0.052, ['A2'] * 24, v=42, dv=3, d=0.06)
    harp.rij(st(14), 0.032, ['A3', 'B3', 'C#4', 'E4', 'A4', 'B4', 'C#5', 'E5', 'A5', 'B5', 'C#6', 'E6', 'A6'], v=74, dv=2, d=0.12)

    # ================================================================ 58.25 - 71.7   het hele liedje, met slotnoot
    # melodie: hele tellen van 2B. bas daalt: D Cis B A G Fis E A D
    k0 = 15
    zin = [('D5', 0, 2), ('D5', 2, 2), ('A5', 4, 2), ('A5', 6, 2), ('B5', 8, 2), ('B5', 10, 2), ('A5', 12, 3.9), ('G5', 16, 2), ('G5', 18, 2), ('F#5', 20, 2), ('F#5', 22, 2), ('E5', 24, 2), ('E5', 26, 2), ('D5', 28, 4.3)]
    akk = [(0, 4, 'D2', ['F#3', 'A3', 'D4'], ['D4', 'F#4', 'A4', 'D5']), (4, 4, 'C#2', ['E3', 'A3', 'C#4'], ['C#4', 'E4', 'A4', 'C#5']), (8, 4, 'B1', ['F#3', 'B3', 'D4'], ['B3', 'D4', 'G4', 'B4']), (12, 4, 'A1', ['F#3', 'A3', 'D4'], ['D4', 'F#4', 'A4', 'D5']),
           (16, 4, 'G1', ['G3', 'B3', 'D4'], ['D4', 'G4', 'B4', 'D5']), (20, 4, 'F#1', ['F#3', 'A3', 'D4'], ['D4', 'F#4', 'A4', 'D5']), (24, 2, 'E1', ['G3', 'B3', 'D4'], ['E4', 'G4', 'B4', 'D5']), (26, 2, 'A1', ['G3', 'A3', 'C#4'], ['E4', 'G4', 'A4', 'C#5']), (28, 4.3, 'D2', ['F#3', 'A3', 'D4'], ['D4', 'F#4', 'A4', 'D5'])]
    akk[2] = (8, 4, 'B1', ['G3', 'B3', 'D4'], ['D4', 'G4', 'B4', 'D5'])
    S_ = lambda q: st(k0 + q) + (0.05 * max(0, q - 24) ** 1.35 / 4 if q > 24 else 0)      # heel licht vertragen aan het eind
    # de slag zelf
    tro.n(S_(0), 1.0, 'D5', 'F#5', 'A5', v=116)
    tbn.n(S_(0), 1.1, 'D2', 'A2', 'D3', v=108)
    hoo.n(S_(0), 1.2, 'F#3', 'A3', 'D4', v=112)
    piz.n(S_(0), 0.4, 'D3', 'D4', 'F#4', 'A4', 'D5', v=118)
    harp.n(S_(0), 1.4, 'D3', 'A3', 'D4', 'F#4', 'A4', 'D5', 'F#5', 'A5', 'D6', v=112)
    pia.n(S_(0), 1.4, 'D3', 'A3', 'D4', 'F#4', 'A4', 'D5', 'F#5', 'D6', v=104)
    pau.n(S_(0), 1.4, 'D2', v=122)
    str_.n(S_(0), 1.3, 'D4', 'F#4', 'A4', 'D5', 'F#5', 'A5', v=118)
    str_.zwel((S_(0) - 0.1, 126), (S_(0) + 0.25, 116), (S_(1.6), 40), (S_(3), 30), (S_(5.0), 92), (S_(6), 112), (S_(8), 122), (S_(22), 124), (S_(25), 104), (S_(28), 98), (TOTAAL - 1.2, 72), (TOTAAL, 0))
    klok.rij(S_(0), 0.052, ['D6', 'F#6', 'A6', 'D7', 'A6', 'F#6', 'D7', 'A7'], v=84, dv=-3, d=0.6)
    for n, q, d in zin:
        D = S_(q + d) - S_(q)
        zacht = q < 4
        vv = 80 if zacht else 102 if q < 8 else 114 if q < 24 else 106 if q < 28 else 96
        (hoog if not zacht else viool).n(S_(q), D * 0.99, n, v=vv)
        hoog.n(S_(q), D * 0.99, m(n) + 12, v=vv - (26 if zacht else 14))
        doos.n(S_(q), D, n, m(n) + 12, v=vv if zacht else 74)
        cele.n(S_(q), D, m(n) + 12, v=vv - 6)
        if q >= 4:
            str_.n(S_(q), D * 0.99, n, m(n) - 12, v=vv)
        if q >= 6:
            hoo.n(S_(q), D * 0.98, m(n) - 12, v=vv)
        if 8 <= q < 28:
            tro.n(S_(q), D * 0.96, n, v=vv - 6)
            klok.n(S_(q), D, m(n) + 12, v=78)
    viool.zwel((S_(0) - 0.05, 90), (S_(1), 80), (S_(3.5), 104), (S_(5), 100), (TOTAAL, 60))
    for q, d, l, mid, ar in akk:
        D = S_(q + d) - S_(q)
        luid = 0 if q == 0 else 1
        bas.n(S_(q), D * 0.98, l, m(l) + 12, v=(76, 100)[luid] if q < 28 else 92)
        cel.n(S_(q), D * 0.98, m(l) + 12, *mid[:2], v=(66, 92)[luid] if q < 28 else 86)
        zach.n(S_(q), D * 0.99, *mid, v=(70, 88)[luid])
        koor.n(S_(q), D * 0.98, *[m(x) + 12 for x in mid], v=(62, 96)[luid] if q < 28 else 90)
        if 8 <= q < 28:
            tbn.n(S_(q), D * 0.95, m(l) + 12, mid[0], v=86)
        n16 = int(round(d * 2)) if q in (0, 28) else int(round(d * 4))
        stapje = d / n16
        patroon = [0, 1, 2, 3, 2, 1, 2, 3]
        for i in range(n16):
            t_ = S_(q + i * stapje)
            rest = S_(q + d) - t_                               # niet over de akkoordwissel heen klinken
            if q == 0 and i < 2 or q == 28 and i > 5:
                continue
            h_ = ar[patroon[i % 8]]
            if q in (0, 28):
                harp.n(t_, min(0.8, rest), h_, m(h_) + 12, v=58)
                pia.n(t_, min(0.8, rest), h_, v=54)
            else:
                str_.n(t_, stapje * B * 0.85, m(h_) + 12, v=(66 if q < 24 else 54) + (10 if i % 4 == 0 else 0))
                harp.n(t_, min(0.4, rest), h_, v=62)
                if i % 2 == 0:
                    pia.n(t_, min(0.4, rest), h_, m(h_) + 12, v=66)
        pia.n(S_(q), D * 0.9, l, m(l) + 12, v=(50, 78)[luid] if q < 28 else 64)
    # tegenstem in de hoorns als de vriend wakker wordt
    for q, d, n in ((14, 1, 'F#4'), (15, 1, 'A4'), (16, 1.5, 'B4'), (17.5, .5, 'A4'), (18, 1, 'B4'), (19, 1, 'D5'), (20, 1.5, 'D5'), (21.5, .5, 'C#5'), (22, 1, 'B4'), (23, 1, 'A4')):
        hoo.n(S_(q), d * B * 0.96, n, v=80)
        flu.n(S_(q), d * B * 0.96, m(n) + 12, v=66)
    for q in (8, 12, 16, 20):
        pau.n(S_(q), 0.9, {8: 'B1', 12: 'A1', 16: 'G2', 20: 'F#2'}[q], v=108)
        pau.n(S_(q + 3.5), 0.2, 'A2', v=66)
    pau.rij(S_(26), 0.055, ['A2'] * 15, v=36, dv=2, d=0.06)
    pau.n(S_(28), 1.4, 'D2', v=90)
    buis.n(S_(16), 2.0, 'D5', v=84).n(S_(20), 2.0, 'D5', v=80).n(S_(28), 2.4, 'D5', v=80)
    # huppeltje: pizzicato en houtblazers onder de blije beelden
    for q in np.arange(8, 24, 1.0):
        a_ = [x for x in akk if x[0] <= q < x[0] + x[1]][0]
        piz.n(S_(q + 0.5), 0.12, *[m(x) + 12 for x in a_[3][1:]], v=80)
        git.n(S_(q + 0.5), 0.14, *a_[4][:3], v=66)
    # uitgeleide: laatste twinkelingen, wijzen terug naar de eerste seconde
    for i, n in enumerate(['D6', 'A6', 'D7']):
        doos.n(S_(30) + 0.21 * i, 1.0, n, v=60 - 8 * i)
    return P


def lagen():
    """synthesizer, sub, grote trommen"""
    N = n_(TOTAAL)
    x, nat = np.zeros((N, 2)), np.zeros((N, 2))
    B = 60 / 144
    top = T('S21', SH.S21.VOL)
    st = lambda k: top - 15 * B + k * B

    def bij(y, t, vol, pan=0.0, zaal=0.3):
        leg_in(x, y, t, vol, pan)
        leg_in(nat, y, t, vol + 20 * math.log10(zaal), pan)

    # begin: spanning
    bij(sub('E1', 1.9, 0.4, 0.05), 0, -17, zaal=0.05)
    bij(zee(['E3', 'B3', 'G4'], 1.95, 1.6, 0.05, (500, 2600), 3), 0, -21)
    # wonder in de krater, de keuze, de sjaal
    bij(zee(['G3', 'D4', 'F#4', 'A4'], 2.0, 0.7, 0.3, (900, 1700), 4), BEGIN['S05'], -25, zaal=0.6)
    bij(zee(['D3', 'A3', 'D4', 'F#4'], 1.3, 0.2, 0.4, (700, 1500), 5), BEGIN['S08'], -24)
    bij(sub('D2', 1.0), BEGIN['S08'], -20, zaal=0.05)
    bij(sub('G1', 1.0), T('S08', 1.04), -20, zaal=0.05)
    # storm
    for i, q in enumerate((0, 0.4166, 0.8332, 1.04, 1.28, 1.55)):
        bij(trom(110, 46, 0.9, 1.0, i), T('S10', q), (-8, -14, -11, -14, -10, -5)[i], (-0.2, 0.2)[i % 2])
    bij(bekken(0.95, 11, 0.95), T('S10', 2.0), -15)
    # gehaald
    h = T('S11', 1.76)
    bij(bekken(1.70, 13, 1.68), h - 1.69, -16)
    bij(bekken(2.6, 12), h, -10)
    bij(trom(120, 44, 1.2, 1.0, 20), h, -4)
    d = T('S12', 0.70) - h + 0.5
    bij(sub('D1', d), h, -13, zaal=0.05)
    bij(zee(['D3', 'A3', 'D4', 'F#4', 'A4'], d, 0.02, 0.05, (2600, 3400), 6), h, -16)
    for k in (0.42, 0.63, 0.84):
        bij(trom(130, 60, 0.6, 0.8, 21), h + k, -11, 0.2)
    # vrolijke stukken: sambabal en vingerknip
    def schud(t, vol, lang=0.014, pan=0.3):
        y = filt(ruis(0.07, int(t * 977)), 5200, 14000) * np.exp(-tt(0.07) / lang)
        bij(rand(y / np.abs(y).max(), 0.003, 0.01), t, vol, pan, 0.12)

    def knip(t, vol, pan=-0.25):
        q = tt(0.12)
        y = filt(ruis(0.12, int(t * 991)), 1700, 5200) * np.exp(-q / 0.009) + 0.5 * np.sin(2 * np.pi * 2300 * q) * np.exp(-q / 0.012)
        bij(rand(y / np.abs(y).max(), 0.001, 0.01), t, vol, pan, 0.35)
    st2 = [T('S02', q) for q in (1.71, 2.05, 2.36, 2.64)] + [T('S03', q) for q in (0.05, 0.29, 0.71)]
    for i, q in enumerate(st2):
        nx = st2[i + 1] if i + 1 < len(st2) else q + 0.36
        schud(q, -25), schud((q + nx) / 2, -21, 0.022)
        if i % 2:
            knip(q, -17)
    for k in range(12):
        q = T('S09', 0.35) + k * 0.4155 / 2
        schud(q, -24 if k % 2 == 0 else -20, 0.013 if k % 2 == 0 else 0.022), schud(q + 0.4155 / 4, -30)
        if k % 4 == 2:
            knip(q, -15)
    # zijn laatste 1%
    nul = T('S16', 3.05)
    for i, (n, l) in enumerate(((['B2', 'F#3', 'D4', 'F#4'], 'B1'), (['A2', 'F#3', 'C#4', 'F#4'], 'A1'), (['G2', 'D3', 'B3', 'G4'], 'G1'))):
        bij(zee(n, 1.15, 0.35, 0.25, (600 + 200 * i, 900 + 350 * i), 30 + i), nul - (6 - 2 * i) * 0.47 - 0.08, -25 + 1.5 * i, zaal=0.4)
        bij(sub(l, 0.98), nul - (6 - 2 * i) * 0.47, -21 + i, zaal=0.05)
    bij(zee(['F#3', 'A3', 'D4', 'F#4'], 1.3, 0.05, 0.8, (1500, 900), 34), nul, -22, zaal=0.5)
    bij(zee(['G3', 'D4', 'A4', 'B4'], 1.7, 0.08, 1.0, (2600, 700), 35), T('S17', 0.40), -21, zaal=0.6)
    bij(bekken(2.0, 14), T('S17', 0.40), -22)
    bij(bekken(0.62, 15, 0.60), T('S18', 3.36), -17)
    # de hemel komt naar beneden
    for k, n, l in ((3, ['G2', 'D3', 'B3', 'D4'], 'G1'), (5, ['A2', 'E3', 'C#4', 'E4'], 'A1'), (7, ['B2', 'F#3', 'D4', 'F#4'], 'B1'), (9, ['G2', 'D3', 'B3', 'G4'], 'G1'), (11, ['A2', 'E3', 'D4', 'A4'], 'A1'), (13, ['A2', 'E3', 'C#4', 'A4'], 'A1')):
        bij(zee(n, 2 * B + 0.12, 0.10, 0.12, (500 + 170 * k, 700 + 210 * k), 40 + k), st(k), -27 + 0.75 * k, zaal=0.4)
        if k >= 5:
            bij(sub(l, 2 * B), st(k), -22 + 0.6 * k, zaal=0.05)
    for k, v in ((7, -17), (9, -14), (10, -16), (11, -11), (12, -12), (12.5, -13), (13, -9), (13.5, -11), (14, -8), (14.25, -11), (14.5, -8), (14.75, -9)):
        bij(trom(112, 50, 0.8, 0.9, int(k * 4)), st(k), v, 0.25 * (-1) ** int(k * 2))
    bij(bekken(4 * B, 16, 4 * B - 0.02), st(11), -12)
    r = kleurruis(4 * B, lambda t: 300 * 2 ** (t / (4 * B) * 4.2), 0.55, lambda t: (t / (4 * B)) ** 1.8, 66)
    bij(r / np.abs(r).max(), st(11), -13)
    # 100%!
    bij(bekken(3.2, 17), st(15), -8.5)
    bij(trom(125, 40, 1.6, 1.1, 60), st(15), -2.5)
    bij(sub('D1', 1.6, 0.01, 0.9), st(15), -13, zaal=0.05)
    bij(zee(['D3', 'A3', 'D4', 'F#4', 'A4', 'D5'], 4 * B, 0.01, 0.3, (3600, 900), 61), st(15), -17, zaal=0.5)
    k0 = 15
    ak = [(4, 4, ['A3', 'C#4', 'E4', 'A4'], 'C#2'), (8, 4, ['G3', 'B3', 'D4', 'G4'], 'B1'), (12, 4, ['F#3', 'A3', 'D4', 'A4'], 'A1'), (16, 4, ['G3', 'B3', 'D4', 'G4'], 'G1'), (20, 4, ['F#3', 'A3', 'D4', 'A4'], 'F#1'), (24, 2, ['G3', 'B3', 'E4', 'G4'], 'E1'), (26, 2, ['G3', 'A3', 'C#4', 'E4'], 'A1'), (28, 4.3, ['F#3', 'A3', 'D4', 'F#4'], 'D1')]
    for q, d_, n, l in ak:
        lt = 0.05 * max(0, q - 24) ** 1.35 / 4 if q > 24 else 0
        bij(zee(n, d_ * B + 0.15, 0.12 if q > 4 else 0.9, 0.2 if q < 28 else 1.5, (900, 2200) if q == 4 else (2400, 2900) if q < 24 else (2000, 900), 70 + q), st(k0 + q) + lt, -20 if q == 4 else -17.5 if q < 24 else -20, zaal=0.4)
        bij(sub(l, d_ * B, 0.02, 0.15 if q < 28 else 1.5), st(k0 + q) + lt, -15 if q < 28 else -17, zaal=0.05)
    bij(bekken(2 * B, 18, 2 * B - 0.02), st(k0 + 6), -17)
    # ritme: de lader springt aan, het dal wordt wakker
    for q in range(8, 24):
        g = q - 8
        if g % 2 == 0:
            bij(trom(118, 46, 0.9, 1.0, 80 + q), st(k0 + q), -6.5 if g % 4 == 0 else -9, 0.0, 0.22)
        else:
            bij(klap(0.35, 90 + q), st(k0 + q), -16.5, 0.05, 0.45)
            bij(trom(150, 80, 0.5, 0.9, 100 + q), st(k0 + q), -14, 0.15)
        if g % 4 == 2:
            bij(trom(118, 52, 0.6, 0.8, 120 + q), st(k0 + q + 1.5), -13, -0.1)
        for s in (0, 0.25, 0.5, 0.75):                          # sambabal
            y = filt(ruis(0.06, 200 + int(q * 4 + s * 4)), 5000, 13000) * np.exp(-tt(0.06) / (0.012 if s != 0.5 else 0.022))
            bij(rand(y / np.abs(y).max(), 0.002, 0.01), st(k0 + q + s), -30 if s != 0.5 else -26, 0.35, 0.15)
    for q, v in ((8, -10), (16, -9), (20, -9), (24, -15), (28, -14)):
        lt = 0.05 * max(0, q - 24) ** 1.35 / 4 if q > 24 else 0
        bij(bekken(2.8, 19 + q), st(k0 + q) + lt, v)
    for q in (22, 22.5, 23, 23.25, 23.5, 23.75):
        bij(trom(140, 62, 0.6, 0.9, int(q * 8)), st(k0 + q), -12 + (q - 22) * 1.5, 0.2)
    bij(trom(110, 42, 1.5, 0.7, 150), st(k0 + 24), -8)
    bij(trom(105, 40, 1.8, 0.5, 151), st(k0 + 28) + 0.05 * 4 ** 1.35 / 4, -10)
    return x, nat


def maak_muziek(map_):
    P = partituur()
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(3) as ex:
        uit = dict(zip(P, ex.map(lambda q: q.render(map_), P.values())))
    return P, uit


if __name__ == '__main__':
    doel = sys.argv[1]
    os.makedirs(doel, exist_ok=True)
    P, st_ = maak_muziek(doel)
    droog, nat = lagen()
    print('lagen piek %.2f' % np.abs(droog).max())
    for k, x in st_.items():
        pk = np.abs(x).max()
        print('%-18s noten %4d  piek %6.2f dB' % (k, len(P[k].noten), 20 * math.log10(pk + 1e-9)))
        droog += x
        nat += x * P[k].zaal
    np.savez(os.path.join(doel, 'muziek.npz'), droog=droog.astype('f'), nat=nat.astype('f'))
    y = droog + galm(nat, 2.7, 0.42, 0.022, 2) * 0.8
    print('muziek klaar, piek %.2f' % np.abs(y).max())
    sf.write(os.path.join(doel, 'muziek.wav'), y / np.abs(y).max() * 0.9, SR)
