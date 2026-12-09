#!/usr/bin/env python3
"""One idea, one object, one burst of movement, one line. Five seconds.

This is the scene format, and it is deliberately smaller than the race. A race is
twenty-four seconds of three figures and it has to hold a whole story. A scene is
five seconds and it holds one thing: a figure that moves, an object that means
something, and a line of text that lands on the beat.

The figure moves in a burst, never in a continuous walk. The source clip has a
phase where both knees are flexed and the body reads as crouching (see
GAIT-NOTES.md), and a long walk will always pass through it. Two or three steps
from standing, a settle, and a hold stays inside the phases that read as a person,
and it is also how the reference videos move: short movement on a beat, then
stillness.

Everything a scene needs to be assembled with another scene is fixed here rather
than chosen per scene: one size, one frame rate, one text position, one line.

Usage:
  python3 onescene.py wall            -> out/scene-wall.json
  python3 onescene.py all
"""
import json, math, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import obstacles
import rig
import words

FPS = 30
DUR = 5.0
SIZE = [1080, 1920]
GROUND = 1780.0
STATEMENT_Y = 442.0
STATEMENT_SIZE = 36.0
SCALE = 1.9
LW = 8.0

# the beats of every scene: stand, burst, settle, beat, hold
T_START = 0.25          # the figure is still until here
T_STOP = 1.85           # three steps, then it stops
SETTLE = 0.24           # the weight arrives after the feet do
BEAT = 0.15             # the line lands this long after the settle begins

PALETTE = {'bg': '#010104', 'bgBottom': '#0a0a10', 'accent': '#ffb04a',
           'figure': '#f8f8f8'}


def fig_h(scale=SCALE):
    return obstacles.figure_height(scale)


def step_distance(scale=SCALE, steps=3.0):
    """how far three of the clip's own steps carry a figure of this size"""
    c = rig.clip('walk')
    return rig.clip_speed('walk') * scale * c['dur'] / 2.0 * steps


def _keys(pairs):
    return [{'t': round(t, 3), 'x': round(v, 1)} for t, v in pairs]


def build(kind, line='', header='', scale=SCALE, steps=2.0, object_at=None,
          props=None, camera=None, light=None):
    """one scene, in the shape the assembler reads"""
    fig = fig_h(scale)
    dist = step_distance(scale, steps)
    x0 = 250.0
    x1 = x0 + dist
    stop = x1
    if object_at is None:
        # the object's own left edge clears the body by a fixed gap, whatever width
        # the object happens to be: a figure that walks into its own prop is the
        # commonest way a scene like this goes wrong
        object_at = stop + 70.0
    cam_cy = 1140.0   # the ground sits at about 70% of the frame, not at 40%
    if props is None:
        props = default_props(kind, object_at, fig, stop)
    # the frame has to hold the body at one end and the whole object at the other,
    # measured from the object's own drawn extents rather than from a guess, because
    # an object that is cut by the edge reads as a mistake and not as a crop
    left = x0 - 110.0
    right = x0 + dist
    for pr in props:
        t = pr.get('type')
        if t == 'scale':
            right = max(right, pr['x'] + pr['h'] * 0.44)
            left = min(left, pr['x'] - pr['h'] * 0.44)
        elif t == 'chasm':
            # the far lip has to be inside the picture, or the gap is a line at the
            # edge of the frame and the eye has nothing to measure it against
            right = max(right, pr['x1'] + 60.0)
        elif t == 'blocks':
            for b in pr['items']:
                right = max(right, pr['x'] + b.get('x', 0) + b.get('w', 150) / 2.0)
                left = min(left, pr['x'] + b.get('x', 0) - b.get('w', 150) / 2.0)
    spread = right - left
    zmax = min(1.02, 1080.0 / (spread + 150.0))
    mid = (left + right) / 2.0
    if camera is None:
        # one frame for the whole scene: the body at one end and the thing it is
        # walking at on the other, held from the first frame so nothing enters or
        # leaves the shot during the beat
        camera = {'keys': [
            {'t': 0.0, 'zoom': round(zmax, 4), 'cx': round(mid - 40, 1), 'cy': cam_cy + 2},
            {'t': T_STOP, 'zoom': round(zmax + 0.015, 4), 'cx': round(mid, 1), 'cy': cam_cy},
            {'t': DUR, 'zoom': round(zmax + 0.03, 4), 'cx': round(mid + 18, 1), 'cy': cam_cy}]}
    if light is None:
        light = {'color': '#ff5a3c', 'x': object_at - fig * 0.2, 'y': 900,
                 'radius': 1000,
                 'keys': [{'t': 0.0, 'intensity': 0.14},
                          {'t': T_STOP, 'intensity': 0.3},
                          {'t': DUR, 'intensity': 0.26}]}
    spec = {
        'name': 'scene-' + kind, 'kind': kind, 'archetype': kind,
        'fps': FPS, 'duration': DUR, 'size': list(SIZE), 'ground': GROUND,
        'vignette': 0.5, 'palette': dict(PALETTE),
        'caption': {'text': '', 'y': 104, 'size': 30, 'tracking': 9,
                    'color': '#ffffff', 'keys': [{'t': 0.0, 'opacity': 0.0}]},
        'watermark': {'text': '', 'y': 1836, 'size': 16, 'tracking': 7,
                      'color': '#63636c', 'opacity': 0.0},
        'text': {'safe': 'shorts', 'statement_y': STATEMENT_Y,
                 'header': {'text': header, 'size': 26, 'tracking': 7},
                 'items': ([{'role': 'statement', 'size': STATEMENT_SIZE,
                             't0': round(T_STOP + BEAT, 2), 't1': DUR - 0.3,
                             'line': line}] if line else [])},
        'figure': {
            'id': 'walker', 'clip': 'walk', 'scale': scale, 'lw': LW,
            'color': PALETTE['figure'],
            'gait': {'x0': round(x0, 1), 'distance': round(dist, 1), 't0': T_START,
                     'stop': T_STOP, 'accel': 0.55, 'decel': 0.42,
                     'bob_gain': 1.0},
            'stand': [{'t': 0.0, 'w': 1.0}, {'t': T_START + 0.30, 'w': 0.0},
                      {'t': T_STOP, 'w': 0.0},
                      {'t': round(T_STOP + SETTLE, 2), 'w': 1.12},
                      {'t': round(T_STOP + SETTLE + 0.28, 2), 'w': 1.0}],
            'stand_pose': 'stand'},
        'camera': camera, 'light': light,
        'props': [{'type': 'ground', 'y': GROUND, 'color': '#08080c', 'line': '#22242c'}]
                 + props,
    }
    return spec


# ---------------- the four primitives ----------------
def default_props(kind, x, fig, stop=None):
    """the object each primitive is built on. Sized against the body it is drawn for,
    so a taller figure gets a taller wall rather than a smaller one."""
    if kind == 'wall':
        # an obstruction is a wall the body cannot take in one step: taller than the
        # figure, and running off both edges so it is a wall and not a board
        return [{'type': 'arena_wall', 'id': 'wall', 'behind': True, 'y': GROUND,
                 'steps': [{'x0': x - 1400, 'x1': x + 1400, 'h': round(fig * 1.28, 1)}],
                 'color': obstacles.SCENERY, 'fill': obstacles.MASS, 'lw': LW,
                 'course': round(fig / 7.0, 1), 'joint': round(fig * 0.52, 1)}]
    if kind == 'gap':
        # a distance is a gap wider than a step, with the far lip visible so the eye
        # can measure it
        return [{'type': 'chasm', 'id': 'gap', 'behind': True, 'y': GROUND,
                 'x0': x, 'x1': x + fig * 0.80, 'color': obstacles.SCENERY, 'lw': LW,
                 'void': obstacles.VOID, 'deep': obstacles.DEEP,
                 'lip': round(fig * 0.12, 1), 'drop': round(fig * 0.95, 1),
                 'bottom': round(fig * 2.6, 1)}]
    stop = x if stop is None else stop
    if kind == 'scale':
        # balance is a beam with two pans, tipping the way the weight went
        h = fig * 0.62
        return [{'type': 'scale', 'id': 'scale', 'x': round(stop + 0.40 * fig + h * 0.44, 1),
                 'y': GROUND, 'h': round(h, 1), 'color': '#e9e9ee',
                 'labelA': '', 'labelB': '',
                 'keys': [{'t': 0.0, 'tilt': 0.0}, {'t': T_STOP, 'tilt': 0.0},
                          {'t': round(T_STOP + 0.55, 2), 'tilt': 0.26},
                          {'t': DUR, 'tilt': 0.22}]}]
    if kind == 'blocks':
        # growth is a stack that is one block taller than the figure can reach
        bw = fig * 0.62
        bh = fig * 0.25
        items = [{'x': 0, 'y': -i * bh, 'w': bw, 'h': bh, 'label': ''} for i in range(4)]
        return [{'type': 'blocks', 'id': 'stack', 'x': round(stop + 0.40 * fig + bw / 2.0, 1), 'y': GROUND,
                 'items': items, 'color': '#e8e8ee', 'size': 26,
                 'keys': [{'t': 0.0, 'fall': 0.0}, {'t': DUR, 'fall': 0.0}]}]
    raise ValueError('no object is built for %r' % kind)


LINES = {
    'wall': 'The wall does not move.',
    'gap': 'Some distances do not close.',
    'scale': 'Weight decides the balance.',
    'blocks': 'One block out of reach.',
}

OUT = os.path.join(os.path.dirname(HERE), 'out')


def write(kind):
    spec = build(kind, line=LINES[kind])
    path = os.path.join(OUT, 'scene-%s.json' % kind)
    with open(path, 'w') as fh:
        json.dump(spec, fh, indent=1)
    return path, spec


def main(argv):
    kinds = ['wall', 'gap', 'scale', 'blocks'] if (len(argv) < 2 or argv[1] == 'all') \
        else [argv[1]]
    for k in kinds:
        path, spec = write(k)
        g = spec['figure']['gait']
        print('%-6s %s  steps %.1f  travel %.0f px  stop %.2f s  line %r'
              % (k, path, g['distance'] / step_distance(SCALE, 1.0), g['distance'],
                 g['stop'], spec['text']['items'][0]['line'][:34]))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
