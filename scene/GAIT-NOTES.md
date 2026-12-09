# The gait, and what it does not do yet

Every scene inherits the walk from `scene/gait.py`. Do not hand-key around the
defects listed here: fix them here, in one place, or they will come back in every
scene that walks.

## What is solid

- **Timing.** The figure owns a speed profile (ease in, cruise, ease out, stop,
  hold) and the walk clip is advanced by distance travelled, `phase = distance /
  stride`. A slow body takes slow steps and a stopped body takes none, so the
  planted foot cannot slide *because of the timing*. `python3 scene/gait.py`
  asserts this and returns 0 failures.
- **Ground contact.** Each frame the stance leg is solved by two-bone IK to the
  ankle it is standing on, so the foot cannot lift or sink.
  `python3 scene/gait.py --check-scene <spec>` checks the planted contact against
  the ground line and the swing foot against the same line, every frame.
- **Torso lag.** Lean, head, shoulder drop and both elbows are sampled 1.65 frames
  behind the hips, so the head trails the torso and the hand trails the elbow.
- **Pelvis bob.** Available as `bob_gain` in the figure's `gait` block, but see the
  first defect: it is not the mechanism for weight.

## The three defects, measured, not hidden

1. **Stance slide in x: 1.0 to 2.5 px per frame.** The foot is locked in y but not
   in x, so it travels with the clip between contacts. At 1080 wide this is a
   small flaw, not an invisible one. The fix is to pin the contact to the world
   position it landed on; two attempts at it broke the ground contact and were
   reverted rather than shipped (commit 2c6d7a6 is the last good state).
2. **A locked knee at push-off: minimum 0.0 degrees** at 1.2 s and 2.2 s of the
   four second lab clip. The clip straightens the trailing leg to nothing. A knee
   floor in the solver lifts the foot when applied to the wrong leg; it needs to be
   applied only to a foot that is provably off the ground.
3. **The long split at full stride reads as a leap.** This is the clip's own
   geometry, not the cadence: the clip is played back by distance, so travel sets
   the cadence and every pose is visited either way. It follows from defect 1: pin
   the foot and the effective stride becomes the one the foot actually took.

## What is not a defect

The cramped mid-swing pose around 0.95 s and 1.65 s of the lab clip is a pose the
clip holds, not a sampling artefact. Measured across the native frame spacing, the
knees change smoothly through it (46.7, 37.5, 27.6, 20.4 degrees on the swing leg
at 0.05 s intervals), so it is a sustained phase of the cycle. Frame selection at
render time cannot fix it.
