#!/usr/bin/env python3
"""Code-generated sound for a scene: a low bed, one click per real footfall
(taken from the mocap clip's own contact frames), and a soft swell at the end.
Nothing sampled, nothing licensed."""
import json, math, os, sys, wave
import numpy as np
import rig

SR = 48000


def footfall_times(clip_name, dur, fps, x_keys):
    c = rig.clip(clip_name)
    fr = c['frames']
    cd = c['dur']
    # walking only while the figure is moving
    moving = [(k['t'], k.get('x', 0)) for k in x_keys]
    def walking(t):
        for i in range(len(moving) - 1):
            if moving[i][0] <= t <= moving[i + 1][0]:
                return abs(moving[i + 1][1] - moving[i][1]) > 1.0
        return False
    times = []
    for k in range(int(dur / cd) + 1):
        base = k * cd
        for i in range(1, len(fr)):
            if fr[i].get('ground') and not fr[i - 1].get('ground'):
                t = base + fr[i]['t']
                if 0 <= t < dur and walking(t):
                    times.append(t)
    return sorted(times)


def build(spec, out):
    dur = spec['duration']
    n = int(dur * SR)
    t = np.arange(n) / SR
    mix = np.zeros(n)

    # bed: two detuned low sines with a slow swell
    acc = spec['palette'].get('accent', '#ffb04a')
    bed = (0.55 * np.sin(2 * math.pi * 55.0 * t) +
           0.35 * np.sin(2 * math.pi * 82.4 * t + 0.7) +
           0.18 * np.sin(2 * math.pi * 110.0 * t + 1.9))
    lfo = 0.75 + 0.25 * np.sin(2 * math.pi * 0.11 * t)
    mix += 0.10 * bed * lfo

    # footfalls
    rng = np.random.default_rng(7)
    for ft in footfall_times(spec['figure'].get('clip', 'walk'), dur, spec['fps'],
                             spec['figure'].get('keys', [])):
        i0 = int(ft * SR)
        ln = int(0.09 * SR)
        if i0 + ln >= n:
            continue
        env = np.exp(-np.linspace(0, 7, ln))
        noise = rng.standard_normal(ln)
        # crude band-pass: difference of two moving averages
        k1, k2 = 6, 24
        lp = np.convolve(noise, np.ones(k1) / k1, 'same')
        lp2 = np.convolve(noise, np.ones(k2) / k2, 'same')
        thump = (lp - lp2) * env
        mix[i0:i0 + ln] += 0.55 * thump / (np.abs(thump).max() + 1e-9)
        mix[i0:i0 + ln] += 0.16 * np.sin(2 * math.pi * 72 * np.arange(ln) / SR) * env

    # end swell
    sw = int(1.6 * SR)
    if n > sw:
        u = np.linspace(0, 1, sw)
        mix[n - sw:] += 0.12 * np.sin(2 * math.pi * (180 + 120 * u) * u * 1.2) * (u ** 2)

    # gentle fade in/out, normalise
    fade = int(0.25 * SR)
    mix[:fade] *= np.linspace(0, 1, fade)
    mix[-fade:] *= np.linspace(1, 0, fade)
    mix /= max(1e-9, np.abs(mix).max())
    pcm = (mix * 0.72 * 32767).astype('<i2')
    with wave.open(out, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return out


if __name__ == '__main__':
    spec = json.load(open(sys.argv[1]))
    print(build(spec, sys.argv[2]))
