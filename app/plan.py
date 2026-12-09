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
import vs                                       # the versus builder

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
    """A topic in, a versus scene out.

    The format is the product: two figures, one ground, one of them stopping. The
    topic's own words name the two sides, the header, the last line and the slam.
    What the system picked goes into the scene as `chosen`, so the page can say it
    instead of asking first.
    """
    # a topic record arrives as JSON from the studio, so the scene is built from the
    # topic's own names, unit and action; a plain line of text still works
    record = json.loads(prompt) if prompt.lstrip().startswith('{') else prompt
    spec = vs.build(record)
    # the header is the topic's own title now, so the two names come from the record
    # rather than from a header that no longer carries them
    if isinstance(record, dict):
        a_name, b_name = record['characters'][0][0], record['characters'][1][0]
    else:
        a_name, b_name = spec['text']['header']['text'].split(' VS ')
    spec['publish'] = {
        'title': '%s vs %s' % (a_name.title(), b_name.title()),
        # the duration comes from the scene, never from a number typed here: this
        # said "twelve seconds" for a day after the clip became twenty-four
        'description': ('Two figures, one ground, %g seconds.\n\n'
                        'Made from one line of text: "%s".\n\n{credits}'
                        % (spec['duration'], prompt.strip().rstrip('.'))),
    }
    spec['chosen'] = {
        'archetype': 'versus',
        'because': 'the format is two figures against each other, and the topic names '
                   'both sides',
        'figures': [{'id': 'A', 'side': a_name, 'clip': 'cmu 07_01 walk',
                     'does': 'keeps walking'},
                    {'id': 'B', 'side': b_name, 'clip': 'cmu 16_35 run',
                     'does': 'runs, then stops'}],
        'missing': ['an arena that is not one shared road',
                    'a twist that turns, not just stops'],
        'length_s': spec['duration'],
    }
    return spec


def main():
    prompt, out = sys.argv[1], sys.argv[2]
    spec = build(prompt)
    json.dump(spec, open(out, 'w'), indent=1)
    print(json.dumps(spec['chosen'], indent=1))


if __name__ == '__main__':
    main()
