#!/usr/bin/env python3
"""The rules the slate lives by: it stays small, it never repeats, and it never
publishes.

Run:  python3 tests/test_slate.py [-v]
"""
import os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, APP)
import slate as Q
import daily

# the rules write a queue, so they write it in their own directory: a test that
# touched the real state would fill the studio's queue with the test's fake topics
Q.STATE = tempfile.mkdtemp(prefix='slate-test-')


TOPICS = ['WHO A?', 'WHO B?', 'WHO C?', 'WHO D?', 'WHO E?', 'WHO F?']


def _st(candidates=(), rendered=(), cap=None):
    return {'candidates': list(candidates), 'rendered': list(rendered),
            'max': cap if cap is not None else Q.MAX_CANDIDATES}


def test_the_queue_stops_at_the_cap():
    """filling from a library of thirty must not put thirty in the queue: the picture
    is one race whatever the topic says, so a full queue is a shelf of the same film"""
    out = Q.fill(TOPICS, [], _st())
    assert len(out) == Q.MAX_CANDIDATES, out
    assert Q.MAX_CANDIDATES <= 5, Q.MAX_CANDIDATES


def test_a_second_fill_changes_nothing():
    st = _st()
    first = Q.fill(TOPICS, [], st)
    second = Q.fill(TOPICS, [], st)
    assert first == second, (first, second)


def test_a_used_topic_never_comes_back():
    out = Q.fill(TOPICS, ['WHO A?', 'WHO B?'], _st())
    assert 'WHO A?' not in out and 'WHO B?' not in out, out
    assert out == ['WHO C?', 'WHO D?', 'WHO E?'], out


def test_an_empty_library_leaves_the_queue_empty():
    assert Q.fill([], [], _st()) == []


def test_rendering_takes_one_and_leaves_the_rest():
    st = _st(candidates=['WHO A?', 'WHO B?'])
    Q.save(Q.QUEUE, st)
    rec = Q.render_next(produce=lambda topic, outdir: {'title': topic, 'topic': topic,
                                                       'mp4': outdir + '/video.mp4'})
    assert rec['topic'] == 'WHO A?', rec
    after = Q.state()
    assert after['candidates'] == ['WHO B?'], after
    assert after['rendered'][0]['topic'] == 'WHO A?', after
    assert after['rendered'][0]['awaiting_review'] is True, after


def test_an_empty_queue_renders_nothing():
    Q.save(Q.QUEUE, _st())
    assert Q.render_next(produce=lambda *a: 1 / 0) is None


def test_the_queue_module_cannot_publish():
    """the one thing that must not exist is a path from the queue to the channel. The
    module may not create a release, upload an asset, or write the library the page
    is built from, and this reads its own source to prove it"""
    src = open(os.path.join(APP, 'slate.py')).read()
    for banned in ('release create', 'release upload', 'library.json',
                   'publish(', 'gh release'):
        assert banned not in src, banned


def test_the_day_count_is_read_from_the_library():
    """eight forced runs left the cursor claiming eight videos in one day, and the
    due-count was wrong for the rest of it. The count now comes from the library"""
    today = '2026-12-09'
    lib = [{'day': today}, {'day': today}, {'day': '2026-12-08'}]
    assert daily.made_on(lib, today) == 2
    settings = {'per_day': 2, 'catchup_days_max': 2}
    cursor = {'last_day': today, 'made_today': 8}
    assert daily.due(settings, cursor, today, lib) == 0
    # the stored tally cannot change the answer
    assert daily.due(settings, {'last_day': today, 'made_today': 0}, today, lib) == 0
    assert daily.due(settings, cursor, today, []) == 2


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
    print('%d/%d slate rules proved' % (len(TESTS) - bad, len(TESTS)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
