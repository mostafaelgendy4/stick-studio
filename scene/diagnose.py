#!/usr/bin/env python3
"""Per-action diagnostic table: every baked clip through the two-tier validator.

For each action it prints the frame count, the hard failures (which abort an
export) and the range each diagnostic field travels, with the frame it peaked on.
A diagnostic outside its range is a question to look at, not a defect; a hard
failure is a defect.

    python3 diagnose.py                # every clip in studio/
    python3 diagnose.py walk grab      # named clips only
    python3 diagnose.py --json out.json
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import render, rig, timeline

TEMPLATE = json.load(open(os.path.join(HERE, '..', 'out', 'carry-grip.json')))
FIELDS = ['lean', 'head', 'knee', 'knee_min', 'elbow', 'elbow_min', 'wrist', 'thigh', 'foot']


def scene_for(clip):
    s = json.loads(json.dumps(TEMPLATE))
    s['props'] = []
    s['duration'] = rig.clip(clip)['dur']
    s['figure'] = {'clip': clip, 'x': 540.0, 'scale': 1.0, 'lw': 8.0, 'speed': 1.0,
                   'color': '#f8f8f8', 'keys': [{'t': 0.0, 'x': 540.0}], 'id': 'figure1'}
    s['camera'] = {'keys': [{'t': 0, 'zoom': 1.0, 'cx': 540, 'cy': 960}]}
    s.pop('figures', None)
    return s


def run(clip):
    spec = scene_for(clip)
    S = render.Scene(spec)
    N = int(round(spec['duration'] * spec['fps']))
    hard = {}
    dg = {}
    for f in range(N):
        t = f / spec['fps']
        J = S.figure_joints(spec['figure'], t)
        h, d = S.validate_frame(t, J)
        for msg in h:
            key = msg.split(' ')[0].split(':')[0]
            hard.setdefault(key, []).append(f)
        for k, v in d.items():
            c = dg.setdefault(k, {'min': v, 'fmin': f, 'max': v, 'fmax': f, 'out': 0})
            if v < c['min']:
                c['min'], c['fmin'] = v, f
            if v > c['max']:
                c['max'], c['fmax'] = v, f
            b = rig.DIAG.get(k.split('_')[0])
            if b and not (b[0] <= v <= b[1]):
                c['out'] += 1
    hands = 'clip'
    fr = rig.clip(clip)['frames']
    if any(f.get('hN') is None for f in fr):
        hands = 'none'
    tl = timeline.build(spec)
    return dict(clip=clip, frames=N, hard={k: len(v) for k, v in hard.items()},
                diag=dg, hand=hands, events=len(tl.events))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    out_json = None
    if '--json' in sys.argv:
        out_json = sys.argv[sys.argv.index('--json') + 1]
        args = [a for a in args if a != out_json]
    clips = args or sorted(os.path.basename(p)[6:-5]
                           for p in os.listdir(os.path.join(HERE, '..', 'studio'))
                           if p.startswith('mocap_') and p not in ('mocap_actions.json',))
    rows = [run(c) for c in clips]
    print('%-12s %5s %-22s %s' % ('action', 'frames', 'hard failures', 'hand data'))
    for r in rows:
        h = ', '.join('%s x%d' % (k, v) for k, v in sorted(r['hard'].items())) or 'none'
        print('%-12s %5d %-22s %s' % (r['clip'], r['frames'], h, r['hand']))
    print()
    print('%-12s %s' % ('action', '  '.join('%-13s' % f for f in FIELDS)))
    for r in rows:
        cells = []
        for f in FIELDS:
            c = r['diag'].get(f)
            cells.append('%-13s' % ('-' if not c else '%.1f..%.1f%s' %
                                    (c['min'], c['max'], '!' if c['out'] else '')))
        print('%-12s %s' % (r['clip'], '  '.join(cells)))
    print('\n! marks a field that left its diagnostic range; ranges: ' +
          ', '.join('%s %g..%g' % (k, v[0], v[1]) for k, v in sorted(rig.DIAG.items())))
    print('peak frames:')
    for r in rows:
        bits = []
        for f in ('lean', 'knee', 'elbow', 'head'):
            c = r['diag'].get(f)
            if c:
                lo = abs(c['min']) > abs(c['max'])
                bits.append('%s %s %.0f@f%d' % (f, 'min' if lo else 'max',
                                                c['min'] if lo else c['max'],
                                                c['fmin'] if lo else c['fmax']))
        print('  %-12s %s' % (r['clip'], ', '.join(bits)))
    if out_json:
        json.dump(rows, open(out_json, 'w'), indent=1)
        print('written', out_json)
    return 0


if __name__ == '__main__':
    sys.exit(main())
