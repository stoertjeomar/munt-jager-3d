"""De wereld: landschap, lucht, laadpaal, bevroren robots en de stad."""
import math
import bpy
import mathutils
import numpy as np
from kern import *
from terrein import hoogte, krater, warp, HEUVEL
import modellen as M
from modellen import Nodes, new_mat, no_light, m_paint, m_plain, m_emit, mesh_ob, grid_faces, lathe, rounded_profile, PBox, child, empty, coll


def mat4(m):
    return mathutils.Matrix([list(map(float, r)) for r in np.asarray(m)])


# ---------------------------------------------------------------- lucht
class Lucht:
    def __init__(self):
        w = bpy.data.worlds.new('lucht')
        bpy.context.scene.world = w
        try:
            w.use_nodes = True
        except Exception:
            pass
        t = w.node_tree
        t.nodes.clear()
        n = Nodes(t)
        self.w, self.t = w, t
        tc = n('ShaderNodeTexCoord')
        sep = n('ShaderNodeSeparateXYZ', {0: tc.outputs['Generated']})
        z = n.math('MAXIMUM', sep.outputs[2], 0.0)
        f = n.math('POWER', z, 0.55)

        def rgb(name, c):
            r = n('ShaderNodeRGB')
            r.name = name
            r.outputs[0].default_value = (*c, 1)
            return r.outputs[0]

        def val(name, v):
            r = n('ShaderNodeValue')
            r.name = name
            r.outputs[0].default_value = v
            return r.outputs[0]

        g = n.mix(n.math('MINIMUM', n.math('MULTIPLY', f, 1.25), 1.0), rgb('horizon', M.NACHT), rgb('zenit', (0.004, 0.011, 0.040)))
        lp = n('ShaderNodeLightPath')
        k = n.math('ADD', n.math('MULTIPLY', lp.outputs['Is Camera Ray'], val('zicht', 1.0)),
                   n.math('MULTIPLY', n.math('SUBTRACT', 1.0, lp.outputs['Is Camera Ray']), val('amb', 1.6)))
        bg = n('ShaderNodeBackground', {'Color': g, 'Strength': k})
        out = n('ShaderNodeOutputWorld')
        n.link(bg.outputs[0], out.inputs[0])
        # maan
        l = bpy.data.lights.new('maan', 'SUN')
        l.angle = 0.06
        self.maan = bpy.data.objects.new('maan', l)
        coll().objects.link(self.maan)
        M.haze_group()

    def bake(self, bk, f, s):
        """s: stemming-dict"""
        t = self.t
        bk.rec(t, 'nodes["horizon"].outputs[0].default_value', f, (*s['horizon'], 1))
        bk.rec(t, 'nodes["zenit"].outputs[0].default_value', f, (*s['zenit'], 1))
        bk.rec(t, 'nodes["zicht"].outputs[0].default_value', f, s.get('zicht', 1.0))
        bk.rec(t, 'nodes["amb"].outputs[0].default_value', f, s['amb'])
        g = bpy.data.node_groups['Nevel']
        zi = s.get('zicht', 1.0)
        bk.rec(g, 'nodes["kleur"].outputs[0].default_value', f, (*[c * zi for c in s.get('nevel', s['horizon'])], 1))
        bk.rec(g, 'nodes["afstand"].outputs[0].default_value', f, s.get('zichtafstand', 90.0))
        d = np.asarray(s.get('maanrichting', (0.45, 0.75, 0.55)), float)       # waar de maan staat
        m = look_at(d * 10, (0, 0, 0))
        bk.matrix(self.maan, f, m)
        bk.rec(self.maan.data, 'energy', f, s['maan'])
        bk.rec(self.maan.data, 'color', f, s.get('maankleur', (0.48, 0.66, 1.0)))


class Lamp:
    def __init__(self, naam, soort='AREA', grootte=1.0, kleur=(1, 1, 1), zicht=False):
        l = bpy.data.lights.new(naam, soort)
        l.color = kleur
        if soort == 'AREA':
            l.shape = 'DISK'
            l.size = grootte
        else:
            l.shadow_soft_size = grootte
        if soort == 'POINT':
            l.specular_factor = 0.0          # geen rare rondjes in het glas
        self.l = l
        self.ob = bpy.data.objects.new(naam, l)
        self.ob.visible_camera = False
        if soort == 'POINT':
            self.ob.visible_glossy = False
        coll().objects.link(self.ob)

    def bake(self, bk, f, plek, doel, energie, kleur=None):
        if doel is not None:
            bk.matrix(self.ob, f, look_at(plek, doel))
        else:
            bk.rec(self.ob, 'location', f, plek)
        bk.rec(self.l, 'energy', f, energie)
        if kleur is not None:
            bk.rec(self.l, 'color', f, kleur)


# ---------------------------------------------------------------- grond
def grond(midden=(0, 0), r=(2.6, 2.6), n=(560, 560), stappen=(), krat=None, naam='grond', kratdiep=0.30, kratr=0.62, extra=None):
    wx, wy = warp(n[0], r[0], 260) + midden[0], warp(n[1], r[1], 260) + midden[1]
    X, Y = np.meshgrid(wx, wy, indexing='ij')
    Z = hoogte(X, Y)
    if krat is not None:
        Z = Z + krater(X, Y, krat, kratr, kratdiep)
    if extra is not None:
        Z = Z + extra(X, Y)
    sn = bpy.data.materials.get('sneeuw') or M.m_snow()
    v = np.stack([X, Y, Z], -1).reshape(-1, 3)
    me = bpy.data.meshes.new(naam)
    nx, ny = n
    i = np.arange(nx * ny).reshape(nx, ny)
    q = np.stack([i[:-1, :-1], i[1:, :-1], i[1:, 1:], i[:-1, 1:]], -1).reshape(-1, 4)
    me.vertices.add(len(v))
    me.vertices.foreach_set('co', v.astype('f').ravel())
    me.loops.add(q.size)
    me.loops.foreach_set('vertex_index', q.astype('i').ravel())
    me.polygons.add(len(q))
    me.polygons.foreach_set('loop_start', np.arange(0, q.size, 4, dtype='i'))
    me.polygons.foreach_set('use_smooth', np.ones(len(q), bool))
    me.update(calc_edges=True)
    me.materials.append(sn)
    ob = bpy.data.objects.new(naam, me)
    coll().objects.link(ob)
    if len(stappen):
        diep = np.zeros(X.shape, 'f')
        tijd = np.full(X.shape, 1e6, 'f')
        for (sx, sy, yaw, fr) in stappen:
            a = math.radians(yaw)
            m = (np.abs(X - sx) < 0.30) & (np.abs(Y - sy) < 0.30)
            if not m.any():
                continue
            dx, dy = X[m] - sx, Y[m] - sy
            lx = math.cos(a) * dx + math.sin(a) * dy
            ly = -math.sin(a) * dx + math.cos(a) * dy + 0.028
            d = (np.abs(lx / 0.098) ** 2.6 + np.abs(ly / 0.142) ** 2.6) ** (1 / 2.6)
            kuil = 0.062 * np.clip(1 - np.clip((d - 0.80) / 0.28, 0, 1) ** 1.5, 0, 1) * (d < 1.08)
            wal = -0.017 * np.exp(-((d - 1.22) / 0.13) ** 2) * (1 + 0.5 * np.sin(9 * np.arctan2(ly, lx)))
            nw = kuil + wal
            old = diep[m]
            beter = np.abs(nw) > np.abs(old)
            diep[m] = np.where(beter, nw, old)
            tt = tijd[m]
            tijd[m] = np.where(beter & (np.abs(nw) > 1e-4), fr, tt)
        for nm, arr in (('diep', diep), ('tijd', tijd)):
            at = me.attributes.new(nm, 'FLOAT', 'POINT')
            at.data.foreach_set('value', arr.ravel())
        g = bpy.data.node_groups.new('stappen', 'GeometryNodeTree')
        g.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry')
        g.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
        nn = Nodes(g)
        gi, go = nn('NodeGroupInput'), nn('NodeGroupOutput')
        a1 = nn('GeometryNodeInputNamedAttribute', data_type='FLOAT')
        a1.inputs['Name'].default_value = 'diep'
        a2 = nn('GeometryNodeInputNamedAttribute', data_type='FLOAT')
        a2.inputs['Name'].default_value = 'tijd'
        st = nn('GeometryNodeInputSceneTime')
        w = nn.math('MULTIPLY', nn.math('SUBTRACT', st.outputs['Frame'], a2.outputs[0]), 0.5, clamp_=True)
        dz = nn.math('MULTIPLY', nn.math('MULTIPLY', a1.outputs[0], w), -1.0)
        cx = nn('ShaderNodeCombineXYZ', {2: dz})
        sp = nn('GeometryNodeSetPosition', {'Geometry': gi.outputs[0], 'Offset': cx.outputs[0]})
        nn.link(sp.outputs[0], go.inputs[0])
        md = ob.modifiers.new('stappen', 'NODES')
        md.node_group = g
    return ob


# ---------------------------------------------------------------- laadpaal
BLIKSEM = [(0.13, 0.50), (-0.27, -0.07), (-0.035, -0.07), (-0.13, -0.50), (0.27, 0.09), (0.035, 0.09)]
PAAL_VOOR = -1       # voorkant kijkt naar -y
BORD_Z = 2.95


class Laadpaal:
    def __init__(self, plek=HEUVEL, yaw=0.0):
        x, y = plek
        self.wortel = empty('paal')
        z = float(hoogte(x, y)) - 0.06
        self.m = T(x, y, z) @ Rz(math.radians(yaw))
        self.wortel.matrix_world = mat4(self.m)
        P = self.wortel
        groen = m_paint('paal_lak', (0.075, 0.30, 0.17), 0.42, 0.5, scale=3.0)
        creme = m_paint('paal_creme', (0.78, 0.70, 0.54), 0.5, 0.45, scale=4.0)
        rub = m_plain('paal_rubber', (0.03, 0.032, 0.036), 0.6)
        met = m_plain('paal_metaal', (0.55, 0.55, 0.57), 0.33, 1.0)
        self.neon = m_emit('paal_neon', (0.10, 1.0, 0.38), 5.0)
        self.scherm = M.m_screen('paal_scherm', 2.0)
        sn = bpy.data.materials.get('sneeuw') or M.m_snow()
        kast = PBox(0.36, 0.26, 0.74, 5.0, taper=-0.05)
        self.kast = kast
        child(kast.mesh('paal_kast', groen, 26), P, T(0, 0, 0.80))
        child(kast.patch('paal_rand', creme, 0, 0.30, 0.235, 0.185, 5, 0.018, 0.01, 6), P, T(0, 0, 0.80))
        child(kast.patch('paal_rubberrand', rub, 0, 0.30, 0.205, 0.155, 5, 0.022, 0.01, 8), P, T(0, 0, 0.80))
        child(kast.patch('paal_beeld', self.scherm, 0, 0.30, 0.190, 0.140, 5, 0.027, 0.008, 8), P, T(0, 0, 0.80))
        child(kast.patch('paal_plaat', creme, 0, -0.24, 0.20, 0.15, 5, 0.014, 0.01, 6), P, T(0, 0, 0.80))
        child(lathe('paal_contact', rounded_profile(0.075, 0.030, 0.010), rub, 32, 'y'), P, T(0, -0.285, 0.56) @ Rz(math.pi))
        child(PBox(0.40, 0.30, 0.10, 4.0).mesh('paal_kap', creme, 16), P, T(0, 0, 1.53))
        child(PBox(0.46, 0.36, 0.09, 4.0).mesh('paal_voet', creme, 16), P, T(0, 0, 0.06))
        child(M.snow_cap('paal_sneeuw', PBox(0.40, 0.30, 0.10, 4.0), 0, 0.10, sn, 0.96, 4), P, T(0, 0, 1.53))
        child(lathe('paal_mast', [(0.050, 0), (0.050, 0.62), (0.042, 0.66), (0.042, 1.0)], met, 24), P, T(0, 0.02, 1.55))
        # bord: donkere schijf met neonring en bliksem
        schijf = lathe('paal_schijf', rounded_profile(0.62, 0.13, 0.045), m_plain('paal_zwart', (0.012, 0.016, 0.018), 0.35, coat=0.4), 72, 'y')
        child(schijf, P, T(0, -0.045, BORD_Z))
        rim = lathe('paal_rim', [(0.60, -0.02), (0.655, 0.0), (0.665, 0.065), (0.655, 0.13), (0.60, 0.15)], creme, 72, 'y')
        child(rim, P, T(0, -0.045, BORD_Z))
        ring = M.arc_tube('paal_ring', 0.515, 0.026, self.neon, 0.001, 359.999, 96, 10)
        # arc_tube wordt aan de uiteinden dunner; voor een gesloten ring dus zelf maken
        bpy.data.objects.remove(ring)
        v = []
        for i in range(96):
            a = 2 * math.pi * i / 96
            for j in range(11):
                b = 2 * math.pi * j / 10
                rr = 0.515 + 0.026 * math.cos(b)
                v.append((rr * math.cos(a), 0.026 * math.sin(b), rr * math.sin(a)))
        child(mesh_ob('paal_ring', v, grid_faces(96, 11, True), self.neon), P, T(0, -0.075, BORD_Z))
        cu = bpy.data.curves.new('bliksem', 'CURVE')
        cu.dimensions = '2D'
        cu.fill_mode = 'BOTH'
        cu.extrude = 0.022
        cu.bevel_depth = 0.018
        cu.bevel_resolution = 3
        sp = cu.splines.new('POLY')
        sp.points.add(len(BLIKSEM) - 1)
        for p, (bx, bz) in zip(sp.points, BLIKSEM):
            p.co = (bx * 0.78, bz * 0.78, 0, 1)
        sp.use_cyclic_u = True
        cu.materials.append(self.neon)
        bo = bpy.data.objects.new('bliksem', cu)
        coll().objects.link(bo)
        child(bo, P, T(0, -0.085, BORD_Z) @ Rx(math.pi / 2))
        child(M.snow_cap('paal_bordsneeuw', PBox(0.30, 0.085, 0.045, 2.6), 0, 0.05, sn, 1.0, 6), P, T(0, 0.02, BORD_Z + 0.625))
        # kabel met stekker aan de zijkant
        self.kabel = M.Hose('paal_kabel', 0.022, rub, 26)
        self.haak = pt(self.m, (0.40, -0.12, 1.10))
        self.stek = empty('stekker')
        child(lathe('stek_lijf', rounded_profile(0.050, 0.13, 0.018), m_plain('stek_oranje', (0.85, 0.22, 0.03), 0.45), 28), self.stek, T(0, 0, -0.02))
        for sx in (-1, 1):
            child(lathe(f'stek_pin{sx}', rounded_profile(0.009, 0.055, 0.004), met, 12), self.stek, T(sx * 0.020, 0, 0.11))
        # licht van het bord
        self.lamp = Lamp('paal_licht', 'AREA', 1.0, (0.16, 1.0, 0.45))
        self.lamp2 = Lamp('paal_gloed', 'POINT', 0.30, (0.16, 1.0, 0.45))
        self.lamp.ob.visible_camera = False
        self.sterk = 1.0

    def bake(self, bk, f, aan, stek=None, stekrot=None):
        bk.rec(self.neon.node_tree, 'nodes["sterkte"].outputs[0].default_value', f, 0.012 + 5.0 * aan)
        a = pt(self.m, (0, -0.35, BORD_Z))
        b = pt(self.m, (0, -2.6, 0.0))
        self.lamp.bake(bk, f, a, b, 210.0 * aan * self.sterk)
        self.lamp2.bake(bk, f, pt(self.m, (0, -0.42, BORD_Z)), None, 40.0 * aan)
        s = stek if stek is not None else pt(self.m, (0.415, -0.135, 1.02))
        R = stekrot if stekrot is not None else Rx(math.pi)
        MS = T(*s) @ R
        bk.matrix(self.stek, f, MS)
        p0 = pt(self.m, (0.33, 0.05, 0.62))
        p1 = pt(MS, (0, 0, -0.02))
        back = MS[:3, :3] @ np.array([0, 0, -1.0])
        L = np.linalg.norm(np.asarray(p1) - p0)
        self.kabel.set(bk, f, p0, p0 + np.array([0.30, -0.05, -0.55 * max(0.25, 1.1 - L)]), p1 + back * 0.28 + np.array([0, 0, -0.05]), p1)


# ---------------------------------------------------------------- bevroren robots
def samenvoegen(naam, obs):
    """alle onderdelen (na modifiers) tot een mesh, zodat we goedkoop kopietjes kunnen neerzetten"""
    dg = bpy.context.evaluated_depsgraph_get()
    vs, ls, lt, mi, uvs, mats = [], [], [], [], [], []
    off = 0
    for o in obs:
        if o.type not in ('MESH', 'CURVE'):
            continue
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        if me is None or not len(me.vertices):
            continue
        n = len(me.vertices)
        co = np.empty(n * 3, 'f')
        me.vertices.foreach_get('co', co)
        mw = np.array(o.matrix_world)
        co = co.reshape(-1, 3) @ mw[:3, :3].T + mw[:3, 3]
        li = np.empty(len(me.loops), 'i')
        me.loops.foreach_get('vertex_index', li)
        t = np.empty(len(me.polygons), 'i')
        me.polygons.foreach_get('loop_total', t)
        pm = np.empty(len(me.polygons), 'i')
        me.polygons.foreach_get('material_index', pm)
        uv = np.zeros(len(me.loops) * 2, 'f')
        if me.uv_layers:
            me.uv_layers[0].data.foreach_get('uv', uv)
        lut = []
        for s in o.data.materials:
            if s not in mats:
                mats.append(s)
            lut.append(mats.index(s))
        lut = np.array(lut or [0])
        vs.append(co)
        ls.append(li + off)
        lt.append(t)
        mi.append(lut[np.clip(pm, 0, len(lut) - 1)])
        uvs.append(uv)
        off += n
        ev.to_mesh_clear()
    v, l, t, m, u = map(np.concatenate, (vs, ls, lt, mi, uvs))
    me = bpy.data.meshes.new(naam)
    me.vertices.add(len(v))
    me.vertices.foreach_set('co', v.astype('f').ravel())
    me.loops.add(len(l))
    me.loops.foreach_set('vertex_index', l.astype('i'))
    me.polygons.add(len(t))
    me.polygons.foreach_set('loop_start', np.concatenate([[0], np.cumsum(t)[:-1]]).astype('i'))
    me.polygons.foreach_set('use_smooth', np.ones(len(t), bool))
    me.polygons.foreach_set('material_index', m.astype('i'))
    for s in mats:
        me.materials.append(s)
    me.update(calc_edges=True)
    ul = me.uv_layers.new(name='UV')
    ul.data.foreach_set('uv', u)
    return me


def dood_scherm(mat, plaatje):
    """scherm dat uit is; gaat aan via object.color[0] (0..1)"""
    t = mat.node_tree
    n = Nodes(t)
    t.nodes['beeld'].image = bpy.data.images.load(plaatje, check_existing=True)
    oi = n('ShaderNodeObjectInfo')
    sep = n('ShaderNodeSeparateColor', {0: oi.outputs['Color']})
    v = t.nodes['sterkte']
    for l in list(t.links):
        if l.from_node == v:
            s = l.to_socket
            t.links.remove(l)
            n.link(n.math('MULTIPLY', sep.outputs[0], v.outputs[0]), s)
            break


VRIENDEN_POSES = [
    dict(head=(20, 6, 5), lean=(7, 0, 2)),
    dict(head=(24, -14, -6), lean=(4, 0, -3), hl=(-0.27, -0.05, 0.27)),
    dict(head=(16, 10, -4), lean=(9, 0, 3), hr=(0.20, -0.22, 0.36)),
]


def bevroren(work):
    """drie soorten stilgevallen robots als mesh"""
    import gezicht as G
    G.schrijf(f'{work}/aan_f.png', G.teken_gezicht(dict(blij=0.0)))
    G.schrijf(f'{work}/aan_b.png', G.teken_batterij('100%', 1.0, G.GROEN))
    res = []
    for i, kl in enumerate(('oranje', 'creme', 'teal')):
        r = M.Robot(f'V{i}', kl, scarf=False, sneeuw=1.0)
        dood_scherm(r.scr, f'{work}/aan_f.png')
        dood_scherm(r.dsp, f'{work}/aan_b.png')
        bk = Baker()
        ps = VRIENDEN_POSES[i]
        r.bake(bk, lambda t: ps, 0, 1, 1)
        bk.flush()
        bpy.context.scene.frame_set(1)
        bpy.context.view_layer.update()
        obs = r.objects()
        # lampje op de antenne uit
        r.bulbmat.node_tree.nodes['sterkte'].outputs[0].default_value = 0.0
        me = samenvoegen(f'vriend{i}', obs)
        for o in obs:
            bpy.data.objects.remove(o)
        res.append(me)
    return res


def zet(me, naam, x, y, yaw=0.0, kantel=(0, 0), schaal=1.0, zak=0.05, z=None):
    o = bpy.data.objects.new(naam, me)
    coll().objects.link(o)
    zz = float(hoogte(x, y)) - zak if z is None else z
    o.matrix_world = mat4(T(x, y, zz) @ Rz(math.radians(yaw)) @ Rx(math.radians(kantel[0])) @ Ry(math.radians(kantel[1])) @ S(schaal))
    o.color = (0, 0, 0, 1)
    return o


# ---------------------------------------------------------------- stad in de verte
def stad(midden=(0, -120), breed=190, aantal=150, seed=5):
    rg = np.random.default_rng(seed)
    m, n, fin = new_mat('stad')
    uv = n('ShaderNodeTexCoord')
    fl = n('ShaderNodeVectorMath', {0: uv.outputs['UV']}, operation='FLOOR')
    fr = n('ShaderNodeVectorMath', {0: uv.outputs['UV']}, operation='FRACTION')
    wn = n('ShaderNodeTexWhiteNoise', {'Vector': fl.outputs[0]}, noise_dimensions='2D')
    s = n('ShaderNodeSeparateXYZ', {0: fr.outputs[0]})
    aan = n('ShaderNodeValue')
    aan.name = 'aan'
    aan.outputs[0].default_value = 0.0
    a = n.math('LESS_THAN', n.math('ABSOLUTE', n.math('SUBTRACT', s.outputs[0], 0.5)), 0.30)
    b = n.math('LESS_THAN', n.math('ABSOLUTE', n.math('SUBTRACT', s.outputs[1], 0.5)), 0.32)
    on = n.math('MULTIPLY', n.math('SUBTRACT', n.math('MULTIPLY', aan.outputs[0], 0.62), wn.outputs[0]), 14.0, clamp_=True)
    k = n.math('MULTIPLY', n.math('MULTIPLY', a, b), on)
    col = n.mix(n.math('FRACT', n.math('MULTIPLY', wn.outputs[0], 37.0)), (1.0, 0.50, 0.14), (1.0, 0.80, 0.45))
    bs = n('ShaderNodeBsdfPrincipled', {'Base Color': (0.035, 0.045, 0.07, 1), 'Roughness': 0.8, 'Emission Color': col,
                                        'Emission Strength': n.math('MULTIPLY', k, 5.0)})
    no_light(fin(bs.outputs[0]))
    v, f, u = [], [], []
    for i in range(aantal):
        x = midden[0] + rg.uniform(-0.5, 0.5) * breed
        y = midden[1] + rg.uniform(-22, 22)
        c = math.exp(-((x - midden[0]) / (breed * 0.24)) ** 2)
        w, d = rg.uniform(3.5, 7.5), rg.uniform(3.5, 7.5)
        h = rg.uniform(5, 13) + c * rg.uniform(6, 30)
        z0 = float(hoogte(x, y)) - 3
        ox, oy = rg.integers(0, 400), rg.integers(0, 400)
        cs = [(-w, -d), (w, -d), (w, d), (-w, d)]
        per = 0.0
        for q in range(4):
            p, r2 = cs[q], cs[(q + 1) % 4]
            L = math.hypot(r2[0] - p[0], r2[1] - p[1]) / 2
            b0 = len(v)
            nw, nh = max(2, round(L / 1.35)), max(3, round(h / 1.5))
            for (pp, uu, vv, zz) in ((p, 0, 0, z0), (r2, nw, 0, z0), (r2, nw, nh, z0 + h), (p, 0, nh, z0 + h)):
                v.append((x + pp[0] / 2, y + pp[1] / 2, zz))
                u.append((ox + per + uu, oy + vv))
            per += nw + 1
            f.append((b0, b0 + 1, b0 + 2, b0 + 3))
        b0 = len(v)
        for pp in cs:
            v.append((x + pp[0] / 2, y + pp[1] / 2, z0 + h))
            u.append((0.02, 0.02))
        f.append((b0, b0 + 1, b0 + 2, b0 + 3))
    ob = mesh_ob('stad', v, f, m, uv=u, smooth=False)
    return ob, m


# ---------------------------------------------------------------- losse sneeuwbrokken
class Brokken:
    def __init__(self, n, bron, t0, seed=1, kracht=1.0, grens=None):
        rg = np.random.default_rng(seed)
        sn = bpy.data.materials.get('sneeuw') or M.m_snow()
        self.o, self.t0 = [], t0
        base = []
        for k in range(4):
            b = PBox(1, 1, 1, 2.3)
            o = b.mesh(f'brok{k}', sn, 6)
            co = np.array([vv.co[:] for vv in o.data.vertices])
            co *= (1 + 0.22 * np.sin(co[:, :1] * 3.1 + k) * np.cos(co[:, 1:2] * 2.7) + 0.13 * np.sin(co[:, 2:3] * 5 + k * 2))
            o.data.vertices.foreach_set('co', co.astype('f').ravel())
            base.append(o.data)
            bpy.data.objects.remove(o)
        for i in range(n):
            o = bpy.data.objects.new(f'b{i}', base[i % 4])
            coll().objects.link(o)
            a = rg.uniform(0, 2 * math.pi)
            up = rg.uniform(1.6, 5.2) * kracht
            out = rg.uniform(0.4, 2.7) * kracht
            r = 0.012 + 0.050 * rg.beta(1.1, 3.2)
            self.o.append((o, np.array(bron, float) + np.array([math.cos(a), math.sin(a), 0]) * rg.uniform(0.05, 0.45),
                           np.array([math.cos(a) * out, math.sin(a) * out, up]), r, rg.uniform(-9, 9, 3), rg.uniform(0, 6, 3)))

    def bake(self, bk, f, t):
        for o, p, v, r, w, ph in self.o:
            u = t - self.t0
            if u <= 0:
                bk.matrix(o, f, T(p[0], p[1], p[2] - 3) @ S(0.001))
                continue
            g = 7.5
            q = p + v * u + np.array([0, 0, -0.5 * g * u * u])
            gz = float(hoogte(q[0], q[1])) + r * 0.3
            uu = u
            if q[2] < gz and v[2] - g * u < 0:
                # blijft liggen waar hij neerkomt
                lo, hi = v[2] / g, u
                for _ in range(24):
                    mm = (lo + hi) / 2
                    qq = p + v * mm + np.array([0, 0, -0.5 * g * mm * mm])
                    if qq[2] > float(hoogte(qq[0], qq[1])) + r * 0.3:
                        lo = mm
                    else:
                        hi = mm
                uu = lo
                q = p + v * lo + np.array([0, 0, -0.5 * g * lo * lo])
            e = ph + w * uu
            bk.matrix(o, f, T(*q) @ Rz(e[2]) @ Rx(e[0]) @ Ry(e[1]) @ S(r))
