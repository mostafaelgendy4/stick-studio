#!/usr/bin/env python3
"""The product surface: one field, one button, one download.

Everything else is automatic. A prompt is queued, the planner turns it into a
scene, the renderer writes the file, and the page hands back one download that
holds the video with its publish text and credits. Nothing on this page asks a
question: when the system has to choose something it chooses and says what it
chose in the text it returns.

Run: python3 server.py --port 8080
"""
import argparse, html, json, os, queue, shutil, subprocess, sys, threading, time, uuid, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.dirname(HERE)                      # /downloads/vs-studio
SCENE = os.path.join(STUDIO, 'scene')
OUT = os.path.join(STUDIO, 'out')
WORK = os.path.join(HERE, 'work')
JOBS = {}
LOCK = threading.Lock()
QUEUE = queue.Queue()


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


def run_job(jid, prompt):
    """plan, render, package. Every step is a file on disk, so a failure is
    inspectable instead of lost in a log."""
    d = job_dir(jid)
    try:
        set_state(jid, state='planning')
        spec_path = os.path.join(d, 'scene.json')
        plan = subprocess.run([sys.executable, os.path.join(HERE, 'plan.py'), prompt, spec_path],
                              capture_output=True, text=True)
        if plan.returncode != 0:
            raise RuntimeError('planner: ' + (plan.stderr or plan.stdout)[-800:])
        set_state(jid, state='rendering', choices=json.load(open(spec_path)).get('chosen'))
        mp4 = os.path.join(d, 'video.mp4')
        wav = os.path.join(d, 'video.wav')
        subprocess.run([sys.executable, os.path.join(SCENE, 'sound.py'), spec_path, wav],
                       capture_output=True, text=True, check=True)
        r = subprocess.run([sys.executable, os.path.join(SCENE, 'render.py'), spec_path,
                            '--out', mp4, '--audio', wav],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError('renderer: ' + (r.stdout or r.stderr)[-1200:])
        pub = os.path.join(d, 'video.publish.txt')
        cre = os.path.join(d, 'video.credits.txt')
        text = open(pub).read() if os.path.exists(pub) else ''
        zpath = os.path.join(d, 'upload.zip')
        with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as z:
            z.write(mp4, 'video.mp4')
            if os.path.exists(pub):
                z.write(pub, 'publish.txt')
            if os.path.exists(cre):
                z.write(cre, 'credits.txt')
        set_state(jid, state='done', text=text, zip=zpath, mp4=mp4,
                  seconds=round(json.load(open(spec_path)).get('duration', 0), 2))
    except Exception as e:                      # noqa: BLE001 - the page shows it
        set_state(jid, state='failed', error=str(e)[-1200:])


def worker():
    while True:
        jid, prompt = QUEUE.get()
        run_job(jid, prompt)
        QUEUE.task_done()


PAGE = """<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Make a video</title>
<style>
 :root{color-scheme:dark}
 body{margin:0;background:#07080c;color:#e9e9ee;font:16px/1.5 -apple-system,system-ui,sans-serif;
      display:flex;min-height:100vh;align-items:center;justify-content:center;padding:24px;box-sizing:border-box}
 form{width:100%;max-width:520px}
 textarea{width:100%;box-sizing:border-box;background:#12141b;color:#e9e9ee;border:1px solid #262a36;
          border-radius:14px;padding:16px;font:16px/1.5 inherit;min-height:110px;resize:vertical}
 button{width:100%;margin-top:14px;padding:16px;border:0;border-radius:14px;background:#ffb04a;
        color:#12141b;font:600 17px inherit;letter-spacing:.02em}
 a.dl{display:block;margin-top:18px;padding:16px;border-radius:14px;background:#ffb04a;color:#12141b;
      text-decoration:none;text-align:center;font-weight:600}
 pre{white-space:pre-wrap;background:#12141b;border:1px solid #262a36;border-radius:12px;padding:14px;
     font:14px/1.5 ui-monospace,monospace;color:#c9ccd6}
 .muted{color:#8b90a0;font-size:14px}
</style>
<form method="post" action="/generate">
 <textarea name="prompt" placeholder="__PH__" autofocus required></textarea>
 <button type="submit">Generate</button>
</form>
"""


class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype='text/html; charset=utf-8'):
        b = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path == '/':
            return self._send(200, PAGE.replace('__PH__', 'What is the idea?'))
        if self.path.startswith('/job/'):
            jid = self.path.split('/')[2]
            st = get_state(jid)
            if not st:
                return self._send(404, 'no such job')
            state = st.get('state')
            if state == 'done':
                return self._send(200, '<meta name="viewport" content="width=device-width">'
                                  '<body style="background:#07080c;color:#e9e9ee;font-family:system-ui;padding:24px">'
                                  '<a class="dl" style="display:block;padding:16px;border-radius:14px;'
                                  'background:#ffb04a;color:#12141b;text-align:center;text-decoration:none;'
                                  'font-weight:600" href="/download/%s">Download</a>'
                                  '<p class="muted">%s s, 1080x1920. The download holds the video and the '
                                  'text to publish it with.</p><pre>%s</pre></body>'
                                  % (jid, st.get('seconds', ''), html.escape(st.get('text') or '')))
            if state == 'failed':
                return self._send(500, '<body style="background:#07080c;color:#e9e9ee;font-family:system-ui;'
                                  'padding:24px"><pre>%s</pre></body>' % html.escape(st.get('error') or ''))
            return self._send(200, '<meta http-equiv="refresh" content="5">'
                              '<body style="background:#07080c;color:#e9e9ee;font-family:system-ui;'
                              'padding:24px"><p>%s...</p></body>' % html.escape(state or 'queued'))
        if self.path.startswith('/download/'):
            jid = self.path.split('/')[2]
            st = get_state(jid)
            zp = st.get('zip')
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

    def do_POST(self):
        if self.path != '/generate':
            return self._send(404, 'not found')
        n = int(self.headers.get('Content-Length') or 0)
        from urllib.parse import parse_qs
        prompt = (parse_qs(self.rfile.read(n).decode()).get('prompt') or [''])[0].strip()
        if not prompt:
            return self._send(400, 'a prompt is required')
        jid = uuid.uuid4().hex[:12]
        set_state(jid, state='queued', prompt=prompt, created=time.time())
        QUEUE.put((jid, prompt))
        self.send_response(303)
        self.send_header('Location', '/job/' + jid)
        self.end_headers()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8080)
    a = ap.parse_args()
    os.makedirs(WORK, exist_ok=True)
    threading.Thread(target=worker, daemon=True).start()
    print('serving on http://0.0.0.0:%d' % a.port, flush=True)
    ThreadingHTTPServer(('0.0.0.0', a.port), H).serve_forever()


if __name__ == '__main__':
    main()
