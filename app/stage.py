#!/usr/bin/env python3
"""The two stages before any production: five topics, then ten actions.

MASTER PROMPT V5 stops twice before it renders anything. First it offers exactly
five VS topics and waits for a person to pick one. Then it offers exactly ten
visual actions for that topic and waits again. This module owns both stages as
data: the screen draws what it is handed, and the daily run picks for itself when
nobody is there. Neither of them invents a topic.

What comes out is deterministic in its seed, so asking the same day twice gives
the same answer, and a test can hold the shape the spec asks for: exactly five,
exactly ten, every field filled, no two alike, and the closing question worded
exactly as written.

Nothing here renders. Each arena says which engine can build it, and most of them
say none, because the renderer today builds one thing: figures walking a shared
course with a counter. An arena without an engine is still offered - the spec's
list is wider than the renderer - but it is offered as not buildable yet instead
of pretending.
"""
import json
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
LIBRARY = os.path.join(HERE, 'stage_library.json')

ASK_TOPIC = 'Which topic do you like? Select one (1-5), or share your own VS comparison idea.'
ASK_ACTION = 'Which action do you like? Select one (1-10), or share your own action idea.'

TOPIC_FIELDS = ('title', 'characters', 'arena', 'hud', 'twist', 'hook', 'visual')

# The arenas step 2b draws from. `engine` names the builder that can render it, or
# None when the studio cannot yet. `split` is how the arena separates two
# contestants, so the differences line is about this arena and not boilerplate.
ARENAS = [
    {'name': 'MINECART PUSH', 'tags': ['load', 'distance', 'effort'], 'engine': None,
     'climax': 'the cart stalls and one keeps pushing',
     'split': 'bursts of force against a pace that never stops',
     'why': 'force after the fun ends is the difference'},
    {'name': 'ENDLESS STAIRCASE', 'tags': ['climb', 'height', 'fatigue'], 'engine': None,
     'climax': 'the stairs keep coming after the counter',
     'split': 'a sprint up the first flights against a step count that never changes',
     'why': 'height only holds if it is kept'},
    {'name': 'OPEN ROAD RACE', 'tags': ['distance', 'streak', 'quit'], 'engine': 'walk-race',
     'climax': 'one figure stops dead, the other walks on',
     'split': 'the one who stops when it hurts against the one who does not',
     'why': 'a shared course makes the difference plain'},
    {'name': 'HEAVY BAR LIFT', 'tags': ['load', 'strength', 'quit'], 'engine': None,
     'climax': 'the bar bends under one still holding',
     'split': 'a single maximum effort against a series of smaller ones',
     'why': 'the load goes up until the difference shows'},
    {'name': 'ROPE CLIMB', 'tags': ['climb', 'height', 'grip'], 'engine': None,
     'climax': 'a hand slips, re-grips, climbs again',
     'split': 'speed up the rope against a hold that does not let go',
     'why': 'a recovered fall reads as effort'},
    {'name': 'WALL BREAK', 'tags': ['break', 'force', 'skill'], 'engine': None,
     'climax': 'the crack runs the height and it falls',
     'split': 'hitting harder against hitting in the right place',
     'why': 'a crack makes invisible progress visible'},
    {'name': 'PLATFORM GAP', 'tags': ['gap', 'jump', 'fall'], 'engine': None,
     'climax': 'the last platform is too far for one',
     'split': 'checking the distance against trusting it',
     'why': 'a gap is a decision you can see'},
    {'name': 'TANK FILL', 'tags': ['fill', 'volume', 'system'], 'engine': None,
     'climax': 'the level jumps when the pipe opens',
     'split': 'carrying what it takes against building something that carries it',
     'why': 'two ways to fill one tank, one gauge'},
    {'name': 'LOG CARRY UP A SLOPE', 'tags': ['load', 'climb', 'quit'], 'engine': None,
     'climax': 'the log goes down and is picked back up',
     'split': 'the weight that is put down against the weight that is picked back up',
     'why': 'carrying shows cost, putting it down shows quit'},
    {'name': 'TIGHTROPE CROSSING', 'tags': ['balance', 'height', 'wind'], 'engine': None,
     'climax': 'a gust hits mid-rope and one stops moving',
     'split': 'rushing the rope against one careful metre at a time',
     'why': 'the slower figure is still on the rope'},
    {'name': 'DESERT CROSSING', 'tags': ['distance', 'resource', 'ration'], 'engine': None,
     'climax': 'the water empties before the far side',
     'split': 'spending the water now against rationing it to the end',
     'why': 'a limited resource makes every step a choice'},
    {'name': 'DEEP WATER DIVE', 'tags': ['depth', 'skill', 'risk'], 'engine': None,
     'climax': 'the water goes black and one keeps going',
     'split': 'going deep on nerve against going deep on preparation',
     'why': 'depth is a score that ignores how you feel'},
    {'name': 'ARCHERY LINE', 'tags': ['skill', 'aim', 'practice'], 'engine': None,
     'climax': 'the last arrow splits the first',
     'split': 'one lucky shot against a hundred measured ones',
     'why': 'accuracy is a percentage, and a graph'},
    {'name': 'BRIDGE OF PLANKS', 'tags': ['bridge', 'gap', 'check'], 'engine': None,
     'climax': 'a plank gives way under the untested step',
     'split': 'stepping out on faith against testing every plank first',
     'why': 'the crossing shows the method, not the result'},
    {'name': 'TOWER BUILD', 'tags': ['build', 'height', 'collapse'], 'engine': None,
     'climax': 'one tower leans and goes down',
     'split': 'height now against a base that will hold height later',
     'why': 'a tower falls in one frame'},
    {'name': 'SNOWFIELD SURVIVAL', 'tags': ['survival', 'weather', 'resource'], 'engine': None,
     'climax': 'the gauge drops past what one can stand',
     'split': 'enduring the cold against preparing for it',
     'why': 'a clock and a thermometer are a scoreboard'},
    {'name': 'TARGET WALL OF ATTEMPTS', 'tags': ['attempt', 'climb', 'quit'], 'engine': None,
     'climax': 'the counter passes eighty and clears',
     'split': 'a fixed number of tries against no number at all',
     'why': 'the count turns stubbornness into a lead'},
    {'name': 'MONEY TREE', 'tags': ['money', 'growth', 'year'], 'engine': None,
     'climax': 'coins fall from a seed three years old',
     'split': 'chasing what is in the air against growing what will fall',
     'why': 'the payoff arrives late, which is the point'},
]

ACTION_FIELDS = ('name', 'climax', 'difference', 'why')


def library():
    with open(LIBRARY) as fh:
        return json.load(fh)['topics']


def _spread(items, seed, n, tags_of):
    """pick n items that differ from each other, not just n items

    The spec asks for five concepts that are visually different. Picking the five
    highest-scoring entries can hand back five variations of the same idea, so each
    pick is scored down for the tags already used. The seed decides the tie-break,
    which keeps the answer stable for a day and different the next day.
    """
    rng = random.Random(seed)
    pool = list(items)
    rng.shuffle(pool)
    chosen, used = [], set()
    while pool and len(chosen) < n:
        best_at = max(range(len(pool)), key=lambda i: -len(set(tags_of(pool[i])) & used))
        best = pool.pop(best_at)
        chosen.append(best)
        used |= set(tags_of(best))
    return chosen


def topics(seed=None, n=5, queue=None):
    """Stage one: exactly n topics, the queue first, then the library.

    `queue` is what he set in the settings screen, in his own order. Those come
    first and the library fills the rest, so a queue of two still leaves five
    cards on the screen.
    """
    lib = library()
    by_id = {t['id']: t for t in lib}
    out, seen = [], set()

    for item in (queue or []):
        key = item if isinstance(item, str) else item.get('id') or item.get('title')
        if isinstance(item, str) and key in by_id:
            t = dict(by_id[key])
        elif isinstance(item, dict) and item.get('title'):
            t = {'id': item.get('id') or 'custom-' + str(len(out)), **{k: item.get(k, '') for k in TOPIC_FIELDS},
                 'characters': item.get('characters') or [], 'tags': item.get('tags') or [],
                 'custom': True}
        else:
            continue
        if t['title'] in seen:
            continue
        seen.add(t['title'])
        out.append(t)
        if len(out) == n:
            break

    if len(out) < n:
        rest = [t for t in lib if t['title'] not in seen]
        for t in _spread(rest, seed if seed is not None else 0, n - len(out), lambda x: x['tags']):
            out.append(dict(t))

    for i, t in enumerate(out, 1):
        t['n'] = i
        missing = [f for f in TOPIC_FIELDS if not t.get(f)]
        if missing:
            raise ValueError('topic %r is missing %s' % (t.get('title'), missing))
    return out


def record_for(topic, action=None, seed=None):
    """the build record the scene layer reads: the topic's own title, its two
    characters, its HUD line, and the action's climax and reason.

    The library writes its characters loser first and survivor last, so the winner
    is the last one named. A record with any other count of characters is refused
    by the scene layer, which draws two lanes.
    """
    acts = actions(topic, seed=seed)
    a = action or next((x for x in acts if x['buildable']), acts[0])
    chars = topic.get('characters') or []
    # the id is what the copy file is keyed by, so a record that goes to the scene
    # layer can find its own words
    return {'id': topic.get('id'), 'title': topic['title'], 'hud': topic.get('hud', ''),
            'arena': topic.get('arena', ''),
            'arena_line': topic.get('arena_line', ''),
            'winner': len(chars) - 1,
            'characters': [list(c) for c in chars],
            'action': {'name': a['name'].lower(), 'climax': a['climax'], 'why': a['why']}}


def custom_topic(text):
    """His own idea, as a one-card topic. The spec allows it at either stage."""
    text = (text or '').strip()
    if not text:
        raise ValueError('a topic needs words')
    if ' vs ' not in ' %s ' % text.lower():
        raise ValueError('a VS comparison needs two sides, written A vs B')
    left, right = [s.strip() for s in text.lower().split(' vs ', 1)]
    if not left or not right:
        raise ValueError('a VS comparison needs a side on each end')
    return {'id': 'custom', 'title': text.upper(),
            'characters': [[left.upper(), 'as he described it'], [right.upper(), 'as he described it']],
            'arena': 'chosen by him', 'hud': 'to be decided with the action',
            'twist': 'to be decided with the action', 'hook': text,
            'visual': 'to be decided with the action', 'tags': [], 'custom': True}


def actions(topic, n=10, seed=None):
    """Stage two: exactly n actions for this topic, each with the four fields.

    Relevance comes from the topic's tags. The differences line names the topic's
    own contestants, because an action that would read the same under any topic is
    not a suggestion, it is filler.
    """
    tags = set(topic.get('tags') or [])
    people = [(c[0], c[1]) for c in (topic.get('characters') or []) if c]
    if not people:
        raise ValueError('an action needs contestants to separate: %r' % topic.get('title'))
    rng = random.Random(seed if seed is not None else 0)
    scored = sorted(ARENAS, key=lambda a: (-len(set(a['tags']) & tags), rng.random()))
    picked = scored[:n]
    if len(picked) < n:
        raise ValueError('only %d arenas exist, %d asked for' % (len(ARENAS), n))

    # A topic whose ten cards are all unbuildable is a dead end on the screen: he
    # picks, and the button says the renderer cannot do it. So one arena the
    # renderer can build is always in the ten, at the cost of the weakest fit.
    if not any(a['engine'] for a in picked):
        buildable = next((a for a in scored if a['engine']), None)
        if buildable is None:
            raise ValueError('no arena can be built at all')
        picked[-1] = buildable

    out = []
    for i, a in enumerate(picked, 1):
        if len(people) == 1:
            diff = '%s meets it alone (%s), %s.' % (people[0][0], people[0][1], a['split'])
        else:
            first, second = people[0], people[1]
            diff = '%s (%s) against %s (%s): %s.' % (
                first[0], first[1], second[0], second[1], a['split'])
            for extra in people[2:]:
                diff += ' %s (%s) is in the same arena.' % (extra[0], extra[1])
        out.append({'n': i, 'name': a['name'], 'climax': a['climax'], 'difference': diff,
                    'why': a['why'], 'engine': a['engine'],
                    'buildable': a['engine'] is not None})
    for a in out:
        missing = [f for f in ACTION_FIELDS if not a.get(f)]
        if missing:
            raise ValueError('action %r is missing %s' % (a.get('name'), missing))
    return out


if __name__ == '__main__':
    import sys
    t = topics(seed=sys.argv[1] if len(sys.argv) > 1 else 'today')
    for x in t:
        print('%d. %s' % (x['n'], x['title']))
        for f in TOPIC_FIELDS:
            print('   %-12s %s' % (f, x[f]))
    print(ASK_TOPIC)
    print()
    for a in actions(t[0], seed='today'):
        print('%2d. %s%s' % (a['n'], a['name'], '' if a['buildable'] else '   [no engine yet]'))
        for f in ACTION_FIELDS[1:]:
            print('     %-11s %s' % (f, a[f]))
    print(ASK_ACTION)
