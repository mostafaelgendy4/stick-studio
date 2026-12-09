"""The settings file, held to its limits.

The daily run reads `state/settings.json` at eight in the morning with nobody
watching, so a value it cannot honour has to be refused when it is typed, not
discovered by a run that builds three videos nobody asked for.
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import settings_store as S  # noqa: E402


def _tmp():
    d = tempfile.mkdtemp()
    S.STATE = d
    S.PATH = os.path.join(d, 'settings.json')
    return d


def test_a_missing_file_reads_as_the_defaults():
    _tmp()
    got = S.load()
    assert got['per_day'] == 2 and got['catchup_days_max'] == 2 and got['topics'] == [], got


def test_too_many_videos_a_day_is_refused():
    settings, errors = S.clean({'per_day': 9})
    assert errors and 'per_day' in errors[0], errors
    assert settings['per_day'] == 2, settings


def test_zero_videos_a_day_is_refused():
    settings, errors = S.clean({'per_day': 0})
    assert errors, errors
    assert settings['per_day'] == 2


def test_words_where_a_number_goes_are_refused():
    _settings, errors = S.clean({'per_day': 'two'})
    assert errors and 'whole number' in errors[0], errors


def test_catchup_is_bounded():
    assert S.clean({'catchup_days_max': 0})[0]['catchup_days_max'] == 0
    assert S.clean({'catchup_days_max': 8})[1], 'a week and a day of catchup was accepted'


def test_the_queue_keeps_his_order():
    q = ['sleep vs screens', 'discipline vs motivation', 'talent vs practice']
    settings, errors = S.clean({'topics': q})
    assert not errors, errors
    assert settings['topics'] == q, settings['topics']


def test_the_same_topic_twice_is_refused():
    settings, errors = S.clean({'topics': ['sleep vs screens', 'Sleep vs Screens']})
    assert errors and 'twice' in errors[0], errors
    assert len(settings['topics']) == 1, settings['topics']


def test_a_topic_longer_than_the_limit_is_refused():
    _settings, errors = S.clean({'topics': ['x' * (S.TOPIC_MAX + 1)]})
    assert errors and 'longer than' in errors[0], errors


def test_a_topic_that_is_only_spaces_is_dropped_quietly():
    settings, errors = S.clean({'topics': ['  ', 'sleep vs screens', '']})
    assert not errors, errors
    assert settings['topics'] == ['sleep vs screens'], settings['topics']


def test_saving_keeps_keys_the_run_wrote():
    _tmp()
    with open(S.PATH, 'w') as fh:
        json.dump({'per_day': 2, 'topics': [], 'catchup_days_max': 2,
                   'next_run_note': 'Last run 2026-12-09, 1 made.'}, fh)
    S.save({'per_day': 3, 'topics': ['a vs b'], 'catchup_days_max': 1})
    on_disk = json.load(open(S.PATH))
    assert on_disk['per_day'] == 3, on_disk
    assert on_disk['next_run_note'].startswith('Last run'), on_disk
    assert not os.path.exists(S.PATH + '.tmp'), 'a temp file was left behind'


def test_saving_an_invalid_value_writes_nothing():
    d = _tmp()
    before = sorted(os.listdir(d))
    try:
        S.save({'per_day': 99})
    except ValueError as e:
        assert 'per_day' in str(e), e
    else:
        raise AssertionError('an invalid value was saved')
    assert sorted(os.listdir(d)) == before, sorted(os.listdir(d))


if __name__ == '__main__':
    failed, total = 0, 0
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            total += 1
            try:
                fn()
                print('  ok   %s' % name)
            except Exception as e:                      # noqa: BLE001
                failed += 1
                print('  FAIL %s: %s' % (name, e))
    print('%d/%d settings rules proved' % (total - failed, total))
    sys.exit(1 if failed else 0)
