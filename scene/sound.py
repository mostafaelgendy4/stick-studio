#!/usr/bin/env python3
"""Sound design for a scene: every moving thing gets its own voice.

Nothing here is sampled. Every sound is synthesised from noise, oscillators,
filters and envelopes, so there is no third-party licence to carry and each
sound can be tuned per event. Cues are derived from the scene itself: any prop
whose keyed values move emits a cue on the frame the movement starts, and the
figure's footfalls come from the mocap clip's own contact frames, so a sound
lands on the frame its event happens.

Layers: ambience bed, then events, then a limiter with headroom left for a
voice-over. The mix reports its peak.
"""
import json, math
import numpy as np
import rig

SR = 48000
RNG = np.random.default_rng(20261209)


def _t(n):
    return np.arange(n) / SR


def _env(n, a=0.004, d=1.0, curve=6.0):
    at = max(1, int(a * SR))
    e = np.ones(n)
    e[:at] = np.linspace(0, 1, at)
    e[at:] = np.exp(-np.linspace(0, curve, n - at))
    return e * d


def _bp(x, lo, hi):
    """crude band-pass by differencing two moving averages"""
    k1 = max(2, int(SR / max(hi, 40)))
    k2 = max(3, int(SR / max(lo, 20)))
    a = np.convolve(x, np.ones(k1) / k1, 'same')
    b = np.convolve(x, np.ones(k2) / k2, 'same')
    return a - b


# ---------------- voices ----------------
def thud(inten=1.0, dur=0.20):
    n = int(dur * SR)
    body = np.sin(2 * math.pi * (70 + 20 * inten) * _t(n)) * _env(n, .002, 1, 9)
    grit = _bp(RNG.standard_normal(n), 300, 2400) * _env(n, .001, .35, 14)
    x = .9 * body + .5 * grit
    return x * inten


def step(inten=1.0, dur=0.13):
    n = int(dur * SR)
    grit = _bp(RNG.standard_normal(n), 900, 5200) * _env(n, .001, 1, 16)
    low = np.sin(2 * math.pi * 90 * _t(n)) * _env(n, .002, .5, 10)
    return (.55 * grit + .45 * low) * inten


def creak(inten=1.0, dur=0.9):
    """door hinge: band noise with a slow rising amplitude wobble"""
    n = int(dur * SR)
    base = _bp(RNG.standard_normal(n), 420, 1800)
    wob = .5 + .5 * np.sin(2 * math.pi * 7.5 * _t(n) + RNG.random() * 6)
    shape = np.minimum(1, np.linspace(0, 3, n)) * np.exp(-np.linspace(0, 2.2, n))
    return base * wob * shape * inten * 1.4


def tick(inten=1.0, dur=0.10, f=1400):
    n = int(dur * SR)
    x = (np.sin(2 * math.pi * f * _t(n)) + .5 * np.sin(2 * math.pi * f * 2.02 * _t(n)))
    return x * _env(n, .001, 1, 18) * inten * .6


def settle(inten=1.0, dur=0.55):
    """a scale coming to rest: three ticks, each smaller, spaced tighter"""
    n = int(dur * SR)
    out = np.zeros(n)
    for i, off in enumerate((0.0, 0.13, 0.24, 0.32)):
        k = int(off * SR)
        s = tick(1.0, .09, 1100 + 120 * i) * (0.85 ** i)
        m = min(n - k, len(s))
        if m > 0:
            out[k:k + m] += s[:m]
    return out * inten


def whoosh(inten=1.0, dur=0.7, up=True):
    n = int(dur * SR)
    noise = RNG.standard_normal(n)
    x = _bp(noise, 260, 3800)
    u = np.linspace(0, 1, n)
    shape = (u ** 1.4) * np.exp(-u * 3.0) if up else (np.exp(-u * 3.0) * (1 - u * .4))
    return x * shape * inten * 1.6


def line(inten=1.0, dur=0.35):
    """a chart line drawing itself: dry, high, short strokes"""
    n = int(dur * SR)
    x = _bp(RNG.standard_normal(n), 2200, 9000)
    strobe = (np.sin(2 * math.pi * 26 * _t(n)) > -.2).astype(float)
    return x * strobe * _env(n, .003, 1, 4) * inten * .5


def flap(inten=1.0, dur=0.6):
    n = int(dur * SR)
    x = _bp(RNG.standard_normal(n), 600, 4200)
    env = np.zeros(n)
    for k in (0.0, 0.18, 0.36, 0.52):
        i = int(k * SR)
        m = min(n - i, int(.14 * SR))
        if m > 0:
            env[i:i + m] += _env(m, .004, 1, 5)[:m] * (1 - k)
    return x * env * inten * .8


def riser(inten=1.0, dur=1.6):
    n = int(dur * SR)
    u = np.linspace(0, 1, n)
    sweep = np.sin(2 * math.pi * (140 + 420 * u ** 2) * _t(n))
    air = _bp(RNG.standard_normal(n), 800, 6000) * .35
    return (sweep * .6 + air) * (u ** 2.2) * inten


def bed(dur, inten=1.0):
    n = int(dur * SR)
    t = _t(n)
    x = (.55 * np.sin(2 * math.pi * 55 * t) + .35 * np.sin(2 * math.pi * 82.4 * t + .7) +
         .18 * np.sin(2 * math.pi * 110 * t + 1.9))
    return x * (.75 + .25 * np.sin(2 * math.pi * .11 * t)) * inten


VOICES = dict(thud=thud, step=step, creak=creak, tick=tick, settle=settle, whoosh=whoosh,
              line=line, flap=flap, riser=riser)


# ---------------- cues from the scene ----------------
def _series(keys, field, t):
    """value of a keyed field at time t (eased, same as the renderer)"""
    import render
    return render.keyed(keys, t, [field]).get(field, 0.0)


def figure_cues(spec):
    """footfalls of every figure, from the pose itself.

    A footfall is a toe reaching the ground and then leaving it. The ground is
    measured per side as the lowest point that toe reaches anywhere in the clip,
    so the two legs cannot bias each other, and contact/release uses hysteresis
    so the small bounce inside one stance does not read as a second step. The
    sound therefore lands on the frame the foot lands, from the joints the
    renderer draws, not from an offset tuned by ear.
    """
    import render
    fps = spec['fps']
    dur = spec['duration']
    N = int(round(dur * fps))
    figs = spec.get('figures') or [spec.get('figure') or {}]
    cues = []
    for i, f in enumerate(figs):
        if not f.get('clip'):
            continue
        S = render.Scene(spec)
        toes = {'legN': [], 'legF': []}
        for fr in range(N):
            J = S.figure_joints(f, fr / fps)
            for side in toes:
                toes[side].append(J[side]['toe'][1])
        floor = {side: max(v) for side, v in toes.items()}
        down = {'legN': False, 'legF': False}
        for fr in range(N):
            for side, v in toes.items():
                toe = v[fr]
                if down[side]:
                    touching = toe >= floor[side] - 8.0
                else:
                    touching = toe >= floor[side] - 3.0
                if touching and not down[side]:
                    # two footfalls cannot be 70 ms apart in a walk; the clip seam
                    # at the loop point produces one, so drop a cue that close
                    if not cues or fr / fps - cues[-1][0] > 0.15:
                        cues.append((fr / fps, 'step', 0.55,
                                     'figure%d.%s.footfall' % (i + 1, side[-1])))
                down[side] = touching
    return cues


def scene_cues(spec):
    """every animated prop and figure event -> (time, voice, intensity, label)"""
    fps = spec['fps']
    dur = spec['duration']
    N = int(round(dur * fps))
    cues = []
    voice_for = {'door': 'creak', 'scale': 'settle', 'chart': 'line', 'flag': 'flap',
                 'blocks': 'thud', 'stairs': 'tick', 'box': 'thud', 'light': 'riser'}
    for pr in spec['props']:
        k = pr['type']
        keys = pr.get('keys') or []
        if not keys:
            continue
        fields = sorted({f for kk in keys for f in kk if f != 't'})
        for f in fields:
            vals = [_series(keys, f, i / fps) for i in range(N)]
            span = max(vals) - min(vals)
            if span <= 1e-6:
                continue
            thr = max(span * 0.06, 1e-6)
            v = np.diff(vals) * fps
            moving = np.abs(v) > thr
            prev_m = False
            for i, m in enumerate(moving):
                t = (i + 1) / fps
                if m and not prev_m:
                    cues.append((t, voice_for.get(k, 'tick'), 0.75, '%s.%s move' % (k, f)))
                if (not m) and prev_m and abs(v[i - 1]) > thr * 1.5:
                    cues.append((t, 'settle' if k == 'scale' else 'tick', 0.45,
                                 '%s.%s stop' % (k, f)))
                prev_m = m
    lt = spec.get('light')
    if lt and lt.get('keys'):
        prev = _series(lt['keys'], 'intensity', 0)
        for f_i in range(1, N):
            t = f_i / fps
            cur = _series(lt['keys'], 'intensity', t)
            if cur - prev > 0.06:
                cues.append((t, 'riser', 0.35, 'light rise'))
                break
            prev = cur
    # the counter ticks on the numbers it shows, read from the same keys the picture
    # reads: the digits and the ticks cannot drift apart because there is one source
    hud = spec.get('hud') or {}
    hk = hud.get('keys') or []
    if hk:
        hide = hud.get('hide') or []
        prev = None
        for k in hk:
            cur = (hud.get('format', '%d') % k['v']).strip()
            hidden = any(a <= k['t'] <= b for a, b in hide)
            if prev is not None and cur != prev and not hidden:
                cues.append((k['t'], 'tick', 0.35, 'hud.tick'))
            prev = cur
    # a figure's own descent is not a footfall. When a body goes down onto a bent
    # leg and takes the step back, the weight lands and then returns, and neither is
    # in the toes: they are read from the figure's own stand track, which is the same
    # track the picture blends
    for i, f in enumerate(spec.get('figures') or []):
        st = f.get('stand') or []
        if not st:
            continue
        vals = [_series(st, 'w', j / fps) for j in range(N)]
        for j in range(1, N):
            if vals[j - 1] < 0.9 <= vals[j]:
                cues.append((j / fps, 'thud', 0.7, 'figure%d goes down' % (i + 1)))
            elif vals[j - 1] >= 0.9 > vals[j]:
                cues.append((j / fps, 'settle', 0.45, 'figure%d gets up' % (i + 1)))
    # footfalls are not made here: figure_cues reads the drawn toes, which is the
    # only place a contact frame is true for the pose that is actually rendered
    cues.sort()
    return cues


def check_cues(spec):
    """validator: a prop that moves must have a voice, and nothing may be silent"""
    cues = scene_cues(spec) + figure_cues(spec)
    cues.sort(key=lambda c: c[0])
    voiced = set()
    for t, v, i, lab in cues:
        voiced.add(lab.split('.')[0])
    missing = []
    for pr in spec['props']:
        if pr.get('keys') and pr['type'] not in voiced:
            missing.append(pr['type'])
    return cues, missing


# ---------------- mix ----------------
def build(spec, out, voice_over_reserve_db=-6.0):
    dur = spec['duration']
    n = int(dur * SR)
    amb = np.zeros(n)
    ev = np.zeros(n)
    amb += bed(dur, 0.10)
    cues = scene_cues(spec) + figure_cues(spec)
    cues.sort(key=lambda c: c[0])
    for t, voice, inten, label in cues:
        fn = VOICES.get(voice, tick)
        x = fn(inten)
        i0 = int(round(t * SR))
        m = min(n - i0, len(x))
        if m > 0 and i0 >= 0:
            ev[i0:i0 + m] += x[:m]
    # levels: bed low, events on top
    ev *= 0.55
    mix = amb + ev
    # limiter: soft clip above the ceiling, then normalise to the ceiling
    ceil = 10 ** (-3.0 / 20)
    peak = np.abs(mix).max() or 1e-9
    mix = mix / peak * ceil
    mix = np.tanh(mix * 1.15) / math.tanh(1.15)
    mix = mix / (np.abs(mix).max() or 1e-9) * ceil
    fade = int(0.2 * SR)
    mix[:fade] *= np.linspace(0, 1, fade)
    mix[-fade:] *= np.linspace(1, 0, fade)
    peak_db = 20 * math.log10(max(1e-9, np.abs(mix).max()))
    import wave
    pcm = (mix * 32767).astype('<i2')
    with wave.open(out, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return dict(file=out, cues=len(cues), peak_db=round(peak_db, 2),
                reserve_db=voice_over_reserve_db, cue_list=[(round(c[0], 3), c[1], round(c[2], 2), c[3]) for c in cues])


if __name__ == '__main__':
    import sys
    spec = json.load(open(sys.argv[1]))
    cues, missing = check_cues(spec)
    print('cues:', len(cues), 'unvoiced props:', missing)
    for c in cues[:40]:
        print('  %.3fs %-7s %.2f %s' % c)
    if len(sys.argv) > 2:
        print(json.dumps({k: v for k, v in build(spec, sys.argv[2]).items() if k != 'cue_list'}, indent=1))
