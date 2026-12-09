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
import obstacles                                # the arena, drawn
import words                                    # every string that reaches a frame

FPS = 60
DUR = 24.0
GROUND = _video1.GROUND
SCALE = _video1.SCALE


# the acts: both run, one stops, the word lands. Every cue and every camera move
# is keyed off these three times so the picture, the counter and the sound cannot
# drift apart.
ACT_RUN, ACT_STOP, ACT_SLAM = 11.0, 19.0, 20.6

# The lowest pixel any line of text reaches, and the air an arena keeps under it.
# Statements are set at 442 and the slam at 78 px under the header block; the tests
# measure both from the text layer rather than trusting this pair, and refuse an
# arena that comes closer than the margin.
TEXT_FLOOR, TEXT_MARGIN = 650.0, 40.0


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


# What the counter counts, and to what. The topic record's HUD line names the unit
# in prose; this reads it into a unit and a target, and refuses a topic whose HUD
# names nothing countable rather than counting days for a wall.
COUNTERS = [
    (('streak',), 'DAYS', 100),
    (('day',), 'DAYS', 30),
    (('kilometre',), 'KM', 42),
    (('litre',), 'LITRES', 30),
    (('net worth',), 'COINS', 30),
    (('coin',), 'COINS', 30),
    (('repetition',), 'REPS', 30),
    (('kilogram',), 'KG', 200),
    (('obstacle',), 'OBSTACLES', 3),
    (('platform',), 'PLATFORMS', 30),
    (('plank',), 'PLANKS', 12),
    (('attempt',), 'TRIES', 87),
    (('accuracy',), '%', 100),
    (('crack',), '%', 100),
    (('progress percentage',), '%', 100),
    (('fatigue percentage',), '%', 100),
    (('water percentage',), '%', 100),
    (('depth',), 'M', 30),
    (('altitude',), 'M', 30),
    (('metre',), 'M', 30),
    (('height',), 'M', 10),
    (('step',), 'STEPS', 30),
    (('year',), 'YEARS', 10),
    (('follower',), 'FOLLOWERS', 30),
    (('skill',), 'SKILL', 100),
    (('distance',), 'KM', 42),
]


# what a unit is called when the count is one. A counter climbing from zero passes
# through one on every topic, so the singular is not a nicety.
ONE = {'DAYS': 'DAY', 'LITRES': 'LITRE', 'COINS': 'COIN', 'REPS': 'REP',
       'PLATFORMS': 'PLATFORM', 'PLANKS': 'PLANK', 'TRIES': 'TRY',
       'STEPS': 'STEP', 'YEARS': 'YEAR', 'FOLLOWERS': 'FOLLOWER',
       'OBSTACLES': 'OBSTACLE'}


def counter_of(hud):
    """the unit and the target the counter counts, from the topic's own HUD line"""
    low = (hud or '').lower()
    for keys, unit, to in COUNTERS:
        if any(k in low for k in keys):
            out = {'unit': unit, 'to': to}
            if unit in ONE:
                out['unit_one'] = ONE[unit]
            return out
    raise ValueError('the HUD line names no countable progress: %r' % (hud,))


def record_of(topic):
    """a topic record, from a record or from a line of text.

    A record is the topic as the studio holds it: title, characters, the HUD line,
    and the action's climax and why. A plain string is the old way in, kept so the
    command line still works; it becomes a record with the pair it names and days
    for a counter.
    """
    if isinstance(topic, dict):
        rec = dict(topic)
    else:
        t = str(topic).strip().rstrip('.')
        names = []
        low = t.lower()
        for sep in (' vs ', ' versus ', ' v '):
            if sep in low:
                i = low.index(sep)
                names = [t[:i].strip().upper(), t[i + len(sep):].strip().upper()]
                break
        rec = {'title': t.upper(), 'hud': 'days',
               'characters': [[n, 'as named'] for n in names] or
                             [['DISCIPLINE', 'keeps going'], ['MOTIVATION', 'stops']],
               'action': {'name': 'open road race',
                          'climax': 'one figure stops dead at the counter while the other '
                                    'keeps the same stride',
                          'why': 'a shared course and a visible counter make the difference '
                                 'impossible to argue with'}}
    if not rec.get('title'):
        raise ValueError('a topic needs a title')
    chars = rec.get('characters') or []
    if len(chars) not in LANES:
        raise ValueError('the scene draws %s lanes and %r names %d: %s'
                         % (' or '.join(str(k) for k in sorted(LANES)), rec['title'],
                            len(chars), ', '.join(c[0] for c in chars)))
    # which of the two is still standing. The topic library writes its characters
    # loser first and survivor last, so a record from the studio says so in order;
    # a plain line of text names the survivor first, the way a title does.
    if 'winner' not in rec:
        rec['winner'] = 1 if isinstance(topic, dict) else 0
    if not 0 <= rec['winner'] < len(chars):
        raise ValueError('the winner is an index into the two characters: %r' % rec['winner'])
    rec['counter'] = rec.get('counter') or counter_of(rec.get('hud'))
    action = rec.get('action') or {}
    if not action.get('climax') or not action.get('why'):
        raise ValueError('the action for %r has no climax or no reason' % rec['title'])
    return rec


def header_size(title):
    """one size for a short title, one for a long one, and a refusal past that: the
    header strip is measured by the text layer, and a title that cannot fit it is a
    title this scene cannot say"""
    n = len(title)
    if n <= 26:
        return 26
    if n <= 34:
        return 22
    raise ValueError('the title is %d characters and does not fit the header strip: %r'
                     % (n, title))


def _counter_keys(target):
    """the counter climbs to the topic's own target: two thirds of it while both
    figures run, the rest after one stops"""
    first = int(round(target * 0.7))
    return (_tick_keys(0.0, ACT_RUN, 0, first)
            + _tick_keys(ACT_RUN, ACT_STOP, first, target)[1:]
            + [{'t': DUR, 'v': float(target)}])


LANES = {
    2: {'scale': 1.38, 'lw': 8.0, 'boxes': [(20, 545), (555, 1070)],
        'clips': ['run', 'walk'], 'stops': [ACT_RUN, None], 'drift': 50.0},
    3: {'scale': 1.05, 'lw': 6.4, 'boxes': [(20, 370), (370, 720), (720, 1070)],
        'clips': ['run', 'run', 'walk'], 'stops': [ACT_RUN, None, None], 'drift': 28.0},
}


def _pose_box(J, rig):
    """the painted body's own width at one pose, relative to its hip"""
    pts = [J['head'], J['hip'], J['shC'], J['legN']['toe'], J['legF']['toe'],
           J['legN']['knee'], J['legF']['knee'], J['armN']['hand'], J['armF']['hand']]
    r = rig.RIG['head_r']
    return (min(p[0] for p in pts) - r, max(p[0] for p in pts) + r)


def _painted_centre(clip):
    """where the painted body sits relative to the figure's own origin.

    Measured on every second frame with the clip's own root motion taken out - the
    clips carry a forward hip drift, so a box measured against the frame origin
    measures the walking rather than the body - then averaged, so a lane centres the
    body through the cycle instead of at one lucky pose.
    """
    import rig
    c = rig.clip(clip)
    offs = []
    for i in range(0, len(c['frames']), 2):
        J = rig.pose_joints(rig.clip_pose_at(clip, c['dur'] * i / len(c['frames'])))
        pts = [J['head'], J['hip'], J['shC'], J['legN']['toe'], J['legF']['toe'],
               J['legN']['knee'], J['legF']['knee'], J['armN']['hand'], J['armF']['hand']]
        r = rig.RIG['head_r']
        lo = min(p[0] for p in pts) - r
        hi = max(p[0] for p in pts) + r
        offs.append((lo + hi) / 2.0 - J['hip'][0])
    return sum(offs) / len(offs)


# The middle fate, and it is not a second stop. The figure goes down on a bent leg,
# takes the step back and keeps running to the cut: it loses the race without
# quitting it. A copy of the loser's held quit pose would say the two failed the
# same way, which is the one thing the middle lane must not say.
# The rig-space union is not the frame's own painted box: the camera zooms and pans
# across the act, so the same body measures a little differently in output pixels.
# This is the measured residual between the two, taken once from the painted box over
# every frame of a three-lane clip, and the validator proves it stays inside the lane.
EVENT_LANE_MARGIN = 23.0

STUMBLE_EVENT = {'pose': 'stumble',
                 'stand': [{'t': 0.0, 'w': 0.0}, {'t': 18.60, 'w': 0.0},
                           {'t': 19.00, 'w': 1.0}, {'t': 19.80, 'w': 1.0},
                           {'t': 20.40, 'w': 0.0}]}


def _figure(fid, clip, lane, stop_at, scale, lw, drift=50.0, event=None):
    """one lane's figure: it moves, and if it has a stop time the quit pose takes
    over there, overshooting a little and settling so the last footfall lands.

    `event` is a fate that is not a stop: the middle figure goes down and comes back
    up, and its lane is centred on the widest body it shows, not on the run cycle.
    """
    import rig as _rig
    arm_cap = 26.0 if scale < 1.2 else None
    if event:
        stand, pose = event['stand'], event['pose']

        def _pose_at(t):
            p = _rig.clip_pose_at(clip, t, arm_cap)
            w = 0.0
            for k in stand:
                if k['t'] <= t:
                    w = k['w']
            return _rig.blend(p, _rig.POSES[pose], min(max(w, 0.0), 1.2)) if w > 0 else p

        # the union of the painted boxes, with the drift and the pose both counted:
        # the stumble is wider than the run, and a lane has to hold the widest body
        # the figure shows or the last frames leave it
        lo, hi = 1e9, -1e9
        n = 60
        for i in range(n):
            t = DUR * i / (n - 1.0)
            J = _rig.pose_joints(_pose_at(t))
            a, b = _pose_box(J, _rig)
            hx = J['hip'][0]          # the box is measured from the hip, as the
            a, b = a - hx, b - hx     # clip centring does
            lo, hi = min(lo, a), max(hi, b)
        # the travel is half the lane's slack, so the union is centred on the middle
        # of the figure's own travel rather than on where it starts
        x = (lane[0] + lane[1]) / 2.0 - (lo + hi) / 2.0 - drift / 2.0
        # the union is measured in rig space; the frame is checked in output pixels,
        # where the glow and the camera's own zoom widen the body by a couple of
        # pixels. The margin is what keeps the painted box inside the lane on every
        # frame, and the validator is what proves it, not this comment.
        x += EVENT_LANE_MARGIN
    else:
        x = (lane[0] + lane[1]) / 2.0 - _painted_centre(clip)
    fig = {'id': fid, 'clip': clip, 'speed': 1.0, 'scale': scale, 'lw': lw,
           'color': '#f4f5f7', 'keys': [{'t': 0.0, 'x': round(x, 2)}]}
    if scale < 1.2:
        # at a small figure there is not enough arm for a bend to read: the forearm
        # at the two-lane angle looks like a bar off the chest, so the forearm is
        # brought closer to vertical rather than the arm pulled into the body
        fig['arm_cap'] = 26.0
    if event:
        fig['stand_pose'] = event['pose']
        fig['stand'] = event['stand']
        fig['keys'].append({'t': DUR, 'x': round(x + drift, 2)})
    elif stop_at is None:
        fig['keys'].append({'t': DUR, 'x': round(x + drift, 2)})
    else:
        fig['keys'] += [{'t': stop_at, 'x': round(x + drift, 2)},
                        {'t': DUR, 'x': round(x + drift, 2)}]
        fig['stand_pose'] = 'quit'
        fig['stand'] = [{'t': 0.0, 'w': 0.0}, {'t': stop_at + 0.05, 'w': 0.0},
                        {'t': stop_at + 0.75, 'w': 1.09},
                        {'t': stop_at + 1.45, 'w': 1.0}]
    return fig


def _sentence(line):
    """the house voice: a statement opens on a capital and closes on a full stop,
    whatever the record's own wording did"""
    line = line.strip()
    if not line:
        return line
    line = line[0].upper() + line[1:]
    if not line.endswith(('.', '?', '!')):
        line += '.'
    return line


def _story(rec, names):
    """the text beats, in the record's own words.

    The names are introduced together in the first beat, left to right in the order
    they stand, because a viewer who has to guess who is who is watching a different
    film. Then the reason the arena fits, the climax the action promises, one stop
    line per figure that stops, and the survivor's name held to the cut.

    The text layer measures every line against its own slot and refuses one that
    does not fit. Nothing here is shortened to make it fit.
    """
    # the reason line is addressed to whoever picks the topic, not to the viewer, so
    # it stays on the selection card. The film says what is happening: the arena in
    # act one, the climax in act two.
    # neither the reason line nor the arena line belongs in the film: both are
    # addressed to whoever picks the topic. The viewer gets what is on screen, so
    # act one holds the names and act two says what happens.
    climax = rec['action']['climax']
    if len(names) == 2:
        intro = words.shared('intro', left=names[0], right=names[1])
        stop_slots = [(16.2, ACT_STOP - 0.2, names[0], 'stop')]
        climax_slot = (ACT_RUN + 1.2, ACT_RUN + 4.78)
    else:
        intro = words.shared('intro3', left=names[0], middle=names[1], right=names[2])
        stop_slots = [(15.82, 17.62, names[0], 'stop'),
                      (17.64, 20.40, names[1], 'stumble')]
        climax_slot = (ACT_RUN + 1.2, ACT_RUN + 4.78)
    items = []
    arena = _sentence(rec.get('arena_line') or '')
    if arena:
        # the hook, in the arena's own words, rewritten short enough to fit: a
        # clip whose first line is only the cast list has nothing to hook on
        items.append({'role': 'statement', 'size': 36, 't0': 1.2, 't1': 4.8,
                      'line': arena})
        items.append({'role': 'statement', 'size': 36, 't0': 5.0, 't1': 9.4,
                      'line': intro})
    else:
        items.append({'role': 'statement', 'size': 36, 't0': 1.4, 't1': 6.6, 'line': intro})
    items.append({'role': 'statement', 'size': 36, 't0': climax_slot[0],
                  't1': climax_slot[1], 'line': _sentence(climax)})
    for t0, t1, name, verb in stop_slots:
        items.append({'role': 'statement', 'size': 36, 't0': t0, 't1': t1,
                      'line': words.shared(verb, name=name)})
    items.append({'role': 'slam', 'size': 78, 't0': ACT_SLAM, 't1': DUR + 0.2,
                  'align': 'left', 'line': words.shared('slam', name=names[-1])})
    return items


SPRINT, PACING = 'run', 'walk'


def _clips(n):
    """every lane sprints except the survivor's, which is on the pacing clip.

    That is the film's argument, not an arrangement: the one still moving at the
    end is the one who kept a pace. Derived from the lane count so a topic can
    never hand the survivor lane a sprint by accident.
    """
    return [SPRINT] * (n - 1) + [PACING]


def _names(chars, winner):
    """left to right: the one who stops first, then any in between, then the survivor.

    Set in normal case, first letter capital, because every statement is: a name
    shouted in caps inside a sentence reads as a typo on a published frame.
    """
    order = [c[0] for i, c in enumerate(chars) if i != winner] + [chars[winner][0]]
    return [n.strip().capitalize() for n in order]


def build(topic='discipline vs motivation'):
    rec = record_of(topic)
    # the copy file owns every string that reaches a frame, and the record keeps the
    # mechanics: which lanes, which clip, how long. A topic from the library carries
    # an id and takes its words from the file; a topic he typed has no id and its own
    # words are the copy.
    copy = words.for_record(rec)
    if copy:
        rec = dict(rec)
        rec['title'] = copy['title']
        rec['arena_line'] = copy.get('arena_line') or ''
        rec['climax'] = copy['climax']
        if len(copy['names']) != len(rec['characters']):
            raise ValueError('the copy for %r names %d characters and the record draws %d'
                             % (rec['title'], len(copy['names']), len(rec['characters'])))
        rec['characters'] = [[n, ''] for n in copy['names']]
        if copy.get('counter'):
            c = copy['counter']
            rec['counter'] = {'unit': c['unit'], 'to': c['to'],
                              'unit_one': c.get('one') or c['unit']}
    chars = rec['characters']
    layout = LANES[len(chars)]
    names = _names(chars, rec['winner'])
    header = rec['title'].upper()
    counter = rec['counter']
    clips = _clips(len(layout['boxes']))
    figs = []
    for i, (clip, lane, stop) in enumerate(zip(clips, layout['boxes'],
                                               layout['stops'])):
        # with three on the course the middle one stumbles; the first still stops
        event = STUMBLE_EVENT if (len(clips) == 3 and i == 1) else None
        figs.append(_figure(chr(65 + i), clip, lane, stop, layout['scale'],
                            layout['lw'], layout['drift'], event))
    # the arena the topic names, drawn behind the figures: an obstacle stands on the
    # same ground they do, in the same stroke, one value below the body
    arena = obstacles.for_record(rec)
    cam_keys = [{'t': 0.0, 'zoom': 1.0, 'cx': 540.0, 'cy': 1500.0},
                {'t': ACT_RUN, 'zoom': 1.02, 'cx': 545.0, 'cy': 1500.0},
                {'t': ACT_STOP, 'zoom': 1.04, 'cx': 558.0, 'cy': 1496.0},
                {'t': DUR, 'zoom': 1.07, 'cx': 576.0, 'cy': 1492.0}]
    props = [
        {'type': 'ground', 'y': GROUND, 'color': '#08080c', 'line': '#22242c'},
        {'type': 'road', 'y': GROUND, 'offset': 92, 'color': '#15171e'},
    ] + obstacles.props_for(arena, layout['boxes'], GROUND,
                            obstacles.figure_height(layout['scale']), layout['lw'],
                            obstacles.view_of(cam_keys),
                            GROUND - obstacles.ceiling(cam_keys, TEXT_FLOOR + TEXT_MARGIN))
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
        'camera': {'keys': cam_keys},
        'figures': figs,
        'lanes': {chr(65 + i): list(box) for i, box in enumerate(layout['boxes'])},
        'hud': {'x': 540.0, 'y': 547.0, 'size': 50, 'tracking': 6.0, 'unit': counter['unit'],
                'unit_one': counter.get('unit_one', ''),
                'format': '%d', 'color': '#f4f5f7', 'stack': True, 'unit_size': 20,
                'hide': [[ACT_SLAM - 0.1, DUR + 0.3]],
                'keys': _counter_keys(counter['to'])},
        'caption': {'text': words.shared('caption'), 'size': 40, 'y': 0.5},
        'watermark': {'text': words.shared('watermark'), 'size': 30, 'y': 0.92},
        'props': props,
        # what the arena drew, so the studio can say it and a test can refuse a
        # topic whose archetype is not built yet
        'arena': obstacles.report(arena),
        'text': {'safe': 'shorts', 'upper_align': 'center', 'statement_y': 442.0,
                 'header': {'text': header, 'size': header_size(header), 'tracking': 7},
                 'items': _story(rec, names)},
        'publish': {
            'title': words.shared('publish_title', title=rec['title'].title()),
            'description': words.shared('publish_description',
                                        names=' against '.join(names).title(),
                                        action=rec['action']['name'].title(),
                                        credits='{credits}'),
        },
        # where the words came from, so the studio can say it and a test can prove
        # that changing the file changes the frame
        'copy': {'file': 'copy/video_copy.json', 'topic': rec.get('id')},
    }
    return spec


def main():
    topic = sys.argv[1] if len(sys.argv) > 1 else 'discipline vs motivation'
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, '..', 'out', 'vs.json')
    json.dump(build(topic), open(out, 'w'), indent=1)
    print('wrote', out)


if __name__ == '__main__':
    main()
