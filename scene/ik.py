#!/usr/bin/env python3
"""Two-bone IK for the stick rig, closed form, in the rig's own angle convention.

Leg:   knee = hip + L1*(sin t, cos t),  ankle = knee + L2*(sin(t-k), cos(t-k))
Arm:   elbow = sh + A1*(sin a, cos a),  hand = sh + A1*(sin a, cos a) + A2*(sin(a+e), cos(a+e))

Angles in degrees, +x forward, +y down, 0 = straight down. k and e are flexes:
k bends the knee backward, e bends the elbow forward. A target that cannot be
reached is reported, never silently stretched: the limb straightens toward it
and reach < 1.
"""
import math

D2R = math.pi / 180.0
EPS = 1e-6


def _ang(dx, dy):
    """direction from straight-down, in degrees (forward positive)"""
    return math.degrees(math.atan2(dx, dy))


def _clamp(v, a, b):
    return max(a, min(b, v))


def solve_leg(hip, target, L1, L2, pole=1.0, limits=None):
    dx, dy = target[0] - hip[0], target[1] - hip[1]
    d = math.hypot(dx, dy)
    lo, hi = abs(L1 - L2) + EPS, L1 + L2 - EPS
    reach = d / (L1 + L2) if (L1 + L2) else 0.0
    dc = _clamp(d, lo, hi)
    phi = _ang(dx, dy)
    cos_a = _clamp((L1 * L1 + dc * dc - L2 * L2) / (2 * L1 * dc), -1, 1)
    alpha = math.degrees(math.acos(cos_a))
    cos_b = _clamp((L1 * L1 + L2 * L2 - dc * dc) / (2 * L1 * L2), -1, 1)
    beta = math.degrees(math.acos(cos_b))
    t = phi + pole * alpha
    k = 180.0 - beta
    if limits:
        t = _clamp(t, limits['thigh'][0], limits['thigh'][1])
        k = _clamp(k, limits['knee'][0], limits['knee'][1])
    return dict(thigh=t, knee=k, reach=reach, ok=(d <= L1 + L2 - 0.5 and d >= abs(L1 - L2) + 0.5))


def solve_arm(sh, target, A1, A2, pole=-1.0, limits=None):
    dx, dy = target[0] - sh[0], target[1] - sh[1]
    d = math.hypot(dx, dy)
    lo, hi = abs(A1 - A2) + EPS, A1 + A2 - EPS
    reach = d / (A1 + A2) if (A1 + A2) else 0.0
    dc = _clamp(d, lo, hi)
    phi = _ang(dx, dy)
    cos_a = _clamp((A1 * A1 + dc * dc - A2 * A2) / (2 * A1 * dc), -1, 1)
    alpha = math.degrees(math.acos(cos_a))
    cos_b = _clamp((A1 * A1 + A2 * A2 - dc * dc) / (2 * A1 * A2), -1, 1)
    beta = math.degrees(math.acos(cos_b))
    a = phi + pole * alpha
    e = 180.0 - beta
    if limits:
        a = _clamp(a, limits['arm'][0], limits['arm'][1])
        e = _clamp(e, limits['elbow'][0], limits['elbow'][1])
    return dict(arm=a, elbow=e, reach=reach, ok=(d <= A1 + A2 - 0.5 and d >= abs(A1 - A2) + 0.5))


# IK clamps only what the solver may return; it is not the validator. A pose that
# needs to sit outside these is a diagnostic in rig.DIAG, not a failed render.
LIMITS = dict(knee=(-2, 155), elbow=(-15, 155), thigh=(-60, 190), arm=(-140, 200))


def solve_arm_bent(sh, target, A1, forearm, hand, wrist, pole=-1.0, limits=None):
    """Two-bone IK where the last link is rigid and bent by the wrist angle.

    A real arm has no joint the solver may ignore: forearm and hand together form
    one rigid link of length |forearm*u(0) + hand*u(wrist)|, sitting at an angle
    delta off the forearm direction. Solving for that composite link is exact, so
    the target is hit with the wrist held at whatever the pose asks for, instead of
    the fingertip landing off target by the wrist offset.
    """
    w = math.radians(wrist)
    l2 = math.hypot(forearm + hand * math.cos(w), hand * math.sin(w))
    delta = math.degrees(math.atan2(hand * math.sin(w), forearm + hand * math.cos(w)))
    s = solve_arm(sh, target, A1, l2, pole, None)
    arm, elbow = s['arm'], s['elbow'] - delta
    if limits:
        arm = _clamp(arm, limits['arm'][0], limits['arm'][1])
        elbow = _clamp(elbow, limits['elbow'][0], limits['elbow'][1])
    return dict(arm=arm, elbow=elbow, reach=s['reach'], ok=s['ok'], l2=l2, delta=delta)


def _self_test():
    import rig
    R = rig.RIG
    worst = 0.0

    def leg_case(root, tgt, pole=1.0):
        nonlocal worst
        L1, L2 = R['L1'], R['L2']
        rel = (tgt[0] - root[0], tgt[1] - root[1])
        s = solve_leg(root, tgt, L1, L2, pole, LIMITS)
        p = rig.base_pose(dict(tN=s['thigh'], kN=s['knee'], fN=0.0, hipY=0.5))
        J = rig.pose_joints(p)
        got = (J['legN']['ankle'][0] - J['hipN'][0], J['legN']['ankle'][1] - J['hipN'][1])
        d = math.hypot(got[0] - rel[0], got[1] - rel[1])
        if s['ok']:
            worst = max(worst, d)
        print('leg  rel %7.1f,%7.1f -> thigh %6.1f knee %5.1f  err %5.2f px  ok %s' %
              (rel[0], rel[1], s['thigh'], s['knee'], d, s['ok']))

    def arm_case(root, tgt, pole=-1.0):
        nonlocal worst
        A1, A2 = R['arm1'], R['arm2']
        rel = (tgt[0] - root[0], tgt[1] - root[1])
        s = solve_arm(root, tgt, A1, A2, pole, LIMITS)
        p = rig.base_pose(dict(aN=s['arm'], eN=s['elbow']))
        J = rig.pose_joints(p)
        got = (J['armN']['hand'][0] - J['shN'][0], J['armN']['hand'][1] - J['shN'][1])
        d = math.hypot(got[0] - rel[0], got[1] - rel[1])
        if s['ok']:
            worst = max(worst, d)
        print('arm  rel %7.1f,%7.1f -> arm   %6.1f elbow %5.1f  err %5.2f px  ok %s' %
              (rel[0], rel[1], s['arm'], s['elbow'], d, s['ok']))

    hip = (540.0, 1090.0)
    for rel in [(40, 180), (90, 150), (-70, 160), (0, 200), (120, 60)]:
        leg_case(hip, (hip[0] + rel[0], hip[1] + rel[1]))
    sh = (580.0, 950.0)
    for rel in [(110, 60), (130, -20), (40, 110), (-20, 130), (150, 40)]:
        arm_case(sh, (sh[0] + rel[0], sh[1] + rel[1]))
    s = solve_arm(sh, (sh[0] + 900, sh[1]), R['arm1'], R['arm2'], -1.0, LIMITS)
    print('unreachable: reach %.2f ok %s, arm %.1f elbow %.1f' % (s['reach'], s['ok'], s['arm'], s['elbow']))
    s = solve_leg(hip, (hip[0] + 5, hip[1] + 5), R['L1'], R['L2'], 1.0, LIMITS)
    print('too close:   reach %.2f ok %s' % (s['reach'], s['ok']))
    print('worst reachable error %.3f px' % worst)
    return worst


if __name__ == '__main__':
    _self_test()
