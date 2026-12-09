// The only routes the page needs. A static page cannot start a workflow or store
// settings, so this Worker holds a fine-grained token (contents + workflows write on
// one repository) and does two things: fire a dispatch, and read/write the settings
// file. Nothing else is exposed - no listing, no file access, no token in the page.
const CORS = (env) => ({
  'Access-Control-Allow-Origin': env.SITE_ORIGIN || '*',
  'Access-Control-Allow-Headers': 'content-type',
  'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
});

async function gh(env, path, init = {}) {
  const r = await fetch(`https://api.github.com/repos/${env.REPO}/${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${env.GH_TOKEN}`,
      Accept: 'application/vnd.github+json',
      'User-Agent': 'stick-studio',
      'Content-Type': 'application/json',
      ...(init.headers || {}),
    },
  });
  const body = r.status === 204 ? null : await r.json().catch(() => null);
  return { ok: r.ok, status: r.status, body };
}

const b64 = (s) => btoa(unescape(encodeURIComponent(s)));
const unb64 = (s) => decodeURIComponent(escape(atob(s.replace(/\n/g, ''))));

export default {
  async fetch(req, env) {
    const cors = CORS(env);
    if (req.method === 'OPTIONS') return new Response(null, { headers: cors });
    const url = new URL(req.url);

    if (url.pathname === '/generate' && req.method === 'POST') {
      let prompt = '';
      try { prompt = String((await req.json()).prompt || '').slice(0, 400); } catch { /* empty */ }
      const r = await gh(env, 'dispatches', {
        method: 'POST',
        body: JSON.stringify({ event_type: 'generate', client_payload: { prompt } }),
      });
      return json({ queued: r.ok }, r.ok ? 202 : 502, cors);
    }

    if (url.pathname === '/settings' && req.method === 'GET') {
      const r = await gh(env, 'contents/state/settings.json');
      if (!r.ok) return json({ error: 'no settings yet' }, 404, cors);
      return json({ settings: JSON.parse(unb64(r.body.content)), sha: r.body.sha }, 200, cors);
    }

    if (url.pathname === '/settings' && req.method === 'POST') {
      let next;
      try { next = await req.json(); } catch { return json({ error: 'bad json' }, 400, cors); }
      const per_day = Math.min(3, Math.max(1, Number(next.per_day) || 2));
      const topics = (Array.isArray(next.topics) ? next.topics : [])
        .map((t) => String(t).slice(0, 200)).filter(Boolean).slice(0, 200);
      const clean = { per_day, topics, catchup_days_max: 2 };
      const cur = await gh(env, 'contents/state/settings.json');
      const body = {
        message: 'settings',
        content: b64(JSON.stringify(clean, null, 1)),
        ...(cur.ok ? { sha: cur.body.sha } : {}),
      };
      const r = await gh(env, 'contents/state/settings.json', {
        method: 'PUT', body: JSON.stringify(body),
      });
      return json({ saved: r.ok, settings: clean }, r.ok ? 200 : 502, cors);
    }

    return new Response('not found', { status: 404, headers: cors });
  },
};

function json(obj, status, cors) {
  return new Response(JSON.stringify(obj), {
    status, headers: { ...cors, 'Content-Type': 'application/json' },
  });
}
