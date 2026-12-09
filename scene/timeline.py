#!/usr/bin/env python3
"""One timeline per scene. Sound and on-screen text both read it.

A word tied to an event and the sound for that event come from the same row, so
they cannot drift: if a foot lands on frame N, the step sound is at N and any
word tied to that footfall is at N too. Nothing here is hand-entered per video;
every event is derived from the scene's own data (keyed prop motion, the clip's
contact frames, light keys).
"""
import math

import numpy as np

import rig


def figures(spec):
    """the scene's figures as a list. The single-figure form is a list of one."""
    figs = spec.get('figures')
    if figs:
        return list(figs)
    f = spec.get('figure')
    return [f] if f else []


def _series(keys, field, t):
    if not keys:
        return 0.0
    if t <= keys[0]['t']:
        return keys[0].get(field, 0.0)
    if t >= keys[-1]['t']:
        return keys[-1].get(field, 0.0)
    for i in range(len(keys) - 1):
        a, b = keys[i], keys[i + 1]
        if a['t'] <= t <= b['t']:
            span = (b['t'] - a['t']) or 1e-9
            u = (t - a['t']) / span
            return a.get(field, 0.0) * (1 - u) + b.get(field, 0.0) * u
    return 0.0


class Timeline:
    def __init__(self, fps, dur):
        self.fps = fps
        self.dur = dur
        self.events = []

    def add(self, t, kind, name, **kw):
        if 0.0 <= t < self.dur + 1e-9:
            e = dict(t=round(t, 6), kind=kind, name=name)
            e.update(kw)
            self.events.append(e)
            return e
        return None

    def sorted(self):
        return sorted(self.events, key=lambda e: (e['t'], e['name']))

    def frame_of(self, t):
        return int(round(t * self.fps))

    def find(self, name):
        return [e for e in self.sorted() if e['name'] == name]

    def first(self, name):
        got = self.find(name)
        return got[0] if got else None


def build(spec):
    """every event the sound layer and the text layer are allowed to use"""
    fps = spec['fps']
    dur = spec['duration']
    N = int(round(dur * fps))
    tl = Timeline(fps, dur)

    for pr in spec.get('props', []):
        k = pr.get('type', 'prop')
        keys = pr.get('keys') or []
        if not keys:
            continue
        pid = pr.get('id', k)
        fields = sorted({f for kk in keys for f in kk if f != 't'})
        for f in fields:
            vals = [_series(keys, f, i / fps) for i in range(N)]
            span = max(vals) - min(vals)
            if span <= 1e-6:
                continue
            thr = max(span * 0.06, 1e-6)
            v = np.diff(vals) * fps
            moving = np.abs(v) > thr
            prev = False
            for i, m in enumerate(moving):
                t = (i + 1) / fps
                if m and not prev:
                    tl.add(t, 'move', '%s.%s' % (pid, f), prop=pid, field=f)
                if (not m) and prev and abs(v[i - 1]) > thr * 1.5:
                    tl.add(t, 'stop', '%s.%s' % (pid, f), prop=pid, field=f)
                prev = m

    lt = spec.get('light')
    if lt and lt.get('keys'):
        prev = _series(lt['keys'], 'intensity', 0.0)
        for i in range(1, N):
            cur = _series(lt['keys'], 'intensity', i / fps)
            if cur - prev > 0.06:
                tl.add(i / fps, 'light', 'light.rise')
                break
            prev = cur

    for fi, fig in enumerate(figures(spec)):
        clipname = fig.get('clip')
        if not clipname:
            continue
        try:
            c = rig.clip(clipname)
        except (IOError, OSError):
            continue
        cd = c['dur']
        fr = c['frames']
        move_keys = fig.get('keys', [])
        who = fig.get('id') or ('figure%d' % (fi + 1))

        def walking(t):
            for i in range(len(move_keys) - 1):
                if move_keys[i]['t'] <= t <= move_keys[i + 1]['t']:
                    return abs(move_keys[i + 1]['x'] - move_keys[i]['x']) > 1.0
            return False

        # footfalls come from the file's own contact list when it has one: that is
        # the measured moment the foot lands, not an edge detected from a flag
        contacts = c.get('contacts')
        for k in range(int(dur / cd) + 1):
            base = k * cd
            if contacts:
                for ct in contacts:
                    t = base + float(ct[0])
                    if walking(t):
                        tl.add(t, 'footfall', '%s.footfall' % who, figure=who)
                continue
            for i in range(1, len(fr)):
                if fr[i].get('ground') and not fr[i - 1].get('ground'):
                    t = base + fr[i]['t']
                    if walking(t):
                        tl.add(t, 'footfall', '%s.footfall' % who, figure=who)
    return tl


VOICE = {'door': 'creak', 'scale': 'settle', 'chart': 'line', 'flag': 'flap',
         'blocks': 'thud', 'stairs': 'tick', 'box': 'thud', 'light': 'riser'}


def sound_cues(spec):
    """timeline -> (time, voice, intensity, label), the sound layer's whole input"""
    tl = build(spec)
    out = []
    for e in tl.sorted():
        if e['kind'] == 'footfall':
            out.append((e['t'], 'step', 0.55, 'footfall'))
        elif e['kind'] == 'light':
            out.append((e['t'], 'riser', 0.35, 'light rise'))
        elif e['kind'] == 'move':
            prop = e.get('prop', '')
            out.append((e['t'], VOICE.get(prop, 'tick'), 0.75, e['name'] + ' move'))
        elif e['kind'] == 'stop':
            prop = e.get('prop', '')
            out.append((e['t'], 'settle' if prop == 'scale' else 'tick', 0.45, e['name'] + ' stop'))
    out.sort()
    return out


if __name__ == '__main__':
    import json, sys
    spec = json.load(open(sys.argv[1]))
    tl = build(spec)
    print('%d events over %.2fs' % (len(tl.events), tl.dur))
    for e in tl.sorted():
        print('  %6.3f  f%3d  %-9s %s' % (e['t'], tl.frame_of(e['t']), e['kind'], e['name']))
