#!/usr/bin/env python3
"""The studio surface: a settings screen and the two selection stages.

The order is the spec's order. He sets what the studio should make and how much of
it in settings. Then a video goes through two stages, and each stage waits for him:
five VS topics, he picks one; ten visual actions for that topic, he picks one; then
the render starts. Nothing here chooses for him, and nothing starts a render before
both choices exist.

The daily run does not come through this page. It picks for itself and records what
it picked, because it runs at eight in the morning when nobody is there.

Run: python3 server.py --port 8080
"""
import argparse
import datetime
import html
import json
import os
import queue
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.dirname(HERE)
SCENE = os.path.join(STUDIO, 'scene')
WORK = os.path.join(HERE, 'work')
sys.path.insert(0, HERE)

import settings_store                                  # noqa: E402
import stage                                           # noqa: E402

JOBS = {}
LOCK = threading.Lock()
QUEUE = queue.Queue()
CUSTOM_TOPICS = {}                                      # key -> topic, this session
CUSTOM_ACTIONS = {}                                     # key -> action, this session
TOPIC_CACHE = {}


# ---------------------------------------------------------------- state helpers

def job_dir(jid):
    d = os.path.join(WORK, jid)
    os.makedirs(d, exist_ok=True)
    return d


def set_state(jid, **kw):
    with LOCK:
        JOBS.setdefault(jid, {}).update(kw)


def get_state(jid):
    with LOCK:
        return dict(JOBS.get(jid) or {})


def today():
    return datetime.date.today().isoformat()


def offered_topics():
    """The five cards, the queue first, stable for the whole day."""
    settings = settings_store.load()
    key = (today(), tuple(settings.get('topics') or []))
    if key not in TOPIC_CACHE:
        TOPIC_CACHE.clear()
        TOPIC_CACHE[key] = stage.topics(seed=today(), queue=settings.get('topics') or [])
    return TOPIC_CACHE[key]


def topic_key(topic):
    return topic.get('id') or 'custom-' + str(abs(hash(topic.get('title', ''))) % 10 ** 8)


def find_topic(key):
    for t in offered_topics():
        if topic_key(t) == key:
            return t
    return CUSTOM_TOPICS.get(key)


def actions_for(topic):
    return stage.actions(topic, seed=today())


# ---------------------------------------------------------------------- the job

def run_job(jid, prompt, chosen):
    d = job_dir(jid)
    try:
        set_state(jid, state='planning', chosen=chosen)
        spec_path = os.path.join(d, 'scene.json')
        plan = subprocess.run([sys.executable, os.path.join(HERE, 'plan.py'), prompt, spec_path],
                              capture_output=True, text=True)
        if plan.returncode != 0:
            raise RuntimeError('planner: ' + (plan.stderr or plan.stdout)[-800:])
        set_state(jid, state='rendering', plan=json.load(open(spec_path)).get('chosen'))
        mp4 = os.path.join(d, 'video.mp4')
        wav = os.path.join(d, 'video.wav')
        subprocess.run([sys.executable, os.path.join(SCENE, 'sound.py'), spec_path, wav],
                       capture_output=True, text=True, check=True)
        r = subprocess.run([sys.executable, os.path.join(SCENE, 'render.py'), spec_path,
                            '--out', mp4, '--audio', wav], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError('renderer: ' + (r.stdout or r.stderr)[-1200:])
        pub = os.path.join(d, 'video.publish.txt')
        cre = os.path.join(d, 'video.credits.txt')
        text = open(pub).read() if os.path.exists(pub) else ''
        zpath = os.path.join(d, 'upload.zip')
        with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as z:
            z.write(mp4, 'video.mp4')
            for name, src in (('publish.txt', pub), ('credits.txt', cre)):
                if os.path.exists(src):
                    z.write(src, name)
            z.writestr('choice.json', json.dumps(chosen, indent=1, ensure_ascii=False))
        set_state(jid, state='done', text=text, zip=zpath, mp4=mp4,
                  seconds=round(json.load(open(spec_path)).get('duration', 0), 2))
    except Exception as e:                              # noqa: BLE001 - the page shows it
        set_state(jid, state='failed', error=str(e)[-1200:])


def worker():
    while True:
        jid, prompt, chosen = QUEUE.get()
        run_job(jid, prompt, chosen)
        QUEUE.task_done()


# --------------------------------------------------------------------- the pages

PAGE_BG = '#07080c'
CARD_BG = '#101218'
LABEL = '#a8aec0'          # 8.45:1 on a card: a scan line has to be readable, not subtle
MUTED = '#8b90a0'
ACCENT = '#ffb04a'
BADGE = '#c9a04a'           # the "no engine yet" badge, a warning that must still be readable
BADGE_EDGE = '#4a3c1c'

CSS = """
 :root{color-scheme:dark}
 *{box-sizing:border-box}
 body{margin:0;background:#07080c;color:#e9e9ee;font:16px/1.55 -apple-system,system-ui,sans-serif}
 .wrap{max-width:760px;margin:0 auto;padding:28px 20px 64px}
 h1{font-size:22px;letter-spacing:.02em;margin:0 0 6px}
 .sub{color:#8b90a0;font-size:14px;margin:0 0 26px}
 .card{background:#101218;border:1px solid #23262f;border-radius:16px;padding:18px 18px 14px;margin:0 0 14px}
 .card h2{font-size:17px;margin:0 0 10px;display:flex;gap:10px;align-items:baseline}
 .num{color:#ffb04a;font-variant-numeric:tabular-nums;font-size:14px;min-width:22px}
 dl{margin:0;display:grid;grid-template-columns:104px 1fr;gap:6px 12px;font-size:14.5px}
 dt{color:__LABEL__;text-transform:uppercase;letter-spacing:.08em;font-size:11.5px;font-weight:600;padding-top:3px}
 dd{margin:0;color:#d6d9e2}
 button{font:600 15px inherit;padding:11px 16px;border:0;border-radius:11px;background:#ffb04a;
        color:#12141b;cursor:pointer}
 button.ghost{background:transparent;color:#9aa0b0;border:1px solid #2b2f3a;font-weight:500}
 button:disabled{background:#1c1f28;color:#5d6270;cursor:not-allowed}
 .pick{margin-top:12px;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
 .badge{font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:#8b90a0;
        border:1px solid #2b2f3a;border-radius:999px;padding:3px 9px}
 .badge.no{color:__BADGE__;border-color:__BADGE_EDGE__}
 textarea,input[type=text],input[type=number]{width:100%;background:#12141b;color:#e9e9ee;
        border:1px solid #262a36;border-radius:12px;padding:12px;font:15px/1.5 inherit}
 label{display:block;font-size:13px;color:#8b90a0;margin:16px 0 6px}
 .row{display:flex;gap:12px;flex-wrap:wrap}
 .row > div{flex:1;min-width:150px}
 .err{background:#2a1414;border:1px solid #5a2323;color:#ffb3b3;border-radius:12px;padding:12px 14px;
      margin:0 0 16px;font-size:14px}
 .ok{background:#12200f;border:1px solid #2c4a24;color:#b6e6a8;border-radius:12px;padding:12px 14px;
     margin:0 0 16px;font-size:14px}
 a{color:__ACCENT__;text-decoration:underline;text-underline-offset:2px}
 a:focus-visible,button:focus-visible{outline:2px solid __ACCENT__;outline-offset:3px}
 a.dl{display:block;margin-top:18px;padding:16px;border-radius:14px;background:#ffb04a;color:#12141b;
      text-decoration:none;text-align:center;font-weight:600}
 pre{white-space:pre-wrap;background:#12141b;border:1px solid #262a36;border-radius:12px;padding:14px;
     font:14px/1.5 ui-monospace,monospace;color:#c9ccd6}
 .top{display:flex;justify-content:space-between;align-items:baseline;gap:12px;margin-bottom:18px}
 .muted{color:#8b90a0;font-size:14px}
"""


def page(title, body, sub=''):
    return ('<!doctype html><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>%s</title><style>%s</style><div class="wrap">%s<h1>%s</h1>%s%s</div>'
            % (html.escape(title), CSS,
               '<div class="top"><span class="muted">stick studio</span>'
               '<a href="/settings">settings</a></div>',
               html.escape(title), '<p class="sub">%s</p>' % html.escape(sub) if sub else '', body))


def stage_one(settings, error='', custom=''):
    cards = []
    for t in offered_topics():
        rows = ''.join('<dt>%s</dt><dd>%s</dd>' % (label, html.escape(value))
                       for label, value in (
                           ('characters', ', '.join('%s (%s)' % (c[0], c[1]) for c in t['characters'])),
                           ('arena', t['arena']), ('hud', t['hud']), ('twist', t['twist']),
                           ('hook', t['hook']), ('visual', t['visual'])))
        cards.append('<div class="card"><h2><span class="num">%d</span>%s</h2><dl>%s</dl>'
                     '<form class="pick" method="post" action="/topic">'
                     '<input type="hidden" name="pick" value="%d">'
                     '<button type="submit">Build this one</button></form></div>'
                     % (t['n'], html.escape(t['title']), rows, t['n']))
    body = (('%s' % ('<div class="err">%s</div>' % html.escape(error) if error else ''))
            + ''.join(cards)
            + '<p class="muted">%s</p>' % html.escape(stage.ASK_TOPIC)
            + '<div class="card"><h2>Your own idea</h2>'
              '<form method="post" action="/topic">'
              '<label for="custom">Write it as A vs B</label>'
              '<input type="text" id="custom" name="custom" value="%s" placeholder="sleep vs screens">'
              '<div class="pick"><button type="submit">Use my idea</button>'
              '<span class="muted">The queue in settings comes first. %d topics a day.</span></div>'
              '</form></div>' % (html.escape(custom), settings.get('per_day', 2)))
    return page('What should this video compare?', body,
                'Stage 1 of 2. Pick a topic and the actions for it appear.')


def stage_two(topic, error=''):
    rows = []
    for a in actions_for(topic):
        badge = ('<span class="badge">buildable</span>' if a['buildable']
                 else '<span class="badge no">no engine yet</span>')
        button = ('<button type="submit">Build this one</button>' if a['buildable']
                  else '<button type="submit" disabled>Cannot build this yet</button>')
        rows.append('<div class="card"><h2><span class="num">%d</span>%s %s</h2>'
                    '<dl><dt>climax</dt><dd>%s</dd><dt>difference</dt><dd>%s</dd>'
                    '<dt>why it fits</dt><dd>%s</dd></dl>'
                    '<form class="pick" method="post" action="/build">'
                    '<input type="hidden" name="t" value="%s">'
                    '<input type="hidden" name="a" value="%d">%s</form></div>'
                    % (a['n'], html.escape(a['name']), badge, html.escape(a['climax']),
                       html.escape(a['difference']), html.escape(a['why']),
                       html.escape(topic_key(topic)), a['n'], button))
    body = (('<div class="err">%s</div>' % html.escape(error) if error else '')
            + '<div class="card"><h2>%s</h2><dl><dt>arena</dt><dd>%s</dd>'
              '<dt>hud</dt><dd>%s</dd></dl>'
              '<div class="pick"><a href="/">change the topic</a></div></div>'
              % (html.escape(topic['title']), html.escape(topic['arena']), html.escape(topic['hud']))
            + ''.join(rows)
            + '<p class="muted">%s</p>' % html.escape(stage.ASK_ACTION)
            + '<div class="card"><h2>Your own action</h2>'
              '<form method="post" action="/build">'
              '<input type="hidden" name="t" value="%s">'
              '<label for="custom">Say the physical challenge in a sentence</label>'
              '<input type="text" id="custom" name="custom" placeholder="carrying a log up a slope while it gets heavier">'
              '<div class="pick"><button type="submit">Use my action</button></div></form></div>'
              % html.escape(topic_key(topic)))
    return page('How do they compete?', body,
                'Stage 2 of 2 for %s. Nothing renders until you pick.' % topic['title'])


def settings_page(settings, errors=(), saved=False, submitted=None):
    s = submitted or settings
    topics = s.get('topics') or []
    err = ''.join('<div class="err">%s</div>' % html.escape(e) for e in errors)
    ok = '<div class="ok">Saved. The next daily run reads this.</div>' if saved else ''
    body = (err + ok +
            '<form method="post" action="/settings">'
            '<div class="card"><h2>How much</h2>'
            '<div class="row"><div><label for="per_day">Videos a day</label>'
            '<input type="number" id="per_day" name="per_day" min="1" max="5" value="%s"></div>'
            '<div><label for="catchup_days_max">Make up missed days, up to</label>'
            '<input type="number" id="catchup" name="catchup_days_max" min="0" max="7" value="%s"></div>'
            '</div><p class="muted">The plan is 2 to 3 a day. A missed day is made up inside the '
            'ceiling above, so a week offline does not start a twenty-video run.</p></div>'
            '<div class="card"><h2>The topic queue</h2>'
            '<label for="topics">One topic a line, in the order you want them. These are offered '
            'first, ahead of the built-in library.</label>'
            '<textarea id="topics" name="topics" rows="8">%s</textarea>'
            '<p class="muted">%d in the queue. Empty is fine: the studio then draws from its '
            'own library of 30.</p></div>'
            '<div class="pick"><button type="submit">Save</button>'
            '<a href="/">back to the studio</a></div></form>'
            % (html.escape(str(s.get('per_day', 2))), html.escape(str(s.get('catchup_days_max', 2))),
               html.escape('\n'.join(topics)), len(topics)))
    return page('Settings', body, 'What the daily run makes, and from which topics.')


def job_page(jid):
    st = get_state(jid)
    if not st:
        return None
    state = st.get('state')
    if state == 'done':
        chosen = st.get('chosen') or {}
        body = ('<a class="dl" href="/download/%s">Download</a>'
                '<p class="muted">%s s, 1080x1920. The download holds the video, the text to '
                'publish it with, and the choice that made it.</p>'
                '<div class="card"><h2>%s</h2><dl><dt>action</dt><dd>%s</dd></dl></div>'
                '<pre>%s</pre>'
                % (jid, st.get('seconds', ''), html.escape(str(chosen.get('topic', ''))),
                   html.escape(str(chosen.get('action', ''))), html.escape(st.get('text') or '')))
        return page('Rendered', body)
    if state == 'failed':
        return page('That render failed', '<pre>%s</pre><p><a href="/">start again</a></p>'
                    % html.escape(st.get('error') or ''))
    return page('Working', '<meta http-equiv="refresh" content="5">'
                '<p class="muted">%s...</p>' % html.escape(state or 'queued'),
                'The page reloads itself. A render takes a few minutes.')


# -------------------------------------------------------------------- the server

CSS = (CSS.replace('__LABEL__', LABEL).replace('__ACCENT__', ACCENT)
          .replace('__BADGE__', BADGE).replace('__BADGE_EDGE__', BADGE_EDGE))


class H(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stderr.write('%s %s\n' % (time.strftime('%H:%M:%S'), fmt % args))

    def _send(self, code, body, ctype='text/html; charset=utf-8'):
        b = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _redirect(self, where):
        self.send_response(303)
        self.send_header('Location', where)
        self.end_headers()

    def do_GET(self):
        path, _, query = self.path.partition('?')
        if path == '/':
            return self._send(200, stage_one(settings_store.load()))
        if path == '/settings':
            return self._send(200, settings_page(settings_store.load()))
        if path == '/actions':
            key = (parse_qs(query).get('t') or [''])[0]
            topic = find_topic(key)
            if not topic:
                return self._send(404, page('No such topic', '<p><a href="/">start again</a></p>'))
            return self._send(200, stage_two(topic))
        if path.startswith('/job/'):
            body = job_page(path.split('/')[2])
            return self._send(200, body) if body else self._send(404, 'no such job')
        if path.startswith('/download/'):
            st = get_state(path.split('/')[2])
            zp = (st or {}).get('zip')
            if not zp or not os.path.exists(zp):
                return self._send(404, 'not ready')
            data = open(zp, 'rb').read()
            self.send_response(200)
            self.send_header('Content-Type', 'application/zip')
            self.send_header('Content-Disposition', 'attachment; filename="video.zip"')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        return self._send(404, 'not found')

    def _form(self):
        n = int(self.headers.get('Content-Length') or 0)
        return {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode()).items()}

    def do_POST(self):
        path = self.path.partition('?')[0]
        f = self._form()

        if path == '/settings':
            raw = {'per_day': f.get('per_day'), 'catchup_days_max': f.get('catchup_days_max'),
                   'topics': [t for t in (f.get('topics') or '').splitlines()]}
            merged = dict(settings_store.load())
            merged.update(raw)
            cleaned, errors = settings_store.clean(merged)
            if errors:
                shown = dict(cleaned)
                shown['per_day'] = f.get('per_day') or cleaned['per_day']
                shown['catchup_days_max'] = f.get('catchup_days_max') or cleaned['catchup_days_max']
                shown['topics'] = [t for t in (f.get('topics') or '').splitlines() if t.strip()]
                return self._send(200, settings_page(settings_store.load(), errors, submitted=shown))
            settings_store.save(cleaned)
            return self._send(200, settings_page(settings_store.load(), saved=True))

        if path == '/topic':
            if f.get('custom'):
                try:
                    t = stage.custom_topic(f['custom'])
                except ValueError as e:
                    return self._send(200, stage_one(settings_store.load(), str(e), f['custom']))
                CUSTOM_TOPICS[topic_key(t)] = t
                return self._redirect('/actions?t=' + topic_key(t))
            try:
                n = int(f.get('pick') or 0)
            except ValueError:
                n = 0
            topics = offered_topics()
            if not 1 <= n <= len(topics):
                return self._send(400, page('Pick one of the five', '<p><a href="/">back</a></p>'))
            return self._redirect('/actions?t=' + topic_key(topics[n - 1]))

        if path == '/build':
            topic = find_topic(f.get('t') or '')
            if not topic:
                return self._send(404, page('That topic is gone', '<p><a href="/">start again</a></p>'))
            if f.get('custom'):
                action = {'name': f['custom'].strip(), 'climax': '', 'difference': '', 'why': '',
                          'engine': None, 'buildable': True, 'custom': True}
            else:
                try:
                    n = int(f.get('a') or 0)
                except ValueError:
                    n = 0
                acts = actions_for(topic)
                if not 1 <= n <= len(acts):
                    return self._send(400, page('Pick one of the ten',
                                                '<p><a href="/">start again</a></p>'))
                action = acts[n - 1]
                if not action['buildable']:
                    return self._send(400, stage_two(topic, 'The renderer cannot build %s yet.'
                                                     % action['name']))
            chosen = {'topic': topic['title'], 'action': action['name'],
                      'arena': topic.get('arena', ''), 'hud': topic.get('hud', '')}
            jid = uuid.uuid4().hex[:12]
            # the scene is built from the record, not from a line of text: the names,
            # the unit and the action all come out of it
            prompt = json.dumps(stage.record_for(topic, action))
            set_state(jid, state='queued', chosen=chosen, prompt=prompt, created=time.time())
            QUEUE.put((jid, prompt, chosen))
            return self._redirect('/job/' + jid)

        return self._send(404, 'not found')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8080)
    a = ap.parse_args()
    os.makedirs(WORK, exist_ok=True)
    threading.Thread(target=worker, daemon=True).start()
    print('serving on http://127.0.0.1:%d' % a.port, flush=True)
    ThreadingHTTPServer(('127.0.0.1', a.port), H).serve_forever()


if __name__ == '__main__':
    main()
