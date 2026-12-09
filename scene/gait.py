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
import json, math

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
    for k in ('kind', 'bob', 'bob_gain', 'lag', 'cycle', 'cycle_hold'):
        b.pop(k, None)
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


# ---------------- the cycle: what the timing alone cannot fix ----------------
# The speed profile fixes the timing of a walk. It does not fix the walk. A real
# stride drops the hip on the swing side, lets the planted knee absorb that drop,
# and lets the head arrive a frame after the shoulders. All three are geometry, so
# they are solved here in joint space and written back as angles: the leg that is
# on the ground is solved to the ground, and the pelvis falls because the knee bent,
# not because the body was moved down and hoped to look right.

def bob_frac(clip_seconds, clip='walk'):
    """where in the stride cycle the body is, 0..1 per step pair"""
    dur = 1.0
    try:
        import rig
        dur = rig.clip(clip)['dur']
    except Exception:
        pass
    return (clip_seconds / dur) % 1.0 if dur else 0.0


def bob(clip_seconds, amp, clip='walk'):
    """pelvis drop in rig px. Two dips per stride, at the contacts, which is where
    the weight actually lands: the body is highest at mid-stance and lowest when a
    foot takes the load."""
    u = bob_frac(clip_seconds, clip)
    return amp * (0.5 - 0.5 * math.cos(4.0 * math.pi * u))


def solve_leg(hip, ankle, L1, L2):
    """two-bone solve in the rig's own convention: the thigh angle is measured from
    straight down, and the knee angle closes the shank back toward the thigh.
    Returns (thigh_deg, knee_deg) with the knee always bending the human way."""
    dx = ankle[0] - hip[0]
    dy = ankle[1] - hip[1]
    d = math.hypot(dx, dy)
    d = max(abs(L1 - L2) + 0.01, min(L1 + L2 - 0.01, d))
    cosk = (d * d - L1 * L1 - L2 * L2) / (2.0 * L1 * L2)
    kn = math.acos(max(-1.0, min(1.0, cosk)))
    phi = math.atan2(dx, dy) - math.atan2(L2 * math.sin(kn), L1 + L2 * math.cos(kn))
    return math.degrees(phi), math.degrees(kn)


def fk_ankle(hip, thigh_deg, knee_deg, L1, L2):
    """the same solve run forwards, so the pair can be checked against itself"""
    th = math.radians(thigh_deg)
    sa = th - math.radians(knee_deg)
    return (hip[0] + L1 * math.sin(th) + L2 * math.sin(sa),
            hip[1] + L1 * math.cos(th) + L2 * math.cos(sa))



HIPCURVE = {}


def hip_curve(clip='walk'):
    """the clip's own pelvis height over one stride: mean and peak-to-peak.

    A walk already carries a pelvis bob. It is small in the clip, and at the size
    these figures are drawn it rounds away to nothing, which is why the figure reads
    as gliding even when the timing is right. Amplifying the curve the clip already
    has keeps the phase correct; inventing a second curve on top of it would fight
    the leg the clip is standing on.
    """
    if clip in HIPCURVE:
        return HIPCURVE[clip]
    import rig
    dur = rig.clip(clip)['dur']
    ys = []
    for i in range(48):
        p = rig.clip_pose_at(clip, dur * i / 48.0)
        ys.append(rig.pose_joints(p)['hipN'][1])
    lo, hi = min(ys), max(ys)
    HIPCURVE[clip] = (sum(ys) / len(ys), hi - lo)
    return HIPCURVE[clip]


def cycle_pass(J, p, t, tr, R, scale, block):
    """one frame of the cycle, applied to the joints rather than to the pose angles.

    The pelvis comes down by the bob, everything hanging off it comes with it, and
    then the planted leg is solved back onto the foot that is already on the line.
    The knee therefore bends because the weight came down on it, which is what a
    knee does. Nothing here re-runs forward kinematics: solving angles and then
    re-solving the body would let the ground solve move the very foot that was just
    planted, and the two would chase each other frame after frame.
    """
    if tr.speed(t) <= 1e-9 and not block.get('cycle_hold', False):
        return J, p
    L1, L2 = R['L1'], R['L2']
    ground = R['ground']

    def contact(side):
        lg = J['leg' + side]
        return max(lg['ankle'][1], lg['toe'][1])

    planted = 'N' if contact('N') >= contact('F') else 'F'
    gain = block.get('bob_gain', 1.0)
    drop = bob(tr.phase(t), block.get('bob', 0.0))
    if gain > 1.0:
        import rig as _r
        dur = _r.clip(block.get('clip') or 'walk')['dur']
        u = (tr.phase(t) / dur) % 1.0 if dur else 0.0
        p0 = _r.clip_pose_at(block.get('clip') or 'walk', dur * u)
        y = _r.pose_joints(p0)['hipN'][1]
        mean, _amp = hip_curve(block.get('clip') or 'walk')
        # negative drop raises the body, positive lowers it: this is the clip's own
        # curve stretched, not a second curve added to it
        drop = drop - (y - mean) * (gain - 1.0)
        drop = max(-6.0, min(14.0, drop))
    if abs(drop) <= 1e-9:
        return J, p
    ank0 = J['leg' + planted]['ankle']
    toe0 = J['leg' + planted]['toe']

    def down(pt):
        return (pt[0], pt[1] + drop)

    for k in ('hipN', 'hipF', 'shC', 'shN', 'shF', 'head'):
        if k in J and isinstance(J[k], tuple):
            J[k] = down(J[k])
    for side in ('N', 'F'):
        lg = J['leg' + side]
        lg['hip'] = down(lg['hip'])
        for k in ('knee', 'ankle', 'toe'):
            lg[k] = down(lg[k])
        a = J['arm' + side]
        for k in ('sh', 'elbow', 'wrist', 'hand'):
            if k in a and isinstance(a[k], tuple):
                a[k] = down(a[k])

    # the planted leg is solved back to the foot it was standing on: the foot does
    # not move, so the leg has to shorten, and a leg shortens at the knee. A leg the
    # clip already has at full stretch has nothing to give, and is left alone rather
    # than snapped up off the ground.
    hip = J['leg' + planted]['hip']
    dx = ank0[0] - hip[0]
    dy = ank0[1] - hip[1]
    d = math.hypot(dx, dy)
    if d < L1 + L2 - 0.5:
        d2 = max(abs(L1 - L2) + 0.5, min(d, L1 + L2 - 0.5))
        cosk = (d2 * d2 - L1 * L1 - L2 * L2) / (2.0 * L1 * L2)
        kn = math.acos(max(-1.0, min(1.0, cosk)))
        phi = math.atan2(dx, dy) - math.atan2(L2 * math.sin(kn), L1 + L2 * math.cos(kn))
        knee = (hip[0] + L1 * math.sin(phi), hip[1] + L1 * math.cos(phi))
        sa = phi - kn
        ank = (hip[0] + L1 * math.sin(phi) + L2 * math.sin(sa),
               hip[1] + L1 * math.cos(phi) + L2 * math.cos(sa))
        lg = J['leg' + planted]
        lg['knee'] = knee
        lg['ankle'] = ank0
        lg['toe'] = (toe0[0], toe0[1])

    # the swing foot must not be pushed through the floor by the drop
    other = 'F' if planted == 'N' else 'N'
    lo = J['leg' + other]
    deep = max(lo['ankle'][1], lo['toe'][1]) - ground
    if deep > 0:
        # raise the swing foot by bending its knee, not by sliding its bones: a bone
        # that changes length is the one thing the validator is right to refuse
        hip2 = lo['hip']
        ank2 = (lo['ankle'][0], lo['ankle'][1] - deep)
        toe2 = (lo['toe'][0], lo['toe'][1] - deep)
        th2, kn2 = solve_leg(hip2, ank2, L1, L2)
        knee2 = (hip2[0] + L1 * math.sin(math.radians(th2)),
                 hip2[1] + L1 * math.cos(math.radians(th2)))
        sa2 = math.radians(th2) - math.radians(kn2)
        ank3 = (hip2[0] + L1 * math.sin(math.radians(th2)) + L2 * math.sin(sa2),
                hip2[1] + L1 * math.cos(math.radians(th2)) + L2 * math.cos(sa2))
        foot2 = (toe2[0] - ank2[0], toe2[1] - ank2[1])
        lo['knee'] = knee2
        lo['ankle'] = ank3
        lo['toe'] = (ank3[0] + foot2[0], ank3[1] + foot2[1])
    return J, p


SLIDE_TOL = 1.0


def check_plant(spec, ground=None, tol=1.0):
    """the assertion the cycle has to pass: the planted foot is on the ground line
    every frame to within a pixel, it does not slide, and the swing foot is never
    below the line. Measured from the joints the renderer actually draws with."""
    import render
    S = render.Scene(spec)
    ground = S.ground if ground is None else ground
    bad = []
    prev = None
    fps = S.s.get('fps', 30)
    n = int(round(S.s['duration'] * fps))
    for f in range(n):
        t = f / float(fps)
        figs = S.scene_figures()
        for fi, fg in enumerate(figs):
            if not fg.get('gait'):
                continue
            J = S.figure_joints(fg, t)
            def low(side):
                lg = J['leg' + side]
                return max(lg['ankle'][1], lg['toe'][1])
            planted = 'N' if low('N') >= low('F') else 'F'
            swing = 'F' if planted == 'N' else 'N'
            pt = J['leg' + planted]['toe']
            pl_ank = J['leg' + planted]['ankle']
            sw = J['leg' + swing]['toe']
            sw_ank = J['leg' + swing]['ankle']
            if abs(low(planted) - ground) > tol:
                bad.append('frame %d: planted %s contact is %.2f px off the ground line'
                           % (f, planted, low(planted) - ground))
            if min(sw[1], sw_ank[1]) > ground - tol:
                bad.append('frame %d: swing %s contact is %.2f px below the line'
                           % (f, swing, min(sw[1], sw_ank[1]) - ground))
            if prev and prev[0] == planted and tr_moving(S, fg, t):
                slide = max(abs(pt[0] - prev[1]), abs(pl_ank[0] - prev[2]))
                if slide > SLIDE_TOL:
                    bad.append('frame %d: planted %s foot slid %.2f px'
                               % (f, planted, slide))
            prev = (planted, pt[0], pl_ank[0])
    return bad


def tr_moving(S, fg, t):
    import gait as _g
    tr = _g.travel(fg['gait'], fg.get('clip', 'walk'), fg.get('scale', 1.0))
    return tr.speed(t) > 1e-6


if __name__ == '__main__':
    import sys
    bad = _check()
    print('GAIT: %s' % ('0 failures' if not bad else '%d failures' % len(bad)))
    if len(sys.argv) > 2 and sys.argv[1] == '--check-scene':
        spec = json.load(open(sys.argv[2]))
        pb = check_plant(spec)
        print('PLANT: %s' % ('0 failures' if not pb else '%d failures' % len(pb)))
        for b in pb[:12]:
            print('  ' + b)
        bad = bad + pb
    for b in bad:
        print('  ' + b)
    sys.exit(1 if bad else 0)
