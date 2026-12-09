#!/usr/bin/env python3
"""Topic -> scene. A rules-based composer over a library of scene archetypes.

Each archetype is a template: which props carry the metaphor, how the light
behaves, how the camera moves, what the figure does, and what the label slots
say. compose() picks an archetype from the topic's words and fills the template.

Two lanes keep the picture clean: the figure walks a ground lane whose speed is
matched to the mocap clip's own stride (so the planted foot never slides), and
every object prop sits either above the figure's head or beyond its stopping
point, so nothing can overlap the body. The renderer enforces that as a
validator failure, not as a judgement call.
"""
import json, re
import rig

STOP = {'the', 'a', 'an', 'and', 'or', 'but', 'if', 'is', 'are', 'was', 'were', 'be', 'to', 'of',
        'in', 'on', 'at', 'for', 'with', 'that', 'this', 'it', 'as', 'by'}

ARCHETYPES = [
    {'id': 'choice', 'words': ['choice', 'choose', 'decide', 'decision', 'door', 'opportunity',
                               'courage', 'risk', 'brave', 'coward', 'escape', 'chance', 'dare',
                               'fear', 'regret', 'time'],
     'labels': [('STAY', 'GO'), ('NOW', 'MOST'), ('COMFORT', 'GROWTH')]},
    {'id': 'journey', 'words': ['consistency', 'consistent', 'patience', 'journey', 'road', 'long',
                                'habit', 'habits', 'daily', 'progress', 'slow', 'steady',
                                'discipline', 'practice', 'far', 'keep'],
     'labels': [('DAY 1', 'DAY 100'), ('START', 'KEEP GOING')]},
    {'id': 'decline', 'words': ['lose', 'loss', 'fall', 'falling', 'drop', 'crash', 'decline',
                                'ruin', 'debt', 'broke', 'failure', 'fail', 'down', 'collapse',
                                'mistake', 'bad'],
     'labels': [('A BAD DAY', 'IS NOT A BAD LIFE')]},
    {'id': 'effort', 'words': ['grow', 'growth', 'climb', 'build', 'building', 'goal', 'success',
                               'win', 'strong', 'stronger', 'better', 'earn', 'effort', 'work',
                               'achieve', 'improve'],
     'labels': [('ONE STEP', 'EVERY DAY')]},
    {'id': 'weight', 'words': ['balance', 'value', 'worth', 'trade', 'honest', 'honesty', 'trust',
                               'words', 'actions', 'promise', 'weight', 'fair', 'truth', 'lie'],
     'labels': [('WORDS', 'ACTIONS'), ('SAID', 'DID')]},
]


def _words(t):
    return re.findall(r"[a-z']+", t.lower())


def pick(topic):
    w = set(_words(topic))
    best, score = ARCHETYPES[0], 0
    for a in ARCHETYPES:
        s = sum(1 for k in a['words'] if k in w)
        if s > score:
            best, score = a, s
    return best, score


def caption_from(topic, limit=34):
    first = re.split(r'[,.;:!?]|\bbut\b|\bbecause\b', topic.strip())[0]
    cap = ' '.join(first.split()).upper()
    if len(cap) > limit:
        cut = cap[:limit].rsplit(' ', 1)[0]
        while cut.split(' ')[-1].lower() in STOP and len(cut.split(' ')) > 2:
            cut = cut.rsplit(' ', 1)[0]
        cap = cut
    return cap


def compose(topic, duration=8.0, accent='#ffb04a', watermark='STICK STUDIO', caption=None,
            scale=1.18, speed=1.0, clip='walk'):
    a, score = pick(topic)
    cap = (caption or caption_from(topic))[:44]
    dur, ground = duration, 1560
    lA, lB = a['labels'][0]

    # ---- the walk, timed to the clip's own stride so the feet never slide
    v = rig.clip_speed(clip) * scale * speed
    x0 = 150.0
    t_arrive = max(1.2, round((dur - 2.3) / .25) * .25)
    x1 = x0 + v * t_arrive
    step = .25
    nk = int(round(dur / step))
    fx_keys, cam_keys = [], []
    for i in range(nk + 1):
        tk = min(dur, i * step)
        xk = x0 + v * min(tk, t_arrive)
        fx_keys.append({'t': tk, 'x': xk})
        zk = 1.04 + (1.16 - 1.04) * min(1.0, tk / dur)
        cam_keys.append({'t': tk, 'zoom': zk, 'cx': xk + 120, 'cy': 1000 if tk < t_arrive else 990})
    anchor = x1 + 150.0                       # where the metaphor lives
    head_top = ground - 520 * scale           # top of the figure's head, world y

    spec = {
        'name': re.sub(r'[^a-z0-9]+', '_', topic.lower())[:40],
        'topic': topic, 'archetype': a['id'], 'archetype_match': score,
        'fps': 30, 'duration': dur, 'size': [1080, 1920], 'ground': ground, 'vignette': 0.55,
        'palette': {'bg': '#010103', 'bgBottom': '#0a0a10', 'accent': accent, 'figure': '#f8f8f8'},
        'caption': {'text': cap, 'y': 104, 'size': 30, 'tracking': 9, 'color': '#ffffff',
                    'keys': [{'t': 0.0, 'opacity': 0.0}, {'t': 0.7, 'opacity': 1.0}]},
        'watermark': {'text': watermark, 'y': 1836, 'size': 16, 'tracking': 7,
                      'color': '#63636c', 'opacity': 0.85},
        'figure': {'clip': clip, 'x': x0, 'scale': scale, 'lw': 8.0, 'speed': speed,
                   'color': '#f8f8f8',
                   'keys': fx_keys,
                   'stand': [{'t': 0.0, 'w': 0.0}, {'t': t_arrive, 'w': 0.0},
                             {'t': min(dur, t_arrive + .8), 'w': 1.0}]},
        # tracking camera: holds the figure just left of centre while the world scrolls
        'camera': {'keys': cam_keys},
    }

    props = [{'type': 'ground', 'y': ground, 'color': '#08080c', 'line': '#22242c'},
             {'type': 'road', 'y': ground, 'offset': 92, 'color': '#15171e'}]

    if a['id'] == 'choice':
        spec['light'] = {'color': accent, 'x': anchor, 'y': ground - 330, 'radius': 760,
                         'keys': [{'t': 0.0, 'intensity': 0.30}, {'t': t_arrive, 'intensity': 0.58},
                                  {'t': dur, 'intensity': 0.86}]}
        props += [
            {'type': 'wall', 'x': anchor, 'y': ground, 'w': 420, 'h': 1060,
             'color': '#14161d', 'edge': '#242833'},
            {'type': 'door', 'x': anchor, 'y': ground, 'w': 172, 'h': 480, 'frame': '#171922',
             'color': '#04040a', 'light': accent,
             'keys': [{'t': 0.0, 'open': 0.03, 'glow': 0.28},
                      {'t': t_arrive * .8, 'open': 0.05, 'glow': 0.45},
                      {'t': dur - 1.4, 'open': 0.32, 'glow': 0.95}, {'t': dur, 'open': 0.44, 'glow': 1.0}]},
            # the scale rides above the walk lane, out of the figure's way
            {'type': 'box', 'id': 'load', 'x': x0 + 60, 'y': ground - 300, 'w': 150, 'h': 112,
             'color': '#101218', 'edge': '#cfd2db', 'label': 'DEBT', 'size': 24,
             'attach': {'limb': 'handN', 't0': 0.0, 't1': dur, 'dx': 30, 'dy': 118}},
            {'type': 'scale', 'x': anchor - 420, 'y': head_top - 40, 'h': 380,
             'color': '#e8e8ee', 'labelA': lA, 'labelB': lB, 'labelColor': '#8b90a0',
             'keys': [{'t': 0.0, 'tilt': 0.0}, {'t': t_arrive * .6, 'tilt': 0.10},
                      {'t': dur - 1.0, 'tilt': 0.32}]},
        ]
    elif a['id'] == 'journey':
        spec['light'] = {'color': accent, 'x': anchor - 200, 'y': ground - 200, 'radius': 1000,
                         'keys': [{'t': 0.0, 'intensity': 0.20}, {'t': dur, 'intensity': 0.40}]}
        props += [
            {'type': 'flag', 'x': anchor + 260, 'y': ground, 'h': 560, 'color': '#e8e8ee',
             'accent': accent, 'keys': [{'t': 0.0, 'wave': 0.0}, {'t': dur, 'wave': 6.0}]},
            {'type': 'blocks', 'x': anchor - 520, 'y': head_top - 120, 'size': 24, 'color': '#d7d9e2',
             'items': [{'x': 0, 'y': 0, 'w': 156, 'h': 62, 'label': lA, 'color': '#0c0d12'},
                       {'x': 0, 'y': -96, 'w': 176, 'h': 62, 'label': lB, 'color': '#0c0d12'}]},
        ]
    elif a['id'] == 'decline':
        spec['light'] = {'color': '#ff5a3c', 'x': anchor - 300, 'y': ground - 420, 'radius': 780,
                         'keys': [{'t': 0.0, 'intensity': 0.14}, {'t': dur - 2, 'intensity': 0.38},
                                  {'t': dur, 'intensity': 0.28}]}
        props += [
            {'type': 'chart', 'x': anchor - 240, 'y': head_top - 30, 'w': 620, 'h': 400,
             'color': '#dcdce4', 'drop': '#ff3b30',
             'points': [[0.00, 0.80], [0.07, 0.92], [0.14, 0.74], [0.22, 0.84], [0.30, 0.66],
                        [0.38, 0.76], [0.46, 0.58], [0.54, 0.66], [0.62, 0.48], [0.70, 0.54],
                        [0.78, 0.34], [0.86, 0.40], [0.93, 0.16], [1.00, 0.05]],
             'labels': [[lA, 0.02, 1.06, '#ffffff'], [lB, 0.02, 0.94, accent]],
             'keys': [{'t': 0.0, 'reveal': 0.0}, {'t': 1.2, 'reveal': 0.22},
                      {'t': dur - 0.6, 'reveal': 1.0}]},
            {'type': 'blocks', 'x': anchor + 90, 'y': head_top - 60, 'size': 26, 'color': '#e8e8ee',
             'items': [{'x': 0, 'y': 0, 'w': 150, 'h': 66, 'label': 'FAIL', 'color': '#0b0c11', 'drop': 6},
                       {'x': -16, 'y': -110, 'w': 150, 'h': 66, 'label': 'FAIL', 'color': '#0b0c11', 'drop': 12}],
             'keys': [{'t': 0.0, 'fall': 0.0}, {'t': dur, 'fall': 1.0}]},
        ]
    elif a['id'] == 'effort':
        spec['light'] = {'color': accent, 'x': anchor, 'y': ground - 500, 'radius': 860,
                         'keys': [{'t': 0.0, 'intensity': 0.22}, {'t': dur, 'intensity': 0.64}]}
        props += [
            {'type': 'stairs', 'x': anchor + 120, 'y': ground, 'n': 5, 'sw': 100, 'sh': 74,
             'color': '#12141b', 'edge': '#262a35', 'glow': accent,
             'keys': [{'t': 0.0, 'lit': 0.0}, {'t': dur - 0.4, 'lit': 1.0}]},
            {'type': 'flag', 'x': anchor + 600, 'y': ground - 5 * 74, 'h': 420, 'color': '#e8e8ee',
             'accent': accent, 'keys': [{'t': 0.0, 'wave': 0.0}, {'t': dur, 'wave': 6.0}]},
        ]
    else:  # weight
        spec['light'] = {'color': accent, 'x': anchor, 'y': ground - 400, 'radius': 900,
                         'keys': [{'t': 0.0, 'intensity': 0.24}, {'t': dur, 'intensity': 0.55}]}
        props += [
            {'type': 'scale', 'x': anchor, 'y': head_top - 60, 'h': 620, 'color': '#e8e8ee',
             'labelA': lA, 'labelB': lB, 'labelColor': '#8b90a0',
             'keys': [{'t': 0.0, 'tilt': 0.0}, {'t': 2.0, 'tilt': 0.06},
                      {'t': dur - 1.0, 'tilt': 0.30}]},
            {'type': 'blocks', 'x': anchor - 640, 'y': head_top - 120, 'size': 22, 'color': '#d7d9e2',
             'items': [{'x': 0, 'y': 0, 'w': 128, 'h': 54, 'label': 'SAID', 'color': '#0c0d12'},
                       {'x': 0, 'y': -80, 'w': 128, 'h': 54, 'label': 'DID', 'color': '#0c0d12'}]},
        ]
    spec['props'] = props
    if a['id'] == 'choice':
        spec['figure']['ik'] = [
            {'limb': 'handF', 'target': (anchor - 96, ground - 300),
             't0': t_arrive + 0.55, 't1': dur, 'pole': -1.0},
        ]
    return spec


def main():
    import sys
    print(json.dumps(compose(' '.join(sys.argv[1:]) or 'the cost of waiting'), indent=1))


if __name__ == '__main__':
    main()
