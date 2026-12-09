#!/usr/bin/env python3
"""The daily run: take the next topics from the queue, make the videos, publish them.

Nothing here asks a person anything. The queue is set once in settings; this reads
it, produces what is due, and records what it did. A topic that cannot make a good
video is skipped with the reason and the run moves on - a run never stalls.

State lives in three small files, all committed by the workflow so a missed day
resumes instead of repeating:
  state/settings.json   how many a day, the topic queue, the schedule
  state/cursor.json     which topics have been used, and the last day that ran
  state/library.json    every finished video, newest first, with its links
"""
import argparse, datetime, json, os, shutil, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, 'state')
DOCS = os.path.join(ROOT, 'docs')
WORK = os.path.join(ROOT, 'build')


def load(name, default):
    p = os.path.join(STATE, name)
    if not os.path.exists(p):
        return default
    with open(p) as fh:
        return json.load(fh)


def save(name, obj):
    os.makedirs(STATE, exist_ok=True)
    p = os.path.join(STATE, name)
    tmp = p + '.tmp'
    with open(tmp, 'w') as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, p)


def made_on(library, today):
    """how many videos were published today, read from the library itself.

    It used to be a number kept in the cursor, and every forced run added to it:
    eight test runs left the cursor claiming eight videos made in one day, which
    then made the due-count wrong for the rest of the day. A tally that can drift
    from the thing it counts is worse than no tally, so it is counted here."""
    return sum(1 for e in library if e.get('day') == today)


def due(settings, cursor, today, library=()):
    """how many videos this run should make. A missed day is made up to a ceiling,
    so a week offline does not start a twenty-video run when the host wakes."""
    per_day = int(settings.get('per_day', 2))
    last = cursor.get('last_day')
    made_today = made_on(library, today)
    missed = 0
    if last:
        gap = (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(last)).days - 1
        missed = max(0, gap) * per_day
    ceiling = per_day * int(settings.get('catchup_days_max', 2))
    return max(0, min(per_day + missed, ceiling) - made_today)


def next_topic(topics, cursor):
    used = set(cursor.get('used', []))
    for t in topics:
        if t not in used:
            return t
    return None


def as_record(topic):
    """the topic queue holds lines of text; a line the library knows becomes a
    record, so the scene carries its own names and unit. Anything else stays a
    line, which the planner still accepts."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import stage
        lib = {t['title'].lower(): t for t in stage.library()}
        hit = lib.get(str(topic).strip().lower())
        if hit:
            return json.dumps(stage.record_for(hit))
    except Exception:                          # noqa: BLE001 - a queue line is enough
        pass
    return topic


def produce(topic, outdir):
    """one video: plan, sound, render, package. Returns the record or raises."""
    os.makedirs(outdir, exist_ok=True)
    scene = os.path.join(outdir, 'scene.json')
    wav = os.path.join(outdir, 'video.wav')
    mp4 = os.path.join(outdir, 'video.mp4')
    for cmd in ([sys.executable, os.path.join(ROOT, 'app', 'plan.py'), as_record(topic), scene],
                [sys.executable, os.path.join(ROOT, 'scene', 'sound.py'), scene, wav]):
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError((r.stdout + r.stderr)[-900:])
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'scene', 'render.py'), scene,
                        '--out', mp4, '--audio', wav], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError((r.stdout + r.stderr)[-1400:])
    pub = os.path.join(outdir, 'video.publish.txt')
    project = os.path.join(outdir, 'project.zip')
    with zipfile_from(outdir, project):
        pass
    spec = json.load(open(scene))
    return {'title': (spec.get('publish') or {}).get('title', topic),
            'topic': topic,
            'seconds': spec.get('duration'),
            'text': open(pub).read() if os.path.exists(pub) else '',
            'mp4': mp4, 'project': project,
            'chosen': spec.get('chosen', {})}


class zipfile_from:
    """context manager so the zip is written the same way in every path"""
    def __init__(self, d, path):
        self.d, self.path = d, path
    def __enter__(self):
        import zipfile
        z = zipfile.ZipFile(self.path, 'w', zipfile.ZIP_DEFLATED)
        for name in ('video.mp4', 'video.publish.txt', 'video.credits.txt', 'scene.json'):
            p = os.path.join(self.d, name)
            if os.path.exists(p):
                z.write(p, name)
        for name in ('rig.py', 'render.py', 'ik.py', 'text.py', 'sound.py', 'timeline.py',
                     'credits.py', 'scene_lib.py'):
            p = os.path.join(ROOT, 'scene', name)
            if os.path.exists(p):
                z.write(p, 'source/' + name)
        z.writestr('README.md', README_FOR(self.d))
        z.close()
        return z
    def __exit__(self, *a):
        return False


def README_FOR(d):
    spec_path = os.path.join(d, 'scene.json')
    spec = json.load(open(spec_path)) if os.path.exists(spec_path) else {}
    # only the timed roles have a t0; a header or a label does not, and that is
    # not an error - a project README with no beat points in it is
    beats = [i['t0'] for i in (spec.get('text', {}) or {}).get('items', []) if 't0' in i]
    return ('# Project\n\nRendered by the studio. Open `video.mp4`.\n\n'
            '## Timing\nDuration %s s at %s fps.\n\n'
            '## Beat points\n%s\n\n'
            '## Render settings\n1080x1920, libx264 crf 18, AAC 128k, supersample 1.5.\n\n'
            '## Known limitations\n- Stick figures are procedural, not 3D.\n'
            '- The hand fields of the motion clips never drive the pose.\n'
            '- Text is English on screen by design.\n'
            % (spec.get('duration'), spec.get('fps'),
               ', '.join('%.1f' % t for t in beats) or 'none'))


def slug(text, limit=40):
    """a tag-safe piece of a topic: lowercase words joined by dashes"""
    out = ''.join(c if c.isalnum() else '-' for c in (text or '').lower())
    out = '-'.join(p for p in out.split('-') if p)
    return out[:limit].strip('-')


def unique_tag(today, topic, exists=None):
    """A tag per video, not per day. Two runs on the same day used to compute the
    same tag, the second release create failed quietly and its upload replaced the
    first video: a whole clip was lost that way."""
    if exists is None:
        def exists(tag):
            return subprocess.run(['gh', 'release', 'view', tag],
                                  capture_output=True, text=True).returncode == 0
    base = 'v-' + today + '-' + (slug(topic) or 'video')
    tag, n = base, 1
    while exists(tag):
        n += 1
        tag = '%s-%d' % (base, n)
    return tag


def publish(rec, tag):
    """upload the two files as release assets, so the page can link them without
    authentication and he can download them with one tap"""
    for p in (rec['mp4'], rec['project']):
        r = subprocess.run(['gh', 'release', 'upload', tag, p, '--clobber'],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError('release upload failed: ' + (r.stderr or r.stdout)[-600:])
    repo = os.environ.get('GITHUB_REPOSITORY', '')
    base = 'https://github.com/%s/releases/download/%s/' % (repo, tag)
    rec['mp4_url'] = base + os.path.basename(rec['mp4'])
    rec['project_url'] = base + os.path.basename(rec['project'])
    return rec


def write_site(library, settings, cursor):
    os.makedirs(DOCS, exist_ok=True)
    rows = []
    for r in library:
        rows.append(
            '<article><h2>%s</h2><p class="meta">%s · %s s</p>'
            '<a class="dl" href="%s">Download MP4</a>'
            '<a class="dl alt" href="%s">Project ZIP</a>'
            '<pre>%s</pre></article>'
            % (esc(r['title']), esc(r.get('topic', '')), r.get('seconds', ''),
               r.get('mp4_url', '#'), r.get('project_url', '#'), esc(r.get('text', ''))))
    html = PAGE % (esc(settings.get('next_run_note', '')), '\n'.join(rows) or
                   '<p class="muted">Nothing yet.</p>')
    open(os.path.join(DOCS, 'index.html'), 'w').write(html)
    open(os.path.join(DOCS, '.nojekyll'), 'w').write('')


def esc(s):
    return (str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))


PAGE = """<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Studio</title>
<style>:root{color-scheme:dark}body{margin:0;background:#07080c;color:#e9e9ee;
font:16px/1.5 -apple-system,system-ui,sans-serif;padding:20px;max-width:680px;margin:0 auto}
h1{font-size:20px;letter-spacing:.04em;text-transform:uppercase;color:#8b90a0}
h2{font-size:17px;margin:0 0 4px}.meta{color:#8b90a0;font-size:13px;margin:0 0 10px}
article{border-top:1px solid #1c1f28;padding:18px 0}
a.dl{display:inline-block;margin:0 8px 8px 0;padding:11px 16px;border-radius:11px;
background:#ffb04a;color:#12141b;text-decoration:none;font-weight:600;font-size:15px}
a.dl.alt{background:#22262f;color:#e9e9ee}
pre{white-space:pre-wrap;background:#12141b;border:1px solid #262a36;border-radius:11px;
padding:12px;font:13px/1.5 ui-monospace,monospace;color:#c9ccd6}
.muted{color:#8b90a0}</style>
<h1>Studio</h1><p class="muted">%s</p>
%s"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--count', type=int, default=None)
    ap.add_argument('--topic', default=None,
                    help='force this topic once, for a pipeline test')
    a = ap.parse_args()
    today = datetime.date.today().isoformat()
    settings = load('settings.json', {'per_day': 2, 'topics': [], 'catchup_days_max': 2})
    cursor = load('cursor.json', {'used': [], 'last_day': None, 'made_today': 0})
    library = load('library.json', [])
    # a forced topic is for a pipeline test only: it never enters the saved queue
    queue = [a.topic] if a.topic else list(settings.get('topics', []))
    if a.topic:
        cursor = dict(cursor, used=[t for t in cursor.get('used', []) if t != a.topic])
    n = a.count if a.count is not None else due(settings, cursor, today, library)
    made = 0
    for i in range(n):
        topic = next_topic(queue, cursor)
        if not topic:
            print('queue empty: nothing to make')
            break
        try:
            outdir = os.path.join(WORK, today + '-' + str(made))
            rec = produce(topic, outdir)
            tag = unique_tag(today, topic)
            cr = subprocess.run(['gh', 'release', 'create', tag, '--title', rec['title'],
                                 '--notes', rec.get('text', '')[:4000]],
                                capture_output=True, text=True)
            if cr.returncode != 0:
                raise RuntimeError('release create failed for %s: %s'
                                   % (tag, (cr.stderr or cr.stdout)[-600:]))
            rec['day'] = today
            rec = publish(rec, tag)
            library.insert(0, {k: v for k, v in rec.items() if k not in ('mp4', 'project')})
            cursor.setdefault('used', []).append(topic)
            made += 1
        except Exception as e:                      # noqa: BLE001
            print('skipped %r: %s' % (topic, str(e)[-500:]))
            cursor.setdefault('skipped', []).append({'topic': topic, 'why': str(e)[-200:]})
    # the cursor keeps no tally of its own any more: the library is the record
    cursor['made_today'] = made_on(library, today)
    cursor['last_day'] = today
    settings['next_run_note'] = ('Last run %s, %d made. Next run is the daily schedule.'
                                 % (today, made))
    save('settings.json', settings)
    save('cursor.json', cursor)
    save('library.json', library)
    write_site(library, settings, cursor)
    print('made %d video(s)' % made)
    if n > 0 and made == 0:
        # a run that was due to produce and produced nothing is a failed run, not a
        # quiet one: the page would otherwise claim the day was handled
        print('FAILED: %d video(s) were due and none were made' % n)
        sys.exit(1)


if __name__ == '__main__':
    main()
