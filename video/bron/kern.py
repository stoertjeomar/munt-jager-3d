"""Kern: timing, easing, veren, ruis en het 'bakken' van animatie naar Blender-keyframes."""
import math
import numpy as np

FPS = 24


def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


def lerp(a, b, t):
    return a + (b - a) * t


# ---------- easing ----------
def _io(x):
    return x * x * (3 - 2 * x)


def _io2(x):
    return x * x * x * (x * (6 * x - 15) + 10)


def _back(x, s=1.9):
    x -= 1
    return x * x * ((s + 1) * x + s) + 1


def _elastic(x):
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    return 2 ** (-9 * x) * math.sin((x - 0.08) * (2 * math.pi) / 0.34) + 1


def _bounce(x):
    n, d = 7.5625, 2.75
    if x < 1 / d:
        return n * x * x
    if x < 2 / d:
        x -= 1.5 / d
        return n * x * x + 0.75
    if x < 2.5 / d:
        x -= 2.25 / d
        return n * x * x + 0.9375
    x -= 2.625 / d
    return n * x * x + 0.984375


EASE = {
    'lin': lambda x: x,
    'io': _io,
    'io2': _io2,
    'in': lambda x: x * x,
    'in3': lambda x: x ** 3,
    'out': lambda x: 1 - (1 - x) ** 2,
    'out3': lambda x: 1 - (1 - x) ** 3,
    'expo': lambda x: 1 - 2 ** (-10 * x) if x < 1 else 1.0,
    'back': _back,
    'zacht': lambda x: _back(x * x * (1.9 - 0.9 * x)),      # rustig vertrek, veert door aan het eind
    'elastic': _elastic,
    'bounce': _bounce,
    'hold': lambda x: 0.0 if x < 1 else 1.0,
}


class Track:
    """Pose-to-pose spoor: K((tijd, waarde[, ease naar deze key]), ...)."""

    def __init__(self, keys):
        self.k = []
        for key in keys:
            t, v = key[0], key[1]
            e = key[2] if len(key) > 2 else 'io'
            v = np.asarray(v, float) if isinstance(v, (tuple, list, np.ndarray)) else float(v)
            self.k.append((float(t), v, e))

    def __call__(self, t):
        k = self.k
        if t <= k[0][0]:
            return k[0][1]
        for i in range(1, len(k)):
            if t < k[i][0]:
                t0, v0, _ = k[i - 1]
                t1, v1, e = k[i]
                return v0 + (v1 - v0) * EASE[e]((t - t0) / (t1 - t0))
        return k[-1][1]


def K(*keys):
    return Track(keys)


class Spline:
    """Vloeiende baan door punten: KS((t, (x,y,z)), ...)"""

    def __init__(self, keys):
        self.t = np.array([k[0] for k in keys], float)
        self.p = np.array([k[1] for k in keys], float)
        if self.p.ndim == 1:
            self.p = self.p[:, None]
        n = len(self.t)
        m = np.zeros_like(self.p)
        for i in range(1, n - 1):
            m[i] = (self.p[i + 1] - self.p[i - 1]) / (self.t[i + 1] - self.t[i - 1])
        self.m = m

    def __call__(self, t):
        T = self.t
        if t <= T[0]:
            r = self.p[0]
        elif t >= T[-1]:
            r = self.p[-1]
        else:
            i = int(np.searchsorted(T, t) - 1)
            h = T[i + 1] - T[i]
            u = (t - T[i]) / h
            a, b = 2 * u ** 3 - 3 * u ** 2 + 1, u ** 3 - 2 * u ** 2 + u
            c, d = -2 * u ** 3 + 3 * u ** 2, u ** 3 - u ** 2
            r = a * self.p[i] + b * h * self.m[i] + c * self.p[i + 1] + d * h * self.m[i + 1]
        return float(r[0]) if len(r) == 1 else r.copy()


def KS(*keys):
    return Spline(keys)


# ---------- ruis ----------
_rng = np.random.default_rng(7)
_tab = _rng.uniform(-1, 1, 4096)


def noise1(x, seed=0):
    i = math.floor(x)
    f = x - i
    f = f * f * f * (f * (f * 6 - 15) + 10)
    a = _tab[(i + seed * 57) & 4095]
    b = _tab[(i + 1 + seed * 57) & 4095]
    return a + (b - a) * f


def fbm1(x, seed=0, octs=3):
    s, amp = 0.0, 0.5
    for o in range(octs):
        s += amp * noise1(x * 2 ** o, seed + o * 11)
        amp *= 0.5
    return s


def handheld(t, amp=1.0, speed=0.6, seed=0):
    return np.array([fbm1(t * speed, seed + 1), fbm1(t * speed, seed + 2), fbm1(t * speed, seed + 3)]) * amp


# ---------- veer (follow-through) ----------
def spring_follow(fn, t0, t1, freq=2.5, damp=0.35, dt=1 / 240, warm=1.0):
    """Laat een waarde als een veer achter fn(t) aan komen. Geeft een opzoekfunctie terug."""
    w = 2 * math.pi * freq
    x = np.asarray(fn(t0), float).copy()
    v = np.zeros_like(x)
    ts, xs = [], []
    t = t0 - warm
    while t <= t1 + 0.2:
        target = np.asarray(fn(max(t, t0)), float)
        a = w * w * (target - x) - 2 * damp * w * v
        v = v + a * dt
        x = x + v * dt
        ts.append(t)
        xs.append(np.array(x))
        t += dt
    ts = np.array(ts)
    xs = np.array(xs)

    def f(tt):
        if xs.ndim == 1:
            return float(np.interp(tt, ts, xs))
        return np.array([np.interp(tt, ts, xs[:, i]) for i in range(xs.shape[1])])

    return f


# ---------- matrices ----------
def T(x, y=None, z=None):
    if y is None:
        x, y, z = x
    m = np.eye(4)
    m[:3, 3] = (x, y, z)
    return m


def S(x, y=None, z=None):
    if y is None:
        y = z = x
    return np.diag([x, y, z, 1.0])


def Rx(a):
    c, s = math.cos(a), math.sin(a)
    m = np.eye(4)
    m[1, 1], m[1, 2], m[2, 1], m[2, 2] = c, -s, s, c
    return m


def Ry(a):
    c, s = math.cos(a), math.sin(a)
    m = np.eye(4)
    m[0, 0], m[0, 2], m[2, 0], m[2, 2] = c, s, -s, c
    return m


def Rz(a):
    c, s = math.cos(a), math.sin(a)
    m = np.eye(4)
    m[0, 0], m[0, 1], m[1, 0], m[1, 1] = c, -s, s, c
    return m


def euler(pitch, yaw, roll):
    """graden; yaw om Z, dan pitch om X, dan roll om Y"""
    return Rz(math.radians(yaw)) @ Rx(math.radians(pitch)) @ Ry(math.radians(roll))


def pt(m, p):
    return (m @ np.array([p[0], p[1], p[2], 1.0]))[:3]


def look_at(eye, target, roll=0.0):
    """Cameramatrix: kijkt langs -Z, Y omhoog."""
    eye = np.asarray(eye, float)
    target = np.asarray(target, float)
    f = target - eye
    f /= np.linalg.norm(f)
    up = np.array([0, 0, 1.0])
    r = np.cross(f, up)
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = r, u, -f, eye
    if roll:
        m = m @ Rz(math.radians(roll))
    return m


def decompose(m):
    loc = m[:3, 3].copy()
    a = m[:3, :3]
    sc = np.linalg.norm(a, axis=0)
    if np.linalg.det(a) < 0:
        sc[0] = -sc[0]
    r = a / np.where(np.abs(sc) < 1e-9, 1e-9, sc)
    tr = r[0, 0] + r[1, 1] + r[2, 2]
    if tr > 0:
        s = math.sqrt(tr + 1) * 2
        q = [0.25 * s, (r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s, (r[1, 0] - r[0, 1]) / s]
    elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
        s = math.sqrt(max(1e-12, 1 + r[0, 0] - r[1, 1] - r[2, 2])) * 2
        q = [(r[2, 1] - r[1, 2]) / s, 0.25 * s, (r[0, 1] + r[1, 0]) / s, (r[0, 2] + r[2, 0]) / s]
    elif r[1, 1] > r[2, 2]:
        s = math.sqrt(max(1e-12, 1 + r[1, 1] - r[0, 0] - r[2, 2])) * 2
        q = [(r[0, 2] - r[2, 0]) / s, (r[0, 1] + r[1, 0]) / s, 0.25 * s, (r[1, 2] + r[2, 1]) / s]
    else:
        s = math.sqrt(max(1e-12, 1 + r[2, 2] - r[0, 0] - r[1, 1])) * 2
        q = [(r[1, 0] - r[0, 1]) / s, (r[0, 2] + r[2, 0]) / s, (r[1, 2] + r[2, 1]) / s, 0.25 * s]
    q = np.array(q)
    return loc, q / np.linalg.norm(q), sc


# ---------- bakken ----------
class Baker:
    """Verzamelt waarden per frame en zet ze in een keer om in F-curves (lineair, dus goede motion blur)."""

    def __init__(self):
        self.d = {}
        self.lastq = {}

    def rec(self, idblock, path, frame, value):
        e = self.d.setdefault(idblock.as_pointer(), (idblock, {}))[1]
        if isinstance(value, (tuple, list, np.ndarray)):
            for i, v in enumerate(value):
                e.setdefault((path, i), []).append((frame, float(v)))
        else:
            e.setdefault((path, -1), []).append((frame, float(value)))

    def matrix(self, ob, frame, m):
        loc, q, sc = decompose(m)
        k = ob.as_pointer()
        if k in self.lastq and np.dot(self.lastq[k], q) < 0:
            q = -q
        self.lastq[k] = q
        if ob.rotation_mode != 'QUATERNION':
            ob.rotation_mode = 'QUATERNION'
        self.rec(ob, 'location', frame, loc)
        self.rec(ob, 'rotation_quaternion', frame, q)
        self.rec(ob, 'scale', frame, sc)

    def flush(self):
        import bpy
        for idb, chans in self.d.values():
            act = bpy.data.actions.new(idb.name + '_a')
            slot = act.slots.new(id_type=idb.id_type, name=idb.name[:50])
            strip = act.layers.new('L').strips.new(type='KEYFRAME')
            bag = strip.channelbag(slot, ensure=True)
            for (path, i), kv in chans.items():
                vals = [v for _, v in kv]
                if max(vals) - min(vals) < 1e-9:
                    kv = kv[:1]
                fc = bag.fcurves.new(path) if i < 0 else bag.fcurves.new(path, index=i)
                fc.keyframe_points.add(len(kv))
                fc.keyframe_points.foreach_set('co', np.array(kv, 'f').ravel())
                for p in fc.keyframe_points:
                    p.interpolation = 'LINEAR'
                fc.update()
            idb.animation_data_create()
            idb.animation_data.action = act
            idb.animation_data.action_slot = slot
        self.d.clear()
