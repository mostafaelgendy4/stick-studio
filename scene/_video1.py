#!/usr/bin/env python3
"""Build the first publishable video: chart mode, one metaphor, one accent colour.

Topic: the compound staircase. The figure walks the baseline of a bar chart that
grows one bar at a time as they pass it. Nobody sees a chart while they are
climbing it, and the chart is only the walking.

Format taken from the reference study: 34 s, 1080x1920, figure mid-action on frame
one, no intro, no outro, a new beat every 3 to 6 s, one accent colour, four text
roles, labels beside characters, continuous audio.
"""
import json, sys
sys.path.insert(0, '/downloads/vs-studio/scene')
import rig

DUR = 34.0
FPS = 30
# the ground line sits at 72 percent of the frame, not 57: on a vertical video the
# lower fifth was empty black, which reads as an unfinished frame. 1826 is the
# world y that lands the line at 1382 px with the camera at cy 1420, zoom 1.04
GROUND = 1826.0
SCALE = 1.38
SPEED = rig.clip_speed('walk')          # measured from the clip, px/s at scale 1.0
NBARS = 32
BAR_W = 190.0
BAR_GAP = 100.0                     # 290 px spacing: 3.5 bars in a 1080 frame
BAR0 = 500.0
# the bar set spans the whole walk (32 * 290 = 9280 px, the walk is 9377 px), and
# the height curve is the metaphor: the rise compounds, so the last bars are steep
# the tallest bar stops below the statement band, which starts at 547 px on screen:
# the band's top is world y 1023, so the bar may be 537 px tall at most; 500 leaves
# the margin, and the word never lands on the accent colour
BAR_MAX_H = 500.0
HEIGHTS = [round(0.30 + 0.70 * (i / (NBARS - 1.0)) ** 1.6, 3) for i in range(NBARS)]
ACCENT = '#ffb04a'                      # the one accent colour in this video


def _unused_lift_keys(x0):
    """the figure steps up onto each bar as it reaches it: the lift is measured in
    clip units (h = 440 at scale 1), so the feet land on the bar's own top"""
    keys = [{'t': 0.0, 'lift': 0.0}]
    unit = 440.0 * SCALE
    for i, frac in enumerate(HEIGHTS):
        t = (BAR0 + i * (BAR_W + BAR_GAP) - x0) / SPEED
        if t <= 0 or t >= DUR - 0.2:
            continue
        keys.append({'t': round(t, 3), 'lift': 0.0})
        keys.append({'t': round(t + 0.34, 3), 'lift': round(620.0 * frac / unit, 4)})
    return keys


def _unused_cam_keys(x0, travel):
    """the camera follows the climber: it pans with the walk and rises with the
    lift, so the figure holds its place in frame and the chart moves under it"""
    keys = [{'t': 0.0, 'zoom': 1.04, 'cx': x0 - (0.68 * 1080 - 540) / 1.04, 'cy': 1420.0}]
    for k in lift_keys(x0):
        if k['t'] <= 0:
            continue
    keys.append({'t': DUR, 'zoom': 1.10,
                 'cx': x0 + travel - (0.68 * 1080 - 540) / 1.10,
                 'cy': 1420.0 - keys[-1]['cy'] * 0 - (1420.0 - keys[-1]['cy'])})
    return keys


def build():
    x0 = 900.0
    travel = SPEED * DUR
    spec = {
        'size': [1080, 1920],
        'fps': FPS,
        'duration': DUR,
        'ground': GROUND,
        'palette': {'bg': '#05060a', 'bgBottom': '#0b0d14'},
        'vignette': .55,
        'light': {'x': 0, 'y': 0, 'radius': 1500, 'color': '#3a2a2a',
                  'keys': [{'t': 0.0, 'intensity': 0.55}, {'t': DUR, 'intensity': 0.8}]},
        'camera': {'keys': [
            {'t': 0.0, 'zoom': 1.04, 'cx': x0 - (0.68 * 1080 - 540) / 1.04, 'cy': 1420},
            {'t': DUR, 'zoom': 1.12, 'cx': x0 + travel - (0.68 * 1080 - 540) / 1.12,
             'cy': 1420}]},
        'figure': {'clip': 'walk', 'speed': 1.0, 'scale': SCALE,
                   'lw': 8.0, 'color': '#f4f5f7',
                   'keys': [{'t': 0.0, 'x': x0}, {'t': DUR, 'x': x0 + travel}],
                   },
        'caption': {'text': '', 'size': 40, 'y': 0.5},
        'watermark': {'text': '', 'size': 30, 'y': 0.92},
        'props': [
            {'type': 'ground', 'y': GROUND, 'color': '#08080c', 'line': '#22242c'},
            {'type': 'road', 'y': GROUND, 'offset': 92, 'color': '#15171e'},
            {'type': 'bars', 'id': 'chart', 'x': BAR0, 'y': GROUND, 'w': BAR_W, 'gap': BAR_GAP,
             'max_h': BAR_MAX_H, 'heights': HEIGHTS, 'color': '#3a4152', 'top': '#5f6a80',
             'accent': ACCENT,
             'accent_i': -1, 'accent_live': True, 'axis': '#3b414f', 'behind': True,
             'keys': [{'t': 0.0, 'reveal': 0.0}, {'t': DUR - 1.0, 'reveal': 1.0}]},
        ],
        'text': {'safe': 'shorts', 'upper_align': 'left', 'statement_y': 442.0,
                 'header': {'text': 'THE LONG GAME', 'size': 26, 'tracking': 7},
                 'items': [
                     {'role': 'label', 'line': 'DISCIPLINE', 't0': 0.3, 't1': DUR + 0.2},
                     {'role': 'statement', 'size': 36, 't0': 1.2, 't1': 5.0,
                      'line': 'No single step looks like progress.'},
                     {'role': 'event', 'event': 'figure1.footfall', 'after': 5.4, 'word': 'ONE'},
                     {'role': 'event', 'event': 'figure1.footfall', 'after': 14.0, 'word': 'SIX'},
                     {'role': 'event', 'event': 'figure1.footfall', 'after': 23.5, 'word': 'TWELVE'},
                     {'role': 'statement', 'size': 36, 't0': 26.4, 't1': 30.6,
                      'line': 'The chart was the walking.'},
                     # the slam holds to the last frame: a Shorts loop that ends on a blank beat
                     # throws away its payoff, so the word and the label stay up: t1 sits past the
                     # last frame, because the text layer fades out over the six frames
                     # before t1 and a faded payoff is the same as no payoff
                     {'role': 'slam', 'size': 78, 't0': 30.9, 't1': DUR + 0.2, 'line': 'COMPOUND.'},
                 ]},
        'publish': {
            'title': 'The Bar Chart You Walk',
            'description': ('Every bar on this chart is a step nobody counted.\n\n'
                            'One metaphor, thirty-four seconds.\n\n'
                            '{credits}'),
        },
    }
    return spec


if __name__ == '__main__':
    out = sys.argv[1] if len(sys.argv) > 1 else '/downloads/vs-studio/out/video1.json'
    json.dump(build(), open(out, 'w'), indent=1)
    print('wrote', out)
