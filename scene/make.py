#!/usr/bin/env python3
"""topic in, mp4 out.

    python3 make.py "consistency beats intensity" out.mp4 [--caption "..."] [--accent "#ffb04a"]

Composes a scene from the topic, validates every frame, renders the video and
generates its sound. If any frame fails validation no file is written.
"""
import argparse, json, os, subprocess, sys
import scene_lib, audio, render


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('topic')
    ap.add_argument('out')
    ap.add_argument('--caption', default=None)
    ap.add_argument('--accent', default='#ffb04a')
    ap.add_argument('--duration', type=float, default=8.0)
    ap.add_argument('--spec-out', default=None)
    a = ap.parse_args()
    spec = scene_lib.compose(a.topic, duration=a.duration, accent=a.accent, caption=a.caption)
    sp = a.spec_out or (os.path.splitext(a.out)[0] + '.json')
    json.dump(spec, open(sp, 'w'), indent=1)
    print('topic     :', spec['topic'])
    print('archetype :', spec['archetype'], '(match', spec['archetype_match'], ')')
    print('caption   :', spec['caption']['text'])
    print('props     :', ', '.join(p['type'] for p in spec['props']))
    wav = os.path.splitext(a.out)[0] + '.wav'
    audio.build(spec, wav)
    print('audio     :', wav)
    rc = render.main.__wrapped__ if hasattr(render.main, '__wrapped__') else None
    # run the renderer as a subprocess so its validator gate is exactly the shipped path
    r = subprocess.run([sys.executable, 'render.py', sp, '--out', a.out, '--audio', wav],
                       capture_output=True, text=True)
    sys.stdout.write(r.stdout[-4000:])
    sys.stderr.write(r.stderr[-2000:])
    return r.returncode


if __name__ == '__main__':
    sys.exit(main())
