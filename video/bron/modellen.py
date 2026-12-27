"""Alle 3D-modellen, materialen en rigs. Alles wordt met code gebouwd (geen modellen van anderen)."""
import math
import bpy
import numpy as np
from kern import *
from houding import fk

NACHT = (0.020, 0.045, 0.115)      # kleur van de nevel in de verte


# =====================================================================
#  Hulpjes
# =====================================================================
def coll():
    return bpy.context.scene.collection


def mesh_ob(name, v, f, mat=None, uv=None, smooth=True, link=True):
    me = bpy.data.meshes.new(name)
    v = np.asarray(v, float)
    me.from_pydata(v.tolist(), [], [list(map(int, q)) for q in f])
    if uv is not None:
        l = me.uv_layers.new(name='UV')
        idx = np.zeros(len(me.loops), 'i')
        me.loops.foreach_get('vertex_index', idx)
        l.data.foreach_set('uv', np.asarray(uv, 'f')[idx].ravel())
    if smooth:
        me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
    me.update()
    ob = bpy.data.objects.new(name, me)
    if mat:
        me.materials.append(mat)
    if link:
        coll().objects.link(ob)
    return ob


def grid_faces(nu, nv, wrapu=False, off=0, flip=False):
    """rooster met nu x nv punten (index = i*nv + j)"""
    f = []
    for i in range(nu if wrapu else nu - 1):
        i2 = (i + 1) % nu
        for j in range(nv - 1):
            q = (off + i * nv + j, off + i2 * nv + j, off + i2 * nv + j + 1, off + i * nv + j + 1)
            f.append(q[::-1] if flip else q)
    return f


def empty(name):
    ob = bpy.data.objects.new(name, None)
    coll().objects.link(ob)
    return ob


def child(ob, par, m=None):
    ob.parent = par
    if m is not None:
        import mathutils
        ob.matrix_parent_inverse = mathutils.Matrix.Identity(4)
        ob.matrix_basis = mathutils.Matrix([list(r) for r in np.asarray(m)])
    return ob


def lathe(name, prof, mat, n=48, axis='z', smooth=True):
    """draailichaam uit profiel [(r, z), ...]"""
    prof = np.asarray(prof, float)
    m = len(prof)
    v = []
    for i in range(n):
        a = 2 * math.pi * i / n
        for r, z in prof:
            p = (r * math.cos(a), r * math.sin(a), z)
            if axis == 'x':
                p = (p[2], p[0], p[1])
            elif axis == 'y':
                p = (p[0], p[2], p[1])
            v.append(p)
    return mesh_ob(name, v, grid_faces(n, m, True, flip=(axis == 'y')), mat, smooth=smooth)


def rounded_profile(r, h, b, seg=5, bottom=True):
    """profiel van een cilinder met afgeronde randen, van z=0 tot h"""
    p = [(1e-4, 0.0)]
    if bottom:
        for i in range(seg + 1):
            a = -math.pi / 2 + (math.pi / 2) * i / seg
            p.append((r - b + b * math.cos(a), b + b * math.sin(a)))
    else:
        p.append((r, 0.0))
    for i in range(seg + 1):
        a = (math.pi / 2) * i / seg
        p.append((r - b + b * math.cos(a), h - b + b * math.sin(a)))
    p.append((1e-4, h))
    return p


class PBox:
    """Zachte doos (p-norm): de basisvorm van alles. Met taps toelopen."""

    def __init__(self, hx, hy, hz, p=4.5, taper=0.0, belly=0.0):
        self.hx, self.hy, self.hz, self.p, self.taper, self.belly = hx, hy, hz, p, taper, belly

    def s(self, zn):
        return 1 + self.taper * zn + self.belly * (1 - zn * zn)

    def yfront(self, x, z):
        zn = np.clip(z / self.hz, -1, 1)
        s = self.s(zn)
        v = 1 - np.abs(x / (self.hx * s)) ** self.p - np.abs(zn) ** self.p
        return -self.hy * s * np.maximum(v, 0) ** (1 / self.p)

    def mesh(self, name, mat, n=22, flat_bottom=None):
        t = np.tan(np.linspace(-math.pi / 4, math.pi / 4, n))
        vs, fs = [], []
        for ax in range(3):
            for sg in (-1, 1):
                off = len(vs)
                for a in t:
                    for b in t:
                        c = [0, 0, 0]
                        c[ax] = sg
                        c[(ax + 1) % 3] = a
                        c[(ax + 2) % 3] = b
                        vs.append(c)
                fs += grid_faces(n, n, off=off, flip=(sg < 0))
        v = np.array(vs, float)
        v /= (np.abs(v) ** self.p).sum(1, keepdims=True) ** (1 / self.p)
        zn = v[:, 2].copy()
        s = self.s(zn)
        v[:, 0] *= self.hx * s
        v[:, 1] *= self.hy * s
        v[:, 2] *= self.hz
        if flat_bottom is not None:
            v[:, 2] = np.maximum(v[:, 2], -self.hz * flat_bottom)
        # dubbele punten op de ribben samenvoegen
        key = np.round(v * 1e5).astype(np.int64)
        _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
        inv = inv.ravel()
        f2 = []
        for q in fs:
            q2 = [int(inv[i]) for i in q]
            u = list(dict.fromkeys(q2))
            if len(u) >= 3:
                f2.append(u)
        return mesh_ob(name, v[first], f2, mat)

    def patch(self, name, mat, cx, cz, w, h, q=5.0, lift=0.01, sink=0.004, edge=7.0, nr=14, na=96):
        """plaatje dat de vorm van de voorkant volgt (scherm, rand, paneel). UV = 0..1 over het vlak."""
        v, uv = [], []
        for i in range(na):
            a = 2 * math.pi * i / na
            ca, sa = math.cos(a), math.sin(a)
            r = 1 / (abs(ca) ** q + abs(sa) ** q) ** (1 / q)
            for j in range(nr + 1):
                rho = 1 - (1 - j / nr) ** 1.9
                x, z = w * rho * ca * r, h * rho * sa * r
                y = float(self.yfront(cx + x, cz + z)) - lift * max(0.0, 1 - rho ** edge) ** (1 / edge)
                if j == nr:
                    y += sink
                v.append((cx + x, y, cz + z))
                uv.append((x / (2 * w) + 0.5, z / (2 * h) + 0.5))
        return mesh_ob(name, v, grid_faces(na, nr + 1, True), mat, uv=uv)


# =====================================================================
#  Materialen
# =====================================================================
class Nodes:
    def __init__(self, tree):
        self.t = tree

    def __call__(self, typ, inp=None, **props):
        n = self.t.nodes.new(typ)
        for k, v in props.items():
            setattr(n, k, v)
        for k, v in (inp or {}).items():
            s = n.inputs[k]
            if isinstance(v, bpy.types.NodeSocket):
                self.t.links.new(v, s)
            else:
                s.default_value = v
        return n

    def link(self, a, b):
        self.t.links.new(a, b)

    def math(self, op, a, b=None, c=None, clamp_=False):
        n = self.t.nodes.new('ShaderNodeMath')
        n.operation = op
        n.use_clamp = clamp_
        for i, v in enumerate((a, b, c)):
            if v is None:
                continue
            if isinstance(v, bpy.types.NodeSocket):
                self.t.links.new(v, n.inputs[i])
            else:
                n.inputs[i].default_value = v
        return n.outputs[0]

    def mix(self, fac, a, b, blend='MIX'):
        n = self.t.nodes.new('ShaderNodeMix')
        n.data_type = 'RGBA'
        n.blend_type = blend
        fs, sa, sb = n.inputs[0], n.inputs[6], n.inputs[7]
        for s, v in ((fs, fac), (sa, a), (sb, b)):
            if isinstance(v, bpy.types.NodeSocket):
                self.t.links.new(v, s)
            else:
                s.default_value = v if s is fs else (*v[:3], 1)
        return n.outputs[2]

    def ramp(self, fac, stops, interp='LINEAR'):
        n = self.t.nodes.new('ShaderNodeValToRGB')
        cr = n.color_ramp
        cr.interpolation = interp
        while len(cr.elements) < len(stops):
            cr.elements.new(0.5)
        for e, (p, c) in zip(cr.elements, stops):
            e.position = p
            e.color = (*c[:3], 1) if hasattr(c, '__len__') else (c, c, c, 1)
        self.t.links.new(fac, n.inputs[0])
        return n.outputs[0]


def haze_group():
    """Nevel: hoe verder weg, hoe meer de nachtlucht erin mengt. Zonder ruis, dus snel te renderen."""
    g = bpy.data.node_groups.get('Nevel')
    if g:
        return g
    g = bpy.data.node_groups.new('Nevel', 'ShaderNodeTree')
    g.interface.new_socket('Shader', in_out='INPUT', socket_type='NodeSocketShader')
    g.interface.new_socket('Shader', in_out='OUTPUT', socket_type='NodeSocketShader')
    n = Nodes(g)
    gi, go = n('NodeGroupInput'), n('NodeGroupOutput')
    col = n('ShaderNodeRGB')
    col.name = 'kleur'
    col.outputs[0].default_value = (*NACHT, 1)
    dens = n('ShaderNodeValue')
    dens.name = 'afstand'
    dens.outputs[0].default_value = 70.0
    cam = n('ShaderNodeCameraData')
    lp = n('ShaderNodeLightPath')
    d = n.math('DIVIDE', cam.outputs['View Distance'], dens.outputs[0])
    e = n.math('EXPONENT', n.math('MULTIPLY', d, -1.0))
    fac = n.math('MULTIPLY', n.math('SUBTRACT', 1.0, e), lp.outputs['Is Camera Ray'])
    em = n('ShaderNodeEmission', {'Color': col.outputs[0]})
    mx = n('ShaderNodeMixShader', {0: fac, 1: gi.outputs[0], 2: em.outputs[0]})
    n.link(mx.outputs[0], go.inputs[0])
    return g


def new_mat(name, haze=True):
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    t = m.node_tree
    t.nodes.clear()
    n = Nodes(t)
    out = n('ShaderNodeOutputMaterial')

    def finish(shader):
        if haze:
            h = n('ShaderNodeGroup', node_tree=haze_group())
            n.link(shader, h.inputs[0])
            n.link(h.outputs[0], out.inputs['Surface'])
        else:
            n.link(shader, out.inputs['Surface'])
        return m

    return m, n, finish


def no_light(m):
    """Emissie wel zien, maar niet apart als lamp bemonsteren (scheelt ruis en tijd)."""
    m.cycles.emission_sampling = 'NONE'
    return m


def m_paint(name, col, rough=0.42, dirt=0.35, metal=0.0, coat=0.25, scale=6.0):
    """Oude, licht versleten lak."""
    m, n, fin = new_mat(name)
    tc = n('ShaderNodeTexCoord')
    nz = n('ShaderNodeTexNoise', {'Vector': tc.outputs['Object'], 'Scale': scale, 'Detail': 6.0, 'Roughness': 0.65})
    nz2 = n('ShaderNodeTexNoise', {'Vector': tc.outputs['Object'], 'Scale': scale * 5, 'Detail': 4.0, 'Roughness': 0.7})
    d = n.ramp(nz.outputs[0], [(0.45, 0.0), (0.75, 1.0)])
    dark = tuple(c * 0.45 for c in col)
    c = n.mix(n.math('MULTIPLY', d, dirt), col, dark)
    chips = n.ramp(nz2.outputs[0], [(0.66, 0.0), (0.69, 1.0)])
    c = n.mix(n.math('MULTIPLY', chips, dirt * 0.9), c, (0.10, 0.09, 0.085))
    r = n.math('ADD', rough, n.math('MULTIPLY', d, 0.2))
    b = n('ShaderNodeBsdfPrincipled', {'Base Color': c, 'Roughness': r, 'Metallic': metal,
                                       'Coat Weight': coat, 'Coat Roughness': 0.25})
    return fin(b.outputs[0])


def m_plain(name, col, rough=0.5, metal=0.0, coat=0.0, emit=0.0, haze=True):
    m, n, fin = new_mat(name, haze)
    b = n('ShaderNodeBsdfPrincipled', {'Base Color': (*col, 1), 'Roughness': rough, 'Metallic': metal, 'Coat Weight': coat})
    if emit:
        b.inputs['Emission Color'].default_value = (*col, 1)
        b.inputs['Emission Strength'].default_value = emit
        no_light(m)
    return fin(b.outputs[0])


def m_emit(name, col, strength):
    m, n, fin = new_mat(name)
    v = n('ShaderNodeValue')
    v.name = 'sterkte'
    v.outputs[0].default_value = strength
    c = n('ShaderNodeRGB')
    c.name = 'kleur'
    c.outputs[0].default_value = (*col, 1)
    e = n('ShaderNodeEmission', {'Color': c.outputs[0], 'Strength': v.outputs[0]})
    return no_light(fin(e.outputs[0]))


def m_screen(name, strength=3.0):
    """Zwart glas met een beeld erachter. Het beeld is een reeks plaatjes (gezicht of batterij)."""
    m, n, fin = new_mat(name)
    tex = n('ShaderNodeTexImage')
    tex.name = 'beeld'
    tex.extension = 'EXTEND'
    v = n('ShaderNodeValue')
    v.name = 'sterkte'
    v.outputs[0].default_value = strength
    b = n('ShaderNodeBsdfPrincipled', {'Base Color': (0.004, 0.005, 0.008, 1), 'Roughness': 0.12, 'Specular IOR Level': 0.28,
                                       'Coat Weight': 0.32, 'Coat Roughness': 0.05,
                                       'Emission Color': tex.outputs[0], 'Emission Strength': v.outputs[0]})
    return no_light(fin(b.outputs[0]))


def _sneeuwtextuur():
    """Naadloos herhaalbare hoogtekaart van poedersneeuw."""
    import os, tempfile
    pad = os.path.join(tempfile.gettempdir(), 'sneeuw_hoogte3.png')
    if not os.path.exists(pad):
        import cv2
        n = 1536
        rg = np.random.default_rng(3)
        fx = np.fft.fftfreq(n)[:, None] * n
        fy = np.fft.fftfreq(n)[None, :] * n
        f = np.hypot(fx, fy)
        f[0, 0] = 1
        amp = np.where(f < 2, 0, f ** -1.95) * np.exp(-(f / 330) ** 2)
        z = np.real(np.fft.ifft2(np.fft.fft2(rg.normal(size=(n, n))) * amp))
        z = (z - z.mean()) / z.std()
        z = z + 0.05 * rg.normal(size=(n, n))          # losse korreltjes
        z = np.clip(z * 0.15 + 0.5, 0, 1)
        cv2.imwrite(pad + f'.{os.getpid()}.png', (z * 65535).astype('uint16'))
        os.replace(pad + f'.{os.getpid()}.png', pad)
    return pad


def m_snow():
    m, n, fin = new_mat('sneeuw')
    geo = n('ShaderNodeNewGeometry')
    img = bpy.data.images.load(_sneeuwtextuur(), check_existing=True)
    img.colorspace_settings.name = 'Non-Color'
    mp = n('ShaderNodeVectorMath', {0: geo.outputs['Position'], 1: (0.42, 0.42, 0.42)}, operation='MULTIPLY')
    tx = n('ShaderNodeTexImage', {'Vector': mp.outputs[0]}, image=img, interpolation='Linear')
    bump = n('ShaderNodeBump', {'Height': tx.outputs[0], 'Strength': 0.55, 'Distance': 0.12})
    col = n.mix(tx.outputs[0], (0.68, 0.77, 0.92), (0.93, 0.95, 0.99))
    b = n('ShaderNodeBsdfPrincipled', {'Base Color': col, 'Roughness': 0.68, 'Normal': bump.outputs[0],
                                       'Specular IOR Level': 0.35})
    return fin(b.outputs[0])


def m_scarf(name='sjaal', gloei=0.0):
    """Rode gebreide sjaal met lichte strepen. UV: x = langs de sjaal, y = eromheen."""
    m, n, fin = new_mat(name)
    uv = n('ShaderNodeTexCoord')
    sep = n('ShaderNodeSeparateXYZ', {0: uv.outputs['UV']})
    at = n('ShaderNodeAttribute', attribute_name='streep', attribute_type='OBJECT')
    # breisel als bobbels
    w1 = n('ShaderNodeTexWave', {'Vector': uv.outputs['Object'], 'Scale': 26.0, 'Distortion': 1.2, 'Detail': 1.0, 'Detail Scale': 2.0})
    nz = n('ShaderNodeTexNoise', {'Vector': uv.outputs['Object'], 'Scale': 40.0, 'Detail': 3.0})
    h = n.math('ADD', n.math('MULTIPLY', w1.outputs[1], 0.6), n.math('MULTIPLY', nz.outputs[0], 0.7))
    bump = n('ShaderNodeBump', {'Height': h, 'Strength': 0.75, 'Distance': 0.012})
    red = n.mix(nz.outputs[0], (0.42, 0.012, 0.016), (0.80, 0.045, 0.035))
    s1 = n.math('GREATER_THAN', n.math('SINE', n.math('MULTIPLY', sep.outputs[0], 44.0)), 0.25)
    s2 = n.math('GREATER_THAN', sep.outputs[0], 0.72)
    st = n.math('MULTIPLY', n.math('MULTIPLY', s1, s2), at.outputs['Fac'])
    c = n.mix(st, red, (0.86, 0.78, 0.66))
    b = n('ShaderNodeBsdfPrincipled', {'Base Color': c, 'Roughness': 0.92, 'Normal': bump.outputs[0],
                                       'Sheen Weight': 0.5, 'Sheen Roughness': 0.5, 'Sheen Tint': (1.0, 0.5, 0.45, 1)})
    if gloei:
        g = n('ShaderNodeValue')
        g.name = 'gloei'
        g.outputs[0].default_value = gloei
        n.link(n.mix(0.25, c, (1.0, 0.16, 0.05)), b.inputs['Emission Color'])
        n.link(g.outputs[0], b.inputs['Emission Strength'])
        no_light(m)
    return fin(b.outputs[0])


def m_star(name='sterhuid'):
    """Sterhuid: van grijs-koud (geen energie) naar warm goud. 'kracht' 0..1+ wordt geanimeerd."""
    m, n, fin = new_mat(name)
    k = n('ShaderNodeValue')
    k.name = 'kracht'
    k.outputs[0].default_value = 1.0
    lw = n('ShaderNodeLayerWeight', {'Blend': 0.42})
    tc = n('ShaderNodeTexCoord')
    ln = n('ShaderNodeVectorMath', {0: tc.outputs['Object']}, operation='LENGTH')
    r = n.math('DIVIDE', ln.outputs[1], 0.21)
    glow = n.ramp(r, [(0.0, (1.0, 0.80, 0.34)), (0.55, (1.0, 0.58, 0.13)), (1.0, (1.0, 0.36, 0.05))])
    glow = n.mix(n.math('MULTIPLY', lw.outputs['Facing'], 0.75), glow, (1.0, 0.27, 0.03))
    kc = n.math('MINIMUM', k.outputs[0], 1.0)
    base = n.mix(kc, (0.21, 0.23, 0.29), (0.95, 0.50, 0.10))
    b = n('ShaderNodeBsdfPrincipled', {'Base Color': base, 'Roughness': 0.38, 'Coat Weight': 0.35, 'Coat Roughness': 0.2,
                                       'Emission Color': glow, 'Emission Strength': n.math('MULTIPLY', k.outputs[0], 1.02)})
    return no_light(fin(b.outputs[0]))


# =====================================================================
#  Kromme buizen (armen, benen, sjaalslippen, kabel)
# =====================================================================
def flat_profile(w, h, n=10, q=2.6):
    """plat ovaal profiel als bevel-object voor linten"""
    cu = bpy.data.curves.new('profiel', 'CURVE')
    cu.dimensions = '2D'
    sp = cu.splines.new('POLY')
    pts = []
    for i in range(n * 2):
        a = 2 * math.pi * i / (n * 2)
        ca, sa = math.cos(a), math.sin(a)
        r = 1 / (abs(ca) ** q + abs(sa) ** q) ** (1 / q)
        pts.append((w * ca * r, h * sa * r, 0, 1))
    sp.points.add(len(pts) - 1)
    for p, c in zip(sp.points, pts):
        p.co = c
    sp.use_cyclic_u = True
    ob = bpy.data.objects.new('profiel', cu)
    coll().objects.link(ob)
    ob.hide_render = True
    return ob


def rib_taper(n_ribs, depth=0.16):
    """taper-curve die ribbels geeft, zoals een stofzuigerslang"""
    key = f'ribbels{n_ribs}'
    if key in bpy.data.objects:
        return bpy.data.objects[key]
    cu = bpy.data.curves.new(key, 'CURVE')
    cu.dimensions = '2D'
    sp = cu.splines.new('POLY')
    m = n_ribs * 8 + 1
    sp.points.add(m - 1)
    for i in range(m):
        u = i / (m - 1)
        s = abs(math.sin(u * n_ribs * math.pi)) ** 0.7
        sp.points[i].co = (u, 1 - depth + depth * s, 0, 1)
    ob = bpy.data.objects.new(key, cu)
    coll().objects.link(ob)
    ob.hide_render = True
    return ob


class Hose:
    """Geribbelde slang tussen twee punten (bezier)."""

    def __init__(self, name, r, mat, ribs=11):
        cu = bpy.data.curves.new(name, 'CURVE')
        cu.dimensions = '3D'
        cu.bevel_depth = r
        cu.bevel_resolution = 12
        cu.resolution_u = ribs * 7
        cu.use_fill_caps = True
        cu.taper_object = rib_taper(ribs)
        sp = cu.splines.new('BEZIER')
        sp.bezier_points.add(1)
        for b in sp.bezier_points:
            b.handle_left_type = b.handle_right_type = 'FREE'
        cu.materials.append(mat)
        self.cu = cu
        self.ob = bpy.data.objects.new(name, cu)
        coll().objects.link(self.ob)

    def set(self, bk, f, p0, h0, h1, p1):
        p0, h0, h1, p1 = map(np.asarray, (p0, h0, h1, p1))
        d = 'splines[0].bezier_points'
        for i, (c, l, r) in enumerate(((p0, 2 * p0 - h0, h0), (p1, h1, 2 * p1 - h1))):
            bk.rec(self.cu, f'{d}[{i}].co', f, c)
            bk.rec(self.cu, f'{d}[{i}].handle_left', f, l)
            bk.rec(self.cu, f'{d}[{i}].handle_right', f, r)


class Ribbon:
    """Lint door n punten (sjaalslip)."""

    def __init__(self, name, n, w, h, mat, streep=1.0):
        cu = bpy.data.curves.new(name, 'CURVE')
        cu.dimensions = '3D'
        cu.bevel_mode = 'OBJECT'
        cu.bevel_object = flat_profile(w, h)
        cu.resolution_u = 6
        cu.use_fill_caps = True
        cu.twist_mode = 'Z_UP'
        sp = cu.splines.new('NURBS')
        sp.points.add(n - 1)
        sp.order_u = 4
        sp.use_endpoint_u = True
        cu.materials.append(mat)
        self.n, self.cu = n, cu
        self.ob = bpy.data.objects.new(name, cu)
        self.ob['streep'] = float(streep)
        coll().objects.link(self.ob)

    def set(self, bk, f, pts, tilt=None):
        for i, p in enumerate(pts):
            bk.rec(self.cu, f'splines[0].points[{i}].co', f, (*p, 1.0))
            if tilt is not None:
                bk.rec(self.cu, f'splines[0].points[{i}].tilt', f, float(tilt[i]) if hasattr(tilt, '__len__') else float(tilt))


# =====================================================================
#  Het robotje
# =====================================================================
HEAD = PBox(0.315, 0.235, 0.225, 4.2, taper=-0.035)
BODY = PBox(0.195, 0.165, 0.185, 3.4, taper=-0.10, belly=0.06)
FACE_W, FACE_H = 0.238, 0.158
DISP_W, DISP_H, DISP_Z = 0.112, 0.066, 0.012

LAK = dict(teal=(0.055, 0.36, 0.34), creme=(0.80, 0.70, 0.52), oranje=(0.86, 0.24, 0.035))


def snow_cap(name, pb, z0, h, mat, spread=0.96, seed=0, n=36):
    """Hoopje sneeuw dat bovenop een PBox ligt."""
    v = []
    for i in range(n):
        a = 2 * math.pi * i / n
        for j in range(9):
            rho = j / 8
            q = 3.2
            ca, sa = math.cos(a), math.sin(a)
            r = 1 / (abs(ca) ** q + abs(sa) ** q) ** (1 / q)
            wob = 1 + 0.05 * math.sin(3 * a + seed) + 0.04 * math.sin(5 * a + 2 * seed)
            x = pb.hx * spread * rho * ca * r * wob
            y = pb.hy * spread * rho * sa * r * wob
            zz = pb.hz * max(0.0, 1 - abs(x / pb.hx) ** pb.p - abs(y / pb.hy) ** pb.p) ** (1 / pb.p)
            top = zz + h * max(0.0, 1 - rho ** 2.6) ** 0.55 * (1 + 0.12 * math.sin(4 * x * 9 + seed) * math.cos(7 * y))
            v.append((x, y, z0 + top - (0.012 if j == 8 else 0)))
    return mesh_ob(name, v, grid_faces(n, 9, True), mat)


class Robot:
    def __init__(self, name='Bliep', kleur='teal', scarf=True, gezicht=None, batterij=None, sneeuw=0.0):
        L = LAK
        main = m_paint(name + '_lak', L[kleur], 0.40, 0.42)
        cream = m_paint(name + '_creme', L['creme'], 0.48, 0.38, scale=8)
        orange = m_paint(name + '_oranje', L['oranje'], 0.42, 0.32, scale=9)
        rubber = m_plain(name + '_rubber', (0.030, 0.032, 0.038), 0.62)
        metal = m_plain(name + '_metaal', (0.50, 0.50, 0.52), 0.32, 1.0)
        zool = m_plain(name + '_zoolrubber', (0.20, 0.085, 0.035), 0.7)
        self.scr = m_screen(name + '_gezicht', 2.3)
        self.dsp = m_screen(name + '_batterij', 1.7)
        self.head, self.body = empty(name + '_hoofd'), empty(name + '_lijf')
        h, b = self.head, self.body

        # --- hoofd: oude tv ---
        child(HEAD.mesh(name + '_kop', main, 26), h)
        child(HEAD.patch(name + '_bezel', cream, 0, -0.004, FACE_W + 0.040, FACE_H + 0.036, 5.0, 0.016, 0.01, 5), h)
        child(HEAD.patch(name + '_rand', rubber, 0, -0.004, FACE_W + 0.012, FACE_H + 0.011, 5.0, 0.0195, 0.01, 8), h)
        child(HEAD.patch(name + '_scherm', self.scr, 0, -0.004, FACE_W, FACE_H, 5.0, 0.0255, 0.008, 7), h)
        # oren (draaiknoppen)
        for sx in (-1, 1):
            e = lathe(f'{name}_oor{sx}', rounded_profile(0.098, 0.050, 0.016), orange, 44, 'x')
            child(e, h, T(sx * 0.300, 0.0, 0.0) @ (S(1) if sx > 0 else Rz(math.pi)))
            e2 = lathe(f'{name}_oorb{sx}', rounded_profile(0.060, 0.022, 0.009), cream, 36, 'x')
            child(e2, h, T(sx * 0.345, 0.0, 0.0) @ (S(1) if sx > 0 else Rz(math.pi)))
            e3 = lathe(f'{name}_oorc{sx}', rounded_profile(0.020, 0.016, 0.005), metal, 20, 'x')
            child(e3, h, T(sx * 0.362, 0.0, 0.0) @ (S(1) if sx > 0 else Rz(math.pi)))
        # streep over het hoofd en koelsleufjes achterop
        for i, zz in enumerate((-0.06, 0.0, 0.06)):
            v = PBox(0.10, 0.010, 0.012, 3.5).mesh(f'{name}_sleuf{i}', rubber, 8)
            child(v, h, T(0, 0.2345, zz))
        # antenne: eigen draaipunt, zwiept mee
        self.ant = empty(name + '_antenne')
        base = lathe(name + '_antvoet', [(1e-4, 0.0), (0.040, 0.0), (0.038, 0.014), (0.024, 0.024), (0.018, 0.036), (1e-4, 0.038)], cream, 28)
        child(base, h, T(0.13, 0.02, 0.205))
        rod = lathe(name + '_antstok', [(1e-4, 0), (0.0075, 0), (0.006, 0.17), (1e-4, 0.17)], metal, 12)
        child(rod, self.ant)
        self.bulbmat = m_emit(name + '_lampje', (1.0, 0.045, 0.02), 2.2)
        bulb = lathe(name + '_antbol', [(1e-4, -0.026)] + [(0.026 * math.cos(a), 0.026 * math.sin(a)) for a in np.linspace(-1.5, 1.5, 12)] + [(1e-4, 0.026)], self.bulbmat, 24)
        child(bulb, self.ant, T(0, 0, 0.185))

        # --- lijf ---
        child(BODY.mesh(name + '_buik', main, 22), b)
        belt = PBox(0.205, 0.176, 0.052, 3.6).mesh(name + '_band', cream, 18)
        child(belt, b, T(0, 0, -0.120))
        child(BODY.patch(name + '_brand', cream, 0, DISP_Z, DISP_W + 0.020, DISP_H + 0.018, 5, 0.012, 0.01, 6), b)
        child(BODY.patch(name + '_brand2', rubber, 0, DISP_Z, DISP_W + 0.007, DISP_H + 0.006, 5, 0.0145, 0.01, 8), b)
        child(BODY.patch(name + '_bscherm', self.dsp, 0, DISP_Z, DISP_W, DISP_H, 5, 0.0185, 0.008, 8), b)
        neck = lathe(name + '_nek', [(0.075, -0.05), (0.082, -0.035), (0.070, -0.02), (0.082, -0.005), (0.070, 0.010), (0.082, 0.025), (0.075, 0.05)], rubber, 32)
        child(neck, b, T(0, 0, 0.205))
        # rugzak met twee ouderwetse batterijen
        pk = PBox(0.130, 0.055, 0.125, 4.5).mesh(name + '_rugzak', cream, 14)
        child(pk, b, T(0, 0.185, 0.02))
        for i, sx in enumerate((-1, 1)):
            cel = lathe(f'{name}_cel{i}', rounded_profile(0.048, 0.20, 0.010), orange if i else main, 28)
            child(cel, b, T(sx * 0.058, 0.235, -0.085))
            cap = lathe(f'{name}_celkop{i}', rounded_profile(0.018, 0.020, 0.005), metal, 18)
            child(cap, b, T(sx * 0.058, 0.235, 0.114))
            ring = lathe(f'{name}_celring{i}', rounded_profile(0.0495, 0.022, 0.004), cream, 28)
            child(ring, b, T(sx * 0.058, 0.235, 0.070))

        # --- handen en voeten ---
        self.hand, self.foot = [], []
        for i, sx in enumerate((-1, 1)):
            g = empty(f'{name}_hand{i}')
            child(PBox(0.056, 0.050, 0.062, 2.7).mesh(f'{name}_palm{i}', cream, 12), g, T(0, 0, -0.035))
            child(PBox(0.021, 0.022, 0.036, 2.4).mesh(f'{name}_duim{i}', cream, 9), g, T(-sx * 0.052, -0.020, -0.026) @ euler(0, 0, sx * 38))
            cuff = lathe(f'{name}_pols{i}', rounded_profile(0.052, 0.036, 0.011), orange, 28)
            child(cuff, g, T(0, 0, 0.010))
            self.hand.append(g)
            g = empty(f'{name}_voet{i}')
            child(PBox(0.082, 0.120, 0.078, 2.9, taper=-0.16).mesh(f'{name}_laars{i}', orange, 14, flat_bottom=0.55), g, T(0, -0.028, 0.052))
            child(PBox(0.088, 0.126, 0.022, 3.4).mesh(f'{name}_zool{i}', zool, 12), g, T(0, -0.028, 0.016))
            cuff = lathe(f'{name}_enkel{i}', rounded_profile(0.060, 0.034, 0.011), cream, 28)
            child(cuff, g, T(0, 0.012, 0.094))
            self.foot.append(g)
        self.arm = [Hose(f'{name}_arm{i}', 0.0315, rubber, 10) for i in range(2)]
        self.leg = [Hose(f'{name}_been{i}', 0.040, rubber, 5) for i in range(2)]
        for i, sx in enumerate((-1, 1)):
            sh = lathe(f'{name}_schouder{i}', rounded_profile(0.052, 0.030, 0.012), orange, 28, 'x')
            child(sh, b, T(sx * 0.172, 0, 0.080) @ (S(1) if sx > 0 else Rz(math.pi)) @ Ry(math.radians(-8)))

        # --- sjaal ---
        self.scarf = None
        if scarf:
            sm = bpy.data.materials.get('sjaal') or m_scarf()
            self.scarf_ring = scarf_ring(name + '_sjaal', 0.128, 0.115, 0.052, sm)
            child(self.scarf_ring, b, T(0, -0.004, 0.205))
            kn = PBox(0.050, 0.040, 0.046, 2.4).mesh(name + '_knoop', sm, 12)
            child(kn, b, T(0.138, -0.098, 0.186) @ euler(0, 40, 14))
            self.tails = [Ribbon(f'{name}_slip{i}', 9, 0.050, 0.013, sm) for i in range(2)]
            self.scarf = [self.scarf_ring, kn] + [t.ob for t in self.tails]
        self.caps = []
        if sneeuw > 0:
            sn = bpy.data.materials.get('sneeuw') or m_snow()
            c = snow_cap(name + '_muts', HEAD, 0, 0.085 * sneeuw, sn, 0.93, 1)
            child(c, h)
            self.caps.append(c)
            for i, sx in enumerate((-1, 1)):
                c2 = snow_cap(f'{name}_schoudersneeuw{i}', PBox(0.050, 0.06, 0.03, 2.4), 0, 0.03 * sneeuw, sn, 1.0, 2 + i)
                child(c2, b, T(sx * 0.165, 0, 0.125))
                self.caps.append(c2)
        self.name = name
        self._sim = None

    # ---------- houding -> matrices ----------
    def fk(self, p):
        return fk(p)

    def simulate(self, pose, t0, t1, wind=None):
        """Antenne en sjaal: natuurkunde-simulatie die de beweging volgt."""
        dt = 1 / 120
        ts = np.arange(t0 - 1.2, t1 + 0.1, dt)
        a = np.zeros(2)
        av = np.zeros(2)
        prev = pv = None
        ant = []
        n = 9
        seg = 0.052
        tails = [None, None]
        tout = [[], []]
        lens = [seg, seg * 0.78]
        gust = wind or (lambda t: np.array([0.35, 0.1, 0.0]))
        for t in ts:
            p = pose(max(t, t0))
            m = self.fk(p)
            H, B = m['head'], m['body']
            tip = pt(H, (0.13, 0.02, 0.42))
            v = np.zeros(3) if prev is None else (tip - prev) / dt
            acc = np.zeros(3) if pv is None else (v - pv) / dt
            prev, pv = tip, v
            acc = np.clip(acc, -60, 60)
            loc = H[:3, :3].T @ acc
            k, c = (2 * math.pi * 3.6) ** 2, 2 * 0.13 * 2 * math.pi * 3.6
            w = H[:3, :3].T @ gust(t)
            frc = np.array([-loc[0] + w[0] * 6, -loc[1] + w[1] * 6]) * 3.2
            av += (frc - k * a - c * av) * dt
            a += av * dt
            a = np.clip(a, -0.7, 0.7)
            ant.append(a.copy())
            if self.scarf:
                for ti in range(2):
                    an = pt(B, (0.150 + 0.022 * ti, -0.112 + 0.030 * ti, 0.160))
                    an2 = pt(B, (0.176 + 0.030 * ti, -0.150 + 0.045 * ti, 0.118))
                    sl = lens[ti]
                    if tails[ti] is None:
                        q = np.array([an2 + np.array([0, 0, -sl * j]) for j in range(n)])
                        tails[ti] = [q, q.copy()]
                    q, q0 = tails[ti]
                    wv = gust(t) * (1 + 0.55 * np.sin(t * 5.1 + ti + np.arange(n)[:, None] * 0.75) + 0.35 * np.sin(t * 8.3 + np.arange(n)[:, None] * 1.3))
                    new = q + (q - q0) * 0.965 + (np.array([0, 0, -9.8]) + wv * 9.0) * dt * dt
                    q0[:] = q
                    q[:] = new
                    ax_f = B[:3, :3] @ np.array([0, -1, 0])
                    ctr = pt(B, (0, 0, 0))
                    for _ in range(9):
                        q[0], q[1] = an, an2
                        for j in range(1, n - 1):
                            d = q[j + 1] - q[j]
                            L = np.linalg.norm(d) + 1e-9
                            corr = d * (1 - sl / L)
                            if j == 1:
                                q[j + 1] -= corr
                            else:
                                q[j] += corr * 0.5
                                q[j + 1] -= corr * 0.5
                        # niet door het lijf heen
                        for j in range(2, n):
                            lp = B[:3, :3].T @ (q[j] - ctr)
                            e = np.array([lp[0] / 0.235, lp[1] / 0.215, lp[2] / 0.235])
                            dd = np.linalg.norm(e)
                            if dd < 1:
                                q[j] = ctr + B[:3, :3] @ (lp / max(dd, 1e-3))
                    gz = m['root'][2, 3] + 0.02
                    q[:, 2] = np.maximum(q[:, 2], gz)
                    tout[ti].append(q.copy())
        self._sim = (ts, np.array(ant), [np.array(x) for x in tout] if self.scarf else None)

    def bake(self, bk, pose, t0, f0, f1, wind=None):
        """pose(t) voor frames f0..f1 (frame f = tijd t0 + (f-f0)/FPS)"""
        t1 = t0 + (f1 - f0) / FPS
        self.simulate(pose, t0, t1, wind)
        ts, ant, tails = self._sim
        for f in range(f0 - 1, f1 + 2):
            t = t0 + (f - f0) / FPS
            p = pose(max(t0, t))
            m = self.fk(p)
            bk.matrix(self.body, f, m['body'])
            bk.matrix(self.head, f, m['head'])
            ai = np.array([np.interp(t, ts, ant[:, 0]), np.interp(t, ts, ant[:, 1])])
            bk.matrix(self.ant, f, m['head'] @ T(0.13, 0.02, 0.235) @ Ry(ai[0] + 0.10) @ Rx(-ai[1]))
            for i, sx in enumerate((-1, 1)):
                key = ('hl', 'hr')[i]
                H = m[key]
                bk.matrix(self.hand[i], f, H)
                sh = pt(m['body'], (sx * 0.190, 0, 0.082))
                wr = pt(H, (0, 0, 0.030))
                out = m['body'][:3, :3] @ np.array([sx, 0, 0.0])
                L = np.linalg.norm(wr - sh)
                slack = max(0.0, 0.40 - L)
                el = np.asarray(p.get(key + 'elb', (sx * 0.4, 0.35, -0.8)), float)
                el = m['body'][:3, :3] @ el
                h0 = sh + out * (0.07 + 0.10 * slack) + el * slack * 0.75
                h1 = wr + H[:3, :3] @ np.array([0, 0, 0.10 + slack * 0.25]) + el * slack * 0.45
                bo = p.get('boog', 0.0)
                if bo:                      # armen om het hoofd heen
                    h0 = h0 + out * bo
                    h1 = h1 + out * bo
                self.arm[i].set(bk, f, sh, h0, h1, wr)
                fk = ('fl', 'fr')[i]
                F = m[fk]
                bk.matrix(self.foot[i], f, F)
                hp = pt(m['body'], (sx * 0.095, 0.0, -0.155))
                an = pt(F, (0, 0.012, 0.115))
                L = np.linalg.norm(hp - an)
                sl = max(0.0, 0.22 - L)
                fw = m['root'][:3, :3] @ np.array([sx * 0.25, -1.0, 0.0])
                h0 = hp + m['body'][:3, :3] @ np.array([0, 0, -0.06]) + fw * sl * 0.7
                h1 = an + F[:3, :3] @ np.array([0, 0, 0.06]) + fw * sl * 0.7
                self.leg[i].set(bk, f, hp, h0, h1, an)
            if tails:
                for ti in range(2):
                    arr = tails[ti]
                    i0 = np.searchsorted(ts, t)
                    i0 = int(np.clip(i0, 0, len(ts) - 1))
                    self.tails[ti].set(bk, f, arr[i0], 0.0)

    def objects(self):
        out = []
        for e in [self.head, self.body, self.ant] + self.hand + self.foot:
            out.append(e)
            out += list(e.children_recursive)
        out += [h.ob for h in self.arm + self.leg]
        if self.scarf:
            out += [t.ob for t in self.tails]
        return out


def scarf_ring(name, rx, ry, r, mat, n=72, m=16):
    """Twee slordige slagen sjaal om de nek."""
    v = []
    for i in range(n):
        a = 2 * math.pi * i / n
        for j in range(m + 1):
            b = 2 * math.pi * j / m
            q = 2.4
            cb, sb = math.cos(b), math.sin(b)
            k = 1 / (abs(cb) ** q + abs(sb) ** q) ** (1 / q)
            groove = 1 - 0.16 * math.exp(-((math.sin(b) * 1.0 + 0.12 * math.sin(2 * a)) / 0.16) ** 2) * (1 if cb > 0 else 0)
            lump = 1 + 0.05 * math.sin(5 * a + 1) + 0.03 * math.sin(9 * a)
            rr = r * k * groove * lump
            x = (rx + rr * cb) * math.cos(a)
            y = (ry + rr * cb) * math.sin(a)
            z = rr * sb * 0.98 - 0.022 * math.cos(a - math.pi * 1.62) + 0.008 * math.sin(3 * a)
            v.append((x, y, z))
    ob = mesh_ob(name, v, grid_faces(n, m + 1, True), mat)
    ob['streep'] = 0.0
    return ob


# =====================================================================
#  Het sterretje
# =====================================================================
def star_outline(na, rin=0.50, smooth_deg=10.0, droop=0.0, cheer=0.0):
    a = np.linspace(0, 2 * math.pi, na, endpoint=False)
    hi = np.linspace(0, 2 * math.pi, 1440, endpoint=False)
    k = 5
    rel = ((hi - math.pi / 2) / (2 * math.pi / k)) % 1.0
    tt = np.abs(rel - 0.5) * 2           # 1 op de punt, 0 in de inkeping
    # rechte zijden van een echte ster
    th = (1 - tt) * math.pi / k
    c = rin / (math.sin(math.pi / k) + 1e-9)
    p1 = np.array([1.0, 0.0])
    p2 = rin * np.array([math.cos(math.pi / k), math.sin(math.pi / k)])
    d = p2 - p1
    r = (p1[0] * d[1] - p1[1] * d[0]) / (np.cos(th) * d[1] - np.sin(th) * d[0])
    sig = smooth_deg / 360 * 1440
    x = np.arange(-int(4 * sig), int(4 * sig) + 1)
    g = np.exp(-x * x / (2 * sig * sig))
    g /= g.sum()
    r = np.convolve(np.concatenate([r[-len(x):], r, r[:len(x)]]), g, 'same')[len(x):-len(x)]
    r = r / r.max()
    return a, np.interp(a, np.concatenate([hi, [2 * math.pi]]), np.concatenate([r, r[:1]]))


STER_R = 0.205


class Ster:
    """Babysterretje met gezicht. Rig: matrix + vormen (hangen, juichen) + knipperen + mond."""

    def __init__(self, name='Ster', scarf=False, face=True, licht=True):
        self.name = name
        self.mat = m_star(name + '_huid')
        na, nr = 120, 26
        a, R = star_outline(na)
        Rm = float(R.mean())

        def build(tipfn=None):
            v = []
            for i in range(na):
                for j in range(nr + 1):
                    th = math.pi * j / nr
                    rho = max(0.0, math.sin(th)) ** 0.92
                    w = clamp((rho - 0.05) / 0.80)
                    w = w * w * (3 - 2 * w)
                    Ri = Rm + (R[i] - Rm) * w          # rond in het midden, puntig aan de rand
                    r = STER_R * Ri * rho
                    x, z = r * math.cos(a[i]), r * math.sin(a[i])
                    y = -math.cos(th) * 0.108 * (0.62 + 0.38 * max(0.0, Ri) ** 0.5) * (1 + 0.10 * (1 - rho))
                    p = np.array([x, y, z])
                    if tipfn is not None:
                        p = tipfn(p, r / STER_R)
                    v.append(p)
            return np.array(v)

        base = build()
        self.ob = mesh_ob(name, base, grid_faces(na, nr + 1, True, flip=False), self.mat)
        me = self.ob.data
        self.ob.shape_key_add(name='basis')

        def droop(p, rr):          # punten hangen slap
            w = max(0.0, rr - 0.42) ** 1.3
            q = p.copy()
            g = clamp((p[2] + 0.10) / 0.12)
            q[2] -= w * 0.115 * (0.25 + 0.75 * g * g * (3 - 2 * g))      # vloeiend, anders komt er een vouw in zijn oksels
            q[0] *= 1 - 0.18 * w
            q[1] -= w * 0.035
            return q

        def cheer(p, rr):          # armpjes omhoog
            w = max(0.0, rr - 0.40) ** 1.2
            q = p.copy()
            d = abs(math.degrees(math.atan2(p[2], abs(p[0]))) - 18.0)      # hoek tot het midden van zijn armpje
            g = clamp((d - 14.0) / 26.0)
            w *= 1 - g * g * (3 - 2 * g)      # loopt vloeiend af naar nek en oksel, anders komt daar een kartel
            q[2] += w * 0.115
            q[0] *= 1 - 0.10 * w
            return q

        def squash(p, rr):
            return p * np.array([1.10, 1.05, 0.86])

        for nm, fn in (('hang', droop), ('juich', cheer), ('plat', squash)):
            sk = self.ob.shape_key_add(name=nm)
            sk.data.foreach_set('co', build(fn).astype('f').ravel())
        self.keys = me.shape_keys
        self.root = empty(name + '_wortel')
        child(self.ob, self.root)
        self.face = []
        if face:
            dark = m_plain(name + '_oog', (0.010, 0.004, 0.004), 0.10, coat=0.5)
            white = m_emit(name + '_glans', (1, 1, 1), 1.6)
            cheek = m_plain(name + '_wang', (1.0, 0.17, 0.10), 0.7, emit=0.14)
            self.eyeL, self.eyeR = [], []
            self.eyes = []
            for i, sx in enumerate((-1, 1)):
                g = empty(f'{name}_oog{i}')
                child(g, self.root)
                o = PBox(0.0290, 0.013, 0.0405, 2.15).mesh(f'{name}_oogbol{i}', dark, 12)
                child(o, g)
                h1 = PBox(0.0095, 0.004, 0.0115, 2.0).mesh(f'{name}_glans{i}', white, 7)
                child(h1, g, T(-0.0075, -0.0112, 0.0140))
                h2 = PBox(0.0045, 0.003, 0.0052, 2.0).mesh(f'{name}_glansb{i}', white, 6)
                child(h2, g, T(0.0085, -0.0112, -0.0125))
                self.eyes.append(g)
                ck = PBox(0.0200, 0.0050, 0.0115, 2.1).mesh(f'{name}_wang{i}', cheek, 8)
                child(ck, self.root, T(sx * 0.0845, -0.0985, -0.0330) @ Rz(sx * 0.30))
            # dichte oogjes (boogje) en monden
            self.arcs, self.arcs2 = [], []
            for i, sx in enumerate((-1, 1)):
                c = arc_tube(f'{name}_dicht{i}', 0.0260, 0.0095, dark, 200, 340)
                child(c, self.root, T(sx * 0.050, -0.1130, 0.0190))
                self.arcs.append(c)
                c = arc_tube(f'{name}_blij{i}', 0.0260, 0.0095, dark, 20, 160)
                child(c, self.root, T(sx * 0.050, -0.1130, 0.0030))
                self.arcs2.append(c)
            self.smile = arc_tube(name + '_lach', 0.0195, 0.0068, dark, 205, 335)
            child(self.smile, self.root, T(0, -0.1160, -0.0150))
            self.sad = arc_tube(name + '_sip', 0.0160, 0.0068, dark, 30, 150)
            child(self.sad, self.root, T(0, -0.1160, -0.0420))
            mouth = m_plain(name + '_mond', (0.16, 0.012, 0.014), 0.35)
            self.open = empty(name + '_open')
            child(self.open, self.root, T(0, -0.1125, -0.0330))
            child(PBox(0.0195, 0.0070, 0.0205, 2.2).mesh(name + '_o', mouth, 10), self.open)
            tong = m_plain(name + '_tong', (0.95, 0.22, 0.20), 0.4)
            child(PBox(0.0100, 0.0040, 0.0070, 2.2).mesh(name + '_tong', tong, 8), self.open, T(0, -0.0045, -0.0085))
        self.tail = None
        self.scarf_objs = []
        self.sjm = None
        if scarf:
            sm = self.sjm = m_scarf(name + '_sjaalstof', 0.5)
            ring = scarf_ring(name + '_sjaal', 0.108, 0.098, 0.033, sm)
            child(ring, self.root, T(0, 0.004, -0.086))
            kn = PBox(0.032, 0.026, 0.030, 2.4).mesh(name + '_knoop', sm, 10)
            child(kn, self.root, T(0.062, -0.120, -0.098))
            self.tail = [Ribbon(f'{name}_slip{i}', 8, 0.034, 0.009, sm) for i in range(2)]
            self.scarf_objs = [ring, kn] + [t.ob for t in self.tail]
        self.lamp = None
        if licht:
            l = bpy.data.lights.new(name + '_licht', 'POINT')
            l.color = (1.0, 0.60, 0.22)
            l.energy = 30
            l.shadow_soft_size = 0.16
            self.lamp = bpy.data.objects.new(name + '_licht', l)
            coll().objects.link(self.lamp)
            # de ster zelf mag het licht niet blokkeren
            for o in [self.ob] + list(self.root.children_recursive):
                if o.type != 'EMPTY' and 'sjaal' not in o.name and 'knoop' not in o.name:
                    o.visible_shadow = False

    def bake(self, bk, fn, t0, f0, f1, wind=None, lamp_gain=26.0):
        """fn(t) -> dict(m=matrix, kracht, hang, juich, plat, knip 0..1, blik=(x,z), mond='lach'|'open'|'sip'|'-', open=1, ogen='open'|'dicht'|'blij')"""
        ts, tl = None, None
        if self.tail:
            ts, tl = self._sim_tail(fn, t0, t0 + (f1 - f0) / FPS, wind)
        kr = self.mat.node_tree
        for f in range(f0 - 1, f1 + 2):
            t = max(t0, t0 + (f - f0) / FPS)
            p = fn(t)
            M = p['m']
            bk.matrix(self.root, f, M)
            for nm in ('hang', 'juich', 'plat'):
                bk.rec(self.keys, f'key_blocks["{nm}"].value', f, float(p.get(nm, 0.0)))
            k = float(p.get('kracht', 1.0))
            bk.rec(kr, 'nodes["kracht"].outputs[0].default_value', f, k)
            if self.sjm:
                bk.rec(self.sjm.node_tree, 'nodes["gloei"].outputs[0].default_value', f, 0.03 + 0.42 * min(1.4, max(0.0, k)))
            if self.lamp:
                bk.rec(self.lamp, 'location', f, pt(M, (0, -0.02, 0.0)))
                sc = np.linalg.norm(M[:3, 0])
                bk.rec(self.lamp.data, 'energy', f, max(0.0, k) * float(p.get('licht', lamp_gain)) * sc)
            if hasattr(self, 'eyes'):
                kn = float(p.get('knip', 0.0))
                st = p.get('ogen', 'open')
                bx, bz = p.get('blik', (0, 0))
                gs = float(p.get('oog', 1.0))
                shut = st != 'open'
                for i, sx in enumerate((-1, 1)):
                    m = T(sx * 0.050 + bx * 0.010, -0.1120 + 0.006 * abs(bx), 0.0120 + bz * 0.010) @ Rz(sx * 0.10) @ S(gs, 1, gs * max(0.08, 1 - 0.92 * kn))
                    bk.matrix(self.eyes[i], f, m @ (S(0.001) if shut else S(1)))
                    for o, s2 in ((self.arcs[i], 'dicht'), (self.arcs2[i], 'blij')):
                        bk.rec(o, 'scale', f, (1, 1, 1) if st == s2 else (0.001, 0.001, 0.001))
                mo = p.get('mond', 'lach')
                op = float(p.get('open', 1.0))
                bk.rec(self.smile, 'scale', f, (1, 1, 1) if mo == 'lach' else (0.001,) * 3)
                bk.rec(self.sad, 'scale', f, (1, 1, 1) if mo == 'sip' else (0.001,) * 3)
                bk.rec(self.open, 'scale', f, (0.55 + 0.45 * op, 1, max(0.15, op)) if mo == 'open' else (0.001,) * 3)
            if self.tail:
                i0 = int(np.clip(np.searchsorted(ts, t), 0, len(ts) - 1))
                for i in range(2):
                    self.tail[i].set(bk, f, tl[i][i0], 0.0)

    def _sim_tail(self, fn, t0, t1, wind):
        dt = 1 / 120
        ts = np.arange(t0 - 1.0, t1 + 0.1, dt)
        n = 8
        out = [[], []]
        st = [None, None]
        gust = wind or (lambda t: np.array([0.25, 0.05, 0.0]))
        for t in ts:
            M = fn(max(t, t0))['m']
            sc = np.linalg.norm(M[:3, 0])
            ctr = pt(M, (0, 0, 0))
            for i in range(2):
                sl = (0.036, 0.029)[i] * sc
                an = pt(M, (0.062 + 0.012 * i, -0.126, -0.108))
                an2 = pt(M, (0.068 + 0.026 * i, -0.140, -0.136))
                if st[i] is None:
                    q = np.array([an2 + np.array([0, 0, -sl * j]) for j in range(n)])
                    st[i] = [q, q.copy()]
                q, q0 = st[i]
                j = np.arange(n)[:, None]
                wv = gust(t) * (1 + 0.5 * np.sin(t * 6 + i + j * 0.8) + 0.3 * np.sin(t * 9 + j))
                new = q + (q - q0) * 0.96 + (np.array([0, 0, -8.0]) + wv * 9) * dt * dt
                q0[:] = q
                q[:] = new
                for _ in range(8):
                    q[0], q[1] = an, an2
                    for jj in range(1, n - 1):
                        d = q[jj + 1] - q[jj]
                        L = np.linalg.norm(d) + 1e-9
                        c = d * (1 - sl / L)
                        if jj == 1:
                            q[jj + 1] -= c
                        else:
                            q[jj] += c * 0.5
                            q[jj + 1] -= c * 0.5
                out[i].append(q.copy())
        return ts, [np.array(o) for o in out]

    def objects(self):
        out = [self.root] + list(self.root.children_recursive)
        if self.tail:
            out += [t.ob for t in self.tail]
        if self.lamp:
            out.append(self.lamp)
        return out


def arc_tube(name, R, r, mat, a0, a1, n=18, m=8):
    v = []
    for i in range(n):
        u = i / (n - 1)
        a = math.radians(lerp(a0, a1, u))
        rr = r * math.sin(math.pi * (0.13 + 0.74 * u)) ** 0.45
        for j in range(m + 1):
            b = 2 * math.pi * j / m
            q = R + rr * math.cos(b)
            v.append((q * math.cos(a), rr * 0.8 * math.sin(b), q * math.sin(a) + (0.0)))
    f = grid_faces(n, m + 1)
    f += [list(range(m)), [(n - 1) * (m + 1) + j for j in range(m)][::-1]]
    return mesh_ob(name, v, f, mat)
