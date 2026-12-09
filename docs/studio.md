# The studio

Two ways in. The daily run makes videos while nobody is watching. The studio page
is where a person picks, one video at a time. Both read the same settings file and
both end in the same render.

## Run it

```
python3 app/server.py --port 8080
```

Open `http://127.0.0.1:8080`. Nothing to install beyond python3 and this repo. It
binds to `127.0.0.1`, so it is on your machine and not on the network.

## The two stages

The spec stops twice before it produces anything, and the page keeps those stops.

1. **Five topics.** Each card carries the seven fields the spec asks for: title,
   characters, arena and challenge, HUD and progression, twist and winner, the
   emotional hook, and what the animation shows. Pick one, or write your own as
   `A vs B`.
2. **Ten actions.** For the topic you picked: ten physical challenges, each with an
   action name, the visual climax, how the two contestants differ in it, and why it
   fits. Pick one, or write your own in a sentence.

Nothing renders until both choices exist. That is the point of the stops: a render
takes minutes, and a wrong topic wastes all of them.

## Settings

`state/settings.json`, written by the settings screen and read by the daily run.

- **Videos a day**, 1 to 5. The plan is 2 to 3.
- **Make up missed days, up to** 0 to 7 days. A missed day is made up inside this
  ceiling, so a week offline does not start a twenty-video run.
- **The topic queue**, one per line, in your order. These are offered first and the
  built-in library of 30 fills the rest of the five cards.

A value outside those limits is refused with the reason and nothing is written. A
save lays the submission over the file, so the run's own note survives it.

## What "no engine yet" means

Eighteen arenas exist. One of them, the open road race, has an engine today: figures
walking one shared course with a counter and a closing word. The other seventeen are
named on the screen with a `no engine yet` badge and a disabled button, because
offering a button that renders something else would be a lie.

A topic always keeps one buildable card in its ten, so the stage is never a dead end.

## The daily run

`app/daily.py`, started by `.github/workflows/daily.yml`. It reads the same settings,
takes the next topics from the queue, picks an action for itself, and records what it
picked in the scene's `chosen` field and in the library page. A topic that cannot
make a good video is skipped with the reason and the run moves on.

## Tests

```
python3 scene/tests/test_rules.py        # 41 rules over the drawing and the poses
python3 app/tests/test_stage.py          # 13 rules over the two stages
python3 app/tests/test_settings.py       # 11 rules over the settings file
python3 app/tests/test_tags.py           # 4 rules over release tags
```

Each rule is broken on purpose once, so a green run means the rule has teeth. They
all run in the workflow's Rules step before any render starts.
