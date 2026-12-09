#!/usr/bin/env python3
"""The copy: every string that reaches a frame, in one file.

`copy/video_copy.json` holds every word the viewer can read, and nothing in `scene/`
or `app/` writes one. The values in it are placeholders until the owner sends his
own: they exist so the video has something to render, not because anyone approved
them. Replacing a value is the whole of the edit; no animation code is touched,
because no animation code holds a string.

The shape is two blocks:

  shared   the lines that are built out of a topic's own names: `intro` ({left}
           against {right}), `stop` ({name} stops), `stumble`, `slam`, the unit
           words, the watermark and caption, and the publish text. Change the house
           phrasing once here and it changes on every clip.

  topics   one entry per topic id from app/stage_library.json: `title`,
           `arena_line`, `climax`, `names` left to right in the order they stand,
           and `counter` (unit, the word for one, and the target).

A topic with no entry is refused by name rather than rendered with whatever string
was nearest, and `python3 scene/words.py --check` lists what is missing. A topic he
types himself has no entry and no id, and its own words are the copy: they are
already his.
"""
import json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, 'copy', 'video_copy.json')
LIBRARY = os.path.join(ROOT, 'app', 'stage_library.json')

_cache = None


def book():
    global _cache
    if _cache is None:
        with open(PATH) as fh:
            _cache = json.load(fh)
    return _cache


def forget():
    """drop the cache: a build that has just been handed new copy reads it"""
    global _cache
    _cache = None


def shared(key, **fields):
    """one of the lines built from a topic's names, filled and returned"""
    try:
        tpl = book()['shared'][key]
    except KeyError:
        raise KeyError('the copy file has no shared line %r: %s' % (key, PATH))
    return tpl.format(**fields) if fields else tpl


def unit_words(unit):
    """what the counter is called, in the plural and at one"""
    units = book()['shared'].get('units') or {}
    if unit not in units:
        raise KeyError('the copy file has no word for the unit %r: %s' % (unit, PATH))
    return {'unit': unit, 'unit_one': units[unit]}


def topic(key):
    """the copy for one topic, by id. Missing is refused, never defaulted."""
    topics = book().get('topics') or {}
    if key not in topics:
        raise KeyError('no copy for topic %r in %s: every topic that can reach a '
                       'frame needs an entry, and `python3 scene/words.py --check` '
                       'lists the ones that do not have one' % (key, PATH))
    return topics[key]


def for_record(rec):
    """the copy for a build record, or None when the record is his own words.

    A topic from the library carries an id and takes every string from the file. A
    topic he typed has no id and no entry, and the record's own words are the copy.
    """
    if rec.get('custom'):
        return None            # his own idea: the record's words are already his
    key = rec.get('id')
    if not key:
        return None
    return topic(key)          # raises by name when the file has no entry for it


def missing():
    """library topics with no entry in the copy file"""
    with open(LIBRARY) as fh:
        lib = json.load(fh)['topics']
    have = book().get('topics') or {}
    return [t['id'] for t in lib if t['id'] not in have]


def stale():
    """entries in the copy file for topics the library no longer has"""
    with open(LIBRARY) as fh:
        lib = json.load(fh)['topics']
    known = set(t['id'] for t in lib)
    return sorted(k for k in (book().get('topics') or {}) if k not in known)


def _seed():
    """add an entry for every library topic that has none, from the library's own
    placeholder words, so a new topic cannot render an empty frame"""
    import subprocess
    out = subprocess.run([sys.executable, os.path.join(ROOT, 'app', 'copybook.py')],
                         capture_output=True, text=True)
    sys.stdout.write(out.stdout)
    sys.stderr.write(out.stderr)
    return out.returncode


def main(argv):
    if '--check' in argv:
        bad = missing()
        for k in bad:
            print('missing copy: %s' % k)
        for k in stale():
            print('copy for a topic that no longer exists: %s' % k)
        print('%d topic(s) without copy, %d stale' % (len(bad), len(stale())))
        return 1 if (bad or stale()) else 0
    if '--seed' in argv:
        return _seed()
    print(__doc__)
    print('copy file: %s' % PATH)
    print('topics with copy: %d' % len(book().get('topics') or {}))
    print('usage: python3 scene/words.py [--check|--seed]')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
