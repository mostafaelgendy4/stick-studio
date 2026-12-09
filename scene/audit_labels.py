#!/usr/bin/env python3
"""Measure what a label actually sits next to, frame by frame.

The overlap rules judge a bounding box of joint points. The strokes the viewer sees
are wider than those points and carry a glow, so a label can pass the rule and still
read as if it were touching the leg. This audit measures the gap to the drawn
strokes, glow included, and to every bar edge, and prints the worst frames.

Run: python3 audit_labels.py <scene.json> [--gap 14]
"""
import json, math, sys
import render, rig


def strokes(J, lw=8.0, sc=1.0):
    """every segment draw_figure paints, in world coords, with its stroke width"""
    lw = lw * sc
    out = []
    for L, s in ((J['legF'], .78), (J['legN'], 1.0)):
        out += [(L['hip'], L['knee'], lw * 1.6 * s), (L['knee'], L['ankle'], lw * 1.22 * s),
                (L['ankle'], L['toe'], lw * .98 * s)]
    for A, s in ((J['armF'], .78), (J['armN'], 1.0)):
        out += [(A['sh'], A['elbow'], lw * 1.45 * s), (A['elbow'], A['wrist'], lw * 1.08 * s),
                (A['wrist'], A['hand'], lw * .92 * s)]
    out += [(J['hipF'], J['hipN'], lw * 1.3), (J['shF'], J['shN'], lw * 1.3),
            (J['hip'], J['shC'], lw * 1.72),
            (J['shC'], (J['head'][0], J['head'][1] + rig.RIG['head_r'] * sc - 2), lw * 1.05)]
    out.append((J['head'], J['head'], rig.RIG['head_r'] * sc * 2))     # the head dot
    return out


def pt_box(px, py, b):
    x0, y0, x1, y1 = b
    return math.hypot(max(x0 - px, 0, px - x1), max(y0 - py, 0, py - y1))


def seg_box(a, b, box, n=40):
    return min(pt_box(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n, box)
               for i in range(n + 1))


def main():
    path = sys.argv[1]
    gap_want = 14.0
    for i, a in enumerate(sys.argv):
        if a == '--gap':
            gap_want = float(sys.argv[i + 1])
    spec = json.load(open(path))
    S = render.Scene(spec)
    fps = spec['fps']
    N = int(round(spec['duration'] * fps))
    glow = 26.0                       # the blur radius draw_figure's glow uses
    worst = []
    for f in range(N):
        t = f / fps
        camk = render.keyed(spec['camera']['keys'], t, ['zoom', 'cx', 'cy'])
        cam = render.Camera(camk['zoom'], camk['cx'], camk['cy'], S.W, S.H)
        J = S.figure_joints(spec['figure'], t)
        for label, tb, it in S.text_boxes_at(t, J, cam):
            if it['role'] != 'label':
                continue
            g = None
            for p0, p1, w in strokes(J, spec['figure'].get('lw', 8.0), J['scale']):
                d = seg_box(cam(p0), cam(p1), tb) - cam.w(w / 2) - glow
                g = d if g is None else min(g, d)
            worst.append((g, f, round(t, 2), label))
    worst.sort()
    bad = [w for w in worst if w[0] < gap_want]
    print('frames with a label: %d, of which within %.0f px of the drawn figure '
          '(glow included): %d' % (len(worst), gap_want, len(bad)))
    for g, f, t, label in worst[:8]:
        print('  frame %4d  t=%5.2f s  gap %6.1f px  %s' % (f, t, g, label))
    if bad:
        print('  worst: %s' % ', '.join('f%d(%.1fpx)' % (b[1], b[0]) for b in bad[:12]))


if __name__ == '__main__':
    main()
