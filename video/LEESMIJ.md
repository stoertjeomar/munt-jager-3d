# 1% — een korte 3D-animatie

Een klein robotje heeft bijna geen batterij meer. Dan valt er een babyster uit de lucht, en die is er nog slechter aan toe...

Een verhaal zonder woorden van ruim een minuut, staand beeld (1080 x 1920), gemaakt voor TikTok, Reels en Shorts.
Het einde loopt vanzelf weer over in het begin, dus de video blijft doordraaien.

Alles is zelf gemaakt met code: de modellen, de animatie, de geluiden en de muziek. Er zit geen materiaal van anderen in
waar je rechten voor nodig hebt. De melodie is het oude slaapliedje dat iedereen kent als *Twinkle Twinkle Little Star*
(18e eeuw, rechtenvrij).

## Kijken

**`1procent.mp4`** is de hele film: 1 minuut en 12 seconden, met geluid en Nederlandse tekst.
Dit bestand is wat kleiner gemaakt om het hier te kunnen bewaren. Wil je de allerbeste kwaliteit, maak hem dan opnieuw zoals hieronder staat.

## Wat zit waar?

| Bestand | Wat doet het? |
| ------- | ------------- |
| `bron/shots.py` | Het verhaal: 24 shots met camera, beweging, gezichten en tekst |
| `bron/houding.py` | Lopen, zitten, springen, knuffelen |
| `bron/modellen.py`, `gezicht.py` | De robotjes, de babyster en hun gezichten |
| `bron/terrein.py`, `wereld.py` | De sneeuwvallei, de laadpaal, de stad en het licht |
| `bron/render.py` | Rekent elk beeld uit met Blender (Cycles) |
| `bron/post.py` | Sneeuw, sterren, gloed, kleur en tekst eroverheen |
| `bron/geluid.py`, `effecten.py` | Alle geluiden, uit formules opgebouwd |
| `bron/muziek.py` | De filmmuziek, noot voor noot |
| `bron/mix.py`, `monteer.py` | Geluid mixen en alles samenvoegen tot een MP4 |

## Zelf opnieuw maken

Nodig: Python 3.13, `ffmpeg`, `fluidsynth` en het FluidR3-soundfont (op Ubuntu: `apt install ffmpeg fluidsynth fluid-soundfont-gm`).

```bash
pip install bpy numpy scipy pillow opencv-python-headless OpenEXR soundfile mido pyloudnorm
```

Alle beelden uitrekenen (duurt een paar uur zonder videokaart):

```bash
cd video/bron && for s in $(python -c "import shots; print(*[c.__name__ for c in shots.ALLES])"); do python render.py $s --uit ../werk/ruw --schaal 75 --spp 4 --voorfilter FAST && python post.py $s --bron ../werk/ruw --uit ../werk/beeld --vol 1920; done
```

Muziek en geluid:

```bash
cd video/bron && python muziek.py ../werk/muziek && python mix.py ../werk/mix.wav ../werk/muziek
```

Samenvoegen:

```bash
cd video/bron && python monteer.py --beeld ../werk/beeld --geluid ../werk/mix.wav --uit ../werk/1procent.mp4 --crf 20
```

(De kleinere versie in deze map is precies zo gemaakt, maar dan met `--crf 25`.)

Een andere tekst? Pas `tekst()` aan in `shots.py` en draai alleen `post.py` opnieuw voor dat shot. Voor Engelse tekst: `post.py ... --taal en`.

## Licenties

- Lettertypes: Montserrat en Fredoka, SIL Open Font License 1.1 (zie `bron/fonts/`).
- Instrumenten: FluidR3 GM soundfont van Frank Wen, MIT-licentie (zit niet in deze map).
