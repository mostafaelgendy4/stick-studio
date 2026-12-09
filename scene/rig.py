"""Stick rig + mocap clip -> joint positions. Port of the studio's poseJoints,
so the scene renderer and the browser studio produce the same figure."""
import json, math, os
D2R = math.pi/180.0

H = 440.0
RIG = dict(h=H, ground=1290.0, x=540.0, fwd=1.0,
           L1=.245*H, L2=.245*H, foot=.082*H, hip_w=.042*H, sh_w=.074*H,
           torso=.315*H, neck=.086*H, head_r=.078*H, arm1=.150*H, arm2=.140*H, lw=13.0,
           # arm2 is the whole elbow-to-fingertip length and is what IK solves with.
           # The wrist joint splits it: forearm = arm2 - hand, hand = .0392*H (28%).
           # Total reach is unchanged, so every baked clip and every prop attachment
           # keeps its position when the wrist is straight (w = 0).
           hand=.0392*H)
FOOT_FLAT = -36.8

# The head bone does not follow the torso one-for-one: its world angle is
# NECK_FOLLOW*lean + head. A baked clip must therefore write
#     head = worldHeadAngle - NECK_FOLLOW*lean
# where worldHeadAngle is the head's angle from vertical, positive forward,
# in the same degrees convention as every other field. Writing head = 0.4*lean
# instead would double the lean contribution and give a head at 0.8*lean.
NECK_FOLLOW = 0.4

BASE = dict(lean=6.0, hipY=0.0, lift=0.0, fwd=1.0, tF=9.0, kF=22.0, fF=0.0, tN=13.0, kN=22.0,
            fN=0.0, aF=4.0, eF=12.0, aN=4.0, eN=12.0, head=0.0, wN=0.0, wF=0.0, shDrop=0.0)

# Diagnostic ranges, physiological not aesthetic. A hit is a question to look at,
# never a defect: a real torso folds past horizontal, a knee hyperextends a
# couple of degrees, an elbow swings behind the upper arm.
DIAG = dict(lean=(-115.0, 115.0), knee=(-2.0, 158.0), elbow=(-15.0, 160.0),
            wrist=(-95.0, 95.0), head=(-95.0, 95.0), thigh=(-60.0, 190.0),
            arm=(-140.0, 200.0), foot=(-160.0, 160.0))
CLIP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'studio')

def base_pose(o=None):
    p = dict(BASE)
    if o: p.update({k: v for k, v in o.items() if v is not None})
    return p

def solve_hipY(p, R=None):
    R = R or RIG
    def one(th, kn, pi):
        t, k, pt = th*D2R, kn*D2R, pi*D2R
        return R['L1']*math.cos(t) + R['L2']*math.cos(t-k) + max(0.0, R['foot']*math.sin(pt))
    return (max(one(p['tN'], p['kN'], p['fN']), one(p['tF'], p['kF'], p['fF']))
            + R['hip_w']*abs(math.sin(p['lean']*D2R)))/R['h']

def pose_joints(p, R=None):
    R = R or RIG
    h, L1, L2, foot = R['h'], R['L1'], R['L2'], R['foot']
    fwd = p.get('fwd', 1.0)
    def leg(thigh, knee, pitch):
        th, kn, pt = thigh*D2R, knee*D2R, pitch*D2R
        kx, ky = L1*math.sin(th)*fwd, L1*math.cos(th)
        sa = th-kn
        ax, ay = kx+L2*math.sin(sa)*fwd, ky+L2*math.cos(sa)
        tx, ty = ax+foot*math.cos(pt)*fwd, ay+foot*math.sin(pt)
        return dict(kx=kx, ky=ky, ax=ax, ay=ay, tx=tx, ty=ty,
                    drop=ay+max(0.0, foot*math.sin(pt)))
    ln, lf = leg(p['tN'], p['kN'], p['fN']), leg(p['tF'], p['kF'], p['fF'])
    hipDrop = R['hip_w']*abs(math.sin(p['lean']*D2R))
    base = p['hipY']*h if p['hipY'] > 0 else max(ln['drop'], lf['drop'])+hipDrop
    def build(px):
        hip = (R['x']+(p.get('dx') or 0)*h, R['ground']-px)
        la = p['lean']*D2R
        ax_, pp = (math.sin(la), -math.cos(la)), (math.cos(la), math.sin(la))
        sh = (hip[0]+R['torso']*ax_[0], hip[1]+R['torso']*ax_[1])
        hh, hs = R['hip_w'], R['sh_w']
        # one shoulder can sit lower than the other: the line of the shoulders is
        # where a body shows that it has given up, and a stick figure has nowhere
        # else to put it
        sd = (p.get('shDrop') or 0.0)*h
        hN = (hip[0]+hh*pp[0], hip[1]+hh*pp[1]); hF = (hip[0]-hh*pp[0], hip[1]-hh*pp[1])
        sN = (sh[0]+hs*pp[0], sh[1]+hs*pp[1]);  sF = (sh[0]-hs*pp[0], sh[1]-hs*pp[1]+sd)
        low = max(hN[1]+ln['ty'], hF[1]+lf['ty'], hN[1]+ln['ay'], hF[1]+lf['ay'])
        return dict(hip=hip, sh=sh, hN=hN, hF=hF, sN=sN, sF=sF, low=low)
    px = base; B = build(px)
    corr = R['ground']-B['low']
    if abs(corr) > 0.01:
        px -= corr; B = build(px)
    if p['lift'] > 0:
        px += p['lift']*h; B = build(px)
    # whole-body ground solve: a lying or rising figure rests on whatever is
    # lowest, not on its feet. No joint may sit below the road.
    def deepest(Bx):
        pts = [Bx['hip'], Bx['sh'], Bx['hN'], Bx['hF'], Bx['sN'], Bx['sF'],
               (Bx['hN'][0] + ln['tx'], Bx['hN'][1] + ln['ty']),
               (Bx['hF'][0] + lf['tx'], Bx['hF'][1] + lf['ty'])]
        return max(pt[1] for pt in pts)
    over = deepest(B) - R['ground']
    if over > 0.01:
        px += over
        B = build(px)
    lean = p['lean']*D2R
    hdA = lean*NECK_FOLLOW + p['head']*D2R
    head = (B['sh'][0]+R['neck']*math.sin(hdA)*fwd,
            B['sh'][1]-R['neck']*math.cos(hdA) + (p.get('shDrop') or 0.0)*h*0.5)
    def arm(sh, a, e, w):
        """upper arm a, elbow flex e, wrist flex w (relative to the forearm)"""
        aa, ea, wa = a*D2R, (a+e)*D2R, (a+e+w)*D2R
        fa = R['arm2']-R['hand']
        wx = sh[0]+(R['arm1']*math.sin(aa)+fa*math.sin(ea))*fwd
        wy = sh[1]+R['arm1']*math.cos(aa)+fa*math.cos(ea)
        return dict(ex=sh[0]+R['arm1']*math.sin(aa)*fwd, ey=sh[1]+R['arm1']*math.cos(aa),
                    wx=wx, wy=wy,
                    hx=wx+R['hand']*math.sin(wa)*fwd, hy=wy+R['hand']*math.cos(wa),
                    fa=ea/D2R, ha=wa/D2R)
    def L(o, hp):
        return dict(hip=hp, knee=(hp[0]+o['kx'], hp[1]+o['ky']), ankle=(hp[0]+o['ax'], hp[1]+o['ay']),
                    toe=(hp[0]+o['tx'], hp[1]+o['ty']))
    def A(o, sh):
        return dict(sh=sh, elbow=(o['ex'], o['ey']), wrist=(o['wx'], o['wy']),
                    hand=(o['hx'], o['hy']), fa=o['fa'], ha=o['ha'])
    out = dict(hip=B['hip'], hipN=B['hN'], hipF=B['hF'], shC=B['sh'], shN=B['sN'], shF=B['sF'],
               head=head, hipY=px/h, legN=L(ln, B['hN']), legF=L(lf, B['hF']),
               armN=A(arm(B['sN'], p['aN'], p['eN'], p.get('wN', 0.0)), B['sN']),
               armF=A(arm(B['sF'], p['aF'], p['eF'], p.get('wF', 0.0)), B['sF']), p=p)
    # every joint, not only the feet: a figure on the floor rests on whatever is
    # lowest. One rigid correction is exact, so a single pass settles it.
    pts = [out['head'], out['hip'], out['shC']]
    for Lg in (out['legN'], out['legF']):
        pts += [Lg['knee'], Lg['ankle'], Lg['toe']]
    for Ar in (out['armN'], out['armF']):
        pts += [Ar['elbow'], Ar['wrist'], Ar['hand']]
    deep = max(pts, key=lambda pt: pt[1])
    feet = (out['legN']['toe'], out['legN']['ankle'], out['legF']['toe'], out['legF']['ankle'])
    # only lift when something other than a foot is the lowest part: a standing or
    # walking figure is already grounded by its feet, and lifting it would move the
    # body away from any IK target solved against the same pose
    over = deep[1] - R['ground']
    if over > 0.01 and deep not in feet:
        # lift the whole figure rigidly: a translation is exact, so one pass settles
        dy = -over

        def lift(pt):
            return (pt[0], pt[1] + dy)
        for k, v in list(out.items()):
            if isinstance(v, tuple):
                out[k] = lift(v)
            elif isinstance(v, dict) and k != 'p':
                out[k] = {kk: (lift(vv) if isinstance(vv, tuple) else vv)
                          for kk, vv in v.items()}
        out['hipY'] = out['hipY'] - dy/h
    return out

# ---------- recorded clips (baked by the motion stack, in this rig's parameter space) ----------
_clips = {}
_hand_ok = {}
def clip(name, path=None):
    if name in _clips: return _clips[name]
    path = path or os.path.join(CLIP_DIR, 'mocap_%s.json' % name)
    c = json.load(open(path))
    _clips[name] = c
    return c

def _num(f, k):
    """a measured field, or None when the bake declares it absent. Null is no data:
    it must never arrive in the rig as a zero, which would read as a real angle."""
    v = f.get(k)
    return float(v) if isinstance(v, (int, float)) and math.isfinite(v) else None


def wrap180(a):
    return (a + 180.0) % 360.0 - 180.0


def clip_pose(f):
    """one baked frame -> this rig's pose params (foot convention converted, hip re-solved)"""
    p = base_pose(dict(lean=f['lean'],
                       head=f['head'] + (f.get('head_median') or 0.0), lift=0.0,
                       dx=f.get('dx', 0.0),
                       tN=f['tN'], kN=f['kN'], fN=-(f['fN']-FOOT_FLAT),
                       tF=f['tF'], kF=f['kF'], fF=-(f['fF']-FOOT_FLAT),
                       aN=f['aN'], eN=f['eN'], aF=f['aF'], eF=f['eF'],
                       wN=0.0, wF=0.0))
    # the wrist comes from the measured hand segment: hand world angle minus the
    # forearm it hangs from. The bake's wN/wF are a thumb-chain divergence check,
    # not a flex, so they are not used here.
    # the wrist is a posed joint, not a measured one. CMU's finger joints were never
    # captured - they are animated filler that swings 80 to 180 degrees - and the
    # hand bone is parallel to the forearm by construction, so a wrist derived from
    # hN is a measurement of an invented finger. It defaults to straight here and a
    # scene or an archetype poses it deliberately.
    p['hand'] = 'posed'
    p['wN'] = 0.0
    p['wF'] = 0.0
    p['hipY'] = max(0.05, solve_hipY(p, RIG))
    return p

# Retarget artefact: the baked walk folds the elbow further than a walking arm
# ever does, and because the forearm is drawn from the elbow angle the fold reads
# as a stub against the chest at the phase where the upper arm swings forward.
# The band is applied where the clip is read, so every scene using the walk gets
# the same arm, not just the one that showed the defect.
# The elbow band alone was not enough: a forward-swung upper arm plus a legal
# elbow still put the forearm nearly horizontal, which reads as a bar sticking out
# of the chest. What the eye rejects is the forearm's own angle, so that is what
# is bounded - a walking forearm never swings past 40 degrees from vertical.
ELBOW_BAND = {'walk': (14.0, 28.0)}
FOREARM_MAX = {'walk': 40.0}
ARM_BIAS = {'walk': (12.0, -10.0)}


def elbow_band(name, p, forearm_cap=None):
    band = ELBOW_BAND.get(name)
    fmax = forearm_cap if forearm_cap is not None else FOREARM_MAX.get(name)
    if not band and forearm_cap is None:
        return p
    # a figure small enough to need a forearm cap gets it whatever clip it is on:
    # the run clip has no band of its own, and at a small size its forearm is the
    # one that reads as a bar off the chest
    lo, hi = band if band else (0.0, 180.0)
    out = dict(p)
    # staging: in a side view the near arm belongs in front of the body and the far
    # arm behind it. Without the bias both hang across the torso line, where a limb
    # that crosses another limb reads as one shape.
    bias = ARM_BIAS.get(name, (0.0, 0.0))
    out['aN'] = out.get('aN', 0.0) + bias[0]
    out['aF'] = out.get('aF', 0.0) + bias[1]
    for s in ('N', 'F'):
        a = out.get('a' + s, 0.0)
        e = min(max(out.get('e' + s, 0.0), lo), hi)
        if fmax is not None:
            e = min(e, max(lo, fmax - a))
        out['e' + s] = e
    return out


def clip_pose_at(name, t, forearm_cap=None):
    c = clip(name)
    dur = c['dur']; fr = c['frames']; n = len(fr)
    x = (t % dur)/dur*n
    i0 = int(math.floor(x)) % n; i1 = (i0+1) % n; u = x-math.floor(x)
    a, b = clip_pose(fr[i0]), clip_pose(fr[i1])
    out = a if u <= 0 else {k: (a[k]*(1-u)+b[k]*u if isinstance(a[k], float) else a[k])
                            for k in a}
    # a looping clip's dx is root motion: the body travelling inside the clip's own
    # frame. The scene owns translation, so it is removed here and the scene's x
    # track is driven at clip_speed(), the measured rate that keeps the planted
    # foot still. Keeping both double-counts the travel and pulls the shoulder away
    # from any IK target by up to 200 px.
    if c.get('loop'):
        out = dict(out)
        out['dx'] = 0.0
    return elbow_band(name, out, forearm_cap)
STAND = base_pose(dict(lean=4.0, head=0.0, tN=6.0, kN=8.0, fN=0.0, tF=-6.0, kF=10.0, fF=0.0,
                       aN=3.0, eN=10.0, aF=-3.0, eF=10.0))
STAND['hipY'] = solve_hipY(STAND, RIG)

# Someone who quit, not someone switched off. Weight goes over the far leg, the
# near knee stays soft, the chest drops a little forward and the arms hang still
# in front of the hips. Nothing here bends far enough to read as an injury.
QUIT = base_pose(dict(lean=10.0, head=-14.0, shDrop=0.05,
                      tN=4.0, kN=11.0, fN=0.0,
                      tF=-4.0, kF=11.0, fF=0.0,
                      aN=4.0, eN=8.0, aF=-4.0, eF=8.0,
                      dx=0.055))
QUIT['hipY'] = solve_hipY(QUIT, RIG)

# Someone who stumbles, not someone who quits. The chest pitches forward over a
# bent near leg, the far leg reaches out to catch the weight, and the near arm
# swings down toward the floor. Nothing here is held: it is a body losing a step
# and taking it back, which is a different fate from standing still.
STUMBLE = base_pose(dict(lean=18.0, head=8.0, shDrop=0.08,
                         tN=30.0, kN=40.0, fN=-4.0,
                         tF=-18.0, kF=24.0, fF=6.0,
                         aN=26.0, eN=10.0, aF=-14.0, eF=12.0,
                         dx=0.0))
STUMBLE['hipY'] = solve_hipY(STUMBLE, RIG)

POSES = {'stand': STAND, 'quit': QUIT, 'stumble': STUMBLE}

def blend(a, b, w):
    out = {}
    for k, v in a.items():
        bv = b.get(k, v)
        out[k] = v*(1-w)+bv*w if isinstance(v, (int, float)) and isinstance(bv, (int, float)) else v
    return out


def clip_speed(name):
    """px/s the body must advance for the planted foot not to slide (rig units, h=440)"""
    c = clip(name)
    fr = c['frames']
    dt = 1.0/c['fps']
    sp = []
    for i in range(len(fr)-1):
        a, b = fr[i], fr[i+1]
        if not (a.get('ground') and b.get('ground')):
            continue
        Ja = pose_joints(clip_pose(a)); Jb = pose_joints(clip_pose(b))
        for side in ('N', 'F'):
            ka = Ja['leg'+side]['ankle'][0]-Ja['hip'][0]
            kb = Jb['leg'+side]['ankle'][0]-Jb['hip'][0]
            sp.append(-(kb-ka)/dt)
    sp.sort()
    return sp[len(sp)//2] if sp else 0.0
