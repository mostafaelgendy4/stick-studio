#!/usr/bin/env python3
"""The text layer: three roles, one timeline, no separate pass.

Roles
  beat      the idea, at the start of a shot, gone before the action
  event     one or two words, on the exact frame its action happens
  emphasis  the key word of the beat line, larger, held longer

Timing comes from timeline.py, the same object the sound cues come from, so a
word tied to an event lands on the same frame as that event's sound. Nothing is
hand-entered per frame.

Grammar the layer enforces, not decorates:
  - a line that cannot be read in the time it has is refused at build time, at
    12 characters per second, rather than squeezed
  - two text blocks never compete at the same instant
  - a text box never crosses the figure; that check lives in the renderer's
    validator and it uses the shaped width, so Arabic is measured, not estimated
"""
import os

import timeline

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(HERE, 'fonts')
REG = os.path.join(FONT_DIR, 'IBMPlexSansArabic-Regular.ttf')
SEMI = os.path.join(FONT_DIR, 'IBMPlexSansArabic-SemiBold.ttf')

# Platform safe areas. The Shorts numbers are Google's own, published on the
# vertical video ad specs page: the safe-zone graphic there is labelled
# Resolution 1080x1920, 288 top, 672 bottom, 192 right, 48 left
# (support.google.com/google-ads/answer/9128498). Long-form has no published
# pixel guidance, so its margins are ours and are labelled as ours: 5% of the
# frame on every edge, which clears the player controls and the title overlay.
SAFE = {'shorts': dict(l=48, t=288, r=192, b=672,
                       source='Google vertical video ads safe zone, 1080x1920'),
        'longform': dict(l=.05, t=.05, r=.05, b=.05,
                         source='our margin; YouTube publishes none')}


def safe_box(spec, W, H):
    prof = (spec.get('text') or {}).get('safe', 'shorts')
    d = SAFE.get(prof) or SAFE['shorts']

    def px(v, span):
        return v if v > 1 else v * span

    l, t = px(d['l'], W), px(d['t'], H)
    r, b = px(d['r'], W), px(d['b'], H)
    return (l, t, W - r, H - b), prof, d['source']


CPS = 12.0              # characters per second a viewer can read
MIN_HOLD = 0.9          # shortest time an event word may stay up
FADE = 6                # frames of fade in and out, with a small rise
RISE = 10               # px the text rises as it fades in

# Four roles, placed where the reference format puts them.
#   label      names a character, floats beside that figure and travels with it
#   statement  the idea, one or two lines, centred in the upper third
#   event      one word on the frame its action happens, in the bottom zone
#   slam       the peak, larger than a statement, upper third
ROLE = {'label': dict(size=30, weight=SEMI, upper=True, tracking=4.0, alpha=1.0,
                      where='beside'),
        'statement': dict(size=46, weight=REG, upper=False, tracking=0.0, alpha=0.96,
                          where='upper'),
        # an event word punches into the reserved upper band. It used to ride the
        # figure's zone, which put ONE, SIX and TWELVE across the walking legs the
        # moment the ground line moved down and the figure came up into that band.
        'event': dict(size=58, weight=SEMI, upper=True, tracking=2.0, alpha=1.0,
                      where='upper'),
        'slam': dict(size=92, weight=SEMI, upper=True, tracking=6.0, alpha=1.0,
                     where='upper'),
        # kept so older scenes still load; the four above are the grammar
        'beat': dict(size=44, weight=REG, upper=False, tracking=0.0, alpha=0.94,
                     where='zone'),
        'emphasis': dict(size=64, weight=SEMI, upper=True, tracking=3.0, alpha=1.0,
                         where='zone')}


class TextError(ValueError):
    pass


def _need(text, secs):
    """seconds this line needs at the reading budget"""
    return len(text) / CPS


def plan(spec):
    """spec text block -> resolved items with absolute times. Refuses what breaks the grammar."""
    fps = spec['fps']
    blk = spec.get('text') or {}
    tl = timeline.build(spec)
    items = []
    for it in blk.get('items', []):
        role = it.get('role', 'beat')
        if role not in ROLE:
            raise TextError('unknown text role %r' % role)
        text = it.get('line') or it.get('word') or ''
        if not text:
            raise TextError('text item with no words: %r' % (it,))
        if 'event' in it:
            ev = None
            for e in tl.sorted():
                if e['name'] == it['event'] and e['t'] >= it.get('after', 0.0):
                    ev = e
                    break
            if ev is None:
                raise TextError('no timeline event named %r for the word %r'
                                % (it['event'], text))
            t0 = ev['t']
            t1 = t0 + max(MIN_HOLD, _need(text, 0) * 1.6)
        else:
            t0 = float(it.get('t0', 0.0))
            t1 = float(it.get('t1', t0 + MIN_HOLD))
        span = t1 - t0
        if span < _need(text, span):
            raise TextError('"%s" needs %.2fs to read at %g characters a second and has '
                            '%.2fs. Shorten the line or give it more time; the type does '
                            'not shrink to fit.' % (text, _need(text, span), CPS, span))
        items.append(dict(role=role, text=text, t0=round(t0, 4), t1=round(t1, 4),
                          size=it.get('size') or ROLE[role]['size'],
                          font=ROLE[role]['weight'], upper=ROLE[role]['upper'],
                          tracking=ROLE[role]['tracking'], alpha=ROLE[role]['alpha'],
                          **({'align': it['align']} if it.get('align') else {})))
    items.sort(key=lambda i: i['t0'])
    # a label rides its character and may sit on screen for the whole video, so it
    # is its own track: the one-at-a-time rule is about the lines the viewer reads
    # as the narration
    spoken = [i for i in items if i['role'] != 'label']
    for a, b in zip(spoken, spoken[1:]):
        if b['t0'] < a['t1'] - 1e-6:
            raise TextError('two text blocks compete at %.2fs: "%s" and "%s"'
                            % (b['t0'], a['text'], b['text']))
    return items


def visible(items, t, fps):
    """items on screen at t, with opacity and rise already applied"""
    out = []
    for it in items:
        if not (it['t0'] <= t <= it['t1']):
            continue
        a = 1.0
        f = FADE / float(fps)
        if t < it['t0'] + f:
            a = (t - it['t0']) / f
        elif t > it['t1'] - f:
            a = max(0.0, (it['t1'] - t) / f)
        a = max(0.0, min(1.0, a))
        out.append(dict(it, alpha=it['alpha'] * a, rise=RISE * (1.0 - a)))
    return out


def layout(spec, items, measure):
    """place each item inside the frame's zones.

    measure(text, size, font, tracking) -> width in frame pixels, using the real
    shaped text, so an Arabic line is as wide as it will actually draw.
    """
    W, H = spec.get('size', [1080, 1920])
    blk = spec.get('text') or {}
    (sl, st, sr, sb), prof, src = safe_box(spec, W, H)
    # the text zone is the bottom of the SAFE area, not the bottom of the frame:
    # the block's own box bottom sits 10 px above the safe edge, and every item is
    # placed against that line so the zone does not jump between roles
    zone_y = blk.get('zone_y') or (sb - 10 - 58 * 1.35)
    head_y = blk.get('header_y') or (st + H * 0.018)
    # the text zone is the bottom third of the SAFE area, not of the frame: the
    # safe area is what keeps a line off the platform's own UI, so the grammar's
    # "not at the edge" is measured from the safe edge inward
    zone_top = sb - (sb - st) / 3.0
    # the upper third of the safe area holds statements and slams: below the header
    # strip and above the middle, which is where the reference format puts them
    # the header strip has its own reserved line; the upper text band starts below
    # it, so a statement can never crowd the mark
    upper_top = max(st + H * 0.045, head_y + 26 * 1.1 + H * 0.040)
    upper_bot = st + (sb - st) / 3.0
    statement_y = blk.get('statement_y') or (upper_top + (upper_bot - upper_top) * 0.42)
    slam_y = blk.get('slam_y') or (upper_top + (upper_bot - upper_top) * 0.80)
    out = []
    for it in items:
        text = it['text'].upper() if it['upper'] else it['text']
        w = measure(text, it['size'], it['font'], it['tracking'])
        where = ROLE[it['role']]['where']
        if where == 'upper':
            y = slam_y if it['role'] == 'slam' else statement_y
            # a line is placed by its baseline, so its box runs down from y: clamp
            # it so a large role cannot push its own box out of the band
            y = min(y, upper_bot - it['size'] * 1.35)
            # upper-third lines sit on the side away from the figure: the format
            # keeps the middle clear, and a centred line would cross a full-size
            # figure staged to one side
            # a line can set its own alignment: the statements centre on the frame,
            # and the slam keeps the left edge so the punch line breaks the pattern
            align = it.get('align') or blk.get('upper_align', 'center')
            x = sl if align == 'left' else (W - w) / 2
            out.append(dict(it, text=text, w=w, x=x, y=y))
        elif where == 'beside':
            # a label belongs to a figure; the renderer knows where that figure is
            out.append(dict(it, text=text, w=w, x=None, y=None))
        else:
            out.append(dict(it, text=text, w=w, x=(W - w) / 2, y=zone_y))
    return out, dict(zone_y=zone_y, zone_top=zone_top, header_y=head_y, W=W, H=H,
                     safe=(sl, st, sr, sb), profile=prof, source=src,
                     upper_top=upper_top, upper_bot=upper_bot,
                     statement_y=statement_y, slam_y=slam_y)


def header_box(spec, geo, text, size, tracking, measure):
    """the channel mark's box, in the header strip inside the safe area"""
    w = measure(text, size, ROLE['beat']['weight'], tracking)
    y = geo['header_y'] + size * 1.1
    return ((geo['W'] - w) / 2, geo['header_y'], (geo['W'] + w) / 2, y), w


def outside_safe(box, safe):
    x0, y0, x1, y1 = box
    sl, st, sr, sb = safe
    return x0 < sl - .5 or y0 < st - .5 or x1 > sr + .5 or y1 > sb + .5


def boxes(items):
    """pixel boxes for the frames that are on screen, for the figure test.

    A label has no place until the renderer has placed it beside its figure, so it
    is skipped here; the renderer supplies its box through the same function it
    draws with.
    """
    out = []
    for it in items:
        if it['alpha'] <= 0.02 or it.get('x') is None:
            continue
        h = it['size'] * 1.35
        out.append((it['text'], (it['x'], it['y'] - it['rise'], it['x'] + it['w'],
                                 it['y'] - it['rise'] + h)))
    return out
