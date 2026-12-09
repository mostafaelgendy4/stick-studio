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
    assert any('CHASER' in l and 'BUILDER' in l for l in lines), lines
    assert spec['hud']['unit'] == 'COINS', spec['hud']['unit']
    assert spec['hud']['keys'][-1]['v'] == 30, spec['hud']['keys'][-1]
    text.plan(spec)                                   # every line fits its slot


def test_the_survivor_is_the_one_left_at_the_end():
    t = {x['title']: x for x in stage.library()}['WHO GETS RICH?']
    spec = vs.build(stage.record_for(t))
    slam = [i['line'] for i in spec['text']['items'] if i['role'] == 'slam'][0]
    assert slam == 'BUILDER.', slam


def test_a_third_character_is_refused_not_dropped():
    """the scene draws two lanes; a three-way topic says so instead of losing one"""
    t = {x['title']: x for x in stage.library()}['WHO BECOMES THE BEST?']
    try:
        vs.build(stage.record_for(t))
    except ValueError as e:
        assert 'two lanes' in str(e), e
    else:
        raise AssertionError('a three-character topic was built as if it had two')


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
