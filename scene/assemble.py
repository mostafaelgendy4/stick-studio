#!/usr/bin/env python3
"""Scenes in, one video out.

The unit that gets published is not a clip, it is a video of six scenes: one idea
each, five seconds each, one line of text each. Six clips in a row are a slideshow
unless something owns the whole object, so this owns the four things a bigger scene
cannot:

  the order     the scenes play in the order the list gives them. The list is what a
                person approves, so it is a file and not an argument.
  the frame     every scene is normalised to one size, one frame rate, one text
                position, so the eye is not re-learning the layout every five seconds.
  the seam      a few frames through black at each boundary. It costs nothing to
                render, it hides the cut, and it is the difference between one video
                and six clips that happen to be next to each other.
  the bed       one music bed across the whole timeline, chosen once for the video,
                because six scenes with six beds sound like six videos.

A scene may be a whole spec or a window into one: {"spec": "out/wall.json",
"start": 4.0, "seconds": 5.0}. A window exists so a scene that is already built can
be used in an assembly without rebuilding it, and so the seam can be tested before
the scene format exists.

Usage:
  python3 assemble.py list.json out.mp4 [--audio a.wav] [--range a:b] [--check]
"""
import argparse, json, math, os, subprocess, sys
import numpy as np
from PIL import Image, ImageChops

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import render

# one layout for every scene: the line sits at the same height in all of them, at the
# same size, so a viewer's eye stays where it was put
LAYOUT = {'size': [1080, 1920], 'fps': 30, 'statement_y': 442.0, 'statement_size': 36}
SEAM = 6                    # frames of the dip at each boundary, split either side


def load(path):
    """the scene list, or a directory of specs in name order"""
    if os.path.isdir(path):
        files = sorted(f for f in os.listdir(path) if f.endswith('.json'))
        return [{'spec': os.path.join(path, f)} for f in files]
    with open(path) as fh:
        data = json.load(fh)
    items = data.get('scenes') if isinstance(data, dict) else data
    if not items:
        raise ValueError('%s names no scenes' % path)
    for it in items:
        if isinstance(it, str):
            continue
        if 'spec' not in it:
            raise ValueError('a scene entry needs a "spec": %r' % (it,))
    return items


def _scene_spec(item):
    path = item if isinstance(item, str) else item['spec']
    with open(path) as fh:
        return json.load(fh)


def normalise(spec, layout=None):
    """one size, one frame rate, one text position: the scene keeps its picture and
    gives up its own idea of where the words go"""
    lay = layout or LAYOUT
    out = json.loads(json.dumps(spec))
    out['size'] = list(lay['size'])
    out['fps'] = lay['fps']
    txt = out.get('text')
    if txt:
        txt['statement_y'] = lay['statement_y']
        for it in txt.get('items') or []:
            if it.get('role') == 'statement':
                it['size'] = lay['statement_size']
    return out


def timeline(items, layout=None):
    """[(start, end, spec, window_start)] for the whole video, in order"""
    lay = layout or LAYOUT
    out, at = [], 0.0
    for it in items:
        spec = normalise(_scene_spec(it), lay)
        win = 0.0 if isinstance(it, str) else float(it.get('start') or 0.0)
        secs = float(it.get('seconds') or spec['duration'])
        if win + secs > spec['duration'] + 1e-6:
            raise ValueError('the window %.2f+%.2f runs past the end of %s (%.2f s)'
                             % (win, secs, it if isinstance(it, str) else it['spec'],
                                spec['duration']))
        out.append((at, at + secs, spec, win))
        at += secs
    return out


class Video:
    """the assembled object: a frame at a time, whichever scene owns that moment"""

    def __init__(self, items, layout=None):
        self.lay = layout or LAYOUT
        self.tl = timeline(items, self.lay)
        self.fps = self.lay['fps']
        self.size = tuple(self.lay['size'])
        self.duration = self.tl[-1][1] if self.tl else 0.0
        self.frames = int(round(self.duration * self.fps))
        self._scenes = {}

    def _scene(self, i):
        if i not in self._scenes:
            self._scenes[i] = render.Scene(self.tl[i][2])
        return self._scenes[i]

    def owner(self, t):
        for i, (a, b, spec, win) in enumerate(self.tl):
            if a <= t < b or (i == len(self.tl) - 1 and t <= b):
                return i, t - a + win
        raise ValueError('%r is outside the video (%.2f s)' % (t, self.duration))

    def frame(self, f):
        """one frame of the whole video, with the seam applied"""
        t = f / self.fps
        i, local = self.owner(t)
        S = self._scene(i)
        img, _Js = S.frame(local)
        img = img.convert('RGB')
        a, b, _spec, _win = self.tl[i]
        half = SEAM // 2
        down = (b - t) * self.fps        # frames to the end of this scene
        up = (t - a) * self.fps          # frames since the start of it
        k = 1.0
        if i > 0 and up < half:
            k = (up + 1) / float(half + 1)
        if i < len(self.tl) - 1 and down <= half:
            k = min(k, max(0.0, down / float(half + 1)))
        if k < 1.0:
            img = Image.fromarray((np.asarray(img, np.float32) * k).astype(np.uint8))
        return img

    def check(self):
        """every frame of every scene validated, exactly as a single clip is"""
        bad = []
        for i, (a, b, spec, win) in enumerate(self.tl):
            S = self._scene(i)
            n = int(round((b - a) * self.fps))
            for j in range(n):
                t = win + j / self.fps
                Js = [S.figure_joints(fg, t) for fg in S.scene_figures()]
                hard, _dg = S.validate_scene(t, Js)
                if hard:
                    bad.append((i, j, hard))
        return bad

    def write(self, out, audio=None, frames=None):
        """raw frames into ffmpeg, the same path a single scene takes"""
        lo, hi = frames or (0, self.frames)
        cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
               '-s', '%dx%d' % self.size, '-r', str(self.fps), '-i', '-']
        if audio:
            cmd += ['-i', audio, '-c:a', 'aac', '-b:a', '128k', '-shortest']
        cmd += ['-c:v', 'libx264', '-preset', 'medium', '-crf', '18',
                '-pix_fmt', 'yuv420p', '-movflags', '+faststart', out]
        pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        for f in range(lo, hi):
            pr.stdin.write(self.frame(f).tobytes())
        pr.stdin.close()
        return pr.wait()


def audio(items, out, music=None):
    """one bed under the whole video, and every scene's own cues at its own offset.

    The bed is picked once for the video. It ducks under nothing, because there is
    no voice to duck under.
    """
    import sound
    tl = timeline(items)
    total = tl[-1][1]
    n = int(total * sound.SR)
    mix = sound.bed(total, 0.10)
    ev = np.zeros(n)
    cues = []
    for a, b, spec, win in tl:
        spec2 = dict(spec, duration=b - a)
        for t, voice, inten, label in sorted(sound.scene_cues(spec2) + sound.figure_cues(spec2)):
            fn = sound.VOICES.get(voice, sound.tick)
            x = fn(inten)
            i0 = int(round((a + t) * sound.SR))
            m = min(n - i0, len(x))
            if m > 0 and i0 >= 0:
                ev[i0:i0 + m] += x[:m]
            cues.append((round(a + t, 3), voice, label))
    mix = mix * 0.6 + ev * 0.55
    ceil = 10 ** (-3.0 / 20)
    peak = np.abs(mix).max() or 1e-9
    mix = mix / peak * ceil
    mix = np.tanh(mix * 1.15) / math.tanh(1.15)
    mix = mix / (np.abs(mix).max() or 1e-9) * ceil
    fade = int(0.3 * sound.SR)
    mix[:fade] *= np.linspace(0, 1, fade)
    mix[-fade:] *= np.linspace(1, 0, fade)
    import wave
    with wave.open(out, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sound.SR)
        w.writeframes((mix * 32767).astype('<i2').tobytes())
    return {'file': out, 'seconds': round(total, 3), 'scenes': len(tl),
            'music': music or 'low', 'cues': len(cues),
            'peak_db': round(20 * math.log10(max(1e-9, np.abs(mix).max())), 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('list')
    ap.add_argument('out')
    ap.add_argument('--audio', default=None)
    ap.add_argument('--music', default='low')
    ap.add_argument('--range', default=None, help='a:b frames, to render in chunks')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--audio-only', default=None)
    a = ap.parse_args()
    items = load(a.list)
    if a.audio_only:
        print(json.dumps(audio(items, a.audio_only, a.music), indent=1))
        return 0
    V = Video(items)
    print('scenes: %d, %.2f s, %d frames at %d fps'
          % (len(V.tl), V.duration, V.frames, V.fps))
    bad = V.check()
    if bad:
        print('VALIDATOR: %d hard failures' % len(bad))
        for i, j, h in bad[:10]:
            print('  scene %d frame %d: %s' % (i, j, '; '.join(h)))
        print('export aborted, no file written')
        return 2
    print('VALIDATOR: every frame of every scene, 0 hard failures')
    if a.check:
        return 0
    lo, hi = (0, V.frames)
    if a.range:
        lo, hi = [int(v) for v in a.range.split(':')]
    rc = V.write(a.out, a.audio, (lo, hi))
    print('wrote', a.out, 'frames %d..%d' % (lo, hi), 'rc', rc)
    return rc


if __name__ == '__main__':
    sys.exit(main())
