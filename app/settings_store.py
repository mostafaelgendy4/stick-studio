#!/usr/bin/env python3
"""The one file a person sets, and the screen that sets it.

`state/settings.json` is read by the daily run and written by the settings screen.
It is small on purpose: how many videos a day, how far a missed day may be made
up, and the topic queue in his own order.

A bad value is refused with the reason rather than written, because the alternative
is finding out at eight in the morning when a run builds three videos he did not
ask for. Unknown keys are kept, so the run's own notes survive a save.
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, 'state')
PATH = os.path.join(STATE, 'settings.json')

DEFAULTS = {'per_day': 2, 'catchup_days_max': 2, 'topics': []}
LIMITS = {'per_day': (1, 5), 'catchup_days_max': (0, 7)}
QUEUE_MAX = 50
TOPIC_MAX = 120


def load():
    if not os.path.exists(PATH):
        return dict(DEFAULTS)
    with open(PATH) as fh:
        raw = json.load(fh)
    return clean(raw)[0]


def clean(raw):
    """(settings, errors). Never raises: the screen shows what is wrong."""
    raw = dict(raw or {})
    out = dict(raw)
    errors = []

    for key, (lo, hi) in LIMITS.items():
        value = raw.get(key, DEFAULTS[key])
        try:
            value = int(value)
        except (TypeError, ValueError):
            errors.append('%s must be a whole number' % key)
            value = DEFAULTS[key]
        if not lo <= value <= hi:
            errors.append('%s must be between %d and %d' % (key, lo, hi))
            value = DEFAULTS[key]
        out[key] = value

    topics = raw.get('topics', [])
    if isinstance(topics, str):
        topics = [t for t in topics.splitlines()]
    if not isinstance(topics, list):
        errors.append('topics must be a list')
        topics = []
    kept, seen = [], set()
    for t in topics:
        t = ' '.join(str(t or '').split())
        if not t:
            continue
        if len(t) > TOPIC_MAX:
            errors.append('a topic is longer than %d characters: %s...' % (TOPIC_MAX, t[:40]))
            continue
        if t.lower() in seen:
            errors.append('the queue has the same topic twice: %s' % t)
            continue
        seen.add(t.lower())
        kept.append(t)
    if len(kept) > QUEUE_MAX:
        errors.append('the queue holds %d topics, the limit is %d' % (len(kept), QUEUE_MAX))
        kept = kept[:QUEUE_MAX]
    out['topics'] = kept
    return out, errors


def save(raw):
    """Write what the screen submitted, over what is already there.

    A caller that posts only its own fields must not wipe the keys the daily run
    wrote, so the file on disk is the base and the submission is laid over it.
    Raises ValueError when the result is not valid, and writes nothing then.
    """
    base = {}
    if os.path.exists(PATH):
        try:
            with open(PATH) as fh:
                base = json.load(fh)
        except (OSError, ValueError):
            base = {}
    base.update(raw or {})
    settings, errors = clean(base)
    if errors:
        raise ValueError('; '.join(errors))
    os.makedirs(STATE, exist_ok=True)
    tmp = PATH + '.tmp'
    with open(tmp, 'w') as fh:
        json.dump(settings, fh, indent=1, ensure_ascii=False)
        fh.write('\n')
    os.replace(tmp, PATH)
    return settings


if __name__ == '__main__':
    import sys
    print(json.dumps(load(), indent=1))
    if len(sys.argv) > 1:
        print('errors:', clean(json.loads(sys.argv[1]))[1])
