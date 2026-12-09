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
