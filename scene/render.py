#!/usr/bin/env python3
"""Scene renderer: declarative JSON -> 1080x1920 mp4.

Layers, in order: background gradient, world light, props, figure (glow + crisp),
vignette, caption, watermark. One camera transform is applied to the world layers.
Every frame's figure is validated before anything is encoded; any failure aborts
the render with a report instead of writing a file.
"""
import argparse, json, math, os, subprocess, sys
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops
import numpy as np
import rig
import ik
import text as textlayer

SS = 1.5                     # supersample factor
LABEL_GAP = 14.0             # output px a label keeps from any bar edge
FIGURE_GAP = 24.0            # output px two figures keep between their bodies
GLOW_TAIL = 65.0             # output px the figure's glow visibly reaches: the blur
                             # radius is 26, and a Gaussian that wide is still legible
                             # at about two and a half times its radius
FONT_DIR = "/usr/share/fonts/truetype/dejavu/"


def _seg_dist(px, py, A, B):
    ax, ay = A
    bx, by = B
    vx, vy = bx - ax, by - ay
    L2 = vx * vx + vy * vy or 1e-9
    u = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / L2))
    return math.hypot(px - (ax + u * vx), py - (ay + u * vy))


def point_in_poly(pt, poly):
    x, y = pt
    inside = False
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if (y0 > y) != (y1 > y):
            xc = x0 + (y - y0) * (x1 - x0) / ((y1 - y0) or 1e-9)
            if x < xc:
                inside = not inside
    return inside


def n_span(pr):
    """how many bars a set declares, whether or not they have started to grow"""
    return max(1, len(pr.get('heights') or []))


def _seg_seg_dist(a0, a1, b0, b1, n=12):
    """Distance between two segments, sampled on both: 12 steps a side puts the
    error under a pixel on a bone this short, and it is far cheaper than the exact
    closed form for the number of pairs a three-figure scene asks for."""
    best = 1e9
    for i in range(n + 1):
        px = a0[0] + (a1[0] - a0[0]) * i / n
        py = a0[1] + (a1[1] - a0[1]) * i / n
        for j in range(n + 1):
            qx = b0[0] + (b1[0] - b0[0]) * j / n
            qy = b0[1] + (b1[1] - b0[1]) * j / n
            d = math.hypot(px - qx, py - qy)
            if d < best:
                best = d
    return best


def _seg_box_dist(a, b, box, n=24):
    """Distance from a segment to an axis-aligned box, zero when they touch.
    Sampled along the segment: a bone is short, and 24 steps put the error well
    under a pixel."""
    x0, y0, x1, y1 = box
    best = 1e9
    for i in range(n + 1):
        px = a[0] + (b[0] - a[0]) * i / n
        py = a[1] + (b[1] - a[1]) * i / n
        d = math.hypot(max(x0 - px, 0.0, px - x1), max(y0 - py, 0.0, py - y1))
        if d < best:
            best = d
    return best


def box_corners(x, y, w, h, rot=0.0):
    """corners of a box whose TOP-LEFT corner (the grip point) is (x, y), turned
    rot degrees about that corner.

    One convention for the whole program: (x, y) is the top-left of the rectangle
    and the body extends right and down. Drawing, the collision tests and the grip
    offsets all read this function, so the box that is checked is the box that is
    drawn. The earlier convention was a bottom-centre anchor for the drawer and a
    top-centre for the rotation, which put the tested rectangle one box height
    away from the painted one."""
    a = math.radians(rot)
    ca, sa = math.cos(a), math.sin(a)
    out = []
    for dx, dy in ((0.0, 0.0), (w, 0.0), (w, h), (0.0, h)):
        out.append((x + dx * ca - dy * sa, y + dx * sa + dy * ca))
    return out


def font(name, size):
    return ImageFont.truetype(os.path.join(FONT_DIR, name), int(size))


def hexc(h, a=None):
    h = h.lstrip('#')
    c = tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    return c if a is None else c + (a,)


def lerp(a, b, u):
    return a + (b - a) * u


def clamp(v, a, b):
    return max(a, min(b, v))


def ease(u):
    return u * u * (3 - 2 * u)


def keyed(keys, t, fields):
    """piecewise-linear (eased) interpolation over a key list"""
    if not keys:
        return {}
    if t <= keys[0]['t']:
        return {f: keys[0].get(f, 0) for f in fields}
    if t >= keys[-1]['t']:
        return {f: keys[-1].get(f, 0) for f in fields}
    for i in range(len(keys) - 1):
        k0, k1 = keys[i], keys[i + 1]
        if k0['t'] <= t <= k1['t']:
            u = (t - k0['t']) / (k1['t'] - k0['t']) if k1['t'] > k0['t'] else 0
            u = ease(u)
            return {f: lerp(k0.get(f, 0), k1.get(f, 0), u) for f in fields}
    return {f: keys[-1].get(f, 0) for f in fields}


class Camera:
    def __init__(self, z, cx, cy, W, H):
        self.z, self.cx, self.cy, self.W, self.H = z, cx, cy, W, H

    def __call__(self, p):
        return ((p[0] - self.cx) * self.z + self.W / 2, (p[1] - self.cy) * self.z + self.H / 2)

    def w(self, v):
        return v * self.z


class Scene:
    def __init__(self, spec, out_w=1080, out_h=1920):
        self.s = spec
        self.W, self.H = out_w, out_h
        self.CW, self.CH = int(out_w * SS), int(out_h * SS)
        self.pal = spec['palette']
        self.ground = spec.get('ground', 1560)
        self.bg = self._bg()
        self.vig = self._vignette(spec.get('vignette', .5))
        # an 8-bit near-black gradient bands in single-level steps, which a dark
        # screen shows as rings. One level of noise breaks the steps, and it is
        # frozen into the background so nothing shimmers from frame to frame.
        arr = np.asarray(self.bg, dtype=np.int16)
        arr = arr + np.random.default_rng(7).integers(-1, 2, arr.shape, dtype=np.int16)
        self.bg = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        # the supersample averages the background dither away on the way down, so a
        # near-black gradient still lands in 1-level bands at output size. One level
        # of fixed grain, added after the downscale, is what breaks the contour.
        self.grain = np.random.default_rng(13).integers(-1, 2, (self.H, self.W, 3),
                                                       dtype=np.int16)
        self._text_fonts = {}
        self.text_items = textlayer.plan(spec) if spec.get('text') else []
        self.text_placed, self.text_geo = ([], {})
        if self.text_items:
            self.text_placed, self.text_geo = textlayer.layout(spec, self.text_items,
                                                               self.text_measure)
        self.f_caption = font('DejaVuSans.ttf', spec['caption']['size'] * SS)
        self.f_mark = font('DejaVuSans.ttf', spec['watermark']['size'] * SS)
        self.glow_sprite = self._radial(256)

    # ---------- static layers ----------
    def _bg(self):
        top = np.array(hexc(self.pal.get('bg', '#000000')), float)
        bot = np.array(hexc(self.pal.get('bgBottom', '#0a0a0f')), float)
        g = np.linspace(0, 1, self.CH)[:, None, None]
        img = top[None, None, :] * (1 - g) + bot[None, None, :] * g
        return Image.fromarray(np.repeat(img, self.CW, axis=1).astype('uint8'))

    def _vignette(self, strength):
        """A falloff with no edge anywhere.

        The old mask was flat out to r=0.35 and then fell, and a clip leaves a break
        in the first derivative: on a near-black field that break draws a soft ring
        across the header and down both sides. This one is a single smooth power
        from the centre to the corners, so its slope changes continuously and there
        is no line for the eye to find.

        The mask also carries half a level of noise. The multiply that applies it
        rounds to 8 bits, and on a near-black field those roundings would otherwise
        land in the same place along a contour and print as a band.
        """
        yy, xx = np.mgrid[0:self.CH, 0:self.CW]
        nx = (xx - self.CW / 2) / (self.CW / 2)
        ny = (yy - self.CH / 2) / (self.CH / 2)
        r = np.clip(np.sqrt(nx ** 2 * .85 + ny ** 2) / 1.36, 0, 1)
        v = 1 - strength * r ** 2.2
        arr = v * 255.0 + np.random.default_rng(11).uniform(-0.5, 0.5, v.shape)
        return Image.fromarray(np.clip(np.dstack([arr] * 3), 0, 255).astype('uint8'))

    def _radial(self, n):
        yy, xx = np.mgrid[0:n, 0:n]
        r = np.sqrt((xx - n / 2) ** 2 + (yy - n / 2) ** 2) / (n / 2)
        a = np.clip(1 - r, 0, 1) ** 2.2
        return Image.fromarray((a * 255).astype('uint8'))

    # ---------- primitives (world space) ----------
    def rect(self, d, cam, x, y, w, h, fill):
        d.polygon([cam((x - w / 2, y - h)), cam((x + w / 2, y - h)),
                   cam((x + w / 2, y)), cam((x - w / 2, y))], fill=fill)

    def seg(self, d, cam, p0, p1, w0, w1, fill):
        a, b = cam(p0), cam(p1)
        w0, w1 = cam.w(w0), cam.w(w1)
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy) or 1e-6
        nx, ny = -dy / L, dx / L
        d.polygon([(a[0] + nx * w0 / 2, a[1] + ny * w0 / 2), (b[0] + nx * w1 / 2, b[1] + ny * w1 / 2),
                   (b[0] - nx * w1 / 2, b[1] - ny * w1 / 2), (a[0] - nx * w0 / 2, a[1] - ny * w0 / 2)], fill=fill)
        d.ellipse([a[0] - w0 / 2, a[1] - w0 / 2, a[0] + w0 / 2, a[1] + w0 / 2], fill=fill)
        d.ellipse([b[0] - w1 / 2, b[1] - w1 / 2, b[0] + w1 / 2, b[1] + w1 / 2], fill=fill)

    def dot(self, d, cam, p, r, fill):
        c = cam(p)
        r = cam.w(r)
        d.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=fill)

    def tracked(self, d, xy, text, fnt, fill, tracking):
        x, y = xy
        for ch in text:
            d.text((x, y), ch, font=fnt, fill=fill, anchor='la')
            x += fnt.getlength(ch) + tracking

    def attach_box(self, pr, at, J):
        """Where a carried prop sits: the hand point, the anchor, the wrist rotation.
        Drawing and every collision test go through this one function, so the box
        that is checked is the box that is drawn."""
        side = 'N' if at.get('limb', 'handN').endswith('N') else 'F'
        jp = J['arm' + side]['hand']
        w = pr.get('w', 150)
        dx, dy = at.get('dx', 0.0), at.get('dy', 0.0)
        if at.get('anchor', 'corner') == 'topcenter':
            dx -= w / 2.0          # hand under the middle of the top edge
        # anchor 'corner' (the default): the hand IS the top-left corner, so the
        # load hangs from the grip with no offset invented on top of it
        # a carried prop is placed by the IK solver on a target. There is no path
        # that rotates a prop by a measured hand angle: that data does not exist.
        rot = 0.0
        return jp[0] + dx, jp[1] + dy, rot

    def rot_rect(self, cam, x, y, w, h, rot, fill, edge, label=None, size=22, lwpx=4):
        """a box turned about its top-centre (the grip point), drawn as a sprite so
        its label turns with it"""
        pw, ph = max(1, int(round(cam.w(w)))), max(1, int(round(cam.w(h))))
        pad = int(max(pw, ph) * .9) + int(cam.w(12))
        PW, PH = pw + 2 * pad, ph + 2 * pad
        img = Image.new('RGBA', (PW, PH), (0, 0, 0, 0))
        dd = ImageDraw.Draw(img)
        dd.rectangle([pad, pad, pad + pw, pad + ph], fill=fill + (255,),
                     outline=edge + (255,), width=max(1, int(cam.w(lwpx))))
        if label:
            f = font('DejaVuSans.ttf', size * SS)
            wd = self.tracked_w(label, f, 2 * SS)
            self.tracked(dd, (pad + (pw - wd) / 2, pad + ph / 2 - size * SS * .55),
                         label, f, edge + (255,), 2 * SS)
        cx, cy = pad, pad          # the top-left corner is the grip point
        r = img.rotate(-rot, resample=Image.BICUBIC, center=(cx, cy))
        sx, sy = cam((x, y))
        return r, (int(sx - cx), int(sy - cy))

    def text_font(self, path, size):
        key = (path, size)
        if key not in self._text_fonts:
            self._text_fonts[key] = ImageFont.truetype(path, int(size * SS),
                                                       layout_engine=ImageFont.Layout.RAQM)
        return self._text_fonts[key]

    def text_measure(self, text, size, path, tracking):
        """width in frame pixels of the shaped text, not an estimate from character count"""
        f = self.text_font(path, size)
        return (f.getlength(text) + tracking * SS * max(0, len(text) - 1)) / SS

    def label_pos(self, it, J, cam):
        """Where a character label sits: beside the figure, clear of its ink and glow
        by LABEL_GAP, clear of every bar by the same gap, inside the safe area, above
        the ground. A tight frame gets a lifted label rather than a crowded one."""
        geo = self.text_geo or {}
        safe = geo.get('safe') or (48, 288, 888, 1248)
        w, h = it['w'], it['size'] * 1.35
        rise = it.get('rise', 0.0)
        t = getattr(self, '_t', 0.0)
        fbx0, fby0, fbx1, fby1 = self.figure_ink_box(J, cam)
        x0 = fbx1 + LABEL_GAP
        if x0 + w > safe[2] - 4:
            x0 = fbx0 - LABEL_GAP - w
        x0 = max(safe[0] + 4, min(x0, safe[2] - 4 - w))
        _, hip_y = cam(J['hip'])
        top0 = hip_y - it['size'] * 0.80
        bar_top = self._bar_top_near(cam, x0, w, t, pad=LABEL_GAP)
        if bar_top is not None and bar_top < top0 + h + LABEL_GAP:
            top0 = bar_top - LABEL_GAP - h
        away = -1.0 if (x0 + w / 2.0) < (fbx0 + fbx1) / 2.0 else 1.0
        cands = [(x0 + away * LABEL_GAP * k, top0) for k in (0, 1, 2, 3, 4, 6)]
        if bar_top is not None:
            cands.append((x0, bar_top - LABEL_GAP - h))
        cands.append((x0, fby0 - LABEL_GAP - h))        # over the figure's head, glow
        cands.append((fbx0 - LABEL_GAP - w, top0))      # fully left of the ink
        cands.append((fbx1 + LABEL_GAP, top0))          # fully right of the ink
        gy = (self.ground - cam.cy) * cam.z + cam.H / 2.0
        best = None
        for xx, top in cands:
            if xx < safe[0] + 4 or xx + w > safe[2] - 4:
                continue
            box = (xx, top, xx + w, top + h)
            gb = self._bar_gap(cam, xx, top, w, h, t)
            gf = self.label_figure_gap(box, J, cam)
            score = min(gb if gb is not None else 1e9, gf)
            if box[3] > gy:                 # a label in the floor is not a label
                score = -1e9
            if score >= LABEL_GAP:
                return xx, top + rise
            if best is None or score > best[0]:
                best = (score, xx, top)
        if best is not None:
            return best[1], best[2] + rise
        return x0, top0 + rise

    def _bar_top_near(self, cam, x, w, t=None, pad=None):
        """the highest bar top in the label's column widened by the gap"""
        pad = LABEL_GAP if pad is None else pad
        t = getattr(self, '_t', 0.0) if t is None else t
        best = None
        for b in self.bar_rects(t):
            bx0, by0, bx1, by1 = b['box']
            sx0, sy0 = cam((bx0, by0))
            sx1, _ = cam((bx1, by1))
            if sx1 < x - pad or sx0 > x + w + pad:
                continue
            best = sy0 if best is None else min(best, sy0)
        return best

    def _bar_gap(self, cam, x, top, w, h, t=None):
        """The smallest separation between a label box and any bar, measured the same
        way the validator measures it: the largest of the two axis gaps, so a corner
        two pixels away reads as two pixels away and not as a comfortable miss."""
        t = getattr(self, '_t', 0.0) if t is None else t
        best = None
        for b in self.bar_rects(t):
            bx0, by0, bx1, by1 = b['box']
            sx0, sy0 = cam((bx0, by0))
            sx1, sy1 = cam((bx1, by1))
            if not (x + w < sx0 or x > sx1 or top + h < sy0 or top > sy1):
                return 0.0            # they intersect; the overlap rule owns that
            sep = max(sx0 - (x + w), x - sx1, sy0 - (top + h), top - sy1)
            best = sep if best is None else min(best, sep)
        return best

    def _clear_of_bars(self, cam, x, top, w, h, safe, figbox=None):
        """Keep the label LABEL_GAP clear of a bar edge by shifting it, and only
        when there is no room to shift, let the caller lift it over the bar."""
        g = self._bar_gap(cam, x, top, w, h)
        if g is None or g >= LABEL_GAP:
            return x
        need = LABEL_GAP - g
        for mult in (1.0, 2.0, 3.0, 5.0):
            for xx in (x + need * mult, x - need * mult):
                if xx < safe[0] + 4 or xx + w > safe[2] - 4:
                    continue
                if figbox is not None and not (xx + w < figbox[0] or xx > figbox[2]
                                               or top + h < figbox[1] or top > figbox[3]):
                    continue          # that shift would put the label on the figure
                g2 = self._bar_gap(cam, xx, top, w, h)
                if g2 is None or g2 >= LABEL_GAP:
                    return xx
        return x

    def _bar_top_frame(self, cam, fx0, fx1, t):
        """the highest bar top, in frame pixels, over a frame-pixel column"""
        best = None
        for b in self.bar_rects(t):
            bx0, by0, bx1, by1 = b['box']
            sx0, sy0 = cam((bx0, by0))
            sx1, _ = cam((bx1, by1))
            if sx1 < fx0 or sx0 > fx1:
                continue
            best = sy0 if best is None else min(best, sy0)
        return best

    def text_boxes_at(self, t, J, cam):
        """every visible line's box, placed: the one geometry both drawing and the
        validator read"""
        self._t = t
        out = []
        for it in textlayer.visible(self.text_placed, t, self.s['fps']):
            if it.get('x') is None:
                x, y = self.label_pos(it, J, cam)
                it = dict(it, x=x, y=y)
            elif it.get('role') == 'label':
                # an authored position keeps the same gap as a computed one: the rule
                # is about what the viewer sees, not about who placed the label
                x = self._clear_of_bars(cam, it['x'], it['y'] - it.get('rise', 0.0),
                                        it['w'], it['size'] * 1.35,
                                        self.text_geo.get('safe'),
                                        self.figure_box_screen(J, cam))
                if x != it['x']:
                    it = dict(it, x=x)
            h = it['size'] * 1.35
            out.append((it['text'], (it['x'], it['y'] - it['rise'], it['x'] + it['w'],
                                     it['y'] - it['rise'] + h), it))
        return out

    def hud_visible(self, t):
        """A readout can stand down for a beat, and a beat it stands down for is
        neither drawn nor checked: the slam owns that slot while it is up."""
        h = self.s.get('hud') or {}
        if t < h.get('at', 0.0):
            return False
        return not any(a <= t <= b for a, b in (h.get('hide') or []))

    def hud_box(self, t):
        """The live number and the box it occupies, in output pixels. Drawing and the
        validator read this one function, so the box checked is the box drawn. A
        stacked readout puts the number over its unit, which is what fits between two
        figures standing in their own lanes."""
        h = self.s.get('hud') or {}
        v = keyed(h.get('keys', []), t, ['v']).get('v', 0.0)
        num = (h.get('format', '%d') % v).strip()
        unit = h.get('unit', '')
        # a count of one takes the singular: "1 OBSTACLES" on a published frame reads
        # as a mistake, and the counter passes through one on its way up
        if h.get('unit_one') and num == '1':
            unit = h['unit_one']
        size = h.get('size', 64)
        cx, cy = h.get('x', 540.0), h.get('y', 380.0)
        if h.get('stack') and unit:
            us = h.get('unit_size', size * 0.36)
            tr = h.get('tracking', 4.0)
            w = max(self.text_measure(num, size, textlayer.SEMI, tr),
                    self.text_measure(unit, us, textlayer.SEMI, tr))
            hn, hu = size * 1.15, us * 1.35
            top = cy - (hn + hu) / 2.0
            return (num, unit), (cx - w / 2.0, top, cx + w / 2.0, top + hn + hu)
        full = (num + ' ' + unit).strip()
        tr = h.get('tracking', 4.0)
        w = self.text_measure(full, size, textlayer.SEMI, tr)
        hgt = size * 1.25
        return full, (cx - w / 2.0, cy - hgt / 2.0, cx + w / 2.0, cy + hgt / 2.0)

    def draw_hud(self, d, t):
        h = self.s.get('hud') or {}
        if not self.hud_visible(t):
            return
        lines, box = self.hud_box(t)
        tr = h.get('tracking', 4.0) * SS
        col = hexc(h.get('color', '#f4f5f7'))
        unit_col = hexc(h.get('unit_color', '#8b90a0'))
        cx = (box[0] + box[2]) / 2.0
        y = box[1]
        size = h.get('size', 64)
        items = ([(lines[0], size, col, 1.15), (lines[1], h.get('unit_size', size * 0.36),
                                               unit_col, 1.35)]
                 if isinstance(lines, tuple) else [(lines, size, col, 1.25)])
        for text, sz, c, lh in items:
            f = self.text_font(textlayer.SEMI, sz)
            w = self.tracked_w(text, f, tr) / SS
            x = (cx - w / 2.0) * SS
            for ch in text:
                d.text((x, y * SS), ch, font=f, fill=c, anchor='la')
                x += f.getlength(ch) + tr
            y += sz * lh

    def draw_text(self, d, t, header=None, J=None, cam=None):
        items = ([b[2] for b in self.text_boxes_at(t, J, cam)] if (J is not None and cam is not None)
                 else textlayer.visible(self.text_placed, t, self.s['fps']))
        for it in items:
            f = self.text_font(it['font'], it['size'])
            a = it['alpha']
            col = tuple(int(c * a) for c in hexc('#f4f5f7'))
            x = it['x'] * SS
            y = (it['y'] - it['rise']) * SS
            tr = it['tracking'] * SS
            for ch in it['text']:
                d.text((x, y), ch, font=f, fill=col, anchor='ls')
                x += f.getlength(ch) + tr
        # the channel mark: a header strip at the top of the safe area, constant
        # across the whole video, never in the action's focal area
        hdr = (self.s.get('text') or {}).get('header')
        if hdr and self.text_geo:
            size = hdr.get('size', 26)
            tr = hdr.get('tracking', 6)
            font_path = textlayer.ROLE['beat']['weight']
            f = self.text_font(font_path, size)
            text = hdr.get('text', '')
            w = self.text_measure(text, size, font_path, tr)
            x = (self.W - w) / 2 * SS
            y = (self.text_geo['header_y'] + size * 1.1) * SS
            col = hexc(hdr.get('color', '#7f828c'))
            for ch in text:
                d.text((x, y), ch, font=f, fill=col, anchor='ls')
                x += f.getlength(ch) + tr * SS

    def tracked_w(self, text, fnt, tracking):
        return sum(fnt.getlength(c) + tracking for c in text) - tracking

    # ---------- the figure ----------
    def figure_strokes(self, J, lw=None):
        """Every segment draw_figure paints, in world coords, with its stroke width.
        Drawing and every clearance test read this one list, so what is measured is
        what is on screen."""
        lw = (self.s.get('figure', {}) or {}).get('lw', 8.0) if lw is None else lw
        sc = J['scale']
        lw = lw * sc
        out = []
        for L, k in ((J['legF'], .78), (J['legN'], 1.0)):
            out += [(L['hip'], L['knee'], lw * 1.6 * k), (L['knee'], L['ankle'], lw * 1.22 * k),
                    (L['ankle'], L['toe'], lw * .98 * k)]
        for A, k in ((J['armF'], .78), (J['armN'], 1.0)):
            out += [(A['sh'], A['elbow'], lw * 1.45 * k), (A['elbow'], A['wrist'], lw * 1.08 * k),
                    (A['wrist'], A['hand'], lw * .92 * k)]
        out += [(J['hipF'], J['hipN'], lw * 1.3), (J['shF'], J['shN'], lw * 1.3),
                (J['hip'], J['shC'], lw * 1.72),
                (J['shC'], (J['head'][0], J['head'][1] + rig.RIG['head_r'] * sc - 2), lw * 1.05)]
        out.append((J['head'], J['head'], rig.RIG['head_r'] * sc * 2))
        return out

    def figure_ink_box(self, J, cam):
        """The figure as it appears on screen: every stroke's extent plus the glow
        that spreads from it. Placement works from this box, so a label placed
        beside it is clear of what a viewer sees, not of the joint points."""
        x0 = y0 = 1e9
        x1 = y1 = -1e9
        for p0, p1, w in self.figure_strokes(J):
            a, b = cam(p0), cam(p1)
            r = cam.w(w / 2.0) + GLOW_TAIL
            x0 = min(x0, a[0] - r, b[0] - r)
            x1 = max(x1, a[0] + r, b[0] + r)
            y0 = min(y0, a[1] - r, b[1] - r)
            y1 = max(y1, a[1] + r, b[1] + r)
        return (x0, y0, x1, y1)

    def figure_body_box(self, J, cam):
        """The figure's body without its glow: strokes plus half their width. Two
        figures may share a glow; they may not share a body."""
        x0 = y0 = 1e9
        x1 = y1 = -1e9
        for p0, p1, w in self.figure_strokes(J):
            a, b = cam(p0), cam(p1)
            r = cam.w(w / 2.0)
            x0 = min(x0, a[0] - r, b[0] - r)
            x1 = max(x1, a[0] + r, b[0] + r)
            y0 = min(y0, a[1] - r, b[1] - r)
            y1 = max(y1, a[1] + r, b[1] + r)
        return (x0, y0, x1, y1)

    def figure_body_gap(self, Ja, Jb, cam):
        """Smallest distance between two figures' painted bodies. The box test runs
        first because it settles almost every frame; the segment test only runs when
        the boxes are already close."""
        A = self.figure_body_box(Ja, cam)
        B = self.figure_body_box(Jb, cam)
        box_gap = max(B[0] - A[2], A[0] - B[2], B[1] - A[3], A[1] - B[3])
        if box_gap > FIGURE_GAP * 3:
            return box_gap
        best = 1e9
        for p0, p1, w0 in self.figure_strokes(Ja):
            a0, a1 = cam(p0), cam(p1)
            for q0, q1, w1 in self.figure_strokes(Jb):
                b0, b1 = cam(q0), cam(q1)
                d = _seg_seg_dist(a0, a1, b0, b1) - (cam.w(w0) + cam.w(w1)) / 2.0
                if d < best:
                    best = d
        return best

    def label_figure_gap(self, box, J, cam, lw=None):
        """The smallest gap between a text box and the figure as it is drawn: every
        painted segment, its stroke half-width, and the glow that spreads from it."""
        best = None
        for p0, p1, w in self.figure_strokes(J, lw):
            d = _seg_box_dist(cam(p0), cam(p1), box) - cam.w(w / 2.0) - GLOW_TAIL
            best = d if best is None else min(best, d)
        return best if best is not None else 1e9

    def figure_box_screen(self, J, cam):
        """The figure's silhouette as a box in output pixels. One geometry, read by
        the text validator and by the label placement, so the space the label avoids
        is the space the figure is actually drawn in."""
        sc = J['scale']
        corners = []
        for k in ('head', 'hip', 'shC'):
            for dx in (-1, 1):
                for dy in (-1, 1):
                    p = (J[k][0] + dx * rig.RIG['head_r'] * sc,
                         J[k][1] + dy * rig.RIG['head_r'] * sc)
                    corners.append(cam(p))
        for k in ('armN', 'armF'):
            for part in ('hand', 'wrist'):
                corners.append(cam(J[k][part]))
        for L in ('legN', 'legF'):
            for part in ('toe', 'knee'):
                corners.append(cam(J[L][part]))
        return (min(c[0] for c in corners), min(c[1] for c in corners),
                max(c[0] for c in corners), max(c[1] for c in corners))

    def scene_figures(self):
        """every figure in the scene, in draw order. The single-figure form
        (`figure`) is a list of one, so a scene with two figures goes through the
        same code as a scene with one."""
        figs = self.s.get('figures')
        if figs:
            return list(figs)
        f = self.s.get('figure')
        return [f] if f else []

    def figure_x(self, spec, t):
        return keyed(spec.get('keys', []), t, ['x']).get('x', spec.get('x', 540))

    def ik_target(self, ikent, fx):
        """absolute world point for an IK limb: an explicit target, or a point that
        travels with the figure when the entry carries rel = [dx, dy]"""
        if ikent.get('rel'):
            return (fx + ikent['rel'][0], self.ground + ikent['rel'][1])
        return ikent.get('target', (0, 0))

    def figure_joints(self, spec, t):
        sc = spec.get('scale', 1.0)
        gt = spec.get('gait')
        if gt:
            # the figure's own speed profile owns both its position and the time the
            # walk clip is at, so an eased body takes eased steps and the planted
            # foot cannot slide (see gait.py)
            import gait
            tr = gait.travel(gt, spec.get('clip', 'walk'), sc)
            fx = tr.x(t)
            clip_t = tr.phase(t)
        else:
            fx = self.figure_x(spec, t)
            clip_t = t * spec.get('speed', 1.0)
        p = rig.clip_pose_at(spec.get('clip', 'walk'), clip_t,
                             spec.get('arm_cap'))
        if gt:
            # the torso and the forearms arrive a frame or two after the hips do.
            # This is most of the difference between a body and a puppet, and it
            # costs one extra sample of a clip that is already in memory.
            lag = gt.get('lag', 0.055)
            pl = rig.clip_pose_at(spec.get('clip', 'walk'),
                                  tr.phase(max(0.0, t - lag)), spec.get('arm_cap'))
            for f in ('lean', 'head', 'shDrop', 'eN', 'eF'):
                if f in pl:
                    p[f] = pl[f]
        w = keyed(spec.get('stand', []), t, ['w']).get('w', 0.0)
        if w > 0:
            # the weight may overshoot a little past the settled pose: that overshoot
            # is the settle a body makes when it stops, and it is the difference
            # between someone who quit and someone switched off
            target = rig.POSES.get(str(spec.get('stand_pose', 'stand')), rig.STAND)
            p = rig.blend(p, target, clamp(w, 0, 1.2))
        # a scene may add wrist flex on top of the clip, after the stand blend so a
        # settled figure keeps the grip it was given: the hand turns, and a prop
        # attached with rot='hand' turns with it
        wr = keyed(spec.get('wrist', []), t, ['wN', 'wF'])
        p['wN'] = p.get('wN', 0.0) + wr.get('wN', 0.0)
        p['wF'] = p.get('wF', 0.0) + wr.get('wF', 0.0)
        # a scene may raise the figure over a rising set (a staircase, a chart it
        # climbs): the lift is in the clip's own units, so the feet stay on whatever
        # the set puts under them
        lf = keyed(spec.get('lift', []), t, ['lift']).get('lift', 0.0)
        if lf:
            p['lift'] = p.get('lift', 0.0) + lf
        J = rig.pose_joints(p)
        # IK: pull a hand or foot onto a world point, in rig space, before the transform
        for e in spec.get('ik', []):
            if not (e.get('t0', 0) <= t <= e.get('t1', 0)):
                continue
            w = self.ik_target(e, fx)
            tgt = ((w[0] - fx) / sc + 540, (w[1] - self.ground) / sc + 1290)
            if e.get('limb', 'handN').startswith('hand'):
                side = 'N' if e['limb'].endswith('N') else 'F'
                sh = J['sh' + side]
                r = ik.solve_arm_bent(sh, tgt, rig.RIG['arm1'],
                                      rig.RIG['arm2'] - rig.RIG['hand'], rig.RIG['hand'],
                                      p.get('w' + side, 0.0), e.get('pole', -1.0), ik.LIMITS)
                p['a' + side] = r['arm']
                p['e' + side] = r['elbow']
            else:
                side = 'N' if e['limb'].endswith('N') else 'F'
                hp = J['hip' + side]
                r = ik.solve_leg(hp, tgt, rig.RIG['L1'], rig.RIG['L2'],
                                 e.get('pole', 1.0), ik.LIMITS)
                p['t' + side] = r['thigh']
                p['k' + side] = r['knee']
            J = rig.pose_joints(p)

        if gt and gt.get('cycle', True):
            # the planted foot is solved to the ground and the pelvis drop comes out
            # of the knee, not out of a moved body (see gait.cycle_pass)
            import gait
            J, p = gait.cycle_pass(J, p, t, tr, rig.RIG, sc, gt)

        def T(pt):
            return (fx + (pt[0] - 540) * sc, self.ground + (pt[1] - 1290) * sc)

        out = {}
        for k, v in J.items():
            if isinstance(v, tuple):
                out[k] = T(v)
            elif isinstance(v, dict):
                out[k] = {kk: (T(vv) if isinstance(vv, tuple) else vv) for kk, vv in v.items()}
            else:
                out[k] = v
        out['p'], out['scale'], out['fx'] = p, sc, fx
        return out

    def draw_figure(self, d, cam, J, col, lw=8.0, sc=1.0):
        lw = lw * sc
        far = tuple(int(c * .55) for c in col)
        # joint markers are a build-time debugging aid, not part of the look. They
        # are off unless the scene asks for them, so no render that leaves the
        # machine can carry a debug dot.
        marks = bool((self.s.get('debug') or {}).get('joints'))
        # Layer order is part of the drawing, not a detail: the far limbs belong
        # behind the body and the near limbs in front. Drawn all before the torso,
        # a far arm that swings across the chest is hidden by the torso line and
        # only its tip shows - which reads as a stub sticking out of the chest.
        def limb(L, c, s):
            self.seg(d, cam, L['hip'], L['knee'], lw * 1.6 * s, lw * 1.22 * s, c)
            self.seg(d, cam, L['knee'], L['ankle'], lw * 1.22 * s, lw * .94 * s, c)
            self.seg(d, cam, L['ankle'], L['toe'], lw * .98 * s, lw * 1.3 * s, c)
            if marks:
                self.dot(d, cam, L['toe'], lw * .62 * s, c)

        def arm(A, c, s):
            self.seg(d, cam, A['sh'], A['elbow'], lw * 1.45 * s, lw * 1.08 * s, c)
            self.seg(d, cam, A['elbow'], A['wrist'], lw * 1.08 * s, lw * .92 * s, c)
            self.seg(d, cam, A['wrist'], A['hand'], lw * .92 * s, lw * .84 * s, c)
            if marks:
                self.dot(d, cam, A['wrist'], lw * .84 * s, c)
                self.dot(d, cam, A['hand'], lw * .95 * s, c)

        limb(J['legF'], far, .78)
        arm(J['armF'], far, .78)
        self.seg(d, cam, J['hipF'], J['hipN'], lw * 1.3, lw * 1.3, col)
        self.seg(d, cam, J['shF'], J['shN'], lw * 1.3, lw * 1.3, col)
        self.seg(d, cam, J['hip'], J['shC'], lw * 1.72, lw * 1.62, col)
        self.seg(d, cam, J['shC'], (J['head'][0], J['head'][1] + rig.RIG['head_r'] * sc - 2),
                 lw * 1.05, lw * 1.0, col)
        self.dot(d, cam, J['head'], rig.RIG['head_r'] * sc, col)
        limb(J['legN'], col, 1.0)
        arm(J['armN'], col, 1.0)

    # ---------- props ----------
    def draw_props(self, base, cam, t, glow, J=None):
        d = ImageDraw.Draw(base)
        for pr in self.s['props']:
            k = pr['type']
            if pr.get('attach') and J is not None:
                a = pr['attach']
                if a.get('t0', 0) <= t <= a.get('t1', 0):
                    pr = dict(pr)
                    pr['x'], pr['y'], pr['rot'] = self.attach_box(pr, a, J)
                    pr['keys'] = []
            fields = sorted({f for kk in pr.get('keys', []) for f in kk if f != 't'})
            kf = keyed(pr.get('keys', []), t, fields)
            if k == 'ground':
                y = pr.get('y', self.ground)
                self.rect(d, cam, 540, y + (self.H - y) / 2 + 200, 6000, self.H, hexc(pr.get('color', '#0a0b0f')))
                d.line([cam((-2000, y)), cam((3000, y))], fill=hexc(pr.get('line', '#20222a')), width=int(cam.w(3)))
            elif k == 'wall':
                x, y, w, h = pr['x'], pr.get('y', self.ground), pr['w'], pr['h']
                self.rect(d, cam, x, y, w, h, hexc(pr.get('color', '#101117')))
                d.line([cam((x - w / 2, y - h)), cam((x + w / 2, y - h))],
                       fill=hexc(pr.get('edge', '#1c1f28')), width=int(cam.w(3)))
            elif k == 'door':
                x, y, w, h = pr['x'], pr.get('y', self.ground), pr['w'], pr['h']
                light = hexc(pr.get('light', self.pal.get('accent', '#ffb04a')))
                op = kf.get('open', 0.0)
                gl = kf.get('glow', 1.0)
                self.rect(d, cam, x, y, w * 1.3, h * 1.12, hexc(pr.get('frame', '#16181f')))
                self.rect(d, cam, x, y, w, h, hexc(pr.get('color', '#04040a')))
                gw = max(w * .05, w * op)
                self.rect(d, cam, x - w / 2 + gw / 2, y, gw, h * .98, light)
                spread = w * (0.35 + 1.5 * op)
                pts = [(x - w / 2 + gw, y), (x + w / 2, y),
                       (x + w / 2 + spread, y + h * 1.02), (x - w / 2 + gw - spread * .55, y + h * 1.02)]
                sp = Image.new('L', (self.CW, self.CH), 0)
                ImageDraw.Draw(sp).polygon([cam(p) for p in pts], fill=int(90 + 70 * clamp(gl, 0, 1)))
                glow.paste(Image.new('RGB', (self.CW, self.CH), light), (0, 0), sp)
                r = int(cam.w(420 * (0.6 + 0.5 * gl)))
                if r > 4:
                    spr = self.glow_sprite.resize((r, r))
                    cxy = cam((x + w / 2, y + h / 2))
                    tint = Image.new('RGB', (r, r), light)
                    glow.paste(tint, (int(cxy[0] - r / 2), int(cxy[1] - r / 2)),
                               spr.point(lambda v: int(v * clamp(gl, 0, 1))))
            elif k == 'scale':
                x, y, h = pr['x'], pr.get('y', self.ground), pr['h']
                col = hexc(pr.get('color', '#e9e9ee'))
                tilt = kf.get('tilt', 0.0)
                top = (x, y - h)
                self.seg(d, cam, (x, y), top, 10, 8, col)
                self.rect(d, cam, x, y - 6, h * .30, 12, col)
                bx0 = (x - h * .42 * math.cos(tilt), y - h - h * .42 * math.sin(tilt))
                bx1 = (x + h * .42 * math.cos(tilt), y - h + h * .42 * math.sin(tilt))
                self.seg(d, cam, bx0, bx1, 9, 9, col)
                for bp, lab in ((bx0, pr.get('labelA', 'A')), (bx1, pr.get('labelB', 'B'))):
                    pan_y = bp[1] + h * .30
                    self.seg(d, cam, bp, (bp[0], pan_y), 3, 3, col)
                    self.seg(d, cam, (bp[0] - h * .10, pan_y), (bp[0] + h * .10, pan_y), 8, 8, col)
                    self.seg(d, cam, (bp[0] - h * .10, pan_y), (bp[0] - h * .07, pan_y + h * .045), 6, 4, col)
                    self.seg(d, cam, (bp[0] + h * .10, pan_y), (bp[0] + h * .07, pan_y + h * .045), 6, 4, col)
                    self.seg(d, cam, (bp[0] - h * .07, pan_y + h * .045), (bp[0] + h * .07, pan_y + h * .045), 4, 4, col)
                    if lab:
                        f = font('DejaVuSans.ttf', 24 * SS)
                        wd = self.tracked_w(lab, f, 3 * SS)
                        cxy = cam((bp[0], pan_y + h * .11))
                        self.tracked(d, (cxy[0] - wd / 2, cxy[1]), lab, f,
                                     hexc(pr.get('labelColor', '#9aa0ad')), 3 * SS)
            elif k == 'stairs':
                x, y, n = pr['x'], pr.get('y', self.ground), pr.get('n', 6)
                sw, sh = pr.get('sw', 96), pr.get('sh', 62)
                col = hexc(pr.get('color', '#14161d'))
                edge = hexc(pr.get('edge', '#272b36'))
                lit = kf.get('lit', 0.0)
                for i in range(n):
                    sx, sy = x + i * sw, y - i * sh
                    self.rect(d, cam, sx, sy, sw, sh, col)
                    d.line([cam((sx - sw / 2, sy - sh)), cam((sx + sw / 2, sy - sh))],
                           fill=edge, width=max(1, int(cam.w(3))))
                if lit > 0:
                    i = int(min(n - 1, lit * n))
                    sx, sy = x + i * sw, y - i * sh
                    self.rect(d, cam, sx, sy, sw * .9, sh * .55, hexc(pr.get('glow', self.pal.get('accent', '#ffb04a'))))
            elif k == 'flag':
                x, y, h = pr['x'], pr.get('y', self.ground), pr['h']
                col = hexc(pr.get('color', '#e8e8ee'))
                acc = hexc(pr.get('accent', self.pal.get('accent', '#ffb04a')))
                self.seg(d, cam, (x, y), (x, y - h), 8, 6, col)
                wave = pr.get('wave', 0.0)
                fw, fh = h * .34, h * .22
                top = y - h
                d.polygon([cam((x, top)), cam((x + fw, top + fh * .30 + math.sin(wave) * fh * .10)),
                           cam((x, top + fh))], fill=acc)
                self.rect(d, cam, x, y - 4, h * .16, 8, col)
            elif k == 'blocks':
                col = hexc(pr.get('color', '#e8e8ee'))
                fnt = font('DejaVuSans.ttf', pr.get('size', 26) * SS)
                fall = kf.get('fall', 0.0)
                for i, b in enumerate(pr['items']):
                    bx = pr['x'] + b.get('x', 0)
                    by = pr.get('y', self.ground) + b.get('y', 0) + fall * b.get('drop', 120) * (i + 1) * .4
                    bw, bh = b.get('w', 150), b.get('h', 74)
                    self.rect(d, cam, bx, by, bw, bh, hexc(b.get('color', '#0d0e14')))
                    for s in (-1, 1):
                        d.line([cam((bx + s * bw / 2, by - bh)), cam((bx + s * bw / 2, by))],
                               fill=col, width=max(1, int(cam.w(3))))
                    d.line([cam((bx - bw / 2, by - bh)), cam((bx + bw / 2, by - bh))],
                           fill=col, width=max(1, int(cam.w(3))))
                    d.line([cam((bx - bw / 2, by)), cam((bx + bw / 2, by))],
                           fill=col, width=max(1, int(cam.w(3))))
                    lab = b.get('label', '')
                    wd = self.tracked_w(lab, fnt, 2 * SS)
                    cxy = cam((bx, by - bh / 2))
                    self.tracked(d, (cxy[0] - wd / 2, cxy[1] - pr.get('size', 26) * SS * .55), lab, fnt, col, 2 * SS)
            elif k == 'box':
                x, y = pr['x'], pr['y']
                w, h = pr.get('w', 150), pr.get('h', 110)
                col = hexc(pr.get('color', '#101218'))
                edge = hexc(pr.get('edge', '#cfd2db'))
                rot = pr.get('rot', 0.0)
                if pr.get('inner'):
                    # a lit top edge: on a near-black floor a black shadow is
                    # invisible, so mass has to come from the object's own value
                    ix, iy = cam((x, y))
                    iw, ih = cam.w(w), cam.w(h)
                    d.line([(ix + cam.w(6), iy + cam.w(6)), (ix + iw - cam.w(6), iy + cam.w(6))],
                           fill=hexc(pr.get('inner', '#3a4152')) + (255,), width=max(1, int(cam.w(4))))
                if pr.get('shadow'):
                    # a contact shadow on the ground beneath the object, so the eye
                    # reads mass in the air instead of an outline. Blurred rather
                    # than a hard ellipse: a sharp edge reads as a second prop.
                    sx, _sy = cam((x, self.ground))
                    sw = cam.w(w * pr.get('shadow_w', 0.9))
                    sh = cam.w(h * 0.16)
                    lay = Image.new('L', (int(sw) + 4, int(sh * 2) + 4), 0)
                    ImageDraw.Draw(lay).ellipse([2, 2, sw + 1, sh * 2 + 1], fill=110)
                    lay = lay.filter(ImageFilter.GaussianBlur(max(2, sw * .06)))
                    dark = Image.new('RGB', lay.size, (0, 0, 0))
                    base = getattr(d, '_image', None) or getattr(d, 'im', None)
                    if base is not None:
                        base.paste(dark, (int(sx - sw / 2),
                                          int(cam((x, self.ground))[1] - sh)), lay)
                if abs(rot) > 0.05:
                    spr, off = self.rot_rect(cam, x, y, w, h, rot, col, edge,
                                             pr.get('label'), pr.get('size', 22))
                    base.paste(spr, off, spr)
                    continue
                self.rect(d, cam, x + w / 2, y + h / 2, w, h, col)
                for a, b in (((x, y), (x + w, y)), ((x, y + h), (x + w, y + h)),
                             ((x, y), (x, y + h)), ((x + w, y), (x + w, y + h))):
                    d.line([cam(a), cam(b)], fill=edge, width=max(1, int(cam.w(4))))
                if pr.get('label'):
                    f = font('DejaVuSans.ttf', pr.get('size', 22) * SS)
                    wd = self.tracked_w(pr['label'], f, 2 * SS)
                    cxy = cam((x + w / 2, y + h / 2))
                    self.tracked(d, (cxy[0] - wd / 2, cxy[1] - pr.get('size', 22) * SS * .55),
                                 pr['label'], f, edge, 2 * SS)
            elif k == 'road':
                y = pr.get('y', self.ground)
                col = hexc(pr.get('color', '#191c24'))
                dash = kf.get('dash', 0.0)
                for i in range(-2, 9):
                    dx = (i * 220 - dash * 220) % 2200 - 400
                    self.rect(d, cam, dx, y + pr.get('offset', 96), 120, 10, col)
            elif k == 'arena_wall':
                # a wall the field is facing: one level per lane, the top edge
                # stepping up, drawn in strokes at the figure's own weight and in one
                # value below the body. It is scenery, so it carries no fill and no
                # second colour, and the courses are what make it read as masonry
                # rather than as a rectangle standing in the dark.
                y = pr.get('y', self.ground)
                col = hexc(pr.get('color', '#3d4350'))
                w3 = max(1, int(cam.w(pr.get('lw', 6.0))))
                w2 = max(1, int(cam.w(pr.get('lw', 6.0)) * .55))
                course = pr.get('course', 60.0)
                joint = pr.get('joint', 120.0)
                fill = hexc(pr.get('fill', '#0c0f16'))
                joint_col = hexc(pr.get('joint_color', '#252a34'))
                cap = hexc(pr.get('cap', '#5a6270'))
                for st in pr['steps']:
                    x0, x1, h = st['x0'], st['x1'], float(st['h'])
                    top = y - h
                    self.rect(d, cam, (x0 + x1) / 2.0, y, x1 - x0, h, fill)
                    d.line([cam((x0, y)), cam((x0, top))], fill=col, width=w3)
                    d.line([cam((x1, y)), cam((x1, top))], fill=col, width=w3)
                    # the top edge is the line the eye reads the height from, so it is
                    # the brightest thing on the wall and still well below the body's
                    # own value: the figure stays the brightest thing in the picture
                    d.line([cam((x0, top)), cam((x1, top))], fill=cap, width=w3)
                    n = int(h // course)
                    for i in range(1, n):
                        yy = y - i * course
                        d.line([cam((x0, yy)), cam((x1, yy))], fill=joint_col, width=w2)
                    for i in range(n):
                        yy = y - i * course
                        xx = x0 + (joint * (.5 if i % 2 else 1.0))
                        while xx < x1 - course * .35:
                            d.line([cam((xx, yy)), cam((xx, yy - course * .62))],
                                   fill=joint_col, width=w2)
                            xx += joint
            elif k == 'chasm':
                # the floor breaks: a void darker than the floor it was cut from,
                # two lips where the ground line ends, and strata on the cliff faces
                # so the drop has depth instead of reading as a black band
                y = pr.get('y', self.ground)
                x0, x1 = float(pr['x0']), float(pr['x1'])
                col = hexc(pr.get('color', '#3d4350'))
                void = hexc(pr.get('void', '#010104'))
                deep = hexc(pr.get('deep', '#2b303c'))
                w3 = max(1, int(cam.w(pr.get('lw', 6.0))))
                w2 = max(1, int(cam.w(pr.get('lw', 6.0)) * .5))
                bottom = y + float(pr.get('bottom', 800.0))
                d.polygon([cam((x0, y)), cam((x1, y)), cam((x1, bottom)), cam((x0, bottom))],
                          fill=void)
                lip = float(pr.get('lip', 40.0))
                drop = float(pr.get('drop', 300.0))
                # the near face and the far face, straight down and off the bottom of
                # the frame: a chasm with a visible floor is a hole you can stand in
                face = [col, hexc(pr.get('deep', '#2b303c')),
                        hexc(pr.get('fade', '#181c24'))]
                for xx, sgn in ((x0, -1.0), (x1, 1.0)):
                    cuts = [y, y + drop, y + drop * 2.4, bottom]
                    for i in range(3):
                        d.line([cam((xx, cuts[i])), cam((xx, cuts[i + 1]))],
                               fill=face[i], width=w3 if i == 0 else w2)
                    # the lip: the floor visibly ends here rather than fading out
                    d.line([cam((xx, y)), cam((xx + sgn * lip, y))], fill=col, width=w3)
                    # strata on the face, shorter with depth, so the drop has a wall
                    for f in (0.22, 0.46, 0.72):
                        yy = y + drop * f
                        d.line([cam((xx - sgn * lip * .25, yy)),
                                cam((xx - sgn * lip * (1.1 - f), yy))],
                               fill=deep, width=w2)
                    # broken ground at the lip: two chips off the edge
                    for dx, dy in ((0.10, 0.22), (0.34, 0.13)):
                        cx = xx + sgn * lip * (1.1 + dx)
                        d.line([cam((cx, y)), cam((cx + sgn * lip * .16, y + drop * dy))],
                               fill=deep, width=w2)
            elif k == 'bars':
                # a bar chart that grows as the figure passes it: one accent colour on
                # the bar that is growing right now. The rectangles come from
                # bar_rects(), the same list the label and the validator read.
                for b in self.bar_rects(t):
                    xl, yt, xr, yb = b['box']
                    acc = (b['i'] == pr.get('accent_i', -1))
                    if pr.get('accent_live') and (0.0 < b['local'] < 1.0
                                                  or (b['local'] >= 1.0 and b['i'] == b['n'] - 1)):
                        acc = True
                    col = hexc(pr.get('accent') if acc else pr.get('color', '#3a4152'))
                    self.rect(d, cam, (xl + xr) / 2, yb, xr - xl, yb - yt, col)
                    # the top edge carries the height when the fill is subtle on a
                    # phone at half brightness, and it sits at the bar's own top
                    top = hexc(pr.get('accent') if acc else pr.get('top', '#5a6478'))
                    self.rect(d, cam, (xl + xr) / 2, yt + 2.0, xr - xl, 2.0, top)
                x0, y0 = pr['x'], pr.get('y', self.ground)
                bw, gap = pr.get('w', 90), pr.get('gap', 46)
                n = max(1, len(pr.get('heights') or []))
                self.rect(d, cam, x0 + (n * (bw + gap) - gap) / 2, y0 + 10,
                          n * (bw + gap) - gap, 6, hexc(pr.get('axis', '#4a5266')))
            elif k == 'chart':
                x, y, w, h = pr['x'], pr.get('y', self.ground), pr['w'], pr['h']
                rev = clamp(kf.get('reveal', 1.0), 0, 1)
                pts = pr['points']
                n = len(pts)
                upto = rev * (n - 1)
                col = hexc(pr.get('color', '#e9e9ee'))
                red = hexc(pr.get('drop', '#ff3b30'))
                draw_pts = []
                for i in range(n):
                    px, py = x - w / 2 + w * pts[i][0], y - h * pts[i][1]
                    if i > upto:
                        u = upto - (i - 1)
                        px0, py0 = draw_pts[-1]
                        draw_pts.append((lerp(px0, px, u), lerp(py0, py, u)))
                        break
                    draw_pts.append((px, py))
                for i in range(1, len(draw_pts)):
                    c = red if i >= len(draw_pts) - 2 else col
                    self.seg(d, cam, draw_pts[i - 1], draw_pts[i], 7, 7, c)
                for lab, lx, ly, lc in pr.get('labels', []):
                    f = font('DejaVuSans.ttf', 24 * SS)
                    cxy = cam((x - w / 2 + w * lx, y - h * ly))
                    self.tracked(d, cxy, lab, f, hexc(lc), 2 * SS)

    # ---------- frame ----------
    def frame(self, t):
        camk = keyed(self.s['camera']['keys'], t, ['zoom', 'cx', 'cy'])
        cam = Camera(camk['zoom'], camk['cx'], camk['cy'], self.CW, self.CH)
        base = self.bg.copy()
        glow = Image.new('RGB', (self.CW, self.CH), (0, 0, 0))
        lt = self.s.get('light')
        if lt:
            li = keyed(lt.get('keys', []), t, ['intensity']).get('intensity', lt.get('intensity', 1.0))
            r = int(cam.w(lt.get('radius', 1000)) * 2)
            spr = self.glow_sprite.resize((r, r))
            cxy = cam((lt['x'], lt['y']))
            tint = Image.new('RGB', (r, r), hexc(lt['color']))
            glow.paste(tint, (int(cxy[0] - r / 2), int(cxy[1] - r / 2)),
                       spr.point(lambda v: int(v * clamp(li, 0, 1))))
        figs = self.scene_figures()
        Js = [self.figure_joints(f, t) for f in figs]
        # props belong to the scene, and today they are placed against the first
        # figure's hands; a prop that names its own figure is step two
        self.draw_props(base, cam, t, glow, Js[0])
        fg = Image.new('RGB', (self.CW, self.CH), (0, 0, 0))
        fd = ImageDraw.Draw(fg)
        # the glow layer takes every figure before it is blurred once, so two figures
        # light the same way one does
        for f, J in zip(figs, Js):
            self.draw_figure(fd, cam, J, hexc(f.get('color', '#f8f8f8')),
                             lw=f.get('lw', 8.0), sc=J['scale'])
        glow = ImageChops.screen(glow, fg.filter(ImageFilter.GaussianBlur(int(cam.w(26)))))
        base = ImageChops.screen(base, glow)
        dbase = ImageDraw.Draw(base)
        for f, J in zip(figs, Js):
            self.draw_figure(dbase, cam, J, hexc(f.get('color', '#f8f8f8')),
                             lw=f.get('lw', 8.0), sc=J['scale'])
        base = ImageChops.multiply(base, self.vig)
        d = ImageDraw.Draw(base)
        self.draw_text(d, t, J=Js[0], cam=Camera(camk['zoom'], camk['cx'], camk['cy'],
                                             self.W, self.H))
        if self.s.get('hud'):
            self.draw_hud(d, t)
        cap = self.s['caption']
        op = keyed(cap.get('keys', []), t, ['opacity']).get('opacity', 1.0)
        cw = self.tracked_w(cap['text'], self.f_caption, cap.get('tracking', 6) * SS)
        self.tracked(d, ((self.CW - cw) / 2, cap['y'] * SS), cap['text'], self.f_caption,
                     hexc(cap.get('color', '#ffffff'), int(255 * clamp(op, 0, 1))), cap.get('tracking', 6) * SS)
        mk = self.s['watermark']
        mw = self.tracked_w(mk['text'], self.f_mark, mk.get('tracking', 5) * SS)
        self.tracked(d, ((self.CW - mw) / 2, mk['y'] * SS), mk['text'], self.f_mark,
                     hexc(mk.get('color', '#66666e'), int(255 * mk.get('opacity', .8))), mk.get('tracking', 5) * SS)
        out = base.resize((self.W, self.H), Image.LANCZOS)
        arr = np.asarray(out, dtype=np.int16) + self.grain
        return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)), Js

    # ---------- collision lanes ----------
    OBJECT_PROPS = ('scale', 'blocks', 'flag', 'stairs', 'chart', 'box', 'bars',
                    'arena_wall', 'chasm')

    def _prop(self, name):
        for pr in self.s['props']:
            if pr.get('id', pr['type']) == name:
                return pr
        return {}

    def bar_rects(self, t):
        """every bar that is on screen at t, in world coords.

        One function, three readers: the drawer paints these rectangles, the label
        placement lifts itself over them, and the validator refuses a label that
        crosses one. rect() anchors a rectangle by its BOTTOM-centre and grows it
        upward, which is what put the light top edge at the middle of every bar and
        left the whole set floating a bar height above the ground."""
        out = []
        for pr in self.s['props']:
            if pr['type'] != 'bars':
                continue
            kf = keyed(pr.get('keys', []), t, ['reveal'])
            x0, y0 = pr['x'], pr.get('y', self.ground)
            bw = pr.get('w', 90)
            gap = pr.get('gap', 46)
            hmax = pr.get('max_h', 400)
            hs = pr.get('heights') or []
            n = max(1, len(hs))
            rev = clamp(kf.get('reveal', 1.0), 0.0, 1.0)
            for i, frac in enumerate(hs):
                local = clamp(rev * n - i, 0.0, 1.0)
                if local <= 0.0:
                    continue
                bh = hmax * frac * local
                xl = x0 + i * (bw + gap)
                out.append({'i': i, 'n': n, 'local': local,
                            'box': (xl, y0 - bh, xl + bw, y0)})
        return out

    def prop_boxes(self, t):
        out = []
        for pr in self.s['props']:
            k = pr['type']
            if k not in self.OBJECT_PROPS:
                continue
            at = pr.get('attach')
            if at and at.get('t0', 0) <= t <= at.get('t1', 0):
                continue
            fields = sorted({f for kk in pr.get('keys', []) for f in kk if f != 't'})
            kf = keyed(pr.get('keys', []), t, fields)
            if k == 'scale':
                x, y, h = pr['x'], pr.get('y', self.ground), pr['h']
                box = (x - .46 * h, y - h - .06 * h, x + .46 * h, y)
            elif k == 'blocks':
                fall = kf.get('fall', 0.0)
                xs, ys = [], []
                for i, b in enumerate(pr['items']):
                    bx = pr['x'] + b.get('x', 0)
                    by = pr.get('y', self.ground) + b.get('y', 0) + fall * b.get('drop', 120) * (i + 1) * .4
                    bw, bh = b.get('w', 150), b.get('h', 74)
                    xs += [bx - bw / 2, bx + bw / 2]
                    ys += [by - bh, by]
                box = (min(xs), min(ys), max(xs), max(ys))
            elif k == 'flag':
                x, y, h = pr['x'], pr.get('y', self.ground), pr['h']
                box = (x - .06 * h, y - h, x + .42 * h, y)
            elif k == 'bars':
                x0, y0 = pr['x'], pr.get('y', self.ground)
                bw = pr.get('w', 90)
                gap = pr.get('gap', 46)
                rs = self.bar_rects(t)
                top = min([b['box'][1] for b in rs] or [y0])
                box = (x0, top, x0 + n_span(pr) * (bw + gap) - gap, y0)
            elif k == 'box':
                x, y = pr['x'], pr['y']
                w, h = pr.get('w', 150), pr.get('h', 110)
                cs = box_corners(x, y, w, h, pr.get('rot', 0.0))
                box = (min(c[0] for c in cs), min(c[1] for c in cs),
                       max(c[0] for c in cs), max(c[1] for c in cs))
            elif k == 'arena_wall':
                y = pr.get('y', self.ground)
                box = (min(st['x0'] for st in pr['steps']),
                       y - max(float(st['h']) for st in pr['steps']),
                       max(st['x1'] for st in pr['steps']), y)
            elif k == 'chasm':
                y = pr.get('y', self.ground)
                box = (float(pr['x0']), y, float(pr['x1']),
                       y + float(pr.get('bottom', 800.0)))
            elif k == 'stairs':
                x, y, n = pr['x'], pr.get('y', self.ground), pr.get('n', 6)
                sw, sh = pr.get('sw', 96), pr.get('sh', 62)
                box = (x - sw / 2, y - n * sh, x + (n - 1) * sw + sw / 2, y)
            else:  # chart
                x, y, w, h = pr['x'], pr.get('y', self.ground), pr['w'], pr['h']
                box = (x - w / 2, y - h, x + w / 2, y)
            out.append((pr.get('id', k), box))
        return out

    def figure_box(self, J):
        pts = [J['head'], J['hip'], J['shC'], J['legN']['toe'], J['legF']['toe'],
               J['legN']['knee'], J['legF']['knee'], J['armN']['hand'], J['armF']['hand'],
               J['armN']['wrist'], J['armF']['wrist']]
        r = rig.RIG['head_r'] * J['scale']
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (min(xs) - r, min(ys) - r, max(xs) + r, max(ys) + 6)

    # ---------- validation ----------
    def validate_scene(self, t, Js):
        """Every figure judged by the rules that already existed, then tagged with
        the figure it belongs to. A single-figure scene returns exactly what
        validate_frame returns, so nothing downstream changes."""
        figs = self.scene_figures()
        if len(Js) == 1:
            return self.validate_frame(t, Js[0])
        camk = keyed(self.s['camera']['keys'], t, ['zoom', 'cx', 'cy'])
        cam = Camera(camk['zoom'], camk['cx'], camk['cy'], self.W, self.H)
        hard, diag = [], {}
        for i, J in enumerate(Js):
            tag = str(figs[i].get('id') or i)
            h, d = self.validate_frame(t, J, figs[i])
            hard += [tag + '/' + x for x in h]
            for k, v in d.items():
                diag[tag + ':' + k] = v
        # two figures may share a light; they may not share a body
        for i in range(len(Js)):
            for j in range(i + 1, len(Js)):
                g = self.figure_body_gap(Js[i], Js[j], cam)
                if g < FIGURE_GAP:
                    hard.append('figure-overlap:%s/%s gap %dpx'
                                % (figs[i].get('id', i), figs[j].get('id', j), round(g)))
        # the live number: inside the safe area, and clear of every figure
        if self.s.get('hud') and self.hud_visible(t):
            txt, hb = self.hud_box(t)
            # the safe area is a property of the platform, not of whether this scene
            # happens to carry text, so it falls back to the Shorts box
            safe = (self.text_geo or {}).get('safe') or (48, 288, 888, 1248)
            if (hb[0] < safe[0] or hb[2] > safe[2]
                    or hb[1] < safe[1] or hb[3] > safe[3]):
                hard.append('hud-outside-safe:' + txt)
            # the readout keeps the same clearance from every piece of text it could
            # sit on, so a caption passing under it is a failure and not a near miss
            for _a, _b, it in (self.text_boxes_at(t, Js[0], cam)
                               if Js else []):
                tb = it['box'] if 'box' in it else _b
                if not (hb[2] < tb[0] - LABEL_GAP or hb[0] > tb[2] + LABEL_GAP
                        or hb[3] < tb[1] - LABEL_GAP or hb[1] > tb[3] + LABEL_GAP):
                    hard.append('hud-over-text:%s' % (it.get('role', '?')))
            hdr = (self.s.get('text') or {}).get('header')
            if hdr and self.text_geo:
                hbox, _w = textlayer.header_box(
                    self.s, self.text_geo, hdr.get('text', ''),
                    hdr.get('size', 26), hdr.get('tracking', 6), self.text_measure)
                if not (hb[2] < hbox[0] - LABEL_GAP or hb[0] > hbox[2] + LABEL_GAP
                        or hb[3] < hbox[1] - LABEL_GAP or hb[1] > hbox[3] + LABEL_GAP):
                    hard.append('hud-over-header')
            for i, J in enumerate(Js):
                ib = self.figure_ink_box(J, cam)
                if not (hb[2] < ib[0] - LABEL_GAP or hb[0] > ib[2] + LABEL_GAP
                        or hb[3] < ib[1] - LABEL_GAP or hb[1] > ib[3] + LABEL_GAP):
                    hard.append('hud-over-figure:%s %s' % (figs[i].get('id', i), txt))
        # a figure that has finished stopping stays stopped: once the settle has
        # arrived, the body may not keep travelling or keep twitching, because a
        # clip running underneath a settled pose is what reads as switched off
        dt = 1.0 / float(self.s['fps'])
        for i, f in enumerate(figs):
            keys = f.get('stand') or []
            if not keys:
                continue
            w0 = keyed(keys, t, ['w']).get('w', 0.0)
            w1 = keyed(keys, t + dt, ['w']).get('w', 0.0)
            if w0 > 1.15:
                hard.append('settle-overshoot-too-large:%s %.2f'
                            % (f.get('id', i), w0))
            if abs(w0 - 1.0) < 1e-3 and abs(w1 - 1.0) < 1e-3:
                J1 = self.figure_joints(f, t + dt)
                d = math.hypot(J1['hip'][0] - Js[i]['hip'][0],
                               J1['hip'][1] - Js[i]['hip'][1])
                if d > 1.0:
                    hard.append('figure-not-settled:%s %.1f px in one frame'
                                % (f.get('id', i), d))
        # a figure keeps its own lane when the scene declares one
        lanes = self.s.get('lanes') or {}
        for i, J in enumerate(Js):
            lane = lanes.get(str(figs[i].get('id') or i))
            if not lane:
                continue
            b = self.figure_body_box(J, cam)
            if b[0] < lane[0] or b[2] > lane[1]:
                hard.append('figure-out-of-lane:%s %.0f..%.0f in %s'
                            % (figs[i].get('id', i), b[0], b[2], lane))
        return hard, diag

    def validate_frame(self, t, J, fig=None):
        """Two tiers, and only one of them can stop an export.

        hard: the figure is mechanically wrong, off the ground, off screen, or
        holding something through itself. Any of these aborts the render.

        diag: a pose outside a physiological range. Reported with the frame and
        the value, never fatal. Our joint limits were authored for procedural
        poses, so they describe taste, not impossibility; a real fall rotates
        through ranges a hand-authored idle never needed.
        """
        hard = []
        R = rig.RIG
        if fig is None:
            fig = (self.scene_figures() or [{}])[0]
        sc = J['scale']
        camk0 = keyed(self.s['camera']['keys'], t, ['zoom', 'cx', 'cy'])
        cam = Camera(camk0['zoom'], camk0['cx'], camk0['cy'], self.W, self.H)

        def dist(a, b):
            return math.hypot(a[0] - b[0], a[1] - b[1])

        def ang(a, b, c):
            u = (a[0] - b[0], a[1] - b[1])
            v = (c[0] - b[0], c[1] - b[1])
            d = (math.hypot(*u) * math.hypot(*v)) or 1e-9
            return math.degrees(math.acos(clamp((u[0] * v[0] + u[1] * v[1]) / d, -1, 1)))

        # ---- hard: bone lengths, including the new hand bone
        for L, tg in ((J['legN'], 'N'), (J['legF'], 'F')):
            for a, b, ref, nm in ((L['hip'], L['knee'], R['L1'], 'thigh'),
                                  (L['knee'], L['ankle'], R['L2'], 'shin'),
                                  (L['ankle'], L['toe'], R['foot'], 'foot')):
                if abs(dist(a, b) - ref * sc) > 1.5:
                    hard.append(tg + nm + ' len ' + str(round(dist(a, b), 1)))
        for A, tg in ((J['armN'], 'N'), (J['armF'], 'F')):
            for a, b, ref, nm in ((A['sh'], A['elbow'], R['arm1'], 'upperarm'),
                                  (A['elbow'], A['wrist'], R['arm2'] - R['hand'], 'forearm'),
                                  (A['wrist'], A['hand'], R['hand'], 'hand')):
                if abs(dist(a, b) - ref * sc) > 1.5:
                    hard.append(tg + nm + ' len ' + str(round(dist(a, b), 1)))

        # ---- hard: every joint finite and not through the ground
        joints = {'toeN': J['legN']['toe'], 'ankleN': J['legN']['ankle'], 'kneeN': J['legN']['knee'],
                  'toeF': J['legF']['toe'], 'ankleF': J['legF']['ankle'], 'kneeF': J['legF']['knee'],
                  'hip': J['hip'], 'shC': J['shC'], 'head': J['head'],
                  'elbowN': J['armN']['elbow'], 'wristN': J['armN']['wrist'], 'handN': J['armN']['hand'],
                  'elbowF': J['armF']['elbow'], 'wristF': J['armF']['wrist'], 'handF': J['armF']['hand']}
        for nm, p in joints.items():
            if any(math.isnan(c) or math.isinf(c) for c in p):
                hard.append('nan ' + nm)
            elif p[1] > self.ground + 2.5:
                hard.append(nm + ' through ground ' + str(round(p[1] - self.ground, 1)))
        low = max(J['legN']['toe'][1], J['legN']['ankle'][1], J['legF']['toe'][1], J['legF']['ankle'][1])
        if low < self.ground - 70:
            hard.append('figure floating ' + str(round(self.ground - low, 1)))

        # ---- hard: still on screen after the camera move
        camk = keyed(self.s['camera']['keys'], t, ['zoom', 'cx', 'cy'])
        z, cx, cy = camk['zoom'], camk['cx'], camk['cy']
        for k in ('head', 'hip', 'shC'):
            if not (math.isfinite(J[k][0]) and math.isfinite(J[k][1])):
                continue          # already reported as nan; never crash the validator
            x = (J[k][0] - cx) * z + self.W / 2
            y = (J[k][1] - cy) * z + self.H / 2
            if not (40 <= x <= self.W - 40):
                hard.append(k + ' out of frame x ' + str(round(x)))
            if not (120 <= y <= self.H - 40):
                hard.append(k + ' out of frame y ' + str(round(y)))

        # ---- hard: an IK limb that cannot reach its target is not stretched
        for ikent in fig.get('ik', []):
            if ikent.get('t0', 0) <= t <= ikent.get('t1', 0):
                limb = ikent.get('limb', 'handN')
                side = 'N' if limb.endswith('N') else 'F'
                jp = (J['arm' + side]['hand'] if limb.startswith('hand') else J['leg' + side]['ankle'])
                tg = self.ik_target(ikent, self.figure_x(fig, t))
                d = math.hypot(jp[0] - tg[0], jp[1] - tg[1])
                if d > 1.5:
                    hard.append('ik-miss ' + str(round(d, 1)) + 'px')

        # ---- hard: a carried prop never passes through the chest or the head
        for pr in self.s['props']:
            at = pr.get('attach')
            if not (at and at.get('t0', 0) <= t <= at.get('t1', 0)):
                continue
            w, h = pr.get('w', 150), pr.get('h', 110)
            bx, by, rot = self.attach_box(pr, at, J)
            cs = box_corners(bx, by, w, h, rot)
            hx, hy = J['hip']
            sx, sy = J['shC']
            # the whole torso, hip to shoulder: the carried prop may hang in front of
            # a thigh, but never through the trunk
            A, B = (hx, hy), (sx, sy)
            halfw = rig.RIG['lw'] * 1.72 / 2 * J['scale'] + 3
            dmin = 1e9
            for i in range(4):
                p0, p1 = cs[i], cs[(i + 1) % 4]
                for k in range(21):
                    dmin = min(dmin, _seg_dist(p0[0] + (p1[0] - p0[0]) * k / 20,
                                               p0[1] + (p1[1] - p0[1]) * k / 20, A, B))
            if dmin < halfw:
                hard.append('carried-prop-through-torso ' + str(round(dmin, 1)))
            hd = J['head']
            hr = rig.RIG['head_r'] * J['scale']
            if point_in_poly(hd, cs) or min(_seg_dist(hd[0], hd[1], cs[i], cs[(i + 1) % 4])
                                            for i in range(4)) < hr:
                hard.append('carried-prop-through-head')

        # ---- hard: on-screen text may never cross the figure
        if self.text_placed:
            z2, cx2, cy2 = z, cx, cy
            fb2 = self.figure_box_screen(J, cam)
            for label, tb, it in self.text_boxes_at(t, J, cam):
                overlap = not (tb[2] < fb2[0] or tb[0] > fb2[2]
                               or tb[3] < fb2[1] or tb[1] > fb2[3])
                if it['role'] == 'label':
                    # a label belongs to its figure, so it does not collide with the
                    # scenery behind it - but it still has to sit beside the figure,
                    # clear of the silhouette, and never in the floor
                    if overlap:
                        hard.append('label-over-figure:' + label)
                    # clearing the box is not clearing the figure: the ink is wider
                    # than the joints and the glow reaches further still
                    if self.label_figure_gap(tb, J, cam, fig.get('lw', 8.0)) < LABEL_GAP:
                        hard.append('label-too-close-to-figure:' + label)
                    gy = (self.ground - cy2) * z2 + self.H / 2
                    if tb[3] > gy:
                        hard.append('label-below-ground:' + label)
                    for b in self.bar_rects(t):
                        bx0, by0, bx1, by1 = b['box']
                        sx0, sy0 = cam((bx0, by0))
                        sx1, sy1 = cam((bx1, by1))
                        if not (tb[2] < sx0 or tb[0] > sx1
                                or tb[3] < sy0 or tb[1] > sy1):
                            hard.append('label-over-bar:' + label)
                            break
                        # clearing a bar by a hair is not clearing it: at a glance the
                        # label reads as part of the bar. The gap is measured on the
                        # axis the two boxes are actually apart on.
                        sep = max(sx0 - tb[2], tb[0] - sx1, sy0 - tb[3], tb[1] - sy1)
                        if sep < LABEL_GAP:
                            hard.append('label-too-close-to-bar:' + label)
                            break
                    continue
                if overlap:
                    hard.append('text-over-figure:' + label)
            # the text has to be readable on a phone with the platform's own UI on top
            safe = self.text_geo.get('safe')
            if safe:
                for label, tb, _it in self.text_boxes_at(t, J, cam):
                    if textlayer.outside_safe(tb, safe):
                        hard.append('text-outside-safe-area:' + label)
                hdr = (self.s.get('text') or {}).get('header')
                if hdr:
                    hbox, _w = textlayer.header_box(self.s, self.text_geo, hdr.get('text', ''),
                                                    hdr.get('size', 26), hdr.get('tracking', 6),
                                                    self.text_measure)
                    if textlayer.outside_safe(hbox, safe):
                        hard.append('header-outside-safe-area')
                # the grammar, enforced: a line lives in the text zone at the bottom
                # of the safe area. Placement is derived from the role, so a scene
                # cannot author a line somewhere else - this proves it per frame.
                ztop = self.text_geo.get('zone_top')
                if ztop is not None:
                    # the zone rule holds for the bottom-zone roles; statements and
                    # slams belong to the upper third, and their band is checked below
                    for label, tb, it in self.text_boxes_at(t, J, cam):
                        if textlayer.ROLE[it['role']]['where'] != 'zone':
                            continue
                        if tb[1] < ztop - .5 or tb[3] > safe[3] + .5:
                            hard.append('text-outside-zone:' + label)
                # the upper third holds statements and slams, below the header strip
                ub = self.text_geo.get('upper_top'), self.text_geo.get('upper_bot')
                if ub[0] is not None:
                    for label, tb, it in self.text_boxes_at(t, J, cam):
                        if textlayer.ROLE[it['role']]['where'] != 'upper':
                            continue
                        if tb[1] < ub[0] - .5 or tb[3] > ub[1] + .5:
                            hard.append('text-outside-upper-third:' + label)


        # ---- hard: a prop that is not being carried may not touch the body
        fb = self.figure_box(J)
        for name, pb in self.prop_boxes(t):
            if self._prop(name).get('behind'):
                continue          # declared background scenery, drawn behind the figure
            if not (pb[2] < fb[0] or pb[0] > fb[2] or pb[3] < fb[1] or pb[1] > fb[3]):
                hard.append('prop-in-body:' + str(name))
        # ---- hard: a prop the viewer has to read has to be visible. Measured in
        # relative luminance against the background, not judged by eye: the bar
        # chart in the first cut was drawn in a value the phone could not show.
        def _rl(c):
            def ch(v):
                v = v / 255.0
                return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
            return 0.2126 * ch(c[0]) + 0.7152 * ch(c[1]) + 0.0722 * ch(c[2])
        bg_l = _rl(hexc(self.pal.get('bg', '#000000'))) + 1e-6
        for pr in self.s['props']:
            if pr['type'] != 'bars':
                continue
            fill_l = _rl(hexc(pr.get('color', '#3a4152')))
            if fill_l / bg_l < 2.5:
                hard.append('prop-too-dark:%s fill %.2fx background'
                            % (pr.get('id', 'bars'), fill_l / bg_l))
            if pr.get('accent'):
                acc_l = _rl(hexc(pr['accent']))
                if acc_l / bg_l < 4.0:
                    hard.append('prop-too-dark:%s accent %.2fx background'
                                % (pr.get('id', 'bars'), acc_l / bg_l))

        # ---- hard: scenery keeps its own lanes. A prop may not enter the header
        # strip or the text zone, and it obeys the same off-frame rule as the
        # figure. Both rules exist because the chart crossed the mark and the
        # scale's boxes ran off the right edge in the previous render.
        # a character label rides in front of the scenery, so scenery behind it is
        # not a collision; the lines the viewer reads as narration are
        tboxes = [b for _l, b, it in self.text_boxes_at(t, J, cam) if it['role'] != 'label']
        hdr = (self.s.get('text') or {}).get('header')
        if hdr and self.text_geo:
            hbox, _w = textlayer.header_box(self.s, self.text_geo, hdr.get('text', ''),
                                            hdr.get('size', 26), hdr.get('tracking', 6),
                                            self.text_measure)
            tboxes.append(hbox)
        ztop = self.text_geo.get('zone_top')
        for pr in self.s['props']:
            if pr['type'] in self.OBJECT_PROPS:
                for k in ('label', 'labels', 'text', 'caption'):
                    if pr.get(k):
                        hard.append('prop-carries-text:%s.%s' % (pr.get('id', pr['type']), k))
        camk = keyed(self.s['camera']['keys'], t, ['zoom', 'cx', 'cy'])
        pz, pcx, pcy = camk['zoom'], camk['cx'], camk['cy']
        def scr(b):
            # prop boxes are world coordinates; the text layer is in frame pixels,
            # so a prop has to pass through the camera before any comparison
            return ((b[0] - pcx) * pz + self.W / 2, (b[1] - pcy) * pz + self.H / 2,
                    (b[2] - pcx) * pz + self.W / 2, (b[3] - pcy) * pz + self.H / 2)
        for name, pb0 in self.prop_boxes(t):
            pb = scr(pb0)
            # a prop may wait outside the frame and enter on a pan, but a prop that
            # is on screen at all has to be wholly on screen: a box sliced by the
            # frame edge reads as a mistake, which is what the scale's labels did.
            on = not (pb[2] <= 0 or pb[0] >= self.W or pb[3] <= 0 or pb[1] >= self.H)
            inside = pb[0] >= -0.5 and pb[1] >= -0.5 and pb[2] <= self.W + .5 and pb[3] <= self.H + .5
            if on and not inside and not self._prop(name).get('behind'):
                hard.append('prop-cut-by-edge:' + str(name))
            if self._prop(name).get('behind'):
                hdr = (self.s.get('text') or {}).get('header')
                if hdr and self.text_geo:
                    hbox, _w = textlayer.header_box(self.s, self.text_geo, hdr.get('text', ''),
                                                    hdr.get('size', 26), hdr.get('tracking', 6),
                                                    self.text_measure)
                    if not (pb[2] < hbox[0] or pb[0] > hbox[2] or pb[3] < hbox[1] or pb[1] > hbox[3]):
                        hard.append('prop-over-header:' + str(name))
                continue
            for tb in tboxes:
                if not (pb[2] < tb[0] or pb[0] > tb[2] or pb[3] < tb[1] or pb[1] > tb[3]):
                    hard.append('prop-over-text:' + str(name))
                    break

        # ---- diagnostics: how far this pose travels, never a failure
        p = J.get('p') or {}
        lean = p.get('lean', 0.0)
        kn = [180.0 - ang(L['hip'], L['knee'], L['ankle']) for L in (J['legN'], J['legF'])]
        el = [180.0 - ang(A['sh'], A['elbow'], A['wrist']) for A in (J['armN'], J['armF'])]
        dg = dict(lean=lean,
                  head=lean * rig.NECK_FOLLOW + p.get('head', 0.0),
                  knee=max(kn), knee_min=min(kn),
                  elbow=max(el), elbow_min=min(el),
                  wrist=max(abs(p.get('wN', 0.0)), abs(p.get('wF', 0.0))),
                  thigh=max(p.get('tN', 0.0), p.get('tF', 0.0)),
                  foot=max(abs(p.get('fN', 0.0)), abs(p.get('fF', 0.0))))
        return hard, dg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('scene')
    ap.add_argument('--out', default=None)
    ap.add_argument('--audio', default=None)
    ap.add_argument('--frames-dir', default=None)
    ap.add_argument('--still', type=float, default=None)
    ap.add_argument('--diag-out', default=None)
    ap.add_argument('--check', action='store_true', help='validate only, write no file')
    ap.add_argument('--range', default=None,
                    help='a:b frame range to encode, for rendering a long clip in chunks')
    a = ap.parse_args()
    spec = json.load(open(a.scene))
    fps, dur = spec['fps'], spec['duration']
    N = int(round(dur * fps))
    S = Scene(spec)
    if a.out is None and not a.check:
        ap.error('--out is required unless --check is given')
    if a.still is not None:
        img, Js = S.frame(a.still)
        p = a.out if a.out.endswith('.png') else a.out + '.png'
        img.save(p)
        print('still', p)
        return 0
    failures, total = [], 0
    runs = {}
    dg = {}
    for f in range(N):
        t = f / fps
        Js = [S.figure_joints(f, t) for f in S.scene_figures()]
        hard, diag = S.validate_scene(t, Js)
        total += 1
        for k, v in diag.items():
            c = dg.setdefault(k, {'min': v, 'fmin': f, 'max': v, 'fmax': f, 'out': 0})
            if v < c['min']:
                c['min'], c['fmin'] = v, f
            if v > c['max']:
                c['max'], c['fmax'] = v, f
            b = rig.DIAG.get(k.split('_')[0])
            if b and not (b[0] <= v <= b[1]):
                c['out'] += 1
        hit = set(x.split(':', 1)[1] for x in hard if x.startswith('prop-in-body:'))
        for pr in S.s['props']:
            nm = pr.get('id', pr['type'])
            if pr['type'] in S.OBJECT_PROPS:
                runs[nm] = runs.get(nm, 0) + 1 if nm in hit else 0
                if runs[nm] > 3:
                    hard.append("prop-lane: " + str(nm) + " overlaps the figure for " + str(runs[nm]) + " frames")
        if hard:
            failures.append((f, hard))
    print("DIAGNOSTICS (reported, never fatal) - %s" % os.path.basename(a.scene))
    print("  %-10s %9s %9s  %9s %9s  %s" % ('field', 'min', '@frame', 'max', '@frame', 'outside range'))
    for k in sorted(dg):
        c = dg[k]
        b = rig.DIAG.get(k.split('_')[0])
        rng = '%g..%g' % b if b else '-'
        print("  %-10s %9.1f %9d  %9.1f %9d  %d frames (%s)" %
              (k, c['min'], c['fmin'], c['max'], c['fmax'], c['out'], rng))
    if a.diag_out:
        json.dump({'scene': a.scene, 'frames': total, 'diag': dg}, open(a.diag_out, 'w'), indent=1)
        print('  diagnostics written to', a.diag_out)
    if failures:
        print("VALIDATOR: %d hard failures in %d frames" % (len(failures), total))
        for f, e in failures[:20]:
            print("  frame", f, ":", "; ".join(e))
        print("export aborted, no file written")
        return 2
    print("VALIDATOR: %d frames, 0 hard failures" % total)
    if a.check:
        return 0
    # attribution is resolved before a single encoded frame is written: a video
    # that cannot carry its required credit is not a video, it is a liability
    import credits
    try:
        credit_lines = credits.for_scene(spec)
    except credits.CreditError as e:
        print("CREDITS: %s" % e)
        print("export aborted, no file written")
        return 3
    cp = os.path.splitext(a.out)[0] + '.credits.txt'
    with open(cp, 'w') as fh:
        fh.write('Credits required for this video. Paste into the description.\n\n')
        for l in credit_lines:
            fh.write(l + '\n')
    # the text that goes out with the file, assembled from the scene so the
    # required credit cannot be dropped on the way to the upload form
    if (spec.get('publish') or {}) and not a.range:
        pp = os.path.splitext(a.out)[0] + '.publish.txt'
        with open(pp, 'w') as fh:
            fh.write(credits.publish_text(spec, credit_lines))
        print('publish text written to', pp)
    cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
           '-s', '%dx%d' % (S.W, S.H), '-r', str(fps), '-i', '-']
    if a.audio:
        cmd += ['-i', a.audio, '-c:a', 'aac', '-b:a', '128k', '-shortest']
    cmd += ['-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p',
            '-movflags', '+faststart', a.out]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    lo, hi = 0, N
    if a.range:
        lo, hi = [int(v) for v in a.range.split(':')]
    for f in range(lo, hi):
        img, Js = S.frame(f / fps)
        if a.frames_dir and f % 30 == 0:
            img.save(os.path.join(a.frames_dir, 'f%03d.png' % f))
        pr.stdin.write(img.tobytes())
        if f % 20 == 0:
            print('  frame %d/%d' % (f, hi), flush=True)
    pr.stdin.close()
    pr.wait()
    print('wrote', a.out, os.path.getsize(a.out), 'bytes')
    print('credits required for this video (%s):' % cp)
    for l in credit_lines:
        print('  ' + l)
    return 0 if pr.returncode == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
