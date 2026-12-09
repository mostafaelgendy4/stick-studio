#!/usr/bin/env python3
"""
make_video.py - MASTER PROMPT V3 short renderer (phase 1 proof of pipeline).

Usage:
    python3 make_video.py --script scripts/run.json --out out/run.mp4 [--stills DIR]

Takes a JSON script (title, three contestants, beats) and produces a 9:16 MP4:
black background, three white stick figures, names + live HUD counters, a white
title whose last word is gold, four stages, a fixed camera with a slow zoom and
a spoken voiceover (free Edge neural TTS). No paid services.
"""
import argparse, asyncio, json, math, os, subprocess, sys, wave
from dataclasses import dataclass
from typing import List

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
FPS = 30
INK = (245, 245, 245)
DIM = (120, 120, 120)
GOLD = (242, 193, 78)
RED = (255, 59, 48)
GREY = (110, 110, 110)
FONT_B = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
FONT_R = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"


# ---------------------------------------------------------------- script model
@dataclass
class Beat:
    text: str
    stage: int
    start: float = 0.0
    dur: float = 0.0


def load_script(path):
    data = json.load(open(path))
    beats = [Beat(b["text"], int(b["stage"])) for b in data["beats"]]
    return data, beats


# ------------------------------------------------------------------- voiceover
async def _synth(text, voice, rate, out):
    import edge_tts
    await edge_tts.Communicate(text, voice, rate=rate).save(out)


def synth_beats(beats, voice, rate, workdir):
    os.makedirs(workdir, exist_ok=True)
    paths = []
    for i, beat in enumerate(beats):
        mp3 = os.path.join(workdir, f"b{i}.mp3")
        wav = os.path.join(workdir, f"b{i}.wav")
        if not os.path.exists(wav):
            asyncio.run(_synth(beat.text, voice, rate, mp3))
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3,
                            "-ar", "44100", "-ac", "1", wav], check=True)
        paths.append(wav)
    return paths


def read_wav(path):
    with wave.open(path, "rb") as f:
        sr = f.getframerate()
        data = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16)
    return data.astype(np.float32) / 32768.0, sr


def build_timeline(beats, wavs, lead=0.7, gap=0.35):
    t = lead
    audio = []
    sr = None
    for beat, wav in zip(beats, wavs):
        samples, sr = read_wav(wav)
        beat.start = t
        beat.dur = len(samples) / sr
        audio.append(samples)
        audio.append(np.zeros(int(gap * sr), dtype=np.float32))
        t += beat.dur + gap
    return np.concatenate(audio), sr, t


def _env(n, sr, attack=0.005, decay=0.9):
    a = max(1, int(attack * sr))
    e = np.ones(n, dtype=np.float32)
    e[:a] = np.linspace(0, 1, a)
    e[a:] = np.exp(-np.linspace(0, 6.5 * decay, n - a))
    return e


def cue_step(sr, rng):
    n = int(0.07 * sr)
    noise = rng.standard_normal(n).astype(np.float32)
    noise = np.diff(noise, prepend=0.0)          # bright, dry tick of a shoe
    thump = np.sin(2 * np.pi * 120 * np.arange(n) / sr) * 0.5
    return (noise * 0.9 + thump) * _env(n, sr, 0.002, 1.1) * 0.55


def cue_thud(sr, rng):
    n = int(0.22 * sr)
    t = np.arange(n) / sr
    body = np.sin(2 * np.pi * (95 - 35 * t / 0.22) * t)
    noise = rng.standard_normal(n).astype(np.float32) * 0.25
    return (body + noise) * _env(n, sr, 0.004, 1.4) * 0.75


def cue_whoosh(sr, rng):
    n = int(0.30 * sr)
    noise = rng.standard_normal(n).astype(np.float32)
    k = np.ones(24, dtype=np.float32) / 24
    noise = np.convolve(noise, k, mode="same")
    e = np.sin(np.linspace(0, np.pi, n)) ** 1.5
    return noise * e * 0.55


def cue_pop(sr, rng):
    n = int(0.06 * sr)
    t = np.arange(n) / sr
    return (np.sin(2 * np.pi * 660 * t) * _env(n, sr, 0.001, 1.6)) * 0.5


def cue_power(sr, rng):
    n = int(0.45 * sr)
    t = np.arange(n) / sr
    sweep = np.sin(2 * np.pi * (180 + 900 * (t / 0.45) ** 2) * t)
    thump = np.sin(2 * np.pi * 70 * t) * np.exp(-t * 9)
    return (sweep * np.linspace(0.1, 0.6, n) + thump) * 0.55


def add_cues(mix, sr, events, rng):
    """events: list of (time_seconds, name, gain). Cues land on the exact sample."""
    makers = {"step": cue_step, "thud": cue_thud, "whoosh": cue_whoosh,
              "pop": cue_pop, "power": cue_power}
    for when, name, gain in events:
        buf = makers[name](sr, rng) * gain
        i0 = int(when * sr)
        i1 = min(len(mix), i0 + len(buf))
        if i0 >= len(mix):
            continue
        mix[i0:i1] += buf[:i1 - i0]
    return mix


# --------------------------------------------------------------------- drawing
def font(size, bold=True):
    return ImageFont.truetype(FONT_B if bold else FONT_R, size)


def text_center(d, xy, s, f, fill, spacing=0):
    if spacing:
        widths = [d.textlength(ch, font=f) + spacing for ch in s]
        total = sum(widths) - spacing
        x = xy[0] - total / 2
        for ch, w in zip(s, widths):
            d.text((x, xy[1]), ch, font=f, fill=fill)
            x += w
        return
    d.text(xy, s, font=f, fill=fill, anchor="mm")


def figure(d, x, ground, scale, phase, lean, color, mode="run"):
    """Draw a stick figure with round joints. mode: run | sit | stand | win."""
    lw = max(5, int(9 * scale))
    h = 380 * scale
    head_r = 0.085 * h
    hip = (x, ground - 0.46 * h)
    sh = (x, ground - 0.78 * h)
    head = (x, ground - 0.90 * h)

    def dot(p, r=lw / 2):
        d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=color)

    def seg(a, b):
        d.line([a, b], fill=color, width=lw)
        dot(a)
        dot(b)

    seg(hip, sh)
    d.ellipse([head[0] - head_r, head[1] - head_r, head[0] + head_r, head[1] + head_r],
              outline=color, width=lw)

    L1, L2 = 0.27 * h, 0.27 * h

    if mode == "sit":
        # sitting on the road, knees forward, arms resting back
        knee = (hip[0] + 0.22 * h, hip[1] + 0.06 * h)
        foot = (hip[0] + 0.34 * h, ground)
        seg(hip, knee); seg(knee, foot)
        knee2 = (hip[0] + 0.20 * h, hip[1] + 0.10 * h)
        foot2 = (hip[0] + 0.31 * h, ground)
        seg(hip, knee2); seg(knee2, foot2)
        for sgn in (-1, 1):
            elbow = (sh[0] - 0.10 * h, sh[1] + 0.16 * h)
            hand = (sh[0] - 0.14 * h + 0.03 * h * sgn, sh[1] + 0.30 * h)
            seg(sh, elbow); seg(elbow, hand)
        return

    if mode == "stand":
        for sgn in (-1, 1):
            knee = (hip[0] + 0.09 * h * sgn, hip[1] + L1)
            foot = (hip[0] + 0.12 * h * sgn, ground)
            seg(hip, knee); seg(knee, foot)
        for sgn in (-1, 1):
            elbow = (sh[0] + 0.08 * h * sgn, sh[1] + L1)
            hand = (sh[0] + 0.10 * h * sgn, sh[1] + 2 * L1)
            seg(sh, elbow); seg(elbow, hand)
        return

    if mode == "win":
        for sgn in (-1, 1):
            knee = (hip[0] + 0.10 * h * sgn, hip[1] + L1)
            foot = (hip[0] + 0.14 * h * sgn, ground)
            seg(hip, knee); seg(knee, foot)
        for sgn in (-1, 1):
            elbow = (sh[0] + 0.18 * h * sgn, sh[1] - 0.10 * h)
            hand = (sh[0] + 0.26 * h * sgn, sh[1] - 0.26 * h)
            seg(sh, elbow); seg(elbow, hand)
        return

    for sgn in (-1, 1):
        p = phase + (0 if sgn > 0 else math.pi)
        thigh = 0.55 * math.sin(p)
        bend = 0.55 + 0.75 * max(0.0, -math.sin(p))
        knee = (hip[0] + L1 * math.sin(thigh), hip[1] + L1 * math.cos(thigh))
        shin = thigh - bend
        foot = (knee[0] + L2 * math.sin(shin), knee[1] + L2 * math.cos(shin))
        seg(hip, knee); seg(knee, foot)

    for sgn in (-1, 1):
        p = phase + (math.pi if sgn > 0 else 0)
        upper = 0.85 * math.sin(p) - 0.25
        elbow = (sh[0] + 0.24 * h * math.sin(upper), sh[1] + 0.24 * h * math.cos(upper))
        fore = upper + 1.15
        hand = (elbow[0] + 0.20 * h * math.sin(fore), elbow[1] + 0.20 * h * math.cos(fore))
        seg(sh, elbow); seg(elbow, hand)


def glow_sprite(radius, color, strength=0.55):
    size = radius * 2
    img = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(img)
    for i in range(14, 0, -1):
        r = radius * i / 14
        d.ellipse([radius - r, radius - r, radius + r, radius + r],
                  fill=int(255 * strength * (1 - i / 15)))
    img = img.filter(ImageFilter.GaussianBlur(radius * 0.10))
    tint = Image.new("RGB", (size, size), color)
    return tint, img


def bubble(d, x, y, text, key, f):
    tw = d.textlength(text, font=f)
    pad = 26
    box = [x - tw / 2 - pad, y - 52, x + tw / 2 + pad, y + 34]
    d.rounded_rectangle(box, 22, fill=(22, 22, 22), outline=(70, 70, 70), width=3)
    d.polygon([(x - 16, box[3]), (x + 16, box[3]), (x, box[3] + 26)], fill=(22, 22, 22))
    # split around the key word so one word can be red
    words = text.split()
    total = sum(d.textlength(w + " ", font=f) for w in words) - d.textlength(" ", font=f)
    cx = x - total / 2
    for w in words:
        col = RED if w.strip(".,!").upper() == key.upper() else INK
        d.text((cx, y - 9), w, font=f, fill=col, anchor="lm")
        cx += d.textlength(w + " ", font=f)


# ------------------------------------------------------------------- timeline
def progress_curve(t, t0, t1, start, end, ease=True):
    if t <= t0:
        return start
    if t >= t1:
        return end
    p = (t - t0) / max(1e-6, (t1 - t0))
    if ease:
        p = p * p * (3 - 2 * p)
    return start + (end - start) * p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stills", default=None)
    ap.add_argument("--workdir", default=None)
    ap.add_argument("--crf", default="20")
    args = ap.parse_args()

    data, beats = load_script(args.script)
    title = data["title"].split()
    names = data["contestants"]
    unit = data.get("hud_unit", "km")
    voice = data.get("voice", "en-US-GuyNeural")
    rate = data.get("rate", "+8%")
    workdir = args.workdir or os.path.join(os.path.dirname(args.out), "_work")
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)

    wavs = synth_beats(beats, voice, rate, workdir)
    voice_audio, sr, total = build_timeline(beats, wavs)
    total = max(total + 0.6, 30.0)

    # stage windows derived from the beats that carry each stage
    stage_start = {}
    for b in beats:
        stage_start.setdefault(b.stage, b.start)
    rain_from = stage_start.get(2, total)
    quit_at = stage_start.get(3, total)
    stop_at = stage_start.get(4, total)
    win_at = stage_start.get(6, total)
    end_at = total

    # voice + one generated cue per movement (no bed, no downloaded audio)
    mix = np.zeros(int(total * sr), dtype=np.float32)
    mix[:len(voice_audio)] = voice_audio * 1.35
    rng = np.random.default_rng(11)
    events = []
    # three runners step onto the road
    for i in range(len(names)):
        events.append((0.7 + 0.09 * i, "pop", 0.14))
    # footfalls: every other contact, only while the figure is still running
    for i in range(len(names)):
        stop = quit_at if i == 0 else (stop_at if i == 1 else end_at)
        k = 0
        while True:
            t_step = (k * math.pi - i * 1.7) / (2 * math.pi * 2.3)
            if t_step > stop:
                break
            if t_step > 0.8 and k % 2 == 0:
                events.append((t_step, "step", 0.11))
            k += 1
    events.append((rain_from, "whoosh", 0.18))          # the rain arrives
    events.append((quit_at, "thud", 0.20))              # comfort sits down
    events.append((quit_at + 0.18, "pop", 0.15))        # her line appears
    events.append((stop_at, "thud", 0.18))              # discipline stops dead
    events.append((win_at + 0.8, "power", 0.22))        # obsession turns red
    mix = add_cues(mix, sr, events, rng)
    peak = float(np.abs(mix).max()) or 1.0
    if peak > 0.89:
        mix = mix * (0.89 / peak)
    mix = np.clip(mix, -1, 1)
    audio_path = os.path.join(workdir, "mix.wav")
    with wave.open(audio_path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sr)
        f.writeframes((mix * 32767).astype(np.int16).tobytes())

    # per-figure HUD tracks (km reached, matching the narration)
    def km(i, t):
        if i == 0:  # COMFORT: runs a little, then goes back to bed
            return progress_curve(t, 0, quit_at, 0, 6)
        if i == 1:  # DISCIPLINE: stops at thirty
            return progress_curve(t, 0, stop_at, 0, 30)
        return progress_curve(t, 0, win_at + 1.2, 0, 42)  # OBSESSION

    xs = [205, 540, 875]
    ground = 1290
    f_name = font(38)
    f_hud = font(64)
    f_title = font(92)
    f_sub = font(34)
    f_bub = font(40)

    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", audio_path,
           "-c:v", "libx264", "-preset", "veryfast", "-crf", args.crf, "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-shortest", args.out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    still_dir = args.stills
    if still_dir:
        os.makedirs(still_dir, exist_ok=True)
    want = {}

    total_frames = int(total * FPS)
    for f_i in range(total_frames):
        t = f_i / FPS
        img = Image.new("RGB", (W, H), (0, 0, 0))
        d = ImageDraw.Draw(img)

        # ---- backdrop: night road
        d.rectangle([0, ground, W, H], fill=(6, 6, 7))
        d.line([(0, ground), (W, ground)], fill=(38, 38, 42), width=4)
        for k in range(6):
            offset = (t * 120) % 260
            x0 = -260 + k * 260 + offset
            d.line([(x0, ground + 120), (x0 + 130, ground + 120)], fill=(26, 26, 30), width=6)
        # distance posts
        for k in range(4):
            x0 = W - ((t * 120 + k * 360) % (W + 200)) + 100
            d.line([(x0, ground - 60), (x0, ground)], fill=(30, 30, 34), width=5)

        # ---- rain
        if t >= rain_from:
            rng = np.random.default_rng(int(t * 1000) % 100000)
            for _ in range(90):
                rx = rng.integers(0, W)
                ry = rng.integers(0, H)
                d.line([(rx, ry), (rx - 6, ry + 46)], fill=(58, 58, 66), width=2)

        # ---- figures
        states = []
        for i, name in enumerate(names):
            if i == 0:
                active = t < quit_at
                color = INK if active else GREY
                mode = "run" if active else "sit"
                lean = 14 if active else 0
                bob = 0
                alpha = 1.0 if active else 0.55
            elif i == 1:
                active = t < stop_at
                color = INK if active else GREY
                mode = "run" if active else "stand"
                lean = 14 if active else 0
                alpha = 1.0 if active else 0.55
            else:
                color = INK
                mode = "run"
                lean = 14
                alpha = 1.0
                if t >= win_at + 0.8:
                    color = RED
                    mode = "win"
                    lean = 0
            phase = t * 2 * math.pi * 2.3 + i * 1.7
            states.append((color, mode, lean, alpha, phase))

        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        for i, (color, mode, lean, alpha, phase) in enumerate(states):
            if color == RED:
                tint, mask = glow_sprite(230, RED, 0.75)
                layer.paste(tint, (int(xs[i] - 230), int(ground - 470)), mask)
                ld = ImageDraw.Draw(layer)
            figure(ld, xs[i], ground, 1.0, phase, lean, color + (int(255 * alpha),), mode)
        img = Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")

        d = ImageDraw.Draw(img)

        # ---- names + HUD
        for i, name in enumerate(names):
            text_center(d, (xs[i], ground - 575), name, f_name, INK, spacing=3)
            val = km(i, t)
            text_center(d, (xs[i], ground - 500), f"{val:.1f}", f_hud, GOLD)
            text_center(d, (xs[i], ground - 452), unit, f_sub, DIM)

        # ---- title
        if title:
            line = " ".join(title[:-1])
            last = title[-1]
            f = f_title if len(line) < 16 else font(78)
            wl = d.textlength(line + " ", font=f)
            wlast = d.textlength(last, font=f)
            x0 = (W - (wl + wlast)) / 2
            d.text((x0, 250), line, font=f, fill=INK, anchor="ls")
            d.text((x0 + wl, 250), last, font=f, fill=GOLD, anchor="ls")

        # ---- speech bubble
        if 0 <= t - quit_at < 2.6:
            bubble(d, xs[0], ground - 470, data.get("quit_line", "NOT FOR ME."),
                   data.get("quit_key", "NOT"), f_bub)

        # ---- slow zoom
        z = 1.0 + 0.06 * (t / total)
        cw, ch = int(W / z), int(H / z)
        cx, cy = (W - cw) // 2, int((H - ch) * 0.55)
        frame = img.crop((cx, cy, cx + cw, cy + ch)).resize((W, H), Image.LANCZOS)

        if still_dir:
            for label, at in (("title", 1.2), ("mid", (rain_from + stop_at) / 2),
                              ("payoff", min(total - 0.6, win_at + 1.6))):
                if label not in want and t >= at:
                    frame.save(os.path.join(still_dir, f"{label}.png"))
                    want[label] = t

        proc.stdin.write(frame.tobytes())

    proc.stdin.close()
    proc.wait()
    meta = {
        "id": data.get("id"),
        "title": data.get("title"),
        "contestants": names,
        "hud_unit": unit,
        "arena": data.get("arena"),
        "width": W, "height": H, "fps": FPS,
        "duration": round(total, 2),
        "voice": voice,
        "stages": {str(k): round(v, 2) for k, v in sorted(stage_start.items())},
        "beats": [{"i": i + 1, "stage": b.stage, "start": round(b.start, 2),
                   "dur": round(b.dur, 2), "voice": b.text} for i, b in enumerate(beats)],
        "hud_final": {names[i]: round(km(i, total - 0.05), 1) for i in range(len(names))},
    }
    meta_path = os.path.splitext(args.out)[0] + ".json"
    json.dump(meta, open(meta_path, "w"), ensure_ascii=False, indent=2)
    print(json.dumps({"out": args.out, "meta": meta_path, "duration": round(total, 2),
                      "frames": total_frames, "stills": want}, ensure_ascii=False))


if __name__ == "__main__":
    main()
