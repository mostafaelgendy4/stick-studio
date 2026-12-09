"""The publishing rules that a run cannot be allowed to get wrong.

A release tag names one video. It used to be built from the date and the
position within that single run, so two runs on the same day computed the same
tag: the second `gh release create` failed quietly and its upload replaced the
first video. A finished versus clip was lost that way.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import daily  # noqa: E402


def test_two_videos_the_same_day_get_two_tags():
    taken = set()
    first = daily.unique_tag('2026-12-09', 'discipline vs motivation', lambda t: t in taken)
    taken.add(first)
    second = daily.unique_tag('2026-12-09', 'discipline vs motivation', lambda t: t in taken)
    assert first != second, (first, second)
    assert second == first + '-2', second


def test_a_tag_is_readable_and_git_safe():
    tag = daily.unique_tag('2026-12-09', 'Why Discipline Beats Motivation!', lambda t: False)
    assert tag == 'v-2026-12-09-why-discipline-beats-motivation', tag
    assert ' ' not in tag and '!' not in tag


def test_a_topic_with_no_letters_still_gets_a_tag():
    assert daily.unique_tag('2026-12-09', '***', lambda t: False) == 'v-2026-12-09-video'


def test_an_existing_release_is_never_reused():
    """a tag that already exists must be walked past, not clobbered"""
    existing = {'v-2026-12-09-one', 'v-2026-12-09-one-2'}
    tag = daily.unique_tag('2026-12-09', 'one', lambda t: t in existing)
    assert tag == 'v-2026-12-09-one-3', tag


if __name__ == '__main__':
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            try:
                fn()
                print('  ok   %s' % name)
            except Exception as e:                  # noqa: BLE001
                failed += 1
                print('  FAIL %s: %s' % (name, e))
    print('%d/%d publishing rules proved' % (4 - failed, 4))
    sys.exit(1 if failed else 0)
