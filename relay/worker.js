// Family Album relay: a fixed workers.dev address for the album app that runs on the home computer.
//
// The computer opens a Cloudflare quick tunnel (a new trycloudflare.com link each run) and registers it here with
// its relay key; this Worker forwards every request to the current link. The photos and the work never pass
// through storage here: requests are streamed through. The first computer to register owns the relay; to move it
// to another computer, delete the row in the D1 table `relay`.
//
// Bindings: DB (D1).

const OFFLINE = `<!doctype html><html lang="he" dir="rtl"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>אלבום משפחתי</title>
<body style="font-family:system-ui,Arial;background:#f6efe4;color:#2b2420;display:grid;place-items:center;min-height:90vh;margin:0">
<div style="background:#fffdf8;border-radius:20px;padding:32px 24px;max-width:340px;text-align:center;box-shadow:0 8px 30px #0001">
<div style="font-size:44px">🏠</div><h2 style="margin:8px 0">המחשב בבית לא מחובר</h2>
<p style="line-height:1.6">האלבום רץ על המחשב בבית. צריך להדליק אותו ולהפעיל את <b>start.bat</b>, ואז לרענן את הדף.</p>
<button onclick="location.reload()" style="background:#b8623f;color:#fff;border:0;border-radius:12px;padding:12px 28px;font-size:17px">רענון</button>
</div></body></html>`;

async function sha256(s) {
  const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(s));
  return [...new Uint8Array(d)].map(b => b.toString(16).padStart(2, '0')).join('');
}

async function current(env) {
  await env.DB.exec('CREATE TABLE IF NOT EXISTS relay (id INTEGER PRIMARY KEY, key TEXT NOT NULL, key_hash TEXT NOT NULL, url TEXT, updated TEXT)');
  return env.DB.prepare('SELECT key, key_hash, url FROM relay WHERE id = 1').first();
}

async function register(req, env) {
  let body;
  try { body = await req.json(); } catch { return Response.json({ error: 'bad json' }, { status: 400 }); }
  const { url, key } = body || {};
  if (typeof key !== 'string' || key.length < 32 || key.length > 200)
    return Response.json({ error: 'bad key' }, { status: 400 });
  if (typeof url !== 'string' || !/^https:\/\/[a-z0-9-]+\.trycloudflare\.com$/.test(url))
    return Response.json({ error: 'bad url' }, { status: 400 });
  const row = await current(env);
  const h = await sha256(key);
  if (row && row.key_hash !== h) return Response.json({ error: 'this relay belongs to another computer' }, { status: 403 });
  await env.DB.prepare('INSERT INTO relay (id, key, key_hash, url, updated) VALUES (1, ?1, ?2, ?3, ?4) ' +
    'ON CONFLICT(id) DO UPDATE SET url = ?3, updated = ?4').bind(key, h, url, new Date().toISOString()).run();
  return Response.json({ ok: true, first: !row });
}

export default {
  async fetch(req, env) {
    const u = new URL(req.url);
    if (u.pathname === '/__relay/register' && req.method === 'POST') return register(req, env);
    if (u.pathname.startsWith('/__relay/')) return new Response('not found', { status: 404 });
    const row = await current(env);
    const offline = () => new Response(OFFLINE, { status: 503, headers: { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store' } });
    if (!row || !row.url) return offline();
    const headers = new Headers();
    for (const [k, v] of req.headers) {
      if (!/^(host|cf-|x-forwarded-|x-real-ip|x-album-|connection|content-length)/i.test(k)) headers.set(k, v);
    }
    headers.set('x-album-relay', row.key);  // lets the computer trust x-album-ip below
    headers.set('x-album-ip', req.headers.get('cf-connecting-ip') || '');
    let res;
    try {
      res = await fetch(row.url + u.pathname + u.search, {
        method: req.method, headers, redirect: 'manual',
        body: ['GET', 'HEAD'].includes(req.method) ? undefined : req.body,
      });
    } catch {
      return offline();
    }
    if (res.status === 530 || res.status === 502) return offline();  // the tunnel is gone: the computer is off
    const out = new Headers(res.headers);
    out.delete('x-album-relay');
    return new Response(res.body, { status: res.status, statusText: res.statusText, headers: out });
  },
};
