"""Bouwt een shot in Blender en rendert de frames als EXR.
   python render.py S01 --uit map [--schaal 100] [--spp 6] [--van 0] [--tot 9999] [--stap 1]"""
import argparse
import importlib
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import warnings
warnings.filterwarnings('ignore')
import bpy
import numpy as np
from kern import *
import gezicht as G
import modellen as M
import wereld as W
import shots as SH

ap = argparse.ArgumentParser()
ap.add_argument('shot')
ap.add_argument('--uit', required=True)
ap.add_argument('--schaal', type=float, default=100)
ap.add_argument('--spp', type=int, default=6)
ap.add_argument('--van', type=int, default=0)
ap.add_argument('--tot', type=int, default=99999)
ap.add_argument('--stap', type=int, default=1)
ap.add_argument('--blur', type=int, default=1)
ap.add_argument('--threads', type=int, default=0)
ap.add_argument('--voorfilter', default='ACCURATE')
ap.add_argument('--ontruis', default='HIGH')
a = ap.parse_args()

sh = SH.maak(a.shot)
N = sh.frames
work = os.path.join(a.uit, a.shot)
schermen = f'{work}/scherm{os.getpid()}'                    # eigen map per proces
os.makedirs(schermen, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.fps = FPS
t_start = time.time()
bk = Baker()
tijd = lambda f: (f - 1) / FPS
F0, F1 = 1, N                     # blender-frames 1..N


class Ctx:
    pass


ctx = Ctx()
ctx.bk, ctx.work, ctx.F0, ctx.F1, ctx.sc = bk, schermen, F0, F1, sc

lucht = W.Lucht()
gr = sh.grond()
if gr is not None:
    for g in (gr if isinstance(gr, list) else [gr]):
        toon = g.pop('toon', None)
        ob = W.grond(**g)
        if toon is not None:
            for f in range(F0 - 1, F1 + 2):
                bk.rec(ob, 'hide_render', f, 0.0 if toon(tijd(f)) else 1.0)

stap = a.stap
frames = [f for f in range(F0, F1 + 1) if a.van <= f - 1 <= a.tot and (f - 1) % stap == 0]

# ---------- robot ----------
rob = None
if sh.robot(0.0) is not None:
    rob = M.Robot('Bliep', sh.robot_kleur, scarf=sh.sjaal_robot, sneeuw=sh.sneeuw_robot)
    ctx.rob = rob
    if sh.glans != 1.0:
        for nd in rob.scr.node_tree.nodes:
            if nd.type == 'BSDF_PRINCIPLED':
                for k in ('Specular IOR Level', 'Coat Weight'):
                    nd.inputs[k].default_value *= sh.glans
    rob.bake(bk, sh.robot, 0.0, F0, F1, sh.wind)
    for f in frames:
        t = tijd(f)
        G.schrijf(f'{ctx.work}/f{f:04d}.png', G.teken_gezicht(sh.gezicht(t)))
        G.schrijf(f'{ctx.work}/b{f:04d}.png', G.teken_batterij(**sh.batterij(t)))
    for f in range(F0 - 1, F1 + 2):
        bk.rec(rob.bulbmat.node_tree, 'nodes["sterkte"].outputs[0].default_value', f, sh.lampje(max(0, tijd(f))))
# ---------- ster ----------
st = None
if sh.ster(0.0) is not None:
    st = M.Ster('Ster', scarf=sh.sjaal_ster)
    st.bake(bk, sh.ster, 0.0, F0, F1, sh.wind)
# ---------- paal ----------
if sh.paal(0.0) is not None:
    paal = W.Laadpaal()
    paal.sterk = sh.paal_lamp
    for f in range(F0 - 1, F1 + 2):
        bk_t = max(0.0, tijd(f))
        W_s = sh.stekker(bk_t)
        paal.bake(bk, f, sh.paal(bk_t), *(W_s if W_s else (None, None)))
        pb = sh.paalbeeld(bk_t)
        if f in frames:
            G.schrijf(f'{ctx.work}/p{f:04d}.png', G.teken_batterij(**pb))
    ctx.paal = paal
# ---------- lampen ----------
for (naam, soort, grootte, kleur, fn) in sh.lampen():
    L = W.Lamp(naam, soort, grootte, kleur)
    for f in range(F0 - 1, F1 + 2):
        r = fn(max(0.0, tijd(f)))
        L.bake(bk, f, *r)
sh.bouw(ctx, W, M)
for f in range(F0 - 1, F1 + 2):
    lucht.bake(bk, f, sh.stemming(max(0.0, tijd(f))))

# ---------- camera ----------
cam = bpy.data.cameras.new('cam')
co = bpy.data.objects.new('cam', cam)
sc.collection.objects.link(co)
sc.camera = co
cam.clip_start, cam.clip_end = 0.02, 2000
cam.dof.use_dof = True
cam.dof.aperture_blades = 0
info = []
for f in range(F0 - 1, F1 + 2):
    c = sh.camera(tijd(f) if f >= F0 else 0.0)
    m = look_at(c['oog'], c['doel'], c.get('rol', 0.0))
    bk.matrix(co, f, m)
    bk.rec(cam, 'lens', f, c.get('lens', 50))
    fd = c.get('scherp', c['doel'])
    if hasattr(fd, '__len__'):
        fd = float(np.dot(np.asarray(fd, float) - m[:3, 3], -m[:3, 2]))
    bk.rec(cam.dof, 'focus_distance', f, max(0.05, fd)) if False else bk.rec(cam, 'dof.focus_distance', f, max(0.05, fd))
    bk.rec(cam, 'dof.aperture_fstop', f, c.get('f', 2.8))
bk.flush()
if rob:
    # schermen: reeksen beelden (frame per frame gekoppeld in de renderlus)
    pass

# ---------- render ----------
sc.render.engine = 'CYCLES'
cy = sc.cycles
cy.samples = a.spp
cy.use_adaptive_sampling = False
cy.max_bounces, cy.diffuse_bounces, cy.glossy_bounces, cy.transmission_bounces = 3, 2, 2, 1
cy.caustics_reflective = cy.caustics_refractive = False
cy.sample_clamp_indirect, cy.sample_clamp_direct = 2.5, 0
cy.use_denoising = True
cy.denoiser = 'OPENIMAGEDENOISE'
cy.denoising_input_passes = 'RGB_ALBEDO_NORMAL'
cy.denoising_prefilter = a.voorfilter
cy.denoising_quality = a.ontruis
cy.seed = 0
r = sc.render
r.resolution_x, r.resolution_y = 1080, 1920
r.resolution_percentage = int(a.schaal)
r.use_persistent_data = True
r.use_motion_blur = bool(a.blur) and stap == 1
r.motion_blur_shutter = 0.45
if a.threads:
    r.threads_mode, r.threads = 'FIXED', a.threads
sc.view_layers[0].use_pass_z = True
im = r.image_settings
try:
    im.media_type = 'MULTI_LAYER_IMAGE'
except Exception:
    pass
im.file_format = 'OPEN_EXR_MULTILAYER'
im.color_depth = '16'
im.exr_codec = 'DWAA'
print(f'[{a.shot}] gebouwd in {time.time() - t_start:.1f}s, {len(frames)} frames', flush=True)
beeld = {}


def zet_beeld(mat, pre, f):
    n = mat.node_tree.nodes['beeld']
    p = f'{ctx.work}/{pre}{f:04d}.png'
    if n.image is None:
        n.image = bpy.data.images.load(p)
        n.image.name = pre + mat.name
    else:
        n.image.filepath = p
        n.image.reload()


for f in frames:
    p = f'{work}/{f - 1:04d}.exr'
    if os.path.exists(p) and os.path.getsize(p) > 1000:
        continue
    # slot: zo kunnen meerdere processen samen aan een shot werken zonder dubbel werk
    slot = p[:-4] + '.bezig'
    try:
        if os.path.exists(slot) and time.time() - os.path.getmtime(slot) > 900:
            os.remove(slot)
        os.close(os.open(slot, os.O_CREAT | os.O_EXCL))
    except FileExistsError:
        continue
    t0 = time.time()
    if rob:
        zet_beeld(rob.scr, 'f', f)
        zet_beeld(rob.dsp, 'b', f)
    if sh.paal(0.0) is not None:
        zet_beeld(ctx.paal.scherm, 'p', f)
    sc.frame_set(f)
    r.filepath = p[:-4] + '.deel'
    bpy.ops.render.render(write_still=True)
    for cand in (p[:-4] + '.deel.exr', p[:-4] + '.deel'):
        if os.path.exists(cand):
            os.replace(cand, p)
            break
    if os.path.exists(slot):
        os.remove(slot)
    print(f'[{a.shot}] frame {f - 1}/{N - 1} {time.time() - t0:.1f}s', flush=True)
shutil.rmtree(schermen, ignore_errors=True)
print(f'[{a.shot}] KLAAR in {time.time() - t_start:.0f}s', flush=True)
