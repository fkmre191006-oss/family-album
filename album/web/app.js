'use strict';
const $ = (s, el = document) => el.querySelector(s);
const app = $('#app');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const enc = encodeURIComponent;
const WEEKDAYS = ['שני','שלישי','רביעי','חמישי','שישי','שבת','ראשון']; // engine: 0 = Monday
const STAGES = {new:'חדש', scanned:'נסרק', designed:'מעוצב', built:'נבנה', ready:'מוכן לזומה'};
let poll = null, map = null, saveTimers = {};

async function api(path, opts = {}) {
  const r = await fetch('/api' + path, opts);
  if (r.status === 401) { location.reload(); throw new Error('צריך קוד גישה'); }
  const ct = r.headers.get('content-type') || '';
  const data = ct.includes('json') ? await r.json() : null;
  if (!r.ok) throw new Error((data && (data.detail || data.error)) || 'משהו השתבש');
  return data;
}
const send = (path, method, body) => api(path, {method, headers: {'content-type': 'application/json'}, body: JSON.stringify(body || {})});
function toast(msg) { const t = $('#toast'); t.textContent = msg; t.classList.add('show'); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('show'), 3200); }
function fmtDate(iso, wd) { const [y, m, d] = iso.split('-'); return `${wd != null ? 'יום ' + WEEKDAYS[wd] + ' · ' : ''}${+d}.${+m}.${y}`; }

// ------------------------------------------------------------------ router
window.addEventListener('hashchange', route);
route();
function route() {
  clearInterval(poll); poll = null;
  if (map) { map.remove(); map = null; }
  const h = location.hash.slice(1) || '/';
  const m = h.match(/^\/a\/([^/]+)(?:\/(\d))?/);
  if (m) return albumPage(decodeURIComponent(m[1]), +(m[2] || 0));
  return home();
}

// ------------------------------------------------------------------ home
async function home() {
  app.innerHTML = '<p class="muted">טוען…</p>';
  const [data, conn] = await Promise.all([api('/albums'), api('/connect').catch(() => null)]);
  app.innerHTML = `
    <div class="row spread" style="margin-bottom:16px"><h1>האלבומים שלנו</h1></div>
    <div class="albums">${data.albums.map(a => `
      <a class="card album" href="#/a/${enc(a.id)}">
        <div class="pic" style="${a.cover ? `background-image:url('/api/albums/${enc(a.id)}/thumb/${a.cover}')` : ''}">${a.cover ? '' : '📷'}</div>
        <div><h3>${esc(a.title)}</h3>
          <span class="chip ${a.stage === 'ready' ? 'ok' : ''}">${STAGES[a.stage] || a.stage}</span>
          <span class="muted small">${a.imports ? ` · ${a.imports} תמונות` : ''}${a.job.state === 'running' ? ' · עובד…' : ''}</span></div>
      </a>`).join('') || `<div class="card empty"><div class="ico">🗺️</div><h2>עוד אין אלבומים</h2><p class="muted">מתחילים מאלבום אחד לטיול אחד.</p></div>`}
    </div>
    <form id="new" class="card stack" style="margin-top:16px">
      <h3>אלבום חדש</h3>
      <input type="text" name="name" placeholder="למשל: איטליה 2024" maxlength="60" required>
      <button class="btn primary wide">יצירת אלבום</button>
    </form>
    ${conn && !conn.remote ? connectCard(conn) : ''}`;
  $('#new').onsubmit = async e => {
    e.preventDefault();
    const btn = e.target.querySelector('button'); btn.disabled = true;
    try { const a = await send('/albums', 'POST', {name: e.target.name.value}); location.hash = `#/a/${enc(a.id)}/1`; }
    catch (err) { toast(err.message); btn.disabled = false; }
  };
}
function connectCard(c) {
  return `<div class="card stack" style="margin-top:16px"><h3>פתיחה מהטלפון</h3>
    ${c.url ? `<div class="row" style="align-items:flex-start"><div class="qr">${c.qr}</div>
      <div class="small"><p>סורקים את הקוד במצלמה של הטלפון, או נכנסים ל:</p><p style="direction:ltr;text-align:right"><b>${esc(c.url)}</b></p>
      <p>קוד גישה: <b style="font-size:20px;letter-spacing:3px">${esc(c.code)}</b></p>
      <p class="muted">אחרי הכניסה: בתפריט הדפדפן, "הוספה למסך הבית".</p></div></div>`
    : `<p class="small">כדי לפתוח מהטלפון מפעילים את השרת עם <code>--tunnel</code>. קוד הגישה: <b>${esc(c.code)}</b></p>`}
    <p class="muted small">האלבומים נשמרים ב: ${esc(c.place)}</p></div>`;
}

// ------------------------------------------------------------------ album
let A = null; // the album being shown
async function albumPage(id, step) {
  app.innerHTML = '<p class="muted">טוען…</p>';
  try { A = await api(`/albums/${enc(id)}`); } catch (e) { app.innerHTML = `<div class="notice err">${esc(e.message)}</div>`; return; }
  if (!step) step = {new: 1, scanned: 2, designed: 4, built: 4, ready: 4}[A.stage] || 1;
  const done = {1: A.stage !== 'new', 2: !!A.brief.confirmed, 3: !!A.brief.confirmed, 4: A.stage === 'ready'};
  const names = ['תמונות', 'הסיפור', 'עיצוב', 'האלבום'];
  app.innerHTML = `
    <div class="row spread"><h1>${esc(A.title)}</h1><a href="#/" class="muted small">כל האלבומים</a></div>
    <nav class="steps">${names.map((n, i) => `<a href="#/a/${enc(id)}/${i + 1}" class="${step === i + 1 ? 'on' : done[i + 1] ? 'done' : ''}"><b>${i + 1}</b>${n}</a>`).join('')}</nav>
    <div id="job"></div><section id="step"></section>`;
  watchJob(id);
  ({1: stepPhotos, 2: stepStory, 3: stepDesign, 4: stepBook})[step](id, $('#step'));
}

const JOB_TEXT = {scan: 'סריקה', gphotos: 'ייבוא מ־Google Photos', build: 'בניית האלבום', styles: 'דוגמאות סגנון'};
function watchJob(id, onDone) {
  let last = null;
  const tick = async () => {
    let j; try { j = await api(`/albums/${enc(id)}/job`); } catch { return; }
    const box = $('#job'); if (!box) return;
    if (j.state === 'running') {
      box.innerHTML = `<div class="job"><b>${JOB_TEXT[j.kind] || 'עובד'}</b> · ${esc(j.step || '')}<div class="bar"><i></i></div>
        <details><summary style="color:#fff9">פרטים</summary><pre class="log">${esc((j.log || []).slice(-12).join('\n'))}</pre></details></div>`;
    } else if (last === 'running') {
      if (j.state === 'error') box.innerHTML = `<div class="job err"><b>${JOB_TEXT[j.kind]} נכשלה:</b> ${esc(j.error)}</div>`;
      else { toast(`${JOB_TEXT[j.kind] || 'הפעולה'} הסתיימה`); route(); return; }
    } else if (j.state === 'error' && !box.innerHTML) {
      box.innerHTML = `<div class="job err"><b>${JOB_TEXT[j.kind] || ''} נכשלה:</b> ${esc(j.error)}</div>`;
    }
    last = j.state;
  };
  tick(); poll = setInterval(tick, 2000);
}
async function startJob(id, path, btn) {
  if (btn) btn.disabled = true;
  try { await send(`/albums/${enc(id)}/${path}`, 'POST'); clearInterval(poll); watchJob(id); window.scrollTo({top: 0, behavior: 'smooth'}); }
  catch (e) { toast(e.message); if (btn) btn.disabled = false; }
}

// ------------------------------------------------------------------ step 1: photos
function stepPhotos(id, el) {
  el.innerHTML = `
    <div class="card row spread"><div><div class="big-num">${A.imports}</div><div class="muted">תמונות וסרטונים באלבום</div></div>
      ${A.stage !== 'new' ? '<span class="chip ok">נסרק</span>' : ''}</div>
    <div class="stack" style="margin-top:16px">
      <button class="btn primary wide" id="gp">בחירה מ־Google Photos</button>
      <label class="btn wide">העלאה מהטלפון או מהמחשב<input type="file" id="up" accept="image/*,video/*" multiple hidden></label>
      <div class="card stack"><h3>המסלול: ציר הזמן של Google Maps</h3>
        <p class="small muted">Google Photos מוחקת את המיקום מהתמונות. ציר הזמן מחזיר אותו, וכך המפה והמסלול עובדים.
</p>
        <details><summary>איך מייצאים?</summary><p class="small">באנדרואיד: הגדרות > מיקום > שירותי מיקום > ציר הזמן > "ייצוא נתוני ציר הזמן".<br>
        באייפון: Google Maps > תמונת הפרופיל > הגדרות > "תוכן אישי" > "ייצוא נתוני ציר הזמן".<br>
        את הקובץ שנוצר מעלים כאן.</p></details>
        ${A.timelines.length ? `<p class="small">✔ נטענו ${A.timelines.length} קבצי ציר זמן</p>` : ''}
        <label class="btn wide">העלאת קובץ ציר זמן (Timeline.json)<input type="file" id="tl" accept=".json,application/json" hidden></label>
      </div>
    </div>
    <div class="foot"><button class="btn primary wide" id="scan" ${A.imports ? '' : 'disabled'}>${A.stage === 'new' ? 'סריקה וחלוקה לימים' : 'סריקה מחדש'}</button></div>`;
  $('#gp').onclick = async e => {
    const w = window.open('', '_blank'); // opened now, inside the tap, so the phone does not block it
    try {
      const r = await send(`/albums/${enc(id)}/gphotos`, 'POST');
      if (w) w.location = r.pickerUri; else location.href = r.pickerUri;
      toast('בוחרים תמונות ולוחצים "סיום". ההורדה מתחילה לבד.');
      clearInterval(poll); watchJob(id);
    } catch (err) { if (w) w.close(); toast(err.message); }
  };
  $('#up').onchange = async e => {
    const files = [...e.target.files]; if (!files.length) return;
    let saved = 0;
    for (let i = 0; i < files.length; i += 10) { // in batches, so a big upload shows progress and survives
      const fd = new FormData(); files.slice(i, i + 10).forEach(f => fd.append('files', f));
      toast(`מעלה ${Math.min(i + 10, files.length)} מתוך ${files.length}…`);
      try { saved += (await api(`/albums/${enc(id)}/upload`, {method: 'POST', body: fd})).saved; } catch (err) { toast(err.message); break; }
    }
    toast(`הועלו ${saved} קבצים`); route();
  };
  $('#tl').onchange = async e => {
    const f = e.target.files[0]; if (!f) return;
    const fd = new FormData(); fd.append('file', f);
    try { const r = await api(`/albums/${enc(id)}/timeline`, {method: 'POST', body: fd});
      toast(`ציר זמן: ${r.from} עד ${r.to}, ${r.visits} ביקורים`); route(); }
    catch (err) { toast(err.message); }
  };
  $('#scan').onclick = e => startJob(id, 'scan', e.target);
}

// ------------------------------------------------------------------ step 2: story
function stepStory(id, el) {
  if (!A.days.length) { el.innerHTML = `<div class="card empty"><div class="ico">🔎</div><h2>עוד לא נסרק</h2><p class="muted">קודם מוסיפים תמונות וסורקים.</p><a class="btn primary" href="#/a/${enc(id)}/1">לתמונות</a></div>`; return; }
  const st = A.brief.story || {};
  const hasMap = A.days.some(d => d.places.length);
  el.innerHTML = `
    ${hasMap ? '<div id="map"></div>' : '<div class="notice">אין מיקומים לתמונות, ולכן אין מפה. העלו קובץ ציר זמן בשלב 1 וסרקו מחדש.</div>'}
    <p class="muted small" style="margin:14px 2px">כמה מילים על כל יום הופכות את האלבום לסיפור שלכם. אפשר גם לדלג. ⭐ מסמן יום שמקבל יותר עמודים.</p>
    <div class="stack">${A.days.map(d => `
      <div class="card day ${d.skip ? 'skip' : ''}" data-date="${d.date}">
        <div class="head"><div><div class="date">יום ${d.n} · ${fmtDate(d.date, d.weekday)}</div>
          <div class="muted small">${esc(d.places.map(p => p.name).filter(Boolean).join(' · ') || 'מקום לא ידוע')} · ${d.count} תמונות</div></div>
          <div class="row" style="gap:6px;flex-wrap:nowrap"><button class="toggle star ${d.star ? 'on' : ''}" aria-pressed="${d.star}">⭐</button>
          <button class="toggle off ${d.skip ? 'on' : ''}" aria-pressed="${d.skip}">${d.skip ? 'לא באלבום' : 'דלג'}</button></div></div>
        <div class="thumbs">${d.thumbs.map(t => `<img loading="lazy" src="/api/albums/${enc(id)}/thumb/${t}" alt="">`).join('')}</div>
        <textarea placeholder="מה היה ביום הזה? (לא חובה)">${esc(d.text)}</textarea>
      </div>`).join('')}
      <div class="card stack"><h3>מי בתמונות?</h3>
        <input type="text" id="best" placeholder="מי חייב לצאת הכי טוב בכל תמונה? (לא חובה)" value="${esc(st.best || '')}">
      </div>
    </div>
    <div class="foot"><a class="btn primary wide" href="#/a/${enc(id)}/3">המשך לעיצוב</a></div>`;
  if (hasMap) drawMap();
  const collect = () => {
    const cards = [...el.querySelectorAll('.day')];
    return {highlight_days: cards.filter(c => $('.star', c).classList.contains('on')).map(c => c.dataset.date),
            skip_days: cards.filter(c => $('.off', c).classList.contains('on')).map(c => c.dataset.date)};
  };
  const save = (body, key = 'all') => { clearTimeout(saveTimers[key]); saveTimers[key] = setTimeout(() =>
    send(`/albums/${enc(id)}/story`, 'PUT', body).catch(e => toast(e.message)), 600); };
  el.querySelectorAll('.day').forEach(c => {
    $('textarea', c).oninput = e => save({days: {[c.dataset.date]: e.target.value}}, c.dataset.date);
    $('.star', c).onclick = e => { e.target.classList.toggle('on'); save(collect(), 'flags'); };
    $('.off', c).onclick = e => { const on = e.target.classList.toggle('on'); e.target.textContent = on ? 'לא באלבום' : 'דלג'; c.classList.toggle('skip', on); save(collect(), 'flags'); };
  });
  $('#best').oninput = e => save({best: e.target.value}, 'best');
}
function drawMap() {
  if (!window.L) return;
  map = L.map('map', {zoomControl: false, attributionControl: true});
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',
    {attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>', maxZoom: 18}).addTo(map);
  const pts = [];
  A.days.forEach(d => d.places.forEach(p => {
    pts.push([p.lat, p.lon]);
    L.circleMarker([p.lat, p.lon], {radius: 7, color: '#fff', weight: 2, fillColor: '#b8613f', fillOpacity: 1})
      .bindTooltip(`יום ${d.n}${p.name ? ' · ' + p.name : ''}`).addTo(map);
  }));
  if (pts.length > 1) L.polyline(pts, {color: '#b8613f', weight: 2.5, dashArray: '6 6'}).addTo(map);
  if (pts.length) map.fitBounds(pts, {padding: [28, 28], maxZoom: 12});
}

// ------------------------------------------------------------------ step 3: design
async function stepDesign(id, el) {
  if (A.stage === 'new') { el.innerHTML = `<div class="card empty"><p class="muted">קודם מוסיפים תמונות וסורקים.</p><a class="btn primary" href="#/a/${enc(id)}/1">לתמונות</a></div>`; return; }
  const P = await api('/zooma-products');
  const pr = A.brief.print || {}, fm = A.brief.format || {}, ds = A.brief.design || {};
  const S = {product: pr.product || 'deluxe-30', cover: pr.cover || 'hard', pages: fm.pages || 24, style: ds.style || 'nordic',
             title: (A.brief.book || {}).title || A.title};
  el.innerHTML = `
    <div class="stack">
      <div class="card stack"><h3>שם האלבום (על הכריכה)</h3><input type="text" id="title" maxlength="40" value="${esc(S.title)}"></div>
      <div class="card stack"><h3>גודל ב־Zooma</h3><div class="choices" id="prod"></div></div>
      <div class="card stack"><h3>כריכה</h3><div class="grid3" id="cov"></div></div>
      <div class="card stack"><h3>מספר עמודים</h3><div class="choices" id="pages"><p class="muted small">מחשב…</p></div></div>
      <div class="card stack"><div class="row spread"><h3>סגנון</h3><button class="btn" id="samples" style="min-height:38px">הצגה על התמונות שלנו</button></div>
        <div id="sample" class="sample"></div><div class="grid3" id="sty"></div></div>
    </div>
    <div class="foot"><button class="btn primary wide" id="save">שמירה והמשך</button></div>`;
  const choice = (name, value, sel, t, s) => `<label class="choice ${sel ? 'sel' : ''}"><input type="radio" name="${name}" value="${value}" ${sel ? 'checked' : ''}><div><div class="t">${t}</div>${s ? `<div class="s">${s}</div>` : ''}</div></label>`;
  const drawProducts = () => {
    $('#prod').innerHTML = P.products.filter(p => p.recommended || p.key === S.product).map(p =>
      choice('product', p.key, p.key === S.product, `${p.name} · ${p.w / 10}×${p.h / 10} ס"מ`, p.key === 'deluxe-30' ? 'מומלץ לאלבום טיול' : '')).join('') +
      `<details><summary>עוד גדלים</summary><div class="choices" style="margin-top:8px">${P.products.filter(p => !p.recommended && p.key !== S.product).map(p =>
        choice('product', p.key, false, `${p.name} · ${p.w / 10}×${p.h / 10} ס"מ`, 'הסגנונות בנויים לעמוד ריבועי או לאורך')).join('')}</div></details>`;
    const prod = P.products.find(p => p.key === S.product);
    if (!prod.covers.includes(S.cover)) S.cover = 'hard';
    $('#cov').innerHTML = prod.covers.map(c => choice('cover', c, c === S.cover, P.covers[c].name.replace('כריכת ', '').replace('כריכה ', ''), `${P.covers[c].min}–${P.covers[c].max}`)).join('');
  };
  const drawPages = async () => {
    try {
      await send(`/albums/${enc(id)}/settings`, 'PUT', {...S, confirm: false});
      const {options} = await api(`/albums/${enc(id)}/pages`);
      if (!options.some(o => o.pages === S.pages)) S.pages = (options.find(o => o.recommended) || options[0]).pages;
      const kinds = {compact: 'קומפקטי', standard: 'רגיל', rich: 'עשיר'};
      $('#pages').innerHTML = options.map(o => choice('pages', o.pages, o.pages === S.pages, `${o.pages} עמודים · ${kinds[o.kind] || ''}${o.recommended ? ' · מומלץ' : ''}`, `בערך ${o.photos} תמונות`)).join('');
    } catch (e) { $('#pages').innerHTML = `<div class="notice err">${esc(e.message)}</div>`; }
  };
  const drawStyles = () => { $('#sty').innerHTML = P.styles.map(s => choice('style', s.key, s.key === S.style, s.name)).join(''); };
  el.addEventListener('change', e => {
    const t = e.target; if (t.type !== 'radio') return;
    S[t.name] = t.name === 'pages' ? +t.value : t.value;
    el.querySelectorAll(`input[name=${t.name}]`).forEach(i => i.closest('.choice').classList.toggle('sel', i.checked));
    if (t.name === 'product' || t.name === 'cover') { drawProducts(); drawPages(); }
  });
  $('#title').oninput = e => S.title = e.target.value;
  drawProducts(); drawStyles(); drawPages();
  const job = await api(`/albums/${enc(id)}/job`);
  if (job.kind === 'styles' && job.state === 'done' && job.result) showSample(id, job.result.image);
  $('#samples').onclick = e => startJob(id, 'styles', e.target);
  $('#save').onclick = async e => {
    e.target.disabled = true;
    try { await send(`/albums/${enc(id)}/settings`, 'PUT', S); location.hash = `#/a/${enc(id)}/4`; }
    catch (err) { toast(err.message); e.target.disabled = false; }
  };
}
function showSample(id, img) { $('#sample').innerHTML = `<img src="/api/albums/${enc(id)}/sample/${enc(img)}?t=${Date.now()}" alt="הסגנונות על התמונות שלכם"><p class="muted small">כל דוגמה מסומנת בשם הסגנון. הכותרות בדוגמאות הן זמניות.</p>`; }

// ------------------------------------------------------------------ step 4: the book
function stepBook(id, el) {
  if (!A.brief.confirmed) { el.innerHTML = `<div class="card empty"><p class="muted">קודם בוחרים גודל וסגנון.</p><a class="btn primary" href="#/a/${enc(id)}/3">לעיצוב</a></div>`; return; }
  const z = A.zooma;
  el.innerHTML = `
    ${A.previews.length ? `<div class="gallery">${A.previews.map(p => `<img loading="lazy" src="/api/albums/${enc(id)}/preview/${p}" alt="">`).join('')}</div>
      <p class="muted small">מחליקים לצדדים כדי לדפדף. ${A.previews.length} כפולות.</p>` :
      `<div class="card empty"><div class="ico">📖</div><h2>מוכנים לבנות</h2>
       <p class="muted">Claude יעבור על כל התמונות, יבחר את הטובות מכל רגע, יכתוב כותרות ויעמד את האלבום. זה לוקח כמה דקות.</p></div>`}
    ${z ? `<div class="card stack" style="margin-top:14px"><h3>הקבצים לזומה מוכנים</h3>
        <p class="small">${esc(z.name)} · ${z.inside_pages} עמודים · ${z.px[0]}×${z.px[1]} פיקסלים לעמוד</p>
        ${(z.problems || []).length ? `<div class="notice err">${z.problems.map(esc).join('<br>')}</div>` : ''}
        <a class="btn primary wide" href="/api/albums/${enc(id)}/zooma.zip" download>הורדת הקבצים (ZIP)</a>
        <details><summary>איך מזמינים בזומה</summary><ol class="small">
          <li>נכנסים ל־<a href="https://www.zooma.co.il/themes" target="_blank" rel="noopener">zooma.co.il</a> ובוחרים בנושא "אלבום ריק".</li>
          <li>בוחרים ${esc(z.name)}, ${esc({soft: 'כריכה רכה', hard: 'כריכה קשה', premium: 'כריכת פרימיום'}[z.cover])}, ו־${z.inside_pages} עמודים.</li>
          <li>מעלים את כל התמונות מהתיקייה "עמודים" ואת שתי תמונות הכריכה.</li>
          <li>בכל עמוד: פריסה של תמונה אחת על כל הדף, וגוררים לפי המספרים (001, 002…).</li>
          <li>בודקים את התצוגה המקדימה, מזינים את קוד הקופון, ומזמינים.</li></ol></details>
      </div>` : ''}
    <div class="foot"><button class="btn ${A.previews.length ? '' : 'primary'} wide" id="build">${A.previews.length ? 'לבנות מחדש (בחירה חדשה)' : 'בניית האלבום'}</button></div>`;
  $('#build').onclick = e => { if (!A.previews.length || confirm('לבנות את האלבום מחדש? Claude יבחר שוב את התמונות.')) startJob(id, 'build', e.target); };
}

if ('serviceWorker' in navigator) { /* no offline mode: the app lives on the home computer */ }
