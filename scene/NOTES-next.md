# Next actions, in order

1. Two owner requirements for the site, stated 2026-12-09, not built yet:
   a. the page shows ONE field to type a prompt and one generate button. No settings,
      dropdowns, toggles or preview controls on the main screen. Every internal
      choice (scene archetype, clip, camera, palette, text roles) is automatic; when
      a choice cannot be automatic the system takes a default and says what it picked
      in the video or in the text it returns, and does not ask first.
   b. the finished state of the page is the video plus a download action that gives
      the file exactly as it should be uploaded: full quality, 1080x1920, with the
      publish text and credits alongside it, nothing to rename or re-encode.
   The mapping to answer with: prompt -> topic plus the object the metaphor uses ->
   one of the built archetypes (walk a chart, carry a load, climb stairs) -> the four
   text roles written from the prompt's own words.

2. video1 is delivered (34 s, 1020 frames, 0 hard failures) with publish text and
   credits. Open: the title and description voice are still provisional.

3. Library: 2,846 clips at /downloads/lib/library (index.jsonl, clips/cmu, clips/accad,
   by_family, manifest.json, reports). Both archives hash-verified before extraction.
   Use the index inside the extracted library; it supersedes the separately sent one.
   Per-clip fetch is the pipeline answer: index carries files.clip and files.bytes.
   For a plain forward walk the pick is cmu/40/40_03 (51.6 s, 0 frames outside).

# State
- render.py: bar_rects() is the one geometry for the bars (drawer, label lift,
  validator). Hard rules now 22, all tested: label-over-figure, label-below-ground,
  label-over-bar, prop-too-dark, text-outside-zone, text-outside-upper-third,
  prop-over-text, prop-over-header, prop-cut-by-edge, prop-carries-text, plus the
  earlier set.
- Background carries a one-level frozen dither.
- out/video1.mp4 34.000 s, audio 34.000 s peak -3.0 dB, 63 cues, joins checked at
  200/400/600/800.

# Service skeleton, started 2026-12-09 19:10 Cairo
- app/server.py: stdlib only, no pip. GET / is one textarea and one button, nothing
  else on the page. POST /generate queues the prompt and redirects to /job/<id>,
  which polls itself every 5 s. When the job is done the page shows one Download
  button and the publish text; the download is a zip holding video.mp4, publish.txt
  and credits.txt, so there is nothing to assemble or rename.
- app/plan.py: prompt -> scene. Reads the prompt, picks the archetype it can serve
  (walk a chart today), writes the four text roles from the prompt's own words
  within the reading budget, and records what it chose in the scene as `chosen` so
  the page can say what the system picked. Verified: an arbitrary prompt produces a
  scene with 0 hard failures.
- Verified tonight: page serves 200 with exactly one field and one button, POST
  returns 303 to a job URL, no exceptions in the log.
- NOT verified end to end: a full generate takes about 6 minutes of rendering, and a
  background process does not survive the end of a run here. The queue must either
  run inside one long-lived call or render in chunks across calls. This is the first
  thing to solve next.
- Still missing for the 21:00 Thursday target: the tunnel so his phone can reach the
  page, a second and third archetype, and a phone-sized check of the whole loop.

# State, 2026-12-09 20:04 Cairo

The pipeline is proven end to end on GitHub Actions: dispatch -> render -> release
(video.mp4 + project.zip) -> Pages. Run 3 green, 6.9 min to render one 34 s video.
Measured, not estimated. A failed produce step now exits 1 instead of looking green.

Multi-figure step 1 is done (commit 4086a99): `Scene.scene_figures()` and the frame
loop draw every figure; `validate_scene` tags per-figure failures; single-figure
output is byte-identical (sha256 of the t=11.3 still, before and after).
`LABEL_GAP = 14` with `test_label_too_close_to_bar_is_hard`, 23/23.

Known, not yet done:
- `validate_frame` still reads `self.s['figure']` for the IK check and the carried-prop
  tests. That is correct for one figure and wrong for three: pass the figure in.
- `diag` keys from `validate_scene` are prefixed per figure, so the rig-range counts in
  the report only apply to a single-figure scene. Fix when the diagnostics matter.
- The label's gap to the FIGURE is "no overlap" only, not 14 px. Owner asked for the
  bar gap; the figure gap is a separate rule if he wants it.
- Next: figure-overlap and lane rules with their fixtures, then scene/vs.py (the VS
  builder), then plan.py picking the VS archetype, then 60 fps.

## Per-figure names: what the frame can actually hold (measured 9 Dec)

The versus frame already carries the channel mark (322..351), the counter
(500..594 at y 547, size 50), the statement band (428..608) and two figures
whose drawn ink plus glow runs 616..1384 at scale 1.38. That is 768 px of
figure in a safe area 288..1248 tall. A name under the feet needs the ink
bottom above 1248 - 33 (label) - 14 (gap) = 1201, and the glow tail alone is
65 px, so the figure has to lose height for every line added under it.

Tried and rejected: labels under the feet at scale 1.28 with the camera raised.
It passes the rules but the frame looks worse - figures at 28 percent of frame
height, names sitting in empty space, and the two names meet in the middle
because each is as wide as the gap between the lanes. The rules passed and the
picture was wrong, which is the same failure the chart labels had.

The layout that should be built instead: a scoreboard row directly under the
channel mark - A's name left-aligned at the safe edge, B's right-aligned to it,
the counter between them on the same line, all at y 370..415. That costs no
vertical space, so the figures keep scale 1.38, and the slam keeps the band
428..608 to itself. It needs its own rules: names clear the counter by 14 px,
each name stays inside the safe area, and no name may cross a figure's ink at
any frame.

## the middle fate (in progress)

The middle figure needs its own kind of failure, not a second stop time. The
pick: it stumbles. The chest pitches forward over a bent near leg, the far leg
reaches out, one arm swings down toward the floor, then it takes the step back
and keeps running. It never quits, it loses ground. That is a different fate
from the loser's held quit pose and from the survivor's pace.

`rig.STUMBLE` is wired: the middle lane carries `STUMBLE_EVENT` instead of a stop
time, its line reads "<Name> stumbles.", and the sound layer reads the figure's own
stand track so the weight landing and returning are heard. The lane is centred on the
union of the painted boxes it shows, measured against the frame's own box, so the
painted body sits 373..716 inside [370, 720] on every frame.
Wiring left: a stumble event on the middle figure's stand track instead of a
stop time, its own statement ("<Name> stumbles." rather than "stops"), and a
body cue when the weight lands (scene_cues reads props, light, hud and footfalls
but not a figure's own descent, so the knee and the catch are silent today).

Open defect found by the validator on the first wiring: the middle figure's
painted box runs 3 px past its lane's left edge at the last frames (367..652 in
[370, 720], frame 1436). The lane centring was measured against the run clip, so
a figure that leaves the clip has to be re-centred against the widest pose it
now shows, with the glow tail counted. Do not ship the middle lane until that
is zero and the stumble has its own statement and cue.
