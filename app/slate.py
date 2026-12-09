#!/usr/bin/env python3
"""The slate: it fills, it renders, and it stops. It never publishes.

Two rules hold this file together, and both are tested:

  It never reaches the channel. Nothing here creates a release, uploads an asset,
  or writes the library the page is built from. A rendered video sits in build/
  with its record in state/queue.json and waits for a person to look at it.

  It stays small. The picture today is one race on three lanes whatever the topic
  says, so filling the queue from the whole library would produce a shelf of clips
  that look the same. The queue holds a handful of candidates and stops there
  until the picture changes.

State: state/queue.json
  candidates   the topics waiting, in order
  rendered     what has been rendered and is waiting for a person, with its path
"""
import argparse, datetime, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, 'state')
WORK = os.path.join(ROOT, 'build')
QUEUE = 'queue.json'

# Small on purpose. Raise it when the arena itself is in the picture and the topics
# stop rendering the same film.
MAX_CANDIDATES = 3


def load(name, default):
    p = os.path.join(STATE, name)
    if not os.path.exists(p):
        return default
    with open(p) as fh:
        return json.load(fh)


def save(name, obj):
    os.makedirs(STATE, exist_ok=True)
    p = os.path.join(STATE, name)
    tmp = p + '.tmp'
    with open(tmp, 'w') as fh:
        json.dump(obj, fh, indent=1)
        fh.write('\n')
    os.replace(tmp, p)


def state():
    return load(QUEUE, {'candidates': [], 'rendered': [], 'max': MAX_CANDIDATES})


def fill(topics, used, st=None, n=None):
    """topics waiting to be made: not already used, not already waiting, and no more
    than the cap. Filling twice changes nothing."""
    st = st or state()
    cap = n if n is not None else int(st.get('max', MAX_CANDIDATES))
    cap = min(cap, MAX_CANDIDATES) if n is None else min(cap, MAX_CANDIDATES)
    taken = set(used) | set(st.get('candidates', []))
    out = list(st.get('candidates', []))
    for t in topics:
        if len(out) >= cap:
            break
        if t in taken:
            continue
        out.append(t)
        taken.add(t)
    st['candidates'] = out
    st['max'] = cap
    save(QUEUE, st)
    return out


def render_next(topics_by_title=None, produce=None):
    """render the first candidate and stop. Returns the record, or None if the queue
    is empty. Nothing is published: the video and its record wait in build/."""
    st = state()
    if not st.get('candidates'):
        return None
    topic = st['candidates'][0]
    if produce is None:                     # imported late so --fill needs no ffmpeg
        import daily
        produce = daily.produce
    day = datetime.date.today().isoformat()
    outdir = os.path.join(WORK, 'queue-%s-%s' % (day, abs(hash(topic)) % 10000))
    rec = produce(topic, outdir)
    rec['day'] = day
    rec['topic'] = topic
    rec['awaiting_review'] = True
    st['candidates'] = st['candidates'][1:]
    st.setdefault('rendered', []).insert(0, rec)
    save(QUEUE, st)
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--fill', action='store_true', help='top the queue up to the cap')
    ap.add_argument('--render', action='store_true',
                    help='render the next candidate and stop; never publishes')
    ap.add_argument('--status', action='store_true')
    a = ap.parse_args()
    if a.fill:
        import daily
        topics = [t['title'] for t in _library_topics()]
        used = load('cursor.json', {'used': []}).get('used', [])
        out = fill(topics, used)
        print('queue: %d waiting (%s)' % (len(out), ', '.join(out)))
    if a.render:
        rec = render_next()
        if rec is None:
            print('queue empty: nothing to render')
        else:
            print('rendered %r -> %s (waiting for a person)' % (rec['title'], rec['mp4']))
    if a.status:
        st = state()
        print('candidates:', st.get('candidates') or 'none')
        print('rendered, awaiting review: %d' % len(st.get('rendered', [])))
        for r in st.get('rendered', [])[:5]:
            print('  %s  %s' % (r.get('title'), r.get('mp4')))


def _library_topics():
    """the studio's topic library, as the picker holds it"""
    import stage
    return stage.library()


if __name__ == '__main__':
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    main()
