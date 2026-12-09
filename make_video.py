#!/usr/bin/env python3
"""
make_video.py - MASTER PROMPT V3 short renderer (phase 1, silent cut).

One script JSON in, one 9:16 MP4 + metadata JSON out. No voiceover: the story is
carried by the motion, the on-screen text and one generated sound per movement.

    python3 make_video.py --script scripts/run.json --out out/x.mp4 --stills out/stills
"""
import argparse, json, math, os, subprocess, sys, wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
FPS = 30
INK = (245, 245, 245)
DIM = (128, 128, 132)
GOLD = (242, 193, 78)
RED = (255, 59, 48)
GREY = (108, 108, 112)
FONT_B = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"


def font(size):
    return ImageFont.truetype(FONT_B, size)


def clamp(v, a, b):
    return a if v < a else (b if v > b else v)


def ease(t):
    t = clamp(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def rot(dx, dy, a):
    c, s = math.cos(a), math.sin(a)
    return (dx * c - dy * s, dx * s + dy * c)


# --------------------------------------------------------------- sound design
def _env(n, sr, decay=0.9, attack=0.003):
    a = max(1, int(attack * sr))
    e = np.ones(n, dtype=np.float32)
    e[:a] = np.linspace(0, 1, a)
    e[a:] = np.exp(-np.linspace(0, 7.0 * decay, n - a))
    return e


def cue_step(sr, rng):
    n = int(0.075 * sr)
    noise = np.diff(rng.standard_normal(n).astype(np.float32), prepend=0.0)
    thump = np.sin(2 * np.pi * 110 * np.arange(n) / sr) * 0.45
    return (noise * 0.9 + thump) * _env(n, sr, 1.1, 0.002) * 0.55


def cue_thud(sr, rng):
    n = int(0.26 * sr)
    t = np.arange(n) / sr
    body = np.sin(2 * np.pi * (90 - 40 * t / 0.26) * t)
    noise = rng.standard_normal(n).astype(np.float32) * 0.22
    return (body + noise) * _env(n, sr, 1.4, 0.004) * 0.75


def cue_whoosh(sr, rng):
    n = int(0.34 * sr)
    noise = np.convolve(rng.standard_normal(n).astype(np.float32), np.ones(26) / 26, mode="same")
    return noise * np.sin(np.linspace(0, np.pi, n)) ** 1.5 * 0.55


def cue_pop(sr, rng):
    n = int(0.06 * sr)
    t = np.arange(n) / sr
    return np.sin(2 * np.pi * 640 * t) * _env(n, sr, 1.6, 0.001) * 0.5


def cue_power(sr, rng):
    n = int(0.5 * sr)
    t = np.arange(n) / sr
    sweep = np.sin(2 * np.pi * (170 + 880 * (t / 0.5) ** 2) * t)
    thump = np.sin(2 * np.pi * 68 * t) * np.exp(-t * 8)
    return (sweep * np.linspace(0.08, 0.55, n) + thump) * 0.5


def cue_finish(sr, rng):
    n = int(0.7 * sr)
    t = np.arange(n) / sr
    a = np.sin(2 * np.pi * 120 * t) * np.exp(-t * 6)
    b = np.sin(2 * np.pi * 240 * t) * np.exp(-t * 9) * 0.5
    return (a + b) * 0.5


CUES = {"step": cue_step, "thud": cue_thud, "whoosh": cue_whoosh,
        "pop": cue_pop, "power": cue_power, "finish": cue_finish}


def add_cues(mix, sr, events, rng, gain=1.0):
    for when, name, g in events:
        buf = CUES[name](sr, rng) * g * gain
        i0 = int(when * sr)
        if i0 >= len(mix):
            continue
        i1 = min(len(mix), i0 + len(buf))
        mix[i0:i1] += buf[:i1 - i0]
    return mix


# -------------------------------------------------------------- character rig
class Runner:
    """Stick figure rig.

    Two points per hip and per shoulder, so the arms and the legs never share a
    single origin and the figure cannot cross into an X. Legs are forward
    kinematic (thigh angle + knee flexion), so the knee can only ever close
    forward. The hips are then dropped onto the ground from the lowest toe, so
    the stance foot never floats or sinks, and the body bob comes out of the
    leg geometry instead of being faked."""

    def __init__(self, x, ground, h=380.0, lw=9.0):
        self.x, self.ground, self.h, self.lw = x, ground, h, lw
        self.hip_h = 0.47 * h
        self.torso = 0.315 * h
        self.head_r = 0.076 * h
        self.neck = 0.086 * h
        self.L1 = self.L2 = 0.245 * h
        self.hip_w = 0.038 * h          # half width of the hip line
        self.sh_w = 0.048 * h           # half width of the shoulder line
        self.arm1 = 0.150 * h
        self.arm2 = 0.140 * h
        self.foot = 0.082 * h
        self.settle = 1.0               # 0 = still standing, 1 = seated
        self.rise = 1.0                 # 0 = arms down, 1 = arms up

    # -- geometry ----------------------------------------------------------
    def _leg(self, p, A):
        """Joints relative to the hip: knee, ankle, toe."""
        p %= 1.0
        th = A * math.cos(2 * math.pi * p)
        if p < 0.5:
            k = 15 + 16 * math.sin(math.pi * p / 0.5)       # stance, knee absorbs
        else:
            q = (p - 0.5) / 0.5
            k = 15 + 100 * math.sin(math.pi * q) ** 0.8      # swing, heel comes up
        k = math.radians(clamp(k, 0.0, 145.0))
        knee = (self.L1 * math.sin(th), self.L1 * math.cos(th))
        a2 = th - k
        ankle = (knee[0] + self.L2 * math.sin(a2), knee[1] + self.L2 * math.cos(a2))
        fang = 0.0 if p < 0.5 else math.radians(26)
        toe = (ankle[0] + self.foot * math.cos(fang), ankle[1] + self.foot * math.sin(fang))
        return knee, ankle, toe

    def _ik(self, a, b, l1, l2, back=True):
        """Two bone IK from a to b; the joint sits on the -x (back) side when
        back is set, which is where a runner's elbow actually goes."""
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = clamp(math.hypot(dx, dy), 1e-3, l1 + l2 - 0.5)
        base = math.atan2(dy, dx)
        cb = clamp((d * d + l1 * l1 - l2 * l2) / (2 * d * l1), -1, 1)
        ang = base + math.acos(cb) * (1 if back else -1)
        return (a[0] + l1 * math.cos(ang), a[1] + l1 * math.sin(ang))

    # -- drawing -----------------------------------------------------------
    def draw(self, d, t, phase, fatigue=0.0, mode="run", color=INK, breath=0.0):
        if mode == "sit":
            self._draw_sit(d, t, color, breath)
            return
        if mode == "stand":
            self._draw_stand(d, t, color, breath)
            return
        if mode == "win":
            self._draw_win(d, t, color, breath)
            return

        h = self.h
        lean = math.radians(9 + 13 * fatigue)
        A = math.radians(19 - 4 * fatigue)

        k0, a0, t0 = self._leg(phase, A)
        k1, a1, t1 = self._leg(phase + 0.5, A)
        low = max(t0[1], t1[1])
        ox, oy = self.x, self.ground - low              # hips land on the ground

        perp = (math.cos(lean), math.sin(lean))
        axis = (math.sin(lean), -math.cos(lean))
        hip_c = (ox, oy)
        hip_n = (hip_c[0] + self.hip_w * perp[0], hip_c[1] + self.hip_w * perp[1])
        hip_f = (hip_c[0] - self.hip_w * perp[0], hip_c[1] - self.hip_w * perp[1])
        sh_c = (hip_c[0] + self.torso * axis[0], hip_c[1] + self.torso * axis[1])
        sh_n = (sh_c[0] + self.sh_w * perp[0], sh_c[1] + self.sh_w * perp[1])
        sh_f = (sh_c[0] - self.sh_w * perp[0], sh_c[1] - self.sh_w * perp[1])
        hd = (sh_c[0] + self.neck * math.sin(lean * 0.4),
              sh_c[1] - self.neck * math.cos(lean * 0.4))

        far = tuple(int(c * 0.52) for c in color[:3]) + (color[3] if len(color) > 3 else 255,)
        near = color

        def abs_leg(hip, k, a, to):
            return (hip,
                    (hip[0] + k[0], hip[1] + k[1]),
                    (hip[0] + a[0], hip[1] + a[1]),
                    (hip[0] + to[0], hip[1] + to[1]))

        def leg(pts, col, lws, halo=False):
            for p, q in zip(pts, pts[1:]):
                self._seg(d, p, q, col, lws, halo=halo)

        def arm(shp, sgn, col, lws, halo=False):
            p = (phase + (0.5 if sgn < 0 else 0.0)) % 1.0
            sw = math.cos(2 * math.pi * p)                 # +1 = that leg forward
            hn = (shp[0] - sw * 0.075 * h + 0.015 * h,     # hand swings near the hip
                  shp[1] + 0.235 * h + 0.014 * h * max(0.0, -sw))
            el = self._ik(shp, hn, self.arm1, self.arm2, back=True)
            self._seg(d, shp, el, col, lws, halo=halo)
            self._seg(d, el, hn, col, lws, halo=halo)

        # ground shadow anchors the figure
        d.ellipse([ox - 0.20 * h, self.ground - 6, ox + 0.20 * h, self.ground + 6],
                  fill=(16, 16, 18))

        leg(abs_leg(hip_f, k1, a1, t1), far, 0.72)
        arm(sh_f, -1, far, 0.72)

        hw = int(self.lw * 0.92)
        for a, b, s in ((hip_f, hip_n, 0.9), (hip_c, sh_c, 1.0), (sh_f, sh_n, 0.9)):
            self._seg(d, a, b, (0, 0, 0), s, halo=True)     # the torso cuts the far limbs
        self._seg(d, hip_f, hip_n, near, 0.9)              # hip line
        self._seg(d, hip_c, sh_c, near)                    # spine
        self._seg(d, sh_f, sh_n, near, 0.9)                # shoulder line
        d.ellipse([hd[0] - self.head_r, hd[1] - self.head_r,
                   hd[0] + self.head_r, hd[1] + self.head_r],
                  outline=(0, 0, 0), width=hw + 10)
        d.ellipse([hd[0] - self.head_r, hd[1] - self.head_r,
                   hd[0] + self.head_r, hd[1] + self.head_r],
                  outline=near, width=hw)

        # the depth gap cut the top of the far arm: close it at the joint only
        swf = math.cos(2 * math.pi * (phase + 0.5))
        hn_f = (sh_f[0] - swf * 0.075 * h + 0.015 * h,
                sh_f[1] + 0.235 * h + 0.014 * h * max(0.0, -swf))
        el_f = self._ik(sh_f, hn_f, self.arm1, self.arm2, back=True)
        stub = (sh_f[0] + (el_f[0] - sh_f[0]) * 0.30, sh_f[1] + (el_f[1] - sh_f[1]) * 0.30)
        self._seg(d, sh_f, stub, far, 1.45, 1.33, scale=0.78)

        leg(abs_leg(hip_n, k0, a0, t0), near, 1.0, halo=True)
        arm(sh_n, 1, near, 1.0, halo=True)

    def _draw_sit(self, d, t, color, breath):
        h, st = self.h, self.settle
        hipy = self.ground - (0.42 - 0.315 * st) * h
        hip = (self.x, hipy + 0.003 * h * math.sin(breath))
        recline = math.radians(-2 - 16 * st)          # weight back, onto the hand
        sh = (hip[0] + self.torso * math.sin(recline) - 0.010 * h,
              hip[1] - self.torso * math.cos(recline))
        hd = (sh[0] + 0.010 * h, sh[1] - self.neck)
        far = tuple(int(c * 0.52) for c in color[:3]) + (color[3],)
        d.ellipse([hip[0] - 0.20 * h, self.ground - 6, hip[0] + 0.20 * h, self.ground + 6],
                  fill=(16, 16, 18))
        fk = (hip[0] + 0.170 * h, self.ground - 0.045 * h)
        ff = (hip[0] + 0.030 * h, self.ground - 0.016 * h)
        self._seg(d, hip, fk, far, 1.60, 1.22, scale=0.78)
        self._seg(d, fk, ff, far, 1.22, 0.94, scale=0.78)
        self._seg(d, ff, (ff[0] - 0.030 * h, self.ground - 0.006 * h), far, 0.98, 1.24, scale=0.78)
        eb = (sh[0] - 0.070 * h, sh[1] + 0.120 * h)
        hb = (hip[0] - 0.145 * h, self.ground - 0.012 * h)
        self._seg(d, sh, eb, far, 1.45, 1.08, scale=0.78)
        self._seg(d, eb, hb, far, 1.08, 0.82, scale=0.78)
        self._dot(d, hb, self.lw * 0.95 * 0.78, far)
        self._seg(d, hip, sh, (0, 0, 0), 1.72, 1.62, halo=True)
        self._seg(d, hip, sh, color, 1.72, 1.62)
        neck_end = (hd[0], hd[1] + self.head_r - 2)
        self._seg(d, sh, neck_end, color, 1.05, 1.00, halo=True)
        self._head(d, hd, color)
        kn = (hip[0] + 0.160 * h, self.ground - 0.145 * h)
        ft = (kn[0] + 0.060 * h, self.ground)
        self._seg(d, hip, kn, color, 1.60, 1.22, halo=True)
        self._seg(d, kn, ft, color, 1.22, 0.94, halo=True)
        self._seg(d, ft, (ft[0] + 0.075 * h, self.ground), color, 0.98, 1.30, halo=True)
        el = (sh[0] + 0.050 * h, sh[1] + 0.150 * h)
        hn = (kn[0] - 0.022 * h, kn[1] - 0.022 * h)
        self._seg(d, sh, el, color, 1.45, 1.08, halo=True)
        self._seg(d, el, hn, color, 1.08, 0.82, halo=True)
        self._dot(d, hn, self.lw * 1.45, (0, 0, 0))
        self._dot(d, hn, self.lw * 0.95, color)

    def _draw_stand(self, d, t, color, breath):
        h = self.h
        hipy = self.ground - 0.455 * h + 0.004 * h * math.sin(breath)
        hip = (self.x, hipy)
        sh = (hip[0] - 0.004 * h, hipy - self.torso)
        hd = (sh[0] + 0.008 * h, sh[1] - self.neck)
        far = tuple(int(c * 0.52) for c in color[:3]) + (color[3],)
        d.ellipse([hip[0] - 0.20 * h, self.ground - 6, hip[0] + 0.20 * h, self.ground + 6],
                  fill=(16, 16, 18))
        for sgn, col, lws in ((-1, far, 0.72), (1, color, 1.0)):
            hp = (hip[0] + sgn * self.hip_w, hipy)
            kn = (hp[0] + sgn * 0.030 * h, hipy + 0.215 * h)
            an = (hp[0] + sgn * 0.075 * h, self.ground)
            self._seg(d, hp, kn, col, lws)
            self._seg(d, kn, an, col, lws)
            self._seg(d, an, (an[0] + 0.075 * h, self.ground), col, lws)
            sp = (sh[0] + sgn * self.sh_w, sh[1])
            el = (sp[0] + sgn * 0.035 * h, sp[1] + 0.155 * h)
            hn = (el[0] + sgn * 0.012 * h, el[1] + 0.145 * h)
            self._seg(d, sp, el, col, lws)
            self._seg(d, el, hn, col, lws)
        self._seg(d, (hip[0] - self.hip_w, hipy), (hip[0] + self.hip_w, hipy), color, 0.9)
        self._seg(d, hip, sh, color)
        d.ellipse([hd[0] - self.head_r, hd[1] - self.head_r,
                   hd[0] + self.head_r, hd[1] + self.head_r],
                  outline=color, width=max(3, int(self.lw * 0.92)))

    def _draw_win(self, d, t, color, breath):
        h, up = self.h, self.rise
        hipy = self.ground - 0.44 * h + 0.005 * h * math.sin(breath)
        hip = (self.x, hipy)
        sh = (hip[0], hipy - self.torso)
        hd = (sh[0], sh[1] - self.neck)
        d.ellipse([hip[0] - 0.20 * h, self.ground - 6, hip[0] + 0.20 * h, self.ground + 6],
                  fill=(16, 16, 18))
        for sgn in (-1, 1):
            hp = (hip[0] + sgn * self.hip_w, hipy)
            kn = (hp[0] + sgn * 0.055 * h, hipy + 0.225 * h)
            an = (hp[0] + sgn * 0.082 * h, self.ground)
            self._seg(d, hp, kn, color)
            self._seg(d, kn, an, color)
            self._seg(d, an, (an[0] + 0.075 * h, self.ground), color)
            sp = (sh[0] + sgn * self.sh_w, sh[1])
            a1 = math.radians(6 + 34 * up) * sgn
            el = (sp[0] + self.arm1 * math.sin(a1), sp[1] - self.arm1 * math.cos(a1) * 1.0)
            a2 = math.radians(4 + 30 * up) * sgn
            hn = (el[0] + self.arm2 * math.sin(a2), el[1] - self.arm2 * math.cos(a2))
            self._seg(d, sp, el, color)
            self._seg(d, el, hn, color)
        self._seg(d, (hip[0] - self.hip_w, hipy), (hip[0] + self.hip_w, hipy), color, 0.9)
        self._seg(d, hip, sh, color)
        d.ellipse([hd[0] - self.head_r, hd[1] - self.head_r,
                   hd[0] + self.head_r, hd[1] + self.head_r],
                  outline=color, width=max(3, int(self.lw * 0.92)))

    def _band(self, d, a, b, w1, w2, color):
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy) or 1e-6
        if abs(w1 - w2) < 0.5:
            d.line([a, b], fill=color, width=max(3, int(round(w1))))
        else:
            nx, ny = -dy / L, dx / L
            d.polygon([(a[0] + nx * w1 / 2, a[1] + ny * w1 / 2),
                       (b[0] + nx * w2 / 2, b[1] + ny * w2 / 2),
                       (b[0] - nx * w2 / 2, b[1] - ny * w2 / 2),
                       (a[0] - nx * w1 / 2, a[1] - ny * w1 / 2)], fill=color)
        for p, w in ((a, w1), (b, w2)):
            d.ellipse([p[0] - w / 2, p[1] - w / 2, p[0] + w / 2, p[1] + w / 2], fill=color)

    def _seg(self, d, a, b, color, lw_scale=1.0, s2=None, halo=False, scale=1.0):
        w1 = max(3.0, self.lw * lw_scale * scale)
        w2 = max(3.0, self.lw * (lw_scale if s2 is None else s2) * scale)
        if halo:                       # dark gap so a near limb reads in front
            self._band(d, a, b, w1 + 10, w2 + 10, (0, 0, 0))
        self._band(d, a, b, w1, w2, color)

    def _dot(self, d, p, r, color):
        d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=color)

    def _head(self, d, hd, color):
        w = max(3, int(self.lw * 0.92))
        d.ellipse([hd[0] - self.head_r, hd[1] - self.head_r,
                   hd[0] + self.head_r, hd[1] + self.head_r],
                  outline=(0, 0, 0), width=w + 10)
        d.ellipse([hd[0] - self.head_r, hd[1] - self.head_r,
                   hd[0] + self.head_r, hd[1] + self.head_r], outline=color, width=w)


def glow_sprite(radius, color, strength=0.7):
    size = radius * 2
    img = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(img)
    for i in range(16, 0, -1):
        r = radius * i / 16
        d.ellipse([radius - r, radius - r, radius + r, radius + r],
                  fill=int(255 * strength * (1 - i / 17)))
    img = img.filter(ImageFilter.GaussianBlur(radius * 0.12))
    return Image.new("RGB", (size, size), color), img


def caption(d, text, key, y, f, alpha=1.0):
    """Large caption, one word optionally in red, fading in."""
    words = text.split()
    widths = [d.textlength(w + " ", font=f) for w in words]
    total = sum(widths) - d.textlength(" ", font=f)
    x = (W - total) / 2
    for w, wd in zip(words, widths):
        col = RED if key and w.strip(".,!?").upper() == key.upper() else INK
        d.text((x, y), w, font=f, fill=tuple(int(c * alpha) for c in col), anchor="ls")
        x += wd


# ------------------------------------------------------------------- timeline
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stills", default=None)
    ap.add_argument("--crf", default="20")
    args = ap.parse_args()

    data = json.load(open(args.script))
    title = data["title"].split()
    names = data["contestants"]
    unit = data.get("hud_unit", "KM")
    tl = data["timeline"]
    total = float(tl["end"])
    rain_at = float(tl["rain"])
    quit_at = float(tl["comfort_quit"])
    stop_at = float(tl["discipline_stop"])
    red_at = float(tl["obsession_red"])
    finish_at = float(tl["finish"])
    captions = data.get("captions", [])

    # ---- audio: cues only, one per movement, on the exact sample
    sr = 44100
    mix = np.zeros(int(total * sr) + sr, dtype=np.float32)
    rng = np.random.default_rng(11)
    ev = []
    for i in range(len(names)):
        ev.append((0.45 + 0.08 * i, "pop", 0.14))          # each runner arrives
    ev.append((rain_at, "whoosh", 0.20))                    # the rain
    ev.append((quit_at + 0.35, "thud", 0.20))               # comfort sits down
    ev.append((stop_at + 0.12, "thud", 0.18))               # discipline stops dead
    ev.append((red_at + 0.25, "power", 0.22))               # obsession turns red
    ev.append((finish_at + 0.30, "finish", 0.20))           # she reaches 42
    mix = add_cues(mix, sr, ev, rng)
    peak = float(np.abs(mix).max()) or 1.0
    if peak > 0.85:
        mix *= 0.85 / peak
    audio_path = os.path.join(os.path.dirname(args.out), "_cues.wav")
    with wave.open(audio_path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sr)
        f.writeframes((np.clip(mix, -1, 1) * 32767).astype(np.int16).tobytes())

    # ---- figures
    ground = 1290
    xs = [205, 540, 875]
    runners = [Runner(xs[i], ground, h=440, lw=13) for i in range(len(names))]
    # distance per runner, in km, tied to the gait: faster cadence = faster counter
    def km(i, t):
        if i == 0:
            return 6.0 * ease(t / quit_at) if t < quit_at else 6.0
        if i == 1:
            return 30.0 * ease(t / stop_at) if t < stop_at else 30.0
        return 42.0 * ease(t / (finish_at + 0.6)) if t < finish_at + 0.6 else 42.0

    f_name, f_hud, f_unit = font(38), font(62), font(30)
    f_title, f_cap = font(92), font(54)

    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", audio_path, "-c:v", "libx264", "-preset", "veryfast", "-crf", args.crf,
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest", args.out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    stills, want = args.stills, {}
    if stills:
        os.makedirs(stills, exist_ok=True)

    total_frames = int(total * FPS)
    for fi in range(total_frames):
        t = fi / FPS
        img = Image.new("RGB", (W, H), (0, 0, 0))
        d = ImageDraw.Draw(img)

        # road
        d.rectangle([0, ground, W, H], fill=(5, 5, 6))
        d.line([(0, ground), (W, ground)], fill=(36, 36, 40), width=4)
        speed = 440.0
        for k in range(7):
            x0 = -300 + k * 240 + (t * speed) % 240
            d.line([(x0, ground + 110), (x0 + 120, ground + 110)], fill=(24, 24, 28), width=6)
        for k in range(4):
            x0 = W - ((t * speed + k * 380) % (W + 240)) + 120
            d.line([(x0, ground - 54), (x0, ground)], fill=(28, 28, 32), width=5)

        if t >= rain_at:
            rr = np.random.default_rng(int(t * 1000) % 99991)
            for _ in range(95):
                rx, ry = rr.integers(0, W), rr.integers(0, H)
                d.line([(rx, ry), (rx - 7, ry + 50)], fill=(56, 56, 64), width=2)

        # figure states
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        for i, name in enumerate(names):
            r = runners[i]
            if i == 0:
                running = t < quit_at
                color = INK if running else GREY
                mode = "run" if running else "sit"
            elif i == 1:
                running = t < stop_at
                color = INK if running else GREY
                mode = "run" if running else "stand"
            else:
                color = RED if t >= red_at + 0.25 else INK
                mode = "win" if t >= finish_at + 0.35 else "run"
                running = mode == "run"
            if color == RED:
                tint, mask = glow_sprite(230, RED, 0.75)
                layer.paste(tint, (int(r.x - 230), int(ground - 470)), mask)
                ld = ImageDraw.Draw(layer)
            if mode == "run":
                fatigue = clamp((t / max(1e-3, finish_at)) * (0.55 if i == 2 else 0.4), 0, 1)
                cadence = 2.75 - 0.45 * fatigue          # steps per second
                phase = (t * cadence / 2.0 + i * 0.37) % 1.0
                r.draw(ld, t, phase, fatigue=fatigue, mode="run",
                       color=color + (255,), breath=t * 2 * math.pi * 0.35)
            elif mode == "sit":
                r.settle = ease((t - quit_at) / 0.55)
                r.draw(ld, t, 0.0, mode="sit", color=color + (185,),
                       breath=t * 2 * math.pi * 0.32)
            elif mode == "stand":
                settle = ease((t - stop_at) / 0.45)
                r.draw(ld, t, 0.0, mode="stand", color=color + (int(255 - 110 * settle),),
                       breath=t * 2 * math.pi * 0.32)
            else:
                r.rise = ease((t - finish_at - 0.35) / 0.5)
                r.draw(ld, t, 0.0, mode="win", color=color + (255,),
                       breath=t * 2 * math.pi * 0.3)
        img = Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")
        d = ImageDraw.Draw(img)

        # names + HUD
        for i, name in enumerate(names):
            d.text((xs[i], ground - 640), name, font=f_name, fill=INK, anchor="mm")
            d.text((xs[i], ground - 568), f"{km(i, t):.1f}", font=f_hud, fill=GOLD, anchor="mm")
            d.text((xs[i], ground - 520), unit, font=f_unit, fill=DIM, anchor="mm")

        # title
        line, last = " ".join(title[:-1]), title[-1]
        f = f_title if len(line) < 16 else font(76)
        wl, wlast = d.textlength(line + " ", font=f), d.textlength(last, font=f)
        x0 = (W - (wl + wlast)) / 2
        d.text((x0, 250), line, font=f, fill=INK, anchor="ls")
        d.text((x0 + wl, 250), last, font=f, fill=GOLD, anchor="ls")

        # captions: one at a time, fading in, never all at once
        for c in captions:
            c0, c1 = float(c["at"]), float(c["at"]) + float(c.get("dur", 2.6))
            if c0 <= t <= c1:
                a = ease((t - c0) / 0.28) * (1 - ease((t - (c1 - 0.25)) / 0.25))
                caption(d, c["text"], c.get("key"), 1560, f_cap, max(0.0, a))

        # slow zoom
        z = 1.0 + 0.06 * (t / total)
        cw, ch = int(W / z), int(H / z)
        frame = img.crop(((W - cw) // 2, int((H - ch) * 0.55),
                          (W - cw) // 2 + cw, int((H - ch) * 0.55) + ch)).resize((W, H), Image.LANCZOS)

        if stills:
            for label, at in (("title", 1.4), ("mid", (rain_at + stop_at) / 2),
                              ("payoff", min(total - 0.4, finish_at + 1.4))):
                if label not in want and t >= at:
                    frame.save(os.path.join(stills, f"{label}.png"))
                    want[label] = round(t, 2)

        proc.stdin.write(frame.tobytes())

    proc.stdin.close()
    proc.wait()

    meta = {
        "id": data.get("id"), "title": data.get("title"), "contestants": names,
        "hud_unit": unit, "arena": data.get("arena"), "audio": "cues only, no voice",
        "width": W, "height": H, "fps": FPS, "duration": round(total, 2),
        "timeline": {k: round(float(v), 2) for k, v in tl.items()},
        "captions": captions,
        "hud_final": {names[i]: round(km(i, total - 0.05), 1) for i in range(len(names))},
        "cues": [{"at": round(w, 2), "cue": n} for w, n, _ in ev],
    }
    mp = os.path.splitext(args.out)[0] + ".json"
    json.dump(meta, open(mp, "w"), ensure_ascii=False, indent=2)
    print(json.dumps({"out": args.out, "meta": mp, "duration": round(total, 2),
                      "frames": total_frames, "stills": want}, ensure_ascii=False))


if __name__ == "__main__":
    main()
