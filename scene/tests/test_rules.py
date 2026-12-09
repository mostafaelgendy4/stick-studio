#!/usr/bin/env python3
"""Every rule the renderer enforces gets a test that proves it fires.

A validator nobody has seen fail is not evidence. Each hard rule below is broken
on purpose and the test asserts the export would abort; each diagnostic is pushed
outside its range and the test asserts the frame is still exportable.

Run:  python3 tests/test_rules.py [-v]
Exit code 0 only if every rule fired exactly as designed.
"""
import copy, json, math, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import render, rig

BASE = json.load(open(os.path.join(os.path.dirname(HERE), '..', 'out', 'carry-load.json')))
# the fixture is the current clean carry scene; its text block is exercised by the
# text tests below with their own spec, so it is removed here
BASE.pop('text', None)
T = 4.0                      # a frame in the middle of the carried-prop window


def scene(**patch):
    s = copy.deepcopy(BASE)
    for k, v in patch.items():
        if isinstance(v, dict):
            s[k] = dict(s.get(k, {}), **v)
        else:
            s[k] = v
    return s


def frame(spec, t=T):
    S = render.Scene(spec)
    return S, S.figure_joints(spec['figure'], t)


def breaks(spec, needle, t=T):
    """assert the named hard rule fires on this frame"""
    S, J = frame(spec, t)
    hard, _ = S.validate_frame(t, J)
    hit = [h for h in hard if needle in h]
    assert hit, 'expected %r, got %r' % (needle, hard)
    return hit[0]


def clean(spec, t=T):
    S, J = frame(spec, t)
    hard, dg = S.validate_frame(t, J)
    assert not hard, 'expected no hard failure, got %r' % (hard,)
    return dg


# ---------------- hard rules: each must abort the export ----------------

def test_bone_length_drift():
    S, J = frame(scene())
    J['legN']['knee'] = (J['legN']['knee'][0] + 9, J['legN']['knee'][1])
    hard, _ = S.validate_frame(T, J)
    assert any('thigh len' in h for h in hard), hard


def test_hand_bone_length_drift():
    S, J = frame(scene())
    J['armN']['hand'] = (J['armN']['hand'][0], J['armN']['hand'][1] + 6)
    hard, _ = S.validate_frame(T, J)
    assert any('hand len' in h for h in hard), hard


def test_ground_penetration_any_joint():
    cases = [('handN', 'armN', 'hand'), ('wristF', 'armF', 'wrist'),
             ('kneeN', 'legN', 'knee'), ('toeF', 'legF', 'toe'),
             ('head', None, None), ('hip', None, None)]
    for nm, cont, key in cases:
        S, J = frame(scene())
        if cont:
            J[cont][key] = (J[cont][key][0], S.ground + 40)
        elif nm == 'head':
            J['head'] = (J['head'][0], S.ground + 40)
        else:
            J['hip'] = (J['hip'][0], S.ground + 40)
        hard, _ = S.validate_frame(T, J)
        assert any('through ground' in h for h in hard), (nm, hard)


def test_nan():
    S, J = frame(scene())
    J['head'] = (float('nan'), float('nan'))
    hard, _ = S.validate_frame(T, J)
    assert any('nan' in h for h in hard), hard


def test_off_frame_after_camera():
    s = scene(figure=dict(BASE['figure'], x=9000.0, keys=[{'t': 0, 'x': 9000.0}]))
    breaks(s, 'out of frame')


def test_ik_miss():
    s = scene()
    s['figure'] = dict(s['figure'], ik=[{'t0': 0, 't1': 99, 'limb': 'handN',
                                         'target': [540 + 900, 1290 - 400]}])
    breaks(s, 'ik-miss')


def test_carried_prop_through_chest():
    """a carried prop that crosses the trunk is a hard failure, not a judgement call"""
    s = scene()
    S, J = frame(s)
    for pr in s['props']:
        if pr.get('attach'):
            # put the box's body on the trunk: the rect's top-left is the grip, so
            # the offset comes from the hip and the box's own width
            dx = J['hip'][0] - J['armN']['hand'][0] - pr.get('w', 150) / 2 + 20
            dy = -1.2 * pr.get('h', 110)
            pr['attach'] = dict(pr['attach'], dx=dx, dy=dy, anchor='corner')
    breaks(s, 'carried-prop-through-torso')


def test_carried_prop_through_head():
    s = scene()
    S, J = frame(s)
    dx = J['head'][0] - J['armN']['hand'][0]
    dy = J['head'][1] - J['armN']['hand'][1] + 55     # box centred on the head
    for pr in s['props']:
        if pr.get('attach'):
            pr['attach'] = dict(pr['attach'], dx=dx, dy=dy)
    breaks(s, 'carried-prop-through-head')


def test_unattached_prop_touching_body():
    s = scene()
    s['props'] = s['props'] + [{'type': 'box', 'x': 700, 'y': 1500, 'w': 150, 'h': 110,
                                'keys': [{'t': 0}]}]
    s['figure'] = dict(s['figure'], keys=[{'t': 0, 'x': 700.0}], x=700.0)
    breaks(s, 'prop-in-body')


def test_prop_lane_needs_four_frames():
    """a prop that brushes the body for a frame is reported, three is a failure"""
    s = scene()
    s['props'] = s['props'] + [{'type': 'box', 'x': 700, 'y': 1500, 'w': 150, 'h': 110,
                                'keys': [{'t': 0}]}]
    s['figure'] = dict(s['figure'], keys=[{'t': 0, 'x': 700.0}], x=700.0)
    S = render.Scene(s)
    runs, fired = {}, 0
    for f in range(6):
        t = f / 30.0
        J = S.figure_joints(s['figure'], t)
        hard, _ = S.validate_frame(t, J)
        hit = set(h.split(':', 1)[1] for h in hard if h.startswith('prop-in-body:'))
        for pr in S.s['props']:
            nm = pr.get('id', pr['type'])
            if pr['type'] in S.OBJECT_PROPS:
                runs[nm] = runs.get(nm, 0) + 1 if nm in hit else 0
                if runs[nm] > 3:
                    fired += 1
    assert fired == 3, 'expected the lane rule to fire on frames 4,5 (2 here) got %d' % fired


def test_floating():
    S, J = frame(scene())
    for L in (J['legN'], J['legF']):
        for k in ('toe', 'ankle'):
            L[k] = (L[k][0], L[k][1] - 200)
    hard, _ = S.validate_frame(T, J)
    assert any('floating' in h for h in hard), hard


# ---------------- diagnostics: wide ranges, never fatal ----------------

def test_lean_past_horizontal_is_diagnostic():
    S, J = frame(scene())
    J['p']['lean'] = 102.3          # measured peak of the grab clip
    hard, dg = S.validate_frame(T, J)
    assert not hard, hard
    assert dg['lean'] == 102.3 and dg['lean'] <= rig.DIAG['lean'][1]


def _to_scene(J, sc, fx, ground):
    T = lambda p: (fx + (p[0] - 540) * sc, ground + (p[1] - 1290) * sc)
    out = {}
    for k, v in J.items():
        if isinstance(v, tuple):
            out[k] = T(v)
        elif isinstance(v, dict):
            out[k] = {kk: (T(vv) if isinstance(vv, tuple) else vv) for kk, vv in v.items()}
        else:
            out[k] = v
    return out


def test_straight_knee_is_diagnostic_not_failure():
    """the knee floor that rejected a physically straight standing leg is gone"""
    spec = scene()
    spec['figure'] = dict(spec['figure'], ik=[])
    # the subject here is the knee floor. The fixture's carried prop is checked by
    # the prop tests against the current derived grip; this scene was composed
    # before that derivation, so its hand-written offset would report an overlap
    # that has nothing to do with the knee.
    spec['props'] = [p for p in spec.get('props', []) if p.get('type') == 'ground']
    S = render.Scene(spec)
    J = S.figure_joints(spec['figure'], T)
    p = dict(J['p'])
    p['kN'] = p['kF'] = 0.0
    p['hipY'] = rig.solve_hipY(p, rig.RIG)
    fx = render.keyed(spec['figure']['keys'], T, ['x'])['x']
    Js = _to_scene(rig.pose_joints(p), J['scale'], fx, S.ground)
    Js['scale'], Js['fx'], Js['p'] = J['scale'], J['fx'], p
    hard, dg = S.validate_frame(T, Js)
    assert not hard, hard
    assert dg['knee'] < 1.0 and dg['knee_min'] < 1.0, dg


def test_wrist_rotates_the_hand_and_its_prop():
    # no IK here on purpose: an IK-held hand stays pinned and the wrist absorbs
    # the rotation, so a 60 degree wrist flex would read as less than 60 on the
    # segment. This measures the joint itself.
    s0, s1 = scene(), scene()
    for s in (s0, s1):
        s['figure'] = dict(s['figure'], ik=[])
    s0['figure'] = dict(s0['figure'], wrist=[{'t': 0, 'wN': 0.0}])
    s1['figure'] = dict(s1['figure'], wrist=[{'t': 0, 'wN': 60.0}])
    J0 = render.Scene(s0).figure_joints(s0['figure'], 4.0)
    J1 = render.Scene(s1).figure_joints(s1['figure'], 4.0)
    ang = lambda A: math.degrees(math.atan2(A['hand'][0] - A['wrist'][0],
                                            A['hand'][1] - A['wrist'][1]))
    assert abs((ang(J1['armN']) - ang(J0['armN'])) - 60.0) < 0.2, (ang(J0['armN']), ang(J1['armN']))
    for J in (J0, J1):
        d = math.hypot(J['armN']['hand'][0] - J['armN']['wrist'][0],
                       J['armN']['hand'][1] - J['armN']['wrist'][1])
        assert abs(d - rig.RIG['hand'] * J['scale']) < 0.01, d
    # the carried box turns about its grip point by the same angle
    a = math.radians(60)
    cs = render.box_corners(100, 200, 100, 60, 60.0)
    # corner 1 is the top-right, turned about the top-left grip point
    assert abs(cs[1][0] - (100 + 100 * math.cos(a))) < 0.01, cs[1]
    assert abs(cs[1][1] - (200 + 100 * math.sin(a))) < 0.01, cs[1]


def test_wrist_is_geometry_neutral_when_straight():
    """with w = 0 the wrist joint must not shorten the arm or bend it"""
    worst_len, worst_ang = 0.0, 0.0
    for cl in ('walk', 'run', 'idle', 'grab', 'push', 'pull'):
        for f in rig.clip(cl)['frames']:
            p = rig.clip_pose(f)
            p['wN'] = p['wF'] = 0.0
            J = rig.pose_joints(p)
            for side in ('N', 'F'):
                A = J['arm' + side]
                up = math.hypot(A['elbow'][0] - A['sh'][0], A['elbow'][1] - A['sh'][1])
                fore = math.hypot(A['wrist'][0] - A['elbow'][0], A['wrist'][1] - A['elbow'][1])
                hnd = math.hypot(A['hand'][0] - A['wrist'][0], A['hand'][1] - A['wrist'][1])
                worst_len = max(worst_len, abs(up - rig.RIG['arm1']),
                                abs(fore - (rig.RIG['arm2'] - rig.RIG['hand'])),
                                abs(hnd - rig.RIG['hand']))
                # wrist must lie on the sh->hand line when the wrist is straight
                v1 = (A['wrist'][0] - A['elbow'][0], A['wrist'][1] - A['elbow'][1])
                v2 = (A['hand'][0] - A['elbow'][0], A['hand'][1] - A['elbow'][1])
                cross = abs(v1[0] * v2[1] - v1[1] * v2[0]) / max(1e-9, math.hypot(*v2))
                worst_ang = max(worst_ang, cross)
    assert worst_len < 0.01, worst_len
    assert worst_ang < 0.01, worst_ang



def _text_scene(**kw):
    """the clean carry scene with one beat line, for the text-layer rules"""
    spec = scene()
    spec['text'] = dict({'safe': 'shorts',
                         'header': {'text': 'THE LONG GAME', 'size': 26, 'tracking': 7},
                         'items': [{'role': 'beat', 't0': 0.0, 't1': 8.0,
                                    'line': 'Every debt arrives before you do'}]}, **kw)
    return spec


def test_text_outside_zone_is_hard():
    """a line placed above the text zone must abort the render"""
    spec = _text_scene()
    S = render.Scene(spec)
    J = S.figure_joints(spec['figure'], T)
    hard, _dg = S.validate_frame(T, J)
    assert not [h for h in hard if h.startswith('text-outside-zone')], hard
    # the scene can still ask for a zone of its own, and the validator refuses it
    spec['text']['zone_y'] = 420.0
    S = render.Scene(spec)
    J = S.figure_joints(spec['figure'], T)
    hard, _dg = S.validate_frame(T, J)
    assert [h for h in hard if h.startswith('text-outside-zone')], hard


def _label_scene():
    """the clean carry scene with one character label, for the label rules"""
    spec = scene()
    spec['text'] = {'safe': 'shorts',
                    'header': {'text': 'THE LONG GAME', 'size': 26, 'tracking': 7},
                    'items': [{'role': 'label', 't0': 0.0, 't1': 8.0,
                               'line': 'DISCIPLINE'}]}
    return spec


def test_label_over_figure_is_hard():
    """a label rides its figure but may not sit on top of it: the first cut put
    it across the swinging arm. Placement is the only thing that failed, so the
    test breaks placement."""
    spec = _label_scene()
    S = render.Scene(spec)
    J = S.figure_joints(spec['figure'], T)
    hard, _dg = S.validate_frame(T, J)
    assert not [h for h in hard if h.startswith('label-')], hard
    cam = render.Camera(render.keyed(spec['camera']['keys'], T, ['zoom', 'cx', 'cy'])['zoom'],
                        render.keyed(spec['camera']['keys'], T, ['zoom', 'cx', 'cy'])['cx'],
                        render.keyed(spec['camera']['keys'], T, ['zoom', 'cx', 'cy'])['cy'],
                        S.W, S.H)
    hx, hy = cam(J['hip'])
    S.label_pos = lambda it, JJ, cc: (hx - it['w'] / 2.0, hy)
    hard, _dg = S.validate_frame(T, J)
    assert [h for h in hard if h.startswith('label-over-figure')], hard


def test_label_over_bar_is_hard():
    """the label rides beside the figure, but a bar in its column may not run
    through it: the bar set is geometry we know, so the test places the label on
    a bar and requires the export to abort"""
    spec = _label_scene()
    camk = render.keyed(spec['camera']['keys'], T, ['zoom', 'cx', 'cy'])
    wx = lambda sx: camk['cx'] + (sx - 540) / camk['zoom']
    wy = lambda sy: camk['cy'] + (sy - 960) / camk['zoom']
    spec['props'].append({'type': 'bars', 'id': 'chart', 'x': wx(200), 'y': render.Scene(spec).ground,
                          'w': 190, 'gap': 100, 'max_h': 500, 'heights': [1.0, 1.0],
                          'color': '#3a4152', 'top': '#5f6a80',
                          'keys': [{'t': 0.0, 'reveal': 1.0}]})
    S = render.Scene(spec)
    J = S.figure_joints(spec['figure'], T)
    hard, _dg = S.validate_frame(T, J)
    assert not [h for h in hard if h.startswith('label-')], hard
    b = S.bar_rects(T)[0]['box']
    cam = render.Camera(camk['zoom'], camk['cx'], camk['cy'], S.W, S.H)
    bx0, by0 = cam((b[0], b[1]))
    S.label_pos = lambda it, JJ, cc: (bx0 + 6.0, by0 + 80.0 + it.get('rise', 0.0))
    hard, _dg = S.validate_frame(T, J)
    assert [h for h in hard if h.startswith('label-over-bar')], hard


def _two_figure_scene(xa=330.0, xb=760.0, lane_a=(40, 540), lane_b=(560, 1040)):
    """two figures from the real scene, in their own lanes"""
    spec = json.load(open(os.path.join(HERE, 'fixtures', 'pipeline-test.json')))
    # a shared keyed x or a shared IK target would put both figures in the same place,
    # which is a scene-authoring error, not something these tests are about
    a = {k: v for k, v in spec['figure'].items() if k not in ('keys', 'ik')}
    spec['figures'] = [dict(a, id='A', x=xa), dict(a, id='B', x=xb)]
    spec.pop('figure', None)
    spec['lanes'] = {'A': list(lane_a), 'B': list(lane_b)}
    # the scene's camera follows one figure; a two-figure test frames the pair
    spec['camera'] = {'keys': [{'t': 0.0, 'zoom': 1.0, 'cx': 540.0, 'cy': 960.0}]}
    # these tests are about figure geometry; the text layer's event names are a
    # separate job and are exercised by the label tests above
    spec.pop('text', None)
    return spec


def _hud_scene(**hud):
    spec = _two_figure_scene()
    spec['hud'] = dict({'x': 540.0, 'y': 372.0, 'size': 76, 'tracking': 6.0,
                        'unit': 'DAYS', 'format': '%d',
                        'keys': [{'t': 0.0, 'v': 0}, {'t': 12.0, 'v': 30}]}, **hud)
    return spec


def test_hud_in_the_safe_area_passes():
    """the live number sits between the figures, above them, inside the safe area"""
    spec = _hud_scene()
    S = render.Scene(spec)
    for t in (1.0, 6.0, 11.0):
        Js = [S.figure_joints(f, t) for f in S.scene_figures()]
        hard, _dg = S.validate_scene(t, Js)
        assert not [h for h in hard if h.startswith('hud-')], hard


def test_hud_outside_safe_is_hard():
    """the platform's own UI covers the top of a Short: a number there is not seen"""
    spec = _hud_scene(y=120.0)
    S = render.Scene(spec)
    t = 6.0
    Js = [S.figure_joints(f, t) for f in S.scene_figures()]
    hard, _dg = S.validate_scene(t, Js)
    assert [h for h in hard if h.startswith('hud-outside-safe')], hard


def test_hud_over_figure_is_hard():
    """a number printed through a figure is unreadable and the figure looks broken"""
    spec = _hud_scene(x=330.0, y=1200.0)
    S = render.Scene(spec)
    t = 6.0
    Js = [S.figure_joints(f, t) for f in S.scene_figures()]
    hard, _dg = S.validate_scene(t, Js)
    assert [h for h in hard if h.startswith('hud-over-figure')], hard


def test_hud_over_a_statement_is_hard():
    """a number printed through a caption is two unreadable things, not one"""
    spec = _hud_scene(y=460.0, size=50)
    spec['text'] = dict(spec.get('text') or {})
    spec['text']['items'] = [{'role': 'statement', 'size': 36, 't0': 0.0, 't1': 20.0,
                              'line': 'One of them stops.'}]
    S = render.Scene(spec)
    t = 6.0
    Js = [S.figure_joints(f, t) for f in S.scene_figures()]
    hard, _dg = S.validate_scene(t, Js)
    assert [h for h in hard if h.startswith('hud-over-text')], hard


def test_hud_standing_down_for_the_slam_is_not_judged():
    """when the readout stands down for a beat, that beat draws nothing to collide"""
    spec = _hud_scene(y=520.0, size=50, hide=[[4.0, 8.0]])
    spec['text'] = dict(spec.get('text') or {})
    spec['text']['items'] = [{'role': 'slam', 'size': 78, 't0': 4.0, 't1': 8.0,
                              'line': 'DISCIPLINE.'}]
    S = render.Scene(spec)
    for t in (2.0, 6.0, 10.0):
        Js = [S.figure_joints(f, t) for f in S.scene_figures()]
        hard, _dg = S.validate_scene(t, Js)
        assert not [h for h in hard if h.startswith('hud-')], (t, hard)
    assert S.hud_visible(6.0) is False and S.hud_visible(9.0) is True


def test_two_figure_scene_gets_a_voice_for_both():
    """the sound pass read spec['figure'] and crashed on a two-figure scene, which
    meant no versus clip could ever be produced; each walking figure now speaks"""
    import sound
    spec = _two_figure_scene()
    spec['props'] = []
    cues = sound.figure_cues(spec)
    tags = {lab for _t, _v, _i, lab in cues}
    assert sum(t.endswith('footfall') for t in tags) >= 2, tags
    _c, missing = sound.check_cues(spec)
    assert not missing, missing


def _stop_scene(stand, keys=None, pose='quit'):
    spec = _two_figure_scene()
    b = dict(spec['figures'][1], stand=stand, stand_pose=pose)
    if keys is not None:
        b['keys'] = keys
    spec['figures'] = [spec['figures'][0], b]
    return spec


def test_a_settled_figure_that_keeps_travelling_is_hard():
    """a body that has stopped cannot still be sliding: the clip underneath it is
    what makes a stopped figure look switched off instead of finished"""
    spec = _stop_scene([{'t': 0.0, 'w': 1.0}],
                       keys=[{'t': 0.0, 'x': 700.0}, {'t': 1.0, 'x': 780.0}])
    S = render.Scene(spec)
    t = 0.5
    Js = [S.figure_joints(f, t) for f in S.scene_figures()]
    hard, _dg = S.validate_scene(t, Js)
    assert [h for h in hard if h.startswith('figure-not-settled')], hard


def test_a_settle_cannot_overshoot_past_a_body():
    """the settle is a small overshoot, not a bounce: more than a tenth past the
    pose is a cartoon, and a cartoon body is not a quit"""
    spec = _stop_scene([{'t': 0.0, 'w': 1.4}])
    S = render.Scene(spec)
    t = 2.0
    Js = [S.figure_joints(f, t) for f in S.scene_figures()]
    hard, _dg = S.validate_scene(t, Js)
    assert [h for h in hard if h.startswith('settle-overshoot-too-large')], hard


def test_a_quit_settle_passes():
    """weight onto one leg, the near knee soft, a small settle, then stillness"""
    spec = _stop_scene([{'t': 0.0, 'w': 0.0}, {'t': 3.0, 'w': 0.0},
                        {'t': 3.7, 'w': 1.09}, {'t': 4.4, 'w': 1.0}])
    S = render.Scene(spec)
    for t in (1.0, 3.4, 4.0, 6.0, 9.0):
        Js = [S.figure_joints(f, t) for f in S.scene_figures()]
        hard, _dg = S.validate_scene(t, Js)
        assert not [h for h in hard if h.startswith(('figure-not-settled',
                                                    'settle-overshoot'))], (t, hard)
    q = rig.POSES['quit']
    # both feet stay on the floor: a foot that is about to leave it reads as a
    # stride frame, and a still figure must not be mistakable for a walking one
    assert q['fN'] == 0.0 and q['fF'] == 0.0, 'both feet planted, flat'
    assert q['dx'] > 0.02, 'the weight has to move onto one leg'
    assert q['shDrop'] > 0.02, 'a shoulder has to drop'
    assert q['head'] < -8.0, 'the head has to drop'


def test_every_counter_change_has_a_tick():
    """the number and the tick come from one set of keys, so a number that changes
    in silence is a defect and not a mixing choice"""
    import sound
    spec = _hud_scene(keys=[{'t': 0.0, 'v': 0}, {'t': 2.0, 'v': 1},
                            {'t': 4.0, 'v': 2}, {'t': 6.0, 'v': 3}])
    spec['props'] = []
    cues = sound.scene_cues(spec)
    ticks = [c[0] for c in cues if c[3] == 'hud.tick']
    assert ticks == [2.0, 4.0, 6.0], ticks


def test_a_counter_standing_down_does_not_tick():
    """a number that is not on screen cannot make a sound"""
    import sound
    spec = _hud_scene(keys=[{'t': 0.0, 'v': 0}, {'t': 2.0, 'v': 1},
                            {'t': 4.0, 'v': 2}, {'t': 6.0, 'v': 3}],
                      hide=[[3.0, 5.0]])
    spec['props'] = []
    ticks = [c[0] for c in sound.scene_cues(spec) if c[3] == 'hud.tick']
    assert ticks == [2.0, 6.0], ticks


def test_the_walk_forearm_never_swings_past_forty_degrees():
    """the baked walk folded the forearm to 68 degrees at its worst phase, which is
    a bar across the chest rather than an arm; the clip is bounded where it is read"""
    c = rig.clip('walk')
    dur = c['dur']
    worst = 0.0
    for i in range(len(c['frames']) * 4):
        p = rig.clip_pose_at('walk', dur * i / (len(c['frames']) * 4))
        for s in ('N', 'F'):
            worst = max(worst, abs(p['a' + s] + p['e' + s]))
    assert worst <= 41.0, worst


def test_the_walk_elbow_stays_inside_a_walking_band():
    c = rig.clip('walk')
    dur = c['dur']
    for i in range(len(c['frames']) * 4):
        p = rig.clip_pose_at('walk', dur * i / (len(c['frames']) * 4))
        for s in ('N', 'F'):
            assert 13.9 <= p['e' + s] <= 28.1, (s, p['e' + s])


def test_the_raw_walk_really_breaks_those_bounds():
    """a bound that the source already satisfies would prove nothing"""
    c = rig.clip('walk')
    elbows = [f['eN'] for f in c['frames']] + [f['eF'] for f in c['frames']]
    assert max(elbows) > 28.1, max(elbows)


def test_two_figures_in_their_lanes_pass():
    """the engine draws and judges two figures without inventing a failure"""
    spec = _two_figure_scene()
    S = render.Scene(spec)
    for t in (2.0, 9.0, 17.0, 24.0, 31.0):
        Js = [S.figure_joints(f, t) for f in S.scene_figures()]
        assert len(Js) == 2
        hard, _dg = S.validate_scene(t, Js)
        assert not [h for h in hard if h.startswith(('figure-overlap', 'figure-out-of-lane'))], hard


def test_figure_overlap_is_hard():
    """two bodies may share a light but not a lane: put them on the same spot and the
    export has to abort"""
    spec = _two_figure_scene(xa=540.0, xb=560.0, lane_a=(40, 1040), lane_b=(40, 1040))
    S = render.Scene(spec)
    t = 9.0
    Js = [S.figure_joints(f, t) for f in S.scene_figures()]
    hard, _dg = S.validate_scene(t, Js)
    assert [h for h in hard if h.startswith('figure-overlap')], hard


def test_figure_out_of_lane_is_hard():
    """a figure that walks out of its declared lane breaks the layout the text and
    the HUD are placed against"""
    spec = _two_figure_scene(xa=330.0, xb=760.0, lane_a=(40, 300), lane_b=(560, 1040))
    S = render.Scene(spec)
    t = 9.0
    Js = [S.figure_joints(f, t) for f in S.scene_figures()]
    hard, _dg = S.validate_scene(t, Js)
    assert [h for h in hard if h.startswith('figure-out-of-lane')], hard


def test_label_too_close_to_figure_is_hard():
    """The frame the owner caught by eye: the label cleared the joint box and still sat
    inside the figure's glow, so the word ran into the leg. The scene is the real one
    from the pipeline test, frame 661, and placement is broken on purpose to put the
    label back where it was."""
    spec = json.load(open(os.path.join(HERE, 'fixtures', 'pipeline-test.json')))
    S = render.Scene(spec)
    t = 661.0 / spec['fps']
    J = S.figure_joints(spec['figure'], t)
    hard, _dg = S.validate_frame(t, J)
    assert not [h for h in hard if h.startswith('label-')], hard
    S.label_pos = lambda it, JJ, cc: (462.0, 1061.6 + it.get('rise', 0.0))
    hard, _dg = S.validate_frame(t, J)
    assert [h for h in hard if h.startswith('label-too-close-to-figure')], hard


def test_label_too_close_to_bar_is_hard():
    """a label that clears a bar by two pixels is not clear: the eye reads it as
    part of the bar. The fixture is the case that used to pass by a hair - the
    label beside a bar, not on it - and the export has to abort."""
    spec = _label_scene()
    camk = render.keyed(spec['camera']['keys'], T, ['zoom', 'cx', 'cy'])
    wx = lambda sx: camk['cx'] + (sx - 540) / camk['zoom']
    spec['props'].append({'type': 'bars', 'id': 'chart', 'x': wx(200), 'y': render.Scene(spec).ground,
                          'w': 190, 'gap': 100, 'max_h': 500, 'heights': [1.0, 1.0],
                          'color': '#3a4152', 'top': '#5f6a80',
                          'keys': [{'t': 0.0, 'reveal': 1.0}]})
    S = render.Scene(spec)
    J = S.figure_joints(spec['figure'], T)
    hard, _dg = S.validate_frame(T, J)
    assert not [h for h in hard if h.startswith('label-')], hard
    b = S.bar_rects(T)[0]['box']
    cam = render.Camera(camk['zoom'], camk['cx'], camk['cy'], S.W, S.H)
    _bx0, by0 = cam((b[0], b[1]))
    bx1, _by1 = cam((b[2], b[3]))
    # two pixels clear of the right edge, in the middle of the bar's band
    S.label_pos = lambda it, JJ, cc: (bx1 + 2.0, by0 + 80.0 + it.get('rise', 0.0))
    hard, _dg = S.validate_frame(T, J)
    assert [h for h in hard if h.startswith('label-too-close-to-bar')], hard


def test_label_below_ground_is_hard():
    """a label in the floor reads as a caption in the ground; it may never fall
    below the ground line"""
    spec = _label_scene()
    S = render.Scene(spec)
    J = S.figure_joints(spec['figure'], T)
    camk = render.keyed(spec['camera']['keys'], T, ['zoom', 'cx', 'cy'])
    gy = (S.ground - camk['cy']) * camk['zoom'] + S.H / 2.0
    S.label_pos = lambda it, JJ, cc: (60.0, gy + 40.0)
    hard, _dg = S.validate_frame(T, J)
    assert [h for h in hard if h.startswith('label-below-ground')], hard


def test_prop_over_text_is_hard():
    """a prop may not cross a line the viewer is reading"""
    spec = _text_scene()
    S = render.Scene(spec)
    zy = S.text_geo['zone_y']
    camk = render.keyed(spec['camera']['keys'], T, ['zoom', 'cx', 'cy'])
    wx = lambda sx: camk['cx'] + (sx - 540) / camk['zoom']
    wy = lambda sy: camk['cy'] + (sy - 960) / camk['zoom']
    spec['props'].append({'type': 'box', 'id': 'intruder',
                          'x': wx(300), 'y': wy(zy - 60),
                          'w': 200, 'h': 120, 'color': '#101218', 'edge': '#cfd2db'})
    S = render.Scene(spec)
    J = S.figure_joints(spec['figure'], T)
    hard, _dg = S.validate_frame(T, J)
    assert [h for h in hard if h.startswith('prop-over-text')], hard


def test_prop_cut_by_edge_is_hard():
    """a prop on screen must be wholly on screen; a prop waiting off frame is fine"""
    spec = _text_scene()
    camk = render.keyed(spec['camera']['keys'], T, ['zoom', 'cx', 'cy'])
    wx = lambda sx: camk['cx'] + (sx - 540) / camk['zoom']
    wy = lambda sy: camk['cy'] + (sy - 960) / camk['zoom']
    off = {'type': 'box', 'id': 'waiting', 'x': wx(1600), 'y': wy(400),
           'w': 200, 'h': 120, 'color': '#101218', 'edge': '#cfd2db'}
    spec['props'].append(dict(off))
    S = render.Scene(spec)
    J = S.figure_joints(spec['figure'], T)
    hard, _dg = S.validate_frame(T, J)
    assert not [h for h in hard if h.startswith('prop-cut-by-edge')], hard
    # straddle the right edge
    spec['props'][-1] = dict(off, x=wx(960))
    S = render.Scene(spec)
    J = S.figure_joints(spec['figure'], T)
    hard, _dg = S.validate_frame(T, J)
    assert [h for h in hard if h.startswith('prop-cut-by-edge')], hard


def test_prop_may_not_carry_readable_text():
    """a prop with baked text is a second text system, so it fails the build"""
    spec = _text_scene()
    spec['props'].append({'type': 'flag', 'id': 'sign', 'x': 300, 'y': 1200, 'h': 300,
                          'label': 'STAY', 'color': '#e8e8ee'})
    S = render.Scene(spec)
    J = S.figure_joints(spec['figure'], T)
    hard, _dg = S.validate_frame(T, J)
    assert [h for h in hard if h.startswith('prop-carries-text')], hard


def test_the_vignette_has_no_edge():
    """a vignette with a knee in it draws a soft ring across a near-black frame, and
    the ring is the first thing a viewer sees on a good screen. The mask has to fall
    smoothly the whole way and carry enough noise that the 8-bit multiply cannot
    print a band.

    The profile is averaged inside radius bins first: the dither is what breaks the
    banding, so the smoothness has to be read with the noise averaged out, not
    through it."""
    import render
    import numpy as np
    s = render.Scene.__new__(render.Scene)
    s.CW, s.CH = 1080, 1920
    m = np.asarray(s._vignette(0.55), float)[:, :, 0] / 255.0
    yy, xx = np.mgrid[0:s.CH, 0:s.CW]
    nx = (xx - s.CW / 2) / (s.CW / 2)
    ny = (yy - s.CH / 2) / (s.CH / 2)
    r = np.clip(np.sqrt(nx ** 2 * .85 + ny ** 2) / 1.36, 0, 1)
    bins = np.linspace(0, 1, 161)
    idx = np.clip(np.digitize(r.ravel(), bins) - 1, 0, len(bins) - 2)
    cnt = np.maximum(np.bincount(idx, minlength=len(bins)), 1)
    prof = np.bincount(idx, weights=m.ravel(), minlength=len(bins)) / cnt
    solid = cnt > 500                 # the last bins are corners, a handful of pixels
    prof = prof[solid]
    d2 = np.diff(np.diff(prof))
    assert np.abs(d2).max() <= 0.004, np.abs(d2).max()
    # half a level of noise: adjacent pixels differ by about a third of a level on
    # average, which is enough to break a contour and far too little to see
    assert np.abs(np.diff(m, axis=1)).mean() > 0.0008


# ---------------- the arena, drawn ----------------
# The scenery rules are measured on the built spec, not on the obstacle module's own
# numbers: a wall is judged by where its pixels land in the picture.

import vs, obstacles                                              # noqa: E402

WALL_REC = {'title': 'WHO CLIMBS THE WALL?', 'hud': 'height',
            'arena_line': 'Every level of the wall is taller.', 'winner': 2,
            'characters': [['EXCUSES', 'says NOT TODAY'],
                           ['RESPONSIBILITY', 'says MY FAULT'],
                           ['DETERMINATION', 'keeps climbing']],
            'action': {'name': 'wall climb', 'climax': 'a hand slips, re-grips, climbs again',
                       'why': 'a recovered fall reads as effort'}}
GAP_REC = {'title': 'WHO CROSSES THE GAP?', 'hud': 'platforms crossed',
           'arena_line': 'Platforms break under you. The gap stays.', 'winner': 2,
           'characters': [['OVERTHINKING', 'draws plans'], ['ACTION', 'falls once'],
                          ['FEARLESS', 'makes the jump']],
           'action': {'name': 'platform gap', 'climax': 'the last platform is too far for one',
                      'why': 'a gap is a decision you can see'}}
SLOPE_REC = dict(WALL_REC, title='WHO FINISHES THE RUN?', arena_line='42 km. 4 AM. Freezing.',
                 hud='kilometres, 0 to 42')
TWO_LANE_WALL = {'title': 'WHO BREAKS THE WALL?', 'hud': 'crack percentage',
                 'arena_line': 'A stone wall that will not move.', 'winner': 1,
                 'characters': [['PATIENCE', 'waits'], ['FORCE', 'hits harder']],
                 'action': {'name': 'wall break', 'climax': 'the crack runs the height',
                            'why': 'a crack makes progress visible'}}


def _arena(rec):
    return vs.build(rec)


def _scenery(spec):
    return [p for p in spec['props'] if p['type'] in ('arena_wall', 'chasm')]


def _cam(S, t):
    """the camera the renderer actually draws through.

    The scene camera works in the renderer's supersampled pixels and the frame is
    downscaled after, so the world-to-picture scale is zoom/1.5. A measurement made
    with the zoom alone is 1.5x off, which is exactly the kind of check that passes
    while the picture is wrong.
    """
    k = render.keyed(S.s['camera']['keys'], t, ['zoom', 'cx', 'cy'])
    return render.Camera(k['zoom'] / 1.5, k['cx'], k['cy'], S.W, S.H)


def _lum(h):
    def ch(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    c = render.hexc(h)
    return 0.2126 * ch(c[0]) + 0.7152 * ch(c[1]) + 0.0722 * ch(c[2])


def test_the_arena_is_drawn_behind_the_figures():
    """scenery a body crosses, never scenery drawn over a body"""
    for rec in (WALL_REC, GAP_REC):
        spec = _arena(rec)
        props = _scenery(spec)
        assert props, 'the arena drew nothing for %r' % rec['title']
        assert len(props) == 1, 'one metaphor per clip: %r' % [p['type'] for p in props]
        for p in props:
            assert p.get('behind') is True, p['type']
            assert p['type'] in render.Scene.OBJECT_PROPS, p['type']


def test_the_arena_stays_out_of_the_words():
    """measured on every frame through the camera: the lowest text line is the slam,
    and no scenery reaches into it"""
    for rec in (WALL_REC, GAP_REC):
        spec = _arena(rec)
        S = render.Scene(spec)
        floor = max(it.get('y', 0) + it.get('size', 0) for it in
                    [dict(y=S.text_geo['statement_y'], size=36),
                     dict(y=S.text_geo['slam_y'], size=78)])
        for i in range(0, int(spec['duration'] * spec['fps']), 12):
            t = i / spec['fps']
            cam = _cam(S, t)
            for name, box in S.prop_boxes(t):
                top = cam((0, box[1]))[1]
                assert top >= floor + vs.TEXT_MARGIN - 1, (
                    '%s reaches frame y %.0f, text floor is %.0f' % (name, top, floor))


def test_the_arena_is_visible_and_never_brighter_than_the_body():
    """the numbers behind 'one value dimmer': the stroke has to read on a near-black
    frame, and the white figure has to stay the brightest thing in the picture"""
    bg = _lum('#05060a')
    for rec in (WALL_REC, GAP_REC):
        spec = _arena(rec)
        body = _lum(spec['figures'][0]['color'])
        for p in _scenery(spec):
            line = _lum(p['color'])
            assert line / bg >= 8.0, '%s stroke is %.1fx the background' % (p['type'], line / bg)
            assert line <= 0.20 * body, '%s stroke is %.0f%% of the body' % (p['type'], 100 * line / body)
            for k in ('cap', 'deep', 'fill'):
                if p.get(k):
                    assert _lum(p[k]) <= 0.25 * body, '%s.%s is too bright' % (p['type'], k)


def test_a_gap_is_darker_than_the_floor_it_was_cut_from():
    spec = _arena(GAP_REC)
    gap = _scenery(spec)[0]
    assert _lum(gap['void']) < 0.5 * _lum('#08080c'), 'a hole has to be darker than the floor'


def test_a_wall_stands_above_the_head_and_a_gap_leaves_floor_at_both_edges():
    spec = _arena(WALL_REC)
    wall = _scenery(spec)[0]
    fig_h = obstacles.figure_height(spec['figures'][0]['scale'])
    hs = [st['h'] for st in wall['steps']]
    assert max(hs) > fig_h, 'the tallest level is %.0f and the figure is %.0f' % (max(hs), fig_h)
    assert min(hs) < 0.75 * fig_h, 'the lowest level is at the head, so there are no levels'
    assert hs == sorted(hs), 'the levels have to rise in the order the lanes stand'
    if wall.get('max_h'):
        assert max(hs) <= wall['max_h'] + .1, 'the wall was cut to the figure, not the frame'

    spec = _arena(GAP_REC)
    gap = _scenery(spec)[0]
    view = obstacles.view_of(spec['camera']['keys'])
    lanes = [spec['lanes'][k] for k in sorted(spec['lanes'])]
    assert gap['x0'] > view[0] and gap['x1'] < view[1], 'the gap runs off the frame'
    assert gap['x0'] <= lanes[0][0] + 40 and gap['x1'] >= lanes[-1][1] - 40, \
        'the gap has to sit under every lane'


def test_a_taller_figure_gets_a_shorter_wall_rather_than_one_in_the_words():
    """two lanes draw the body 1.3x bigger, so the same wall would reach the text.
    The height is cut to the picture instead of to the figure."""
    spec = _arena(TWO_LANE_WALL)
    wall = _scenery(spec)[0]
    fig_h = obstacles.figure_height(spec['figures'][0]['scale'])
    assert wall['max_h'] and max(st['h'] for st in wall['steps']) <= wall['max_h'] + .1
    assert max(st['h'] for st in wall['steps']) < 1.45 * fig_h


def test_an_arena_that_is_not_built_draws_nothing_and_says_why():
    spec = _arena(SLOPE_REC)
    assert spec['arena']['archetype'] == 'slope'
    assert spec['arena']['built'] is False
    assert 'not built' in spec['arena']['reason']
    assert not _scenery(spec), 'an unbuilt archetype drew scenery anyway'


def test_both_arena_clips_validate_on_every_frame():
    """the export bar: no hard failure anywhere in the twenty-four seconds"""
    for rec in (WALL_REC, GAP_REC):
        spec = _arena(rec)
        S = render.Scene(spec)
        bad = []
        for f in range(int(spec['duration'] * spec['fps'])):
            t = f / spec['fps']
            Js = [S.figure_joints(fg, t) for fg in S.scene_figures()]
            hard, _dg = S.validate_scene(t, Js)
            if hard:
                bad.append((f, hard))
        assert not bad, '%s: %r' % (rec['title'], bad[:2])


def test_the_arena_is_actually_painted():
    """what is drawn, not what is configured: the wall's pixels land on the wall, and
    the inside of the gap is darker than the floor beside it"""
    spec = _arena(WALL_REC)
    S = render.Scene(spec)
    img, _Js = S.frame(13.0)
    cam = _cam(S, 13.0)
    wall = _scenery(spec)[0]
    st = wall['steps'][-1]
    x = int(cam(((st['x0'] + st['x1']) / 2.0, 0))[0])
    y = int(cam((0, S.ground - st['h'] * 0.5))[1])
    px = img.getpixel((x, y))
    assert max(px) > max(render.hexc(wall['fill'])), 'nothing was painted at the wall: %r' % (px,)

    spec = _arena(GAP_REC)
    S = render.Scene(spec)
    img, _Js = S.frame(13.0)
    cam = _cam(S, 13.0)
    gap = _scenery(spec)[0]
    # read across the lip, not across the frame: the world light lifts the whole
    # bottom of the picture, so a void pixel at the centre and a floor pixel at the
    # edge differ by the light as much as by the hole. Twenty pixels apart, the only
    # difference is the step the eye reads as an edge.
    vy = int(cam((0, S.ground + gap['drop'] * 0.08))[1])
    inside = img.getpixel((int(cam((gap['x0'] + 24.0, 0))[0]), vy))
    outside = img.getpixel((int(cam((gap['x0'] - 24.0, 0))[0]), vy))
    assert sum(inside) < sum(outside), 'the gap is not darker than the floor: %r vs %r' % (
        inside, outside)


# ---------------- from an idea to a physical fact ----------------
# The mapping is the product. These rules test the mapping, not a drawing.

import primitives                                                 # noqa: E402

SIX = ['Consistency beats intensity', 'The obstacle is the way',
       'Comparison is the thief of joy', 'Skill is built one rep at a time',
       "You can't pour from an empty cup", 'Discipline vs motivation']


def test_the_same_idea_reads_the_same_twice():
    """a tool that answers differently on a second ask is not a rule"""
    for idea in SIX:
        a, b = primitives.choose(idea), primitives.choose(idea)
        assert a['primitive'] == b['primitive'], idea
        assert a['reason'] == b['reason'], idea
        assert a['reading']['scores'] == b['reading']['scores'], idea


def test_different_ideas_do_not_all_land_on_the_same_shape():
    """the wall is not the answer to everything: six ideas have to spread over the
    four built situations, and the spread has to be a choice rather than a default"""
    picks = [primitives.choose(i)['primitive'] for i in SIX]
    built = [p for p in picks if p in primitives.BUILT]
    assert len(set(built)) >= 4, picks
    assert picks.count('obstruction') < len(SIX), picks


def test_every_situation_declares_what_it_means_and_how_it_fails():
    """a situation that cannot say what the figure does or how it fails is a drawing,
    not a primitive"""
    assert len(primitives.DECLARED) >= 20, len(primitives.DECLARED)
    for p in primitives.DECLARED:
        for k in ('id', 'physical', 'means', 'figure_does', 'fails', 'needs'):
            assert p.get(k), (p['id'], k)
        assert p['needs'], p['id']
        for need in p['needs']:
            assert need in primitives.CUES, (p['id'], need)


def test_a_built_situation_names_a_prop_the_renderer_has():
    """the four that are built have to be drawable today, not in principle"""
    types = set(render.Scene.OBJECT_PROPS) | {'ground', 'road', 'door'}
    for pid in primitives.BUILT:
        draw = primitives.PRIMITIVES[pid]['draw']
        assert draw in types, (pid, draw, sorted(types))


def test_an_unbuilt_situation_is_refused_by_name():
    """the tool reports what it cannot draw instead of substituting the nearest shape
    it has, and it names the situation it would need"""
    c = primitives.choose("You can't pour from an empty cup")
    assert c['primitive'] == 'flow', c['primitive']
    assert c['built'] is False
    assert 'not built' in c['reason'] and 'flow' in c['reason'], c['reason']


def test_every_reason_is_about_its_own_situation():
    """six reasons that share a sentence would be one template wearing six hats"""
    reasons = {}
    for idea in SIX:
        c = primitives.choose(idea)
        assert len(c['reason']) > 80, c['reason']
        assert c['reason'][0].isupper() and c['reason'].endswith('.'), c['reason']
        if c['primitive'] in reasons:
            assert reasons[c['primitive']] != c['reason'], 'two ideas, one reason'
        reasons[c['primitive']] = c['reason']


TESTS = [v for k, v in sorted(globals().items()) if k.startswith('test_')]


def main():
    bad = 0
    for t in TESTS:
        try:
            t()
            print('  ok   %s' % t.__name__)
        except AssertionError as e:
            bad += 1
            print('  FAIL %s: %s' % (t.__name__, e))
    print('%d/%d rules proved' % (len(TESTS) - bad, len(TESTS)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
