#!/usr/bin/env python3
"""Prompt to scene. The only thing the person types is the idea.

This is the planner's first shape: it reads the prompt, picks the archetype it can
serve today (walk a chart), and writes the four text roles from the prompt's own
words, within the reading budget the text layer enforces. What it chose goes into
the scene as `chosen`, so the page can tell him what the system picked instead of
asking him first.
"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scene'))
import _video1                                  # the archetype builder

CPS = 14.0                                      # characters a second, from text.py
STOP = {'the', 'a', 'an', 'of', 'and', 'to', 'in', 'is', 'it', 'that', 'you', 'your',
        'my', 'me', 'for', 'on', 'with', 'about', 'how', 'why', 'what', 'when'}


def fit(text, seconds):
    """the longest prefix of the sentence that fits the slot's reading budget"""
    room = int(seconds * CPS)
    if len(text) <= room:
        return text
    cut = text[:room].rsplit(' ', 1)[0].rstrip(',.;:')
    return cut or text[:room]


def keywords(prompt):
    words = [w.strip('.,!?;:"\'').lower() for w in prompt.split()]
    words = [w for w in words if w and w not in STOP and len(w) > 2]
    return words


def build(prompt):
    spec = _video1.build()
    kw = keywords(prompt)
    label = (kw[0] if kw else 'PROGRESS').upper()[:11]
    slam = (kw[-1] if kw else 'COMPOUND').upper()[:10] + '.'
    stmt = fit(prompt.strip().rstrip('.'), 3.8)
    items = spec['text']['items']
    for it in items:
        if it['role'] == 'label':
            it['line'] = label
        elif it['role'] == 'statement' and abs(it['t0'] - 1.2) < 0.01:
            it['line'] = stmt
        elif it['role'] == 'slam':
            it['line'] = slam
    spec['publish'] = {
        'title': (prompt.strip().split('.')[0][:70] or 'Untitled'),
        'description': ('%s\n\nMade from one line of text, thirty-four seconds, one metaphor.\n\n'
                        '{credits}' % stmt.rstrip('.') + '.'),
    }
    spec['chosen'] = {
        'archetype': 'walk a chart',
        'because': 'the prompt reads as slow progress, which is the one archetype built so far',
        'clip': 'cmu 07_01 walk',
        'label': label, 'slam': slam, 'statement': stmt,
        'length_s': spec['duration'], 'accent': '#ffb04a',
    }
    return spec


def main():
    prompt, out = sys.argv[1], sys.argv[2]
    spec = build(prompt)
    json.dump(spec, open(out, 'w'), indent=1)
    print(json.dumps(spec['chosen'], indent=1))


if __name__ == '__main__':
    main()
