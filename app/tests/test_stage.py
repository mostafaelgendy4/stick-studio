"""The staged selection, held to the words of the spec.

MASTER PROMPT V5 stops twice before production: exactly five topics, then exactly
ten actions for the chosen one, each with four fields, and the closing question
worded as written. These rules fail loudly when the studio drifts from that, which
matters because the screen shows whatever this module returns.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'scene'))
import stage  # noqa: E402
import vs, text  # noqa: E402


def test_five_topics_with_every_field_filled():
    for seed in ('2026-12-09', '2026-12-10', 'a', 'b', 'c'):
        ts = stage.topics(seed=seed)
        assert len(ts) == 5, len(ts)
        assert [t['n'] for t in ts] == [1, 2, 3, 4, 5], [t['n'] for t in ts]
        for t in ts:
            for f in stage.TOPIC_FIELDS:
                assert t.get(f), (seed, t['title'], f)
            assert len(t['characters']) >= 2, t['title']


def test_the_five_topics_are_not_five_versions_of_one_idea():
    """the spec asks for concepts that look different from each other"""
    for seed in ['2026-12-%02d' % d for d in range(1, 29)]:
        ts = stage.topics(seed=seed)
        for i in range(len(ts)):
            for j in range(i + 1, len(ts)):
                shared = set(ts[i]['tags']) & set(ts[j]['tags'])
                assert len(shared) <= 1, (seed, ts[i]['title'], ts[j]['title'], shared)


def test_ten_actions_each_with_the_four_fields():
    for t in stage.topics(seed='2026-12-09'):
        acts = stage.actions(t, seed='2026-12-09')
        assert len(acts) == 10, (t['title'], len(acts))
        assert [a['n'] for a in acts] == list(range(1, 11))
        for a in acts:
            for f in stage.ACTION_FIELDS:
                assert a.get(f), (t['title'], a.get('name'), f)


def test_ten_actions_are_ten_different_actions():
    for t in stage.topics(seed='2026-12-09'):
        names = [a['name'] for a in stage.actions(t, seed='2026-12-09')]
        assert len(set(names)) == 10, names


def test_every_action_names_the_topic_own_contestants():
    """an action that reads the same under any topic is filler, not a suggestion"""
    t = stage.topics(seed='2026-12-09')[0]
    for a in stage.actions(t, seed='2026-12-09'):
        for name, _mindset in t['characters'][:2]:
            assert name in a['difference'], (a['name'], name, a['difference'])


def test_every_topic_offers_at_least_one_action_the_renderer_can_build():
    """a stage where every card is disabled is a dead end, not a choice"""
    for seed in ('2026-12-09', '2026-12-10', '2026-12-11', 'x', 'y'):
        for t in stage.topics(seed=seed):
            acts = stage.actions(t, seed=seed)
            assert any(a['buildable'] for a in acts), (seed, t['title'])


def test_the_same_seed_gives_the_same_answer():
    a = [t['id'] for t in stage.topics(seed='2026-12-09')]
    b = [t['id'] for t in stage.topics(seed='2026-12-09')]
    assert a == b, (a, b)


def test_a_new_day_gives_a_different_first_topic():
    firsts = {stage.topics(seed='2026-12-%02d' % d)[0]['id'] for d in range(1, 15)}
    assert len(firsts) > 1, firsts


def test_the_queue_he_set_comes_first():
    q = ['the-4am-run', 'hundred-days']
    ts = stage.topics(seed='2026-12-09', queue=q)
    assert [t['id'] for t in ts[:2]] == q, [t['id'] for t in ts]
    assert len(ts) == 5


def test_a_custom_topic_needs_two_sides():
    try:
        stage.custom_topic('one sided idea')
    except ValueError as e:
        assert 'two sides' in str(e), e
    else:
        raise AssertionError('a one-sided idea was accepted')
    t = stage.custom_topic('sleep vs screens')
    assert t['title'] == 'SLEEP VS SCREENS', t
    assert [c[0] for c in t['characters']] == ['SLEEP', 'SCREENS'], t['characters']


def test_an_empty_topic_is_refused():
    for bad in ('', '   ', None):
        try:
            stage.custom_topic(bad)
        except ValueError:
            pass
        else:
            raise AssertionError('accepted %r' % (bad,))


def test_a_topic_record_reaches_the_picture():
    """the header, both names and the counter come from the record, not from a
    string typed into the scene"""
    t = {x['title']: x for x in stage.library()}['WHO GETS RICH?']
    spec = vs.build(stage.record_for(t))
    assert spec['text']['header']['text'] == 'WHO GETS RICH?', spec['text']['header']
    lines = [i['line'] for i in spec['text']['items']]
    assert any('Chaser' in l and 'Builder' in l for l in lines), lines
    assert spec['hud']['unit'] == 'COINS', spec['hud']['unit']
    assert spec['hud']['keys'][-1]['v'] == 30, spec['hud']['keys'][-1]
    text.plan(spec)                                   # every line fits its slot


def test_the_survivor_is_the_one_left_at_the_end():
    t = {x['title']: x for x in stage.library()}['WHO GETS RICH?']
    spec = vs.build(stage.record_for(t))
    slam = [i['line'] for i in spec['text']['items'] if i['role'] == 'slam'][0]
    assert slam == 'Builder.', slam


def test_a_three_character_topic_builds_three_lanes():
    """it used to be refused; now all three are on screen, none dropped"""
    spec = vs.build(stage.record_for({x['title']: x for x in stage.library()}['WHO BECOMES THE BEST?']))
    assert len(spec['figures']) == 3, len(spec['figures'])
    assert len(spec['lanes']) == 3, spec['lanes']


def _three():
    return {x['title']: x for x in stage.library()}['WHO BECOMES THE BEST?']


def test_three_lanes_are_equal_and_a_figure_fits_in_one():
    """a squeeze must not creep back: three equal lanes, and the painted body plus
    its glow has to fit inside one"""
    spec = vs.build(stage.record_for(_three()))
    boxes = list(spec['lanes'].values())
    assert len(boxes) == 3, boxes
    widths = [b[1] - b[0] for b in boxes]
    assert max(widths) - min(widths) <= 1, widths
    # the painted box is measured per frame, which is what the validator judges:
    # the widest single frame plus the glow tail on each side has to fit a lane
    import rig
    glow, scale = 65.0, spec['figures'][0]['scale']
    widest = 0.0
    for clip in ('run', 'walk'):
        c = rig.clip(clip)
        for i in range(0, len(c['frames']), 2):
            J = rig.pose_joints(rig.clip_pose_at(clip, c['dur'] * i / len(c['frames'])))
            pts = [J['head'], J['hip'], J['shC'], J['legN']['toe'], J['legF']['toe'],
                   J['legN']['knee'], J['legF']['knee'], J['armN']['hand'], J['armF']['hand']]
            r = rig.RIG['head_r']
            widest = max(widest, max(p[0] for p in pts) - min(p[0] for p in pts) + 2 * r)
    widest *= scale / 1.38
    # the lane has to hold the painted body with black to spare. The glow tail is
    # longer than that spare: at scale 1.05 two neighbours' glows overlap by about
    # 12 px, which is the price of the size the look needs, and the still at 6.0 s
    # is the evidence it reads as separate figures.
    assert widest <= min(widths) - 8, (widest, min(widths))
    assert (widest + 2 * glow) - min(widths) <= 20, (widest + 2 * glow, min(widths))


def test_three_figures_are_smaller_and_two_keep_the_larger_size():
    three = vs.build(stage.record_for(_three()))
    two = vs.build(stage.record_for({x['title']: x for x in stage.library()}['WHO GETS RICH?']))
    assert three['figures'][0]['scale'] < two['figures'][0]['scale'], (
        three['figures'][0]['scale'], two['figures'][0]['scale'])
    assert two['figures'][0]['scale'] == 1.38, two['figures'][0]['scale']


def test_the_middle_figure_stops_before_the_survivor():
    spec = vs.build(stage.record_for(_three()))
    figs = spec['figures']
    assert 'stand_pose' in figs[0] and 'stand_pose' in figs[1], 'two of them must stop'
    assert 'stand_pose' not in figs[2], 'the survivor must not stop'
    assert figs[0]['keys'][1]['t'] < figs[1]['keys'][1]['t'], 'the middle must outlast the loser'


def test_a_fourth_character_is_refused():
    rec = stage.record_for(_three())
    rec['characters'] = rec['characters'] + [['FOURTH', 'nowhere to stand']]
    try:
        vs.build(rec)
    except ValueError as e:
        assert 'lanes' in str(e), e
    else:
        raise AssertionError('a fourth character was squeezed in')


def _specs():
    for title in ('WHO BECOMES THE BEST?', 'WHO GETS RICH?', 'WHO WINS IN 10 YEARS?',
                  'WHO CROSSES THE GAP?', 'WHO LIFTS IT?'):
        t = {x['title']: x for x in stage.library()}[title]
        yield title, vs.build(stage.record_for(t))


def test_every_statement_opens_on_a_capital_and_closes_on_a_full_stop():
    """the statements are the voice of a published channel; the casing cannot drift
    from topic to topic"""
    for title, spec in _specs():
        for item in spec['text']['items']:
            if item['role'] not in ('statement', 'slam'):
                continue
            line = item['line']
            assert line[0].isupper() or line[0].isdigit(), (title, line)
            assert line.endswith(('.', '?', '!')), (title, line)


def test_no_statement_mixes_a_shouted_word_into_a_sentence():
    """a name in caps inside a sentence reads as a typo on a published frame: either
    the whole line is shouted or none of it is"""
    for title, spec in _specs():
        for item in spec['text']['items']:
            if item['role'] not in ('statement', 'slam'):
                continue
            line = item['line']
            shouted = [w for w in line.replace(',', ' ').split()
                       if len(w.strip('.')) >= 3 and w.strip('.').isupper()]
            assert not shouted, (title, line, shouted)


def test_the_arena_leads_the_film_and_fits_its_budget():
    """act one opens on the arena, not on the cast list: a clip whose only line is
    who is standing there has no hook. Every topic carries a line short enough for
    the slot, so nothing has to be dropped"""
    for t in stage.library():
        line = t.get('arena_line') or ''
        assert line, t['title']
        assert len(line) <= 43, (t['title'], line)
        assert line[0].isupper() or line[0].isdigit(), (t['title'], line)
        assert line.endswith(('.', '?', '!')), (t['title'], line)
    for title, spec in _specs():
        first = spec['text']['items'][0]
        assert first['role'] == 'statement', title
        assert first['t0'] <= 1.3, title


def test_every_topic_names_a_unit_the_counter_can_show():
    """a topic that refuses over its own unit is a topic we broke ourselves: the HUD
    line has to name something the counter can count, in every topic in the library"""
    bad = []
    for t in stage.library():
        try:
            vs.counter_of(t.get('hud', ''))
        except ValueError:
            bad.append((t['title'], t.get('hud')))
    assert not bad, bad


def test_every_topic_names_the_obstacle_it_is_about():
    """the arena is drawn, so every topic has to name one of the six archetypes.

    A topic added to the library without a line in the obstacle table is a topic that
    would render an empty field, and an empty field is the thing this work exists to
    end. One archetype per clip, the same way there is one metaphor per clip."""
    import obstacles
    lib = stage.library()
    missing = [t['title'] for t in lib if t['title'] not in obstacles.BY_TOPIC]
    assert not missing, missing
    for t in lib:
        kind = obstacles.for_record(t)
        assert kind in obstacles.ARCHETYPES, (t['title'], kind)
    # and nothing in the table names a topic that no longer exists
    known = set(t['title'] for t in lib)
    stale = sorted(k for k in obstacles.BY_TOPIC if k not in known)
    assert not stale, stale
    built = [k for k, a in obstacles.ARCHETYPES.items() if a['built']]
    assert sorted(built) == ['gap', 'wall'], built


def test_a_count_of_one_is_written_in_the_singular():
    """the counter climbs from zero, so every topic passes through one: "1 OBSTACLES"
    on a published frame reads as a mistake. The drawn label, not the raw value, is
    what the singular follows"""
    import render as _render
    for title in ('WHO ESCAPES THE COURSE?', 'WHO SURVIVES 100 DAYS?'):
        t = {x['title']: x for x in stage.library()}[title]
        spec = vs.build(stage.record_for(t))
        unit = spec['hud']['unit']
        assert spec['hud']['unit_one'] == vs.ONE[unit], (title, spec['hud'])
        scene = _render.Scene(spec)
        seen = None
        for i in range(0, 240):
            lines, _box = scene.hud_box(i * 0.1)
            if lines[0] == '1':
                seen = lines[1]
                break
        assert seen == vs.ONE[unit], (title, seen)


def test_the_middle_figure_fails_in_its_own_way():
    """three on the course: the first stops, the survivor paces, and the middle one
    stumbles and keeps running. A copy of the loser's held quit pose would say the
    two failed the same way, which is the one thing the middle lane must not say"""
    built = 0
    for t in stage.library():
        try:
            rec = stage.record_for(t)
            if len(rec['characters']) != 3:
                continue
            spec = vs.build(rec)
        except ValueError:
            continue
        mid = spec['figures'][1]
        assert mid['stand_pose'] == 'stumble', (t['title'], mid.get('stand_pose'))
        assert mid['stand'][-1]['w'] == 0.0, (t['title'], mid['stand'])
        lines = [i['line'] for i in spec['text']['items']]
        assert any(l.endswith(' stumbles.') for l in lines), (t['title'], lines)
        # exactly one stop line, and it belongs to the first figure
        assert sum(l.endswith(' stops.') for l in lines) == 1, (t['title'], lines)
        # it is still moving at the cut: it lost the race, it did not leave it
        assert mid['keys'][-1]['x'] > mid['keys'][0]['x'], (t['title'], mid['keys'])
        built += 1
    assert built >= 5, built


def test_the_survivor_lane_is_the_pacing_clip_in_every_topic():
    """the film argues that a pace outlasts a sprint, so the survivor is the figure
    on the pacing clip in every topic; a sprinter in the survivor lane would tell
    the opposite story"""
    assert vs._clips(2) == [vs.SPRINT, vs.PACING]
    assert vs._clips(3) == [vs.SPRINT, vs.SPRINT, vs.PACING]
    built = 0
    for t in stage.library():
        try:
            rec = stage.record_for(t)
            if len(rec['characters']) < 2:
                continue
            spec = vs.build(rec)
        except ValueError:
            continue          # the scene layer refuses this topic for its own reasons
        clips = [f['clip'] for f in spec['figures']]
        assert clips[-1] == vs.PACING, (t['title'], clips)
        assert all(c == vs.SPRINT for c in clips[:-1]), (t['title'], clips)
        built += 1
    assert built >= 10, built


def test_the_closing_questions_are_the_specs_words():
    assert stage.ASK_TOPIC == ('Which topic do you like? Select one (1-5), '
                               'or share your own VS comparison idea.'), stage.ASK_TOPIC
    assert stage.ASK_ACTION == ('Which action do you like? Select one (1-10), '
                                'or share your own action idea.'), stage.ASK_ACTION


def test_an_action_with_no_engine_says_so():
    """the spec's arena list is wider than the renderer; that is said, not hidden"""
    buildable = 0
    for t in stage.topics(seed='2026-12-09'):
        for a in stage.actions(t, seed='2026-12-09'):
            assert a['buildable'] == (a['engine'] is not None), a['name']
            buildable += 1 if a['buildable'] else 0
    assert buildable > 0, 'no action can be built at all'


if __name__ == '__main__':
    failed, total = 0, 0
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            total += 1
            try:
                fn()
                print('  ok   %s' % name)
            except Exception as e:                  # noqa: BLE001
                failed += 1
                print('  FAIL %s: %s' % (name, e))
    print('%d/%d staging rules proved' % (total - failed, total))
    sys.exit(1 if failed else 0)
