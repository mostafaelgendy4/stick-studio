#!/usr/bin/env python3
"""The vocabulary: from an idea to a physical fact.

A scene is not a drawing of a word. It is a physical situation that behaves the way
the idea behaves: something in the way, something carried, something accumulating,
something weighed against something else. The reference channel's whole trick is
that the drawing is simple because the mapping is doing the work, so this file is
the mapping and nothing else. It draws nothing.

Three layers, in this order:

  the twenty      physical situations, each declared with what it means, what the
                  figure does in it, and how the figure fails. Four of them carry a
                  `draw` field naming the prop that already draws them.

  the reading     what an idea is made of, in the terms the situations are chosen
                  from: is something in the way, is something carried, does
                  something accrue, is there a stretch with a far end, are two
                  things weighed. The evidence is lexical, because there is no
                  language model here, and that is the honest limit of this file.
                  What keeps it from being a lookup is that no single piece of
                  evidence picks a situation on its own: a cue is worth a point, a
                  situation needs the points its own `needs` list names, and the
                  winner has to beat every other situation that scored.

  the choice      the situation with the most evidence, the reason it won in the
                  idea's own terms, and the reason the runners-up lost. A situation
                  that is declared but not built is named as such rather than
                  quietly swapped for one that is: the tool should know what it
                  cannot draw yet.

Determinism: the reading is a pure function of the idea's text, ties are broken by
the order the situations are declared, and the same idea always reads the same.
"""
import re, sys

# ---------------- the twenty ----------------
# `needs` names the evidence a situation is selected by. `draw` is the prop that
# already draws it; a situation without one is declared and not built, and the tool
# says so by name instead of substituting a shape it has.
DECLARED = [
    {'id': 'obstruction',
     'physical': 'a wall standing in the way, one level taller than the last',
     'means': 'the thing in the way does not move; the person has to',
     'figure_does': 'climbs it level by level, and each level is higher than the last',
     'fails': 'stops at the base with a hand flat on the wall',
     'needs': ['barrier'], 'draw': 'arena_wall'},
    {'id': 'distance',
     'physical': 'the floor breaking away, with nothing under the feet',
     'means': 'the cost is the ground between here and there, not the effort of one step',
     'figure_does': 'runs to the lip and crosses it',
     'fails': 'stops at the lip and looks down',
     'needs': ['span'], 'draw': 'chasm'},
    {'id': 'balance',
     'physical': 'a scale with two pans and one beam',
     'means': 'what is put on one side against what is put on the other',
     'figure_does': 'puts something in one pan and stands in it',
     'fails': 'the pan it stands in goes up',
     'needs': ['worth'], 'draw': 'scale'},
    {'id': 'growth',
     'physical': 'a stack that grows one block at a time',
     'means': 'something small added again and again until it is a structure',
     'figure_does': 'puts one block on another and steps up with it',
     'fails': 'the stack comes down and it starts from the floor',
     'needs': ['accrual', 'repeat'], 'draw': 'blocks'},

    # declared, not built. Each is a physical fact this renderer could draw with a
    # prop it already has, once the mapping has earned it.
    {'id': 'weight',
     'physical': 'a bar loaded heavier each round',
     'means': 'the cost is carried in the body, not in the ground',
     'figure_does': 'lifts it, holds it, and does not put it down',
     'fails': 'the bar goes back to the floor',
     'needs': ['load'], 'draw': None},
    {'id': 'opening',
     'physical': 'a door that opens a little at a time',
     'means': 'a way through that has to be chosen before it can be used',
     'figure_does': 'turns the handle and walks into the light',
     'fails': 'walks past the door',
     'needs': ['choice'], 'draw': None},
    {'id': 'reflection',
     'physical': 'a mirror that shows the figure back to itself',
     'means': 'the thing being measured is the person, not the world',
     'figure_does': 'stands in front of it and does not turn away',
     'fails': 'turns its back on the glass',
     'needs': ['self'], 'draw': None},
    {'id': 'tension',
     'physical': 'a rope pulled from both ends',
     'means': 'two forces held against each other until one lets go',
     'figure_does': 'pulls and does not slacken',
     'fails': 'the rope goes slack in its hands',
     'needs': ['pull'], 'draw': None},
    {'id': 'heat',
     'physical': 'a flame that shrinks as the fuel runs out',
     'means': 'energy that is spent, not energy that is stored',
     'figure_does': 'cups it and keeps it alive',
     'fails': 'the flame goes out',
     'needs': ['energy'], 'draw': None},
    {'id': 'flow',
     'physical': 'a tank filling from a pipe',
     'means': 'a level that rises whether or not anyone is watching',
     'figure_does': 'opens the pipe and waits',
     'fails': 'the tank drains through a hole it did not see',
     'needs': ['fill'], 'draw': None},
    {'id': 'erosion',
     'physical': 'a stone worn thinner by water',
     'means': 'change too slow to see in one frame and impossible to miss in a hundred',
     'figure_does': 'stands still while it happens',
     'fails': 'nothing fails; the stone is simply gone',
     'needs': ['wear'], 'draw': None},
    {'id': 'tide',
     'physical': 'a tide going out and coming back',
     'means': 'a cycle that returns whether the figure is ready or not',
     'figure_does': 'waits for it and moves when it turns',
     'fails': 'is caught standing where the water was',
     'needs': ['cycle'], 'draw': None},
    {'id': 'crossing',
     'physical': 'a bridge that loses a plank every step',
     'means': 'a way across that is used up by using it',
     'figure_does': 'walks without stopping to check',
     'fails': 'stops to test the next plank',
     'needs': ['trust'], 'draw': None},
    {'id': 'stair',
     'physical': 'a staircase that gets longer as it is climbed',
     'means': 'progress that does not shorten the way ahead',
     'figure_does': 'climbs and does not count the steps',
     'fails': 'sits down on a step',
     'needs': ['progress'], 'draw': None},
    {'id': 'net',
     'physical': 'a net stretched under a fall',
     'means': 'the thing that makes a fall survivable',
     'figure_does': 'falls and is caught',
     'fails': 'falls where the net is not',
     'needs': ['safety'], 'draw': None},
    {'id': 'seed',
     'physical': 'a seed going into soil',
     'means': 'a beginning too small to look like anything yet',
     'figure_does': 'waters it and walks away',
     'fails': 'digs it up to check on it',
     'needs': ['start'], 'draw': None},
    {'id': 'knot',
     'physical': 'a knot pulled tighter',
     'means': 'a constraint that tightens with every attempt to escape it',
     'figure_does': 'pulls at it',
     'fails': 'pulls harder',
     'needs': ['constraint'], 'draw': None},
    {'id': 'wheel',
     'physical': 'a wheel turning on an axle',
     'means': 'the same motion, again, doing the work',
     'figure_does': 'turns it and keeps turning it',
     'fails': 'lets go of the handle',
     'needs': ['repetition'], 'draw': None},
    {'id': 'sand',
     'physical': 'sand running out of a glass',
     'means': 'a fixed amount of time that does not care how it is spent',
     'figure_does': 'works while it runs',
     'fails': 'watches it run',
     'needs': ['deadline'], 'draw': None},
    {'id': 'fade',
     'physical': 'a light going down slowly',
     'means': 'an ending that arrives without a single moment to point at',
     'figure_does': 'keeps working in less and less light',
     'fails': 'stops when it can no longer see',
     'needs': ['ending'], 'draw': None},
]

PRIMITIVES = {p['id']: p for p in DECLARED}
ORDER = [p['id'] for p in DECLARED]
BUILT = [p['id'] for p in DECLARED if p['draw']]


# ---------------- the reading ----------------
# Each cue is a kind of evidence, not a topic label: what the idea says about the
# shape of the situation. The words under a cue are the ways English says that
# thing, and a cue is worth one point to any situation whose `needs` names it.
CUES = {
    'barrier': ('block', 'blocked', 'wall', 'obstacle', 'stuck', 'refuse', 'refused',
                'limit', 'ceiling', 'closed', 'door', 'gate', 'prevent', 'stops',
                'stop', 'hard', 'difficult', 'fear', 'afraid', 'quit'),
    'span': ('long', 'far', 'distance', 'road', 'journey', 'mile', 'miles', 'step',
             'steps', 'until', 'last', 'lasts', 'keep', 'keeps', 'stay', 'endure',
             'outlast', 'consistency', 'consistent', 'patience', 'slow', 'steady',
             'years', 'year', 'gap', 'cross', 'crossing', 'beyond'),
    'worth': ('worth', 'value', 'trust', 'respect', 'love', 'priority', 'compare',
              'comparison', 'jealous', 'envy', 'cost', 'price', 'weigh', 'weighs',
              'matters', 'cheap', 'expensive', 'equal'),
    'comparison': ('vs', 'versus', 'beats', 'beat', 'over', 'than', 'instead', 'or',
                   'against', 'better', 'worse', 'more', 'less', 'but'),
    'accrual': ('build', 'built', 'building', 'grow', 'growth', 'learn', 'compound',
                'practice', 'habit', 'skill', 'save', 'saved', 'inch', 'improve',
                'progress', 'one at a time', 'little by little', 'accumulate'),
    'repeat': ('again', 'every', 'each', 'daily', 'day', 'days', 'rep', 'reps',
               'repeat', 'repeatedly', 'always', 'never miss'),
    'load': ('weight', 'load', 'burden', 'carry', 'carried', 'hold', 'held',
             'pressure', 'heavy', 'shoulder', 'bear', 'lift', 'pull'),
    'choice': ('choice', 'choose', 'decide', 'decision', 'option', 'opportunity'),
    'self': ('yourself', 'myself', 'who you are', 'identity', 'mirror', 'honest',
             'honesty', 'ego', 'character'),
    'pull': ('conflict', 'fight', 'tension', 'pull', 'push', 'against each other'),
    'energy': ('burn', 'burnout', 'tired', 'energy', 'fuel', 'rest', 'sleep',
               'exhausted', 'flame'),
    'fill': ('fill', 'full', 'empty', 'pour', 'cup', 'tank', 'water', 'overflow'),
    'wear': ('wear', 'worn', 'erode', 'erosion', 'slowly', 'years of', 'grind'),
    'cycle': ('cycle', 'season', 'return', 'returns', 'again and again', 'tide',
              'wave', 'routine'),
    'trust': ('trust', 'faith', 'believe', 'rely', 'plank', 'bridge', 'fragile',
              'break', 'breaks'),
    'progress': ('progress', 'level', 'levels', 'higher', 'climb', 'climbing',
                 'stair', 'stairs', 'up'),
    'safety': ('safe', 'safety', 'support', 'fall', 'falls', 'net', 'protect',
               'protecton', 'risk'),
    'start': ('start', 'begin', 'began', 'beginning', 'seed', 'small', 'first'),
    'constraint': ('trap', 'trapped', 'knot', 'tight', 'tighter', 'stuck', 'cannot',
                   "can't", 'anxiety', 'worry', 'overthinking'),
    'repetition': ('repetition', 'repeat', 'routine', 'every day', 'same', 'again'),
    'deadline': ('time', 'deadline', 'late', 'run out', 'running out', 'limited',
                 'only', 'end of'),
    'ending': ('end', 'ending', 'lost', 'loss', 'gone', 'fade', 'fades', 'death',
               'over', 'finished'),
}

# A cue is worth one point. A situation scores the points its `needs` list names.
# Two sides weighed counts for more than one word that merely mentions trust, which
# is why a comparison is scored twice: once as a structure, once as a cue.
STRUCTURE = {'comparison': 2}


def _words(idea):
    return re.findall(r"[a-z']+", idea.lower())


def _sides(idea):
    """the two things an idea sets against each other, if it does"""
    low = ' %s ' % idea.lower()
    for sep in (' vs ', ' versus ', ' vs. ', ' beats ', ' over ', ' than ',
                ' instead of ', ' against '):
        if sep in low:
            i = low.index(sep)
            left = low[:i].strip(' .,')
            right = low[i + len(sep):].strip(' .,')
            if left and right:
                return [left, right]
    return None


def read(idea):
    """what the idea is made of, with the evidence that says so.

    The reading is a pure function of the words: no clock, no random, no order
    dependence, so the same idea reads the same twice.
    """
    low = ' %s ' % (idea or '').lower()
    words = set(_words(idea or ''))
    hits = {}
    for cue, keys in CUES.items():
        found = [k for k in keys if (' %s ' % k in low) or (k in words)]
        if found:
            hits[cue] = sorted(found)
    sides = _sides(idea or '')
    out = {'idea': (idea or '').strip(), 'sides': sides, 'hits': hits,
           'scores': {}, 'tied': []}
    if sides:
        hits.setdefault('comparison', []).append(' vs '.join(sides))
    for pid in ORDER:
        p = PRIMITIVES[pid]
        score = 0
        for need in p['needs']:
            if need in hits:
                score += 1
                if need == 'comparison':
                    score += STRUCTURE['comparison']
        out['scores'][pid] = score
    # A comparison with nothing weighed, nothing carried and nothing blocking can
    # only be separated in a picture by how long each side keeps going. That is a
    # stretch, so distance gets the points even when no word in the idea says
    # "distance": the structure says it. This is the one place the rule reads the
    # shape of the idea rather than its words.
    if sides and not ({'worth', 'load', 'barrier'} & set(hits)):
        out['scores']['distance'] += 2
        out['rule'] = ('two sides, nothing weighed, nothing carried and nothing '
                       'blocking: the only difference a picture can show is endurance')
    best = max(out['scores'].values()) if out['scores'] else 0
    out['tied'] = [pid for pid in ORDER if out['scores'][pid] == best and best > 0]
    return out


# ---------------- the choice ----------------
# Why each built situation is the one, said in the idea's own terms. These read like
# a person arguing for a shape, and they have to, because a reason nobody could have
# thought of is not a reason.
WHY = {
    'obstruction': ('something is in the way and it is not going to move, and nothing '
                    'here is a quantity or a comparison. That leaves one physical fact: '
                    'a wall the figure has to get over, failing by stopping at the base.'),
    'distance': ('the difference is how long each side keeps going, not how hard '
                 'either one pushes, so the idea is a stretch that has to be covered. '
                 'The floor breaking away does that with nothing underneath: the '
                 'figure crosses it, and it fails at the lip.'),
    'balance': ('what is being measured is worth, not size, so the two things have to '
                'be put on one beam and seen to tip. That is a scale: two pans and the '
                'figure standing in one of them.'),
    'growth': ('nothing is in the way and nothing is being weighed; something small is '
               'added again and again. That is a stack: one block on another, and the '
               'figure stepping up with it.'),
}

NOT_WHY = {
    'obstruction': 'nothing here blocks anything',
    'distance': 'there is no stretch to cover',
    'balance': 'nothing is being weighed against anything',
    'growth': 'nothing accumulates',
}


def _table(idea):
    """the table's own answer: the floor under every other reader.

    A declared situation that is not built is named as such: the tool reports what
    it cannot draw instead of substituting the nearest shape it has.
    """
    r = read(idea)
    if not r['tied']:
        return {'idea': r['idea'], 'primitive': None, 'built': False,
                'reason': ('This names no physical fact in the vocabulary: nothing is '
                           'in the way, nothing is carried, nothing accumulates and '
                           'nothing is weighed. Drawing it would be guessing.'),
                'reading': r}
    pid = r['tied'][0]                    # ties break in declaration order
    p = PRIMITIVES[pid]
    won = r['scores'][pid]
    beaten = [(q, r['scores'][q]) for q in BUILT if q != pid and q in r['scores']]
    lost = '; '.join('%s (%d)' % (q, s) for q, s in beaten if s < won)
    if p['draw']:
        reason = WHY.get(pid, p['means'])
        if r['sides']:
            reason = ('%s and %s are the two sides, and ' % (r['sides'][0], r['sides'][1])
                      + reason)
        reason = reason[0].upper() + reason[1:]
        if r.get('rule'):
            reason += ' No word in it says so, but the structure does: %s.' % r['rule']
        if lost:
            reason += ' It beat %s.' % lost
        return {'idea': r['idea'], 'primitive': pid, 'built': True,
                'draw': p['draw'], 'physical': p['physical'], 'means': p['means'],
                'figure_does': p['figure_does'], 'fails': p['fails'],
                'reason': reason, 'reading': r}
    return {'idea': r['idea'], 'primitive': pid, 'built': False,
            'physical': p['physical'], 'means': p['means'],
            'reason': ('This reads as %s: %s. That situation is declared and not built, '
                       'so the honest answer is that the studio cannot draw this idea yet, '
                       'rather than drawing it as the nearest thing it has.'
                       % (pid, p['means'])),
            'reading': r}


# ---------------- a reader on top of the table ----------------
# A model may answer first, and it may not break anything. It answers with one of the
# declared ids and nothing else: never a new shape, never prose. If it names something
# undeclared, names nothing, raises, or is not there at all, the table answers exactly
# as it does with no reader. The table is the floor; the model is an upgrade.
MIN_REASON = 80          # a reason shorter than this is a label, not a reason


def _check(idea, answer):
    """validate a reader's answer against the vocabulary. Returns (clean, why_not)."""
    if answer is None:
        return None, 'the reader answered nothing'
    if not isinstance(answer, dict):
        return None, 'the reader answered %r, which is not an answer' % (answer,)
    pid = answer.get('primitive')
    if pid not in PRIMITIVES:
        return None, ('the reader answered %r, which is not one of the %d declared '
                      'situations' % (pid, len(DECLARED)))
    out = dict(answer)
    reason = (out.get('reason') or '').strip()
    out['thin_reason'] = len(reason) < MIN_REASON
    out['evidence'] = list(out.get('evidence') or [])
    out['rejected'] = list(out.get('rejected') or [])
    if out['thin_reason'] and not out['evidence']:
        return None, ('the reader answered %r with no evidence and no reason beyond '
                      '%r, which is a label rather than a reading' % (pid, reason))
    return out, None


def choose(idea, reader=None):
    """the situation this idea behaves like.

    With no reader this is the table, offline and free. With a reader, the reader
    answers first and the table is the floor: an answer that is undeclared, empty,
    thin, or raised never reaches the caller, and the table's answer is returned
    with a note saying the reader was passed over and why.
    """
    table = _table(idea)
    if reader is None:
        table['reader'] = {'used': False, 'why': 'no reader configured: the table answered'}
        return table
    try:
        raw = reader(idea, [p['id'] for p in DECLARED])
    except Exception as exc:                      # a reader must never break a build
        table['reader'] = {'used': False, 'why': 'the reader failed: %s' % (exc,)}
        return table
    clean, why = _check(idea, raw)
    if clean is None:
        table['reader'] = {'used': False, 'why': why}
        return table
    out = _table(idea)
    out['primitive'] = clean['primitive']
    p = PRIMITIVES[clean['primitive']]
    out['built'] = bool(p['draw'])
    out['reason'] = (clean.get('reason') or '').strip()
    out['evidence_reader'] = clean['evidence']
    out['rejected_reader'] = clean['rejected']
    out['thin_reason'] = clean['thin_reason']
    out['table_primitive'] = table['primitive']
    out['table_reason'] = table['reason']
    out['reader'] = {'used': True, 'why': 'the reader answered with a declared situation'}
    if not p['draw']:
        out['reason'] = ('This reads as %s, which is declared and not built, so the '
                         'studio cannot draw this idea yet.' % p['id'])
    return out


def answer(c):
    """the one line whoever is feeding the tool needs, drawn or refused"""
    if c.get('built'):
        return '%s: %s' % (c['primitive'], c['reason'])
    return ('Cannot draw this yet: the idea is %s, and %s is not built.'
            % (c.get('primitive') or 'not in the vocabulary', c.get('primitive') or 'it'))


def compare(ideas, reader=None):
    """the table and the reader on the same ideas, side by side.

    The only way to know whether a reader is reading the idea or writing a plausible
    sentence is to put it next to a dumb baseline and look at both answers.
    """
    rows = []
    for idea in ideas:
        t = _table(idea)
        r = choose(idea, reader) if reader else None
        rows.append({'idea': idea, 'table': t, 'reader': r,
                     'same': (r or {}).get('primitive') == t['primitive'],
                     'fallback': bool(r and not r.get('reader', {}).get('used'))})
    return rows


def main(argv):
    if not argv:
        print(__doc__)
        print('built: %s' % ', '.join(BUILT))
        print('declared: %d' % len(DECLARED))
        return 0
    for idea in argv:
        c = choose(idea)
        print('answer    : %s' % answer(c))
        print('idea      : %s' % c['idea'])
        print('primitive : %s%s' % (c['primitive'], '' if c['built'] else '  (not built)'))
        print('reason    : %s' % c['reason'])
        hits = c['reading']['hits']
        print('evidence  : %s' % ', '.join('%s=%s' % (k, '/'.join(v))
                                           for k, v in sorted(hits.items())))
        print('scores    : %s' % ', '.join('%s %d' % (k, v) for k, v in
                                           sorted(c['reading']['scores'].items(),
                                                  key=lambda kv: -kv[1])[:4]))
        print('')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
