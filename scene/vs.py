#!/usr/bin/env python3
"""The VS builder: one topic in, two figures against each other out.

This is the first shape of the format the owner asked for. Two figures on the same
ground, each on its own clip, each in its own lane, one of them stopping while the
other keeps going, and the text carrying the story rather than a voice.

What it does NOT do yet, so nobody mistakes it for finished:
  - no live number between the figures (the HUD is the next piece)
  - no per-figure label on the figures themselves: the text layer places every label
    against one figure, so the names ride the header line instead
  - the twist is a stop, not a turn: the motion library has a fall and a get-up, and
    neither is wired into a figure yet
  - 30 fps, not 60

Usage:  python3 vs.py "<topic>" [out.json]
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _video1                                  # palette, scale, ground, accent

FPS = 60
DUR = 24.0
GROUND = _video1.GROUND
SCALE = _video1.SCALE


# the acts: both run, one stops, the word lands. Every cue and every camera move
# is keyed off these three times so the picture, the counter and the sound cannot
# drift apart.
ACT_RUN, ACT_STOP, ACT_SLAM = 11.0, 19.0, 20.0


def _tick_keys(t0, t1, v0, v1):
    """one key per number, so the counter counts instead of jumping: the format
    truncates the interpolated value, which means each integer shows for exactly
    one step, and the sound pass reads these same keys for its tick"""
    n = int(round(v1 - v0))
    step = (t1 - t0) / max(n, 1)
    keys = [{'t': round(t0, 4), 'v': float(v0)}]
    for i in range(1, n + 1):
        keys.append({'t': round(t0 + step * i, 4), 'v': float(v0 + i)})
    return keys


def _pair(topic):
    """the two sides of the topic. A topic with 'vs' in it names them; anything else
    gets the pair the format is about."""
    t = topic.strip().rstrip('.')
    low = t.lower()
    for sep in (' vs ', ' versus ', ' v '):
        if sep in low:
            i = low.index(sep)
            return (t[:i].strip().upper()[:18], t[i + len(sep):].strip().upper()[:18])
    return ('DISCIPLINE', 'MOTIVATION')


def build(topic='discipline vs motivation'):
    a_name, b_name = _pair(topic)
    fig_a = {'id': 'A', 'clip': 'walk', 'speed': 1.0, 'scale': SCALE, 'lw': 8.0,
             'color': '#f4f5f7',
             'keys': [{'t': 0.0, 'x': 300.0}, {'t': DUR, 'x': 352.0}]}
    fig_b = {'id': 'B', 'clip': 'run', 'speed': 1.0, 'scale': SCALE, 'lw': 8.0,
             'color': '#f4f5f7',
             'keys': [{'t': 0.0, 'x': 770.0}, {'t': ACT_RUN, 'x': 830.0},
                      {'t': DUR, 'x': 830.0}],
             # B stops: the run keeps going underneath and the quit pose takes over,
             # overshooting slightly and settling, so the last footfall lands, the
             # weight drops onto the far leg and the near knee stays soft
             'stand_pose': 'quit',
             'stand': [{'t': 0.0, 'w': 0.0}, {'t': ACT_RUN + 0.05, 'w': 0.0},
                       {'t': ACT_RUN + 0.75, 'w': 1.09},
                       {'t': ACT_RUN + 1.45, 'w': 1.0}]}
    spec = {
        'size': [1080, 1920],
        'fps': FPS,
        'duration': DUR,
        'ground': GROUND,
        'palette': {'bg': '#05060a', 'bgBottom': '#0b0d14'},
        'vignette': .55,
        'light': {'x': 540, 'y': 1500, 'radius': 1600, 'color': '#332a2a',
                  'keys': [{'t': 0.0, 'intensity': 0.48},
                           {'t': ACT_STOP, 'intensity': 0.66},
                           {'t': DUR, 'intensity': 0.8}]},
        # one slow move per act: the frame widens on the run, drifts onto the figure
        # that stopped, and closes on the word
        'camera': {'keys': [{'t': 0.0, 'zoom': 1.0, 'cx': 540.0, 'cy': 1500.0},
                            {'t': ACT_RUN, 'zoom': 1.02, 'cx': 545.0, 'cy': 1500.0},
                            {'t': ACT_STOP, 'zoom': 1.04, 'cx': 558.0, 'cy': 1496.0},
                            {'t': DUR, 'zoom': 1.07, 'cx': 576.0, 'cy': 1492.0}]},
        'figures': [fig_a, fig_b],
        # a lane holds the whole painted body, arm swing included, with room for the
        # figure to drift inside it
        'lanes': {'A': [20, 545], 'B': [555, 1070]},
        # the live number between them: the one element the format needs that the
        # figures cannot carry themselves
        'hud': {'x': 540.0, 'y': 547.0, 'size': 50, 'tracking': 6.0, 'unit': 'DAYS',
                'format': '%d', 'color': '#f4f5f7', 'stack': True, 'unit_size': 20,
                'hide': [[ACT_SLAM - 0.1, DUR + 0.3]],
                'keys': (_tick_keys(0.0, ACT_RUN, 0, 21)
                         + _tick_keys(ACT_RUN, ACT_STOP, 21, 30)[1:]
                         + [{'t': DUR, 'v': 30}])},
        'caption': {'text': '', 'size': 40, 'y': 0.5},
        'watermark': {'text': '', 'size': 30, 'y': 0.92},
        'props': [
            {'type': 'ground', 'y': GROUND, 'color': '#08080c', 'line': '#22242c'},
            {'type': 'road', 'y': GROUND, 'offset': 92, 'color': '#15171e'},
        ],
        'text': {'safe': 'shorts', 'upper_align': 'center', 'statement_y': 442.0,
                 'header': {'text': '%s VS %s' % (a_name, b_name), 'size': 26, 'tracking': 7},
                 'items': [
                     # act one: the run, and what the two of them share
                     {'role': 'statement', 'size': 36, 't0': 1.4, 't1': 4.2,
                      'line': 'Both of them start.'},
                     {'role': 'statement', 'size': 36, 't0': 5.0, 't1': 7.6,
                      'line': 'Same days. Same pace.'},
                     {'role': 'statement', 'size': 36, 't0': 8.2, 't1': 10.6,
                      'line': 'One of them keeps going.'},
                     # act two: the stop, then the reason it happened
                     {'role': 'statement', 'size': 36, 't0': ACT_RUN + 2.4,
                      't1': ACT_RUN + 5.4, 'line': 'One of them stops.'},
                     {'role': 'statement', 'size': 36, 't0': ACT_RUN + 5.9,
                      't1': ACT_STOP - 0.2, 'line': '%s is a mood.' % b_name.title()},
                     # act three: the word, held
                     {'role': 'slam', 'size': 78, 't0': ACT_SLAM, 't1': DUR + 0.2,
                      'align': 'left', 'line': '%s.' % a_name},
                 ]},
        'publish': {
            'title': '%s vs %s' % (a_name.title(), b_name.title()),
            'description': ('Two figures, one ground, twenty-four seconds.\n\n'
                            'Made from one line of text.\n\n{credits}'),
        },
    }
    return spec


def main():
    topic = sys.argv[1] if len(sys.argv) > 1 else 'discipline vs motivation'
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, '..', 'out', 'vs.json')
    json.dump(build(topic), open(out, 'w'), indent=1)
    print('wrote', out)


if __name__ == '__main__':
    main()
