#!/usr/bin/env python3
"""How a figure crosses the ground.

A body does not move at a constant rate. It leans into the first step, it reaches a
speed it can hold, and before it stops it gives the last step away and lets the
weight settle. A figure that travels at one speed and stops on a frame is the
clearest tell of amateur animation, and it is the cheapest thing here to fix.

The catch is the feet. Travel is normally keyed on the x track and the walk clip
runs on the clock, so the moment the two disagree the planted foot slides, and a
sliding foot is a worse tell than a linear walk. So this module owns both at once:
the clip is advanced by distance travelled rather than by time, phase = distance /
stride. A slow body takes slow steps, a stopped body takes none, and the planted
foot is still by construction rather than by tuning.

  tr = travel({'x0': 200, 'distance': 620, 't0': 0.0, 'stop': 3.1,
               'accel': 0.9, 'decel': 0.7}, clip='walk', scale=1.7)
  tr.x(1.0)      # where the figure is
  tr.phase(1.0)  # what time the walk clip should be at
"""
import math

CACHE = {}


def _stride(clip, scale):
    key = (clip, round(scale, 4))
    if key not in CACHE:
        import rig
        CACHE[key] = rig.clip_speed(clip) * scale
    return CACHE[key]


class Travel:
    """a trapezoid of speed with smooth ends: ease in, hold a speed, ease out, stop.

    `stop` is when the figure comes to rest; everything after it is the hold, which
    is where a scene puts its beat. Nothing here is a curve fit: the distance is the
    exact integral of the speed, so speed and position can never disagree.
    """

    def __init__(self, x0=0.0, distance=0.0, t0=0.0, stop=0.0, accel=0.8, decel=0.6,
                 clip='walk', scale=1.0):
        self.x0 = float(x0)
        self.distance = float(distance)
        self.t0 = float(t0)
        self.stop = float(stop) if stop else self.t0 + float(accel) + float(decel)
        self.clip = clip
        self.scale = float(scale)
        self.stride = _stride(clip, self.scale) or 1.0
        total = max(1e-6, self.stop - self.t0)
        a = max(0.0, float(accel))
        d = max(0.0, float(decel))
        if a + d > total:                      # a short move cannot have both ramps
            k = total / (a + d)
            a, d = a * k, d * k
        self.accel, self.decel = a, d
        self.cruise = max(0.0, total - a - d)
        ramp = a / 2.0 + self.cruise + d / 2.0
        self.vmax = self.distance / ramp if ramp > 1e-9 else 0.0

    # ---- speed ----
    def speed(self, t):
        t = t - self.t0
        if t <= 0 or t >= self.stop - self.t0:
            return 0.0
        a, c, d, V = self.accel, self.cruise, self.decel, self.vmax
        if t < a:
            return V * (0.5 - 0.5 * math.cos(math.pi * t / a))
        if t < a + c:
            return V
        u = (t - a - c) / d if d > 0 else 1.0
        return V * (0.5 + 0.5 * math.cos(math.pi * min(1.0, u)))

    # ---- distance ----
    def dist(self, t):
        t = t - self.t0
        if t <= 0:
            return 0.0
        a, c, d, V = self.accel, self.cruise, self.decel, self.vmax
        if t < a:
            u = t / a
            return V * a * (u / 2.0 - math.sin(math.pi * u) / (2 * math.pi))
        da = V * a / 2.0
        if t < a + c:
            return da + V * (t - a)
        dc = da + V * c
        if d <= 0:
            return self.distance
        u = min(1.0, (t - a - c) / d)
        return dc + V * d * (u / 2.0 + math.sin(math.pi * u) / (2 * math.pi))

    # ---- what the scene and the clip read ----
    def x(self, t):
        return self.x0 + min(self.distance, self.dist(t))

    def phase(self, t):
        """clip seconds, advanced by distance so the planted foot never slides"""
        return self.dist(t) / self.stride

    def held(self, t):
        return t >= self.stop


def travel(block, clip='walk', scale=1.0):
    b = dict(block)
    b.pop('kind', None)
    return Travel(clip=clip, scale=scale, **b)


# ---------------- checks ----------------
def _check():
    bad = []
    tr = Travel(x0=200.0, distance=620.0, t0=0.0, stop=3.1, accel=0.9, decel=0.7,
                clip='walk', scale=1.7)
    # speed is zero at both ends and never negative
    if abs(tr.speed(0.0)) > 1e-6:
        bad.append('speed at t0 is not zero')
    if abs(tr.speed(3.1)) > 1e-6:
        bad.append('speed at the stop is not zero')
    if min(tr.speed(i / 240.0) for i in range(0, 800)) < -1e-9:
        bad.append('negative speed somewhere')
    # it actually eases: the first tenth of the move covers less than a tenth
    early = tr.dist(0.31)
    if not (0 < early < 0.35 * tr.distance * 0.31 / 3.1 * 1.6):
        bad.append('the start is not slower than the average: %.1f px in 0.31 s' % early)
    # distance is monotone and lands exactly on the total
    prev = -1.0
    for i in range(0, 400):
        v = tr.dist(i / 100.0)
        if v < prev - 1e-9:
            bad.append('distance went backwards at t=%.2f' % (i / 100.0))
        prev = v
    if abs(tr.x(10.0) - (200.0 + 620.0)) > 1e-6:
        bad.append('the figure does not land on its mark')
    if abs(tr.phase(10.0) - 620.0 / tr.stride) > 1e-6:
        bad.append('the clip phase does not stop with the body')
    # the planted foot: clip phase advanced per frame times stride equals the
    # distance covered, which is the definition of no slide
    for t in (0.4, 1.2, 2.0, 2.9):
        dt = 1 / 300.0
        slide = (tr.phase(t + dt) - tr.phase(t)) * tr.stride - (tr.dist(t + dt) - tr.dist(t))
        if abs(slide) > 1e-6:
            bad.append('foot slide %.6f px at t=%.2f' % (slide, t))
    return bad


if __name__ == '__main__':
    import sys
    bad = _check()
    print('GAIT: %s' % ('0 failures' if not bad else '%d failures' % len(bad)))
    for b in bad:
        print('  ' + b)
    sys.exit(1 if bad else 0)
