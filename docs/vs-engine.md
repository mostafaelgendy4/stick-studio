# The VS engine

Two or three figures, one frame, the same ground, a live number between them, and a
story that escalates. This note is the design the code is being built to, written
before the code so the shape is reviewable on its own.

## What is already in place

- `timeline.figures(spec)` already returns a list. A single-figure scene is a list of
  one, and every reader that asks for figures goes through it.
- `sound.figure_cues(spec)` already walks every figure and derives footfalls from that
  figure's own toe contact frames, so two figures walking out of step do not share a
  soundtrack.
- A figure block already carries everything a second figure needs: `clip`, `x`,
  `scale`, `speed`, `color`, `lw`, `keys`, `stand`, `ik`, `lift`, `wrist`.
- The renderer draws one figure per frame (`render.Scene.figure_joints`), and
  `validate_frame(t, J)` judges one figure at a time.

So the work is not a rewrite. It is: draw all the figures, judge them against each
other, and build scenes that use more than one.

## The scene shape

```json
{
  "figures": [
    {"id": "A", "clip": "cmu/40/40_03", "x": 330, "speed": 1.0, "color": "#ffffff",
     "label": "DISCIPLINE"},
    {"id": "B", "clip": "cmu/07/07_01", "x": 750, "speed": 0.86, "color": "#ffffff",
     "label": "MOTIVATION"}
  ],
  "lanes": {"A": [40, 520], "B": [560, 1040]},
  "hud": {"unit": "REPS", "x": 540, "y": 300, "keys": [{"t": 0, "v": 0}, {"t": 9, "v": 12}]},
  "stages": [{"t": 0, "name": "tie"}, {"t": 8, "name": "difficulty"}]
}
```

- `x` is the figure's home lane centre in output pixels, before the camera.
- `lanes` is the promise each figure keeps: a figure's silhouette stays inside its
  own lane. Two figures may only share space in a scripted contact moment, and a
  contact moment has to be declared in `stages` (see the overlap rule below).
- `hud` is the live number. It is a keyed series, so it moves on screen while the
  figures move, and it is the only text allowed in the upper band besides the header.
- `stages` is the story, in order, with the second each one starts. Everything else
  (text roles, sound, camera) is built from these beats.

## The rules, and the test each one needs

A rule nobody has seen fail is not a rule. Every line below gets a fixture that
breaks it on purpose, in `scene/tests/test_rules.py`, and the test asserts the export
aborts.

1. `figure-overlap`: two figures' silhouettes intersect for more than 3 consecutive
   frames outside a declared contact stage. Silhouettes are the union of the joint
   capsules `draw_figure` already draws, so the thing tested is the thing on screen.
2. `figure-lane`: a figure's silhouette leaves its declared lane.
3. `figure-off-frame`: any figure's silhouette leaves the safe frame. This exists per
   figure today as a single-figure rule and becomes a per-figure loop.
4. `hud-over-figure`: the HUD box overlaps any figure's silhouette.
5. `hud-outside-safe`: the HUD box leaves the safe area.
6. `hud-over-header`: the HUD box overlaps the header text.
7. `label-over-figure`: each figure's label clears that figure and the others.
8. `stage-unreachable`: a stage starts before the text it carries can be read at the
   reading budget (`text.CPS`), or after the clip it depends on has ended.
9. `twist-missing`: a VS scene has no twist stage. The format is the twist, so a
   scene without one is not a VS scene.

## Build order

1. Draw every figure (render loop over `timeline.figures`), keeping today's
   single-figure behaviour byte-identical for existing scenes. No new rules yet.
2. `validate_scene(t, Js)`: run the existing per-figure rules for each figure with the
   figure's id on the failure string, then add rules 1 and 2 with their tests.
3. HUD: draw it, then rules 4 to 6 with their tests.
4. `scene/vs.py`: the builder. Topic in, two figures and a stage list out, with the
   text written from the topic's own words and every duration derived from the
   reading budget and the clips' contact frames.
5. `plan.py` learns to pick the VS archetype and to say what it picked.
6. 60 fps. The frame count doubles, so the render budget below is the thing to watch.

## Render budget

A single-figure 34 s clip at 1080x1920, supersample 1.5, is the current unit of cost.
Three figures is not three times the cost: the background, vignette, text and encode
are shared, so budget roughly 1.8 to 2.2 times the single-figure render for three
figures. The workflow allows 300 minutes per run and the daily queue asks for two to
three videos, so the first measured CI render time decides whether the daily run
renders at 60 fps or at 30 fps. That is a measurement, not a preference, and it goes
in the notes when it exists.

## What this deliberately does not do

- No 3D, no perspective, no per-figure depth scaling. The look is flat vector on a
  near-black gradient, and two figures at different sizes would read as depth the
  style does not have.
- No copy of any specific scene from the reference account. The format (versus, live
  number, escalation, twist) is the format; the scenes are built from the topic.
