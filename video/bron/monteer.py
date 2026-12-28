"""Montage: beelden (na post.py) + geluid -> kant-en-klare MP4 voor TikTok (1080x1920, H.264 + AAC).
   python monteer.py --beeld MAP --geluid mix.wav --uit film.mp4 [--anders S01=MAP2 S24=MAP2]"""
import argparse
import os
import subprocess
import sys

import shots as SH
from kern import FPS

ap = argparse.ArgumentParser()
ap.add_argument('--beeld', required=True)
ap.add_argument('--geluid', required=True)
ap.add_argument('--uit', required=True)
ap.add_argument('--anders', nargs='*', default=[], help='andere map voor losse shots (bijv. de Engelse tekst)')
ap.add_argument('--crf', type=float, default=17)
ap.add_argument('--preset', default='slow')
ap.add_argument('--maxrate', default='14M')
ap.add_argument('--titel', default='1%')
ap.add_argument('--threads', default='0')
ap.add_argument('--shots', default='', help='proefstukje: alleen deze opeenvolgende shots, bijv. S01,S02')
a = ap.parse_args()

anders = dict(q.split('=', 1) for q in a.anders)
kies = [q for q in a.shots.split(',') if q]
lijst, fout, n, begin, t = a.uit + '.lijst.txt', [], 0, None, 0.0
with open(lijst, 'w') as f:
    f.write('ffconcat version 1.0\n')
    for c in SH.ALLES:
        s = SH.maak(c.__name__)
        t0, t = t, t + s.frames / FPS
        if kies and s.naam not in kies:
            continue
        begin = t0 if begin is None else begin
        for i in range(s.frames):
            p = os.path.abspath(f'{anders.get(s.naam, a.beeld)}/{s.naam}/{i:04d}.png')
            if not os.path.exists(p):
                fout.append(p)
            f.write(f"file '{p}'\nduration {1 / FPS:.9f}\n")
            n += 1
if fout:
    sys.exit(f'{len(fout)} beelden ontbreken, bijv. {fout[:3]}')
duur = n / FPS
cmd = ['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error', '-stats', '-r', str(FPS), '-f', 'concat', '-safe', '0', '-i', lijst, '-ss', f'{begin:.6f}', '-i', a.geluid,
       '-map', '0:v', '-map', '1:a', '-frames:v', str(n), '-t', f'{duur:.6f}',
       '-vf', 'scale=in_range=full:out_range=tv:out_color_matrix=bt709:flags=accurate_rnd+full_chroma_int,format=yuv420p', '-r', str(FPS), '-fps_mode', 'cfr',
       '-c:v', 'libx264', '-preset', a.preset, '-crf', str(a.crf), '-maxrate', a.maxrate, '-bufsize', '28M', '-profile:v', 'high', '-level', '4.2', '-g', '48', '-bf', '3',
       '-x264-params', 'aq-mode=3:aq-strength=0.9:deblock=-1,-1', '-threads', a.threads,
       '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv',
       '-c:a', 'aac', '-b:a', '256k', '-ar', '48000', '-ac', '2', '-movflags', '+faststart', '-metadata', f'title={a.titel}', a.uit]
subprocess.run(cmd, check=True)
os.remove(lijst)
print(f'{a.uit}: {n} beelden, {duur:.3f} s, {os.path.getsize(a.uit) / 1e6:.1f} MB')
