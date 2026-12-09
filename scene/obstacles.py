#!/usr/bin/env python3
"""The arena, drawn: obstacle archetypes, and which topic gets which.

The film says what the arena is with words. This draws it, so a viewer who cannot
read the words still knows what the topic is about. One archetype per clip, the
same way there is one metaphor per clip.

The rules every archetype obeys, and the tests that hold them:

  Line, not paint. Every archetype is a silhouette in strokes at the figure's own
  weight, with no fill and no new colour: the same hand drew the arena as drew the
  body.

  One value dimmer. The stroke is one value below the body and stays there, so the
  white figure is still the brightest thing on the frame. The gap's inside is
  darker than the floor, because a hole is darker than what it was cut from.

  Behind, never in front. Every prop here is drawn behind the figures and marked
  `behind`, so a body crosses the obstacle rather than the obstacle crossing the
  body. A silhouette drawn over a white figure reads as a mistake; the figure
  passing over it reads as the figure in the arena.

  Out of the words. Scenery keeps its own lanes: it never enters the statement
  zone or the header strip, and the tests measure that through the camera on every
  frame rather than trusting these numbers.

Two archetypes are built. The other four are named, mapped and honest: a topic
whose archetype is not built yet draws nothing and says so in the spec, because a
shape nobody has designed is worse than an empty arena.
"""
import rig

# The stroke every obstacle is drawn in. Measured, not guessed: it sits at 17x the
# floor's luminance, so it is plainly visible on a near-black frame, and at a
# sixteenth of the figure's, so the figure stays the brightest thing in the shot.
SCENERY = '#3d4350'
MASS = '#0c0f16'          # the wall's own value: strokes alone read as glass
VOID = '#010104'          # inside a gap: darker than the floor it was cut from
DEEP = '#2b303c'          # strata on a cliff face, below the lip's own value

# A wall reads as a wall when it is taller than the head, not a kerb, and as a set
# of levels when each one is taller than the last by enough to see: the tallest step
# is nearly half again the body, the shortest is at the chest.
WALL_LOW, WALL_HIGH = 0.65, 1.45

ARCHETYPES = {
    'wall': {'built': True,
             'reads': 'a wall across the field, one level taller than the last'},
    'gap': {'built': True,
            'reads': 'the floor breaks away and there is nothing under the feet'},
    'water': {'built': False, 'reads': 'water rising up the frame'},
    'slope': {'built': False, 'reads': 'a slope that keeps climbing'},
    'gate': {'built': False, 'reads': 'a gate that narrows as it is approached'},
    'crowd': {'built': False, 'reads': 'a crowd pressing in from both sides'},
}

# One archetype per topic, chosen for what the arena *is*, not for a word that
# happens to appear in the line. Every topic in the library is here; a topic added
# without a line in this table fails the stage tests rather than quietly rendering
# an empty field.
BY_TOPIC = {
    # a wall is the thing in the way: something that does not move and has to be
    # got over, through or broken
    'WHO CLIMBS THE WALL?': 'wall',
    'WHO CLEARS THE WALL?': 'wall',
    'WHO BREAKS THE WALL?': 'wall',
    'WHO ESCAPES THE COURSE?': 'wall',
    # a gap is a break in the floor: something to cross with nothing underneath
    'WHO CROSSES THE GAP?': 'gap',
    'WHO CROSSES THE ROPE?': 'gap',
    'WHO CROSSES THE BRIDGE?': 'gap',
    'WHO REACHES THE STAR?': 'gap',
    'WHO REACHES THE CITY ON THE HILL?': 'gap',
    # water is a level that rises and has to be stayed above
    'WHO FILLS THE TANK?': 'water',
    'WHO SWIMS THE DEEPEST?': 'water',
    'WHO SURVIVES THE ISLAND?': 'water',
    # a slope is height gained, and it is where load and distance live
    'WHO BECOMES THE BEST?': 'slope',
    'WHO FINISHES THE RUN?': 'slope',
    'WHO LIFTS IT?': 'slope',
    'WHO SURVIVES 100 DAYS?': 'slope',
    'WHO BUILDS THE TALLEST TOWER?': 'slope',
    'WHO GROWS THE TREE?': 'slope',
    'WHO BUILDS WEALTH?': 'slope',
    'WHO WINS IN 10 YEARS?': 'slope',
    'WHO CROSSES THE DESERT?': 'slope',
    'WHO REACHES THE SUMMIT?': 'slope',
    'WHO WINS IN 365 DAYS?': 'slope',
    'WHO GETS RICH?': 'slope',
    'WHO FINISHES THE MARATHON?': 'slope',
    'WHO LASTS THE LONGEST?': 'slope',
    'WHO HOLDS THE WEIGHT?': 'slope',
    'WHO SURVIVES THE SNOW?': 'slope',
    # a gate is a way through that has to be hit exactly
    'WHO REACHES THE CITY?': 'gate',
    'WHO HITS THE TARGET?': 'gate',
}

# for a topic nobody has mapped: the first archetype whose words it uses
WORDS = [
    ('gap', ('gap', 'chasm', 'bridge', 'plank', 'platform', 'rope', 'star')),
    ('wall', ('wall', 'stone', 'crack')),
    ('water', ('water', 'sea', 'swim', 'tide', 'flood', 'rain', 'island', 'tank')),
    ('gate', ('gate', 'door', 'target', 'city')),
    ('crowd', ('crowd', 'followers', 'market')),
    ('slope', ('slope', 'mountain', 'hill', 'stairs', 'summit', 'climb', 'weight')),
]


def for_record(rec):
    """the archetype for a topic record, or None when it names nothing to draw"""
    title = (rec.get('title') or '').strip().upper()
    if title in BY_TOPIC:
        return BY_TOPIC[title]
    words = ' '.join([title, rec.get('arena_line') or '', rec.get('arena') or '']).lower()
    for kind, keys in WORDS:
        if any(k in words for k in keys):
            return kind
    return None


def report(kind):
    """what the spec tells the rest of the studio about the arena it drew"""
    if not kind:
        return {'archetype': None, 'built': False,
                'reason': 'the topic names no arena this studio can draw'}
    a = ARCHETYPES[kind]
    out = {'archetype': kind, 'built': bool(a['built']), 'reads': a['reads']}
    if not a['built']:
        out['reason'] = ('the %s archetype is designed and mapped but not built yet, '
                         'so this clip has an empty field' % kind)
    return out


def view_of(camera_keys, out_w=1080.0):
    """the world x range the picture covers, over every camera key.

    The world is wider than the frame: the camera's zoom is applied in the
    renderer's supersampled pixels, so the frame shows about two thirds of the world
    it is centred on. An obstacle sized against the lanes alone stops in mid-air
    inside the picture, which is why this exists and why the wall is sized from it.
    """
    half = out_w / 2.0
    lo, hi = 1e9, -1e9
    for k in camera_keys:
        z = float(k['zoom']) / 1.5
        lo = min(lo, float(k['cx']) - half / z)
        hi = max(hi, float(k['cx']) + half / z)
    return (lo, hi)


def ceiling(camera_keys, text_floor, out_h=1920.0):
    """the world y the lowest line of text sits at, at the camera key that brings the
    picture closest to it.

    Text is placed in frame pixels and never moves; the camera does. So the highest a
    standing obstacle may reach is a world y that depends on the zoom, and it is
    measured here instead of being typed as a height in world units that happens to
    fit today's camera.
    """
    worst = -1e9
    for k in camera_keys:
        z = float(k['zoom']) / 1.5
        worst = max(worst, float(k['cy']) + (text_floor - out_h / 2.0) / z)
    return worst


def props_for(kind, lanes, ground, fig_h, lw, view=None, max_h=None):
    """the props that draw the archetype, in world coords, behind the figures.

    `lanes` are the lane boxes the layout drew, so an obstacle stands on the same
    ground the figures do and its levels line up with the lanes rather than with
    numbers of their own.
    """
    if not kind or not ARCHETYPES[kind]['built']:
        return []
    if kind == 'wall':
        return _wall(lanes, ground, fig_h, lw, view, max_h)
    if kind == 'gap':
        return _gap(lanes, ground, fig_h, lw, view)
    raise ValueError('the %s archetype says it is built but nothing draws it' % kind)


def _wall(lanes, ground, fig_h, lw, view=None, max_h=None):
    """one level per lane, the left one lowest: a wall the field is facing, with the
    top edge stepping up so the height is visible in the silhouette itself."""
    if view:
        # the wall runs off both edges of the picture: a wall that stops inside the
        # frame reads as a board standing in a field, not as a wall
        edges = [view[0] - 60.0] + [float(b[1]) for b in lanes] + [view[1] + 60.0]
    else:
        edges = [lanes[0][0] - 140.0] + [float(b[1]) for b in lanes] + [lanes[-1][1] + 140.0]
    n = len(lanes)
    heights = []
    for i in range(n):
        f = WALL_LOW if n == 1 else WALL_LOW + (WALL_HIGH - WALL_LOW) * i / (n - 1.0)
        heights.append(round(f * fig_h, 1))
    if max_h:
        # a taller figure leaves less room between the ground and the words, so the
        # wall is cut to the picture rather than to the figure
        heights = [min(h, round(float(max_h), 1)) for h in heights]
    steps = [{'x0': round(edges[i], 1), 'x1': round(edges[i + 1], 1), 'h': heights[i]}
             for i in range(n)]
    return [{'type': 'arena_wall', 'id': 'arena-wall', 'behind': True, 'y': ground,
             'steps': steps, 'color': SCENERY, 'fill': MASS, 'lw': lw,
             'course': round(fig_h / 7.0, 1), 'joint': round(fig_h * 0.52, 1),
             'max_h': None if max_h is None else round(float(max_h), 1)}]


def _gap(lanes, ground, fig_h, lw, view=None):
    """the floor breaks once, across the field, with the near lip left of the first
    figure and the far lip right of the last: the whole field is over the drop.

    A gap per lane was the other shape, and it is wrong: at three lanes the voids
    are narrower than a stride and read as dashes painted on the floor.
    """
    # the drop is as wide as the field the figures run on, so every lane is over it
    # and the floor still shows at both edges of the picture: a gap the width of the
    # frame reads as a mask over the shot, and a gap narrower than a stride reads as
    # a dash painted on the floor
    x0, x1 = lanes[0][0] + 30.0, lanes[-1][1] - 30.0
    return [{'type': 'chasm', 'id': 'arena-gap', 'behind': True, 'y': ground,
             'x0': round(x0, 1), 'x1': round(x1, 1), 'color': SCENERY, 'lw': lw,
             'void': VOID, 'deep': DEEP, 'lip': round(fig_h * 0.12, 1),
             'drop': round(fig_h * 0.95, 1), 'bottom': round(fig_h * 2.6, 1)}]


def figure_height(scale):
    """the figure's own height in world units, so an obstacle can be sized against
    the body it is drawn for instead of against a number of its own"""
    return rig.RIG['h'] * scale
