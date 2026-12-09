#!/usr/bin/env python3
"""Measure what every label actually sits next to, frame by frame.

The rules and the placement read the same geometry (render.Scene.label_figure_gap and
_bar_gap: painted strokes, their half-width, the glow tail, and every bar edge). This
audit walks the whole scene and prints the worst gaps, so a claim about clearance is a
measurement and not an opinion.

Run: python3 audit_labels.py <scene.json> [--gap 14]
"""
import json, sys
import render


def main():
    path = sys.argv[1]
    want = 14.0
    if '--gap' in sys.argv:
        want = float(sys.argv[sys.argv.index('--gap') + 1])
    spec = json.load(open(path))
    S = render.Scene(spec)
    fps = spec['fps']
    N = int(round(spec['duration'] * fps))
    rows = []
    for f in range(N):
        t = f / fps
        camk = render.keyed(spec['camera']['keys'], t, ['zoom', 'cx', 'cy'])
        cam = render.Camera(camk['zoom'], camk['cx'], camk['cy'], S.W, S.H)
        J = S.figure_joints(spec['figure'], t)
        for label, tb, it in S.text_boxes_at(t, J, cam):
            if it['role'] != 'label':
                continue
            gf = S.label_figure_gap(tb, J, cam)
            gb = S._bar_gap(cam, tb[0], tb[1], it['w'], it['size'] * 1.35)
            rows.append((min(gf, gb if gb is not None else 1e9), f, t, gf, gb))
    rows.sort()
    bad = [r for r in rows if r[0] < want]
    print('%d label frames; %d of them closer than %.0f px to the figure ink+glow or a bar'
          % (len(rows), len(bad), want))
    for g, f, t, gf, gb in rows[:6]:
        print('  frame %4d t=%5.2f  figure %6.1f px  bar %s  -> min %.1f'
              % (f, t, gf, 'n/a' if gb is None else '%.1f px' % gb, g))
    if bad:
        print('  worst frames: ' + ', '.join('f%d(%.1f)' % (b[1], b[0]) for b in bad[:12]))
        sys.exit(1)
    print('  every label clears both by at least %.0f px' % want)


if __name__ == '__main__':
    main()
