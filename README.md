# vs-studio (phase 1)

One command: script JSON in, 9:16 MP4 + metadata JSON out.

```bash
python3 make_video.py --script scripts/run.json --out out/who-finishes-the-run.mp4 --stills out/stills
```

Outputs:
- `out/<name>.mp4` — 1080x1920, 30 fps, H.264 + AAC
- `out/<name>.json` — duration, stage timings, every beat (start, length, voice line), final HUD values
- `out/stills/{title,mid,payoff}.png` when `--stills DIR` is passed

The script JSON is the only content input:

```json
{
  "id": "who-finishes-the-run",
  "title": "WHO FINISHES THE RUN?",        // last word is drawn in gold
  "contestants": ["COMFORT", "DISCIPLINE", "OBSESSION"],
  "hud_unit": "KM",
  "voice": "en-US-GuyNeural",
  "rate": "+8%",
  "quit_line": "NOT FOR ME.",              // speech bubble, max 4 words
  "quit_key": "NOT",                       // the word drawn in red
  "beats": [ { "text": "...", "stage": 0 } ]
}
```

Stage numbers drive the film: 0 intro, 1 tie, 2 difficulty (rain starts), 3 first
withdrawal, 4 second stop, 5 the winner pushes on, 6 payoff. The timeline is
built from the real TTS audio lengths, so every shot starts when its line starts.

Sound is generated in code (`cue_step`, `cue_thud`, `cue_whoosh`, `cue_pop`,
`cue_power`): one cue per movement, placed on the exact sample its movement
begins, mixed under the voice, then limited to 0.89 peak. No audio files, no bed.

Requirements: python3 with numpy + Pillow, ffmpeg, and `pip install edge-tts`
(free Edge neural voices, no key). Nothing paid, nothing downloaded as media.

Known limits of this version: the run cycle is procedural, so it is rhythmic
rather than weighted; there is no fatigue, no foot sliding correction, no facial
acting; the sitting pose reads wide; rain is a fixed streak pattern.
