import json, sys
sys.path.insert(0, '/downloads/vs-studio/scene')
import render, scene_lib, rig

def build(scale, cy, drop=('chart', 'scale', 'blocks'), out=None):
    spec = scene_lib.compose('debt', duration=8.0, watermark='THE LONG GAME')
    spec['props'] = [p for p in spec['props'] if p['type'] not in drop]
    spec['figure']['scale'] = scale
    # the carried load is the metaphor in a debt clip: a box the figure grips at
    # the near top corner. Its size, the grip offset and the arm's hold point are
    # all fractions of the figure's height, taken from the carry scene that was
    # tuned by hand at H=519, so a change of character size cannot leave the box
    # hanging in the air or swallowing the torso.
    H = 440.0 * scale
    ref = 440.0 * 1.18
    k = H / ref
    spec['props'].append(dict(type='box', id='load', x=0, y=0,
                              w=150 * k, h=112 * k, color='#101218', edge='#cfd2db',
                              
                              shadow=True,
                              attach=dict(limb='handN', t0=0.0, t1=8.0, dx=0.0, dy=6 * k + 112 * k,  # the rect is drawn above its anchor, so the grip sits on the top edge when the anchor is a box-height down
                                          anchor='corner')))
    spec['figure']['ik'] = [dict(limb='handN', t0=0.35, t1=8.0,
                                 rel=[58 * k + 0.10 * H, -300 * k], pole=-1.0)]
    for k in spec['camera']['keys']:
        k['cy'] = cy
    spec['caption'] = dict(spec['caption'], text='')
    spec['watermark'] = dict(spec['watermark'], text='')
    spec['text'] = {'safe': 'shorts',
                    'header': {'text': 'THE LONG GAME', 'size': 26, 'tracking': 7},
                    'items': [
                        {'role': 'beat', 't0': 0.4, 't1': 3.2,
                         'line': 'Every debt arrives before you do'},
                        {'role': 'event', 'event': 'figure1.footfall', 'after': 4.4,
                         'word': 'again'}]}
    if out:
        json.dump(spec, open(out, 'w'), indent=1)
    return spec

def check(spec, step=2):
    S = render.Scene(spec)
    bad = {}
    for f in range(0, int(spec['duration'] * spec['fps']), step):
        t = f / spec['fps']
        J = S.figure_joints(spec['figure'], t)
        hard, dg = S.validate_frame(t, J)
        for h in hard:
            bad.setdefault(h.split(':')[0], []).append(f)
    return S, bad

if __name__ == '__main__':
    for scale, cy in [(1.18, 1470), (1.40, 1450), (1.53, 1435)]:
        spec = build(scale, cy)
        S, bad = check(spec)
        fb = S.figure_box(S.figure_joints(spec['figure'], 2.0))
        print('scale %.2f cy %d  figure y %.0f..%.0f (h %.0f = %.0f%%)  hard %s'
              % (scale, cy, fb[1], fb[3], fb[3] - fb[1],
                 100 * (fb[3] - fb[1]) / 1920, {k: len(v) for k, v in bad.items()} or 'none'))
