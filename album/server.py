"""The family's album app: a small web server on the home computer, opened from the phone.

    py run.py serve [--phone | --tailscale [--public] | --tunnel] [--port 8765]

The photos and the work stay on this computer. From the phone it is reached at a fixed Tailscale address
(--tailscale: only your own devices; with --public, any phone) or through a Cloudflare quick tunnel (--tunnel, a new
link each time), and protected by an access code; on the computer itself, http://localhost:8765 opens without one.
"""
import glob
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import zipfile
from datetime import datetime

from .util import ENGINE, SCRIPTS, load_json, save_json, wpath

CONFIG_DIR = os.environ.get('FAMILY_ALBUM_HOME') or os.path.join(os.path.expanduser('~'), '.family-album')
CONFIG = os.path.join(CONFIG_DIR, 'config.json')
WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web')
ALBUMS = 'אלבומים'
WORKDIR = 'קבצי עבודה'
IMPORTS = 'תמונות'
STYLE_NAMES = {'nordic': 'נורדי', 'minimal': 'מינימלי', 'classic': 'קלאסי', 'scrapbook': 'סקראפבוק', 'kids': 'ילדים',
               'vintage': 'וינטג׳', 'colourful': 'צבעוני', 'bold': 'נועז', 'newspaper': 'עיתון', 'swiss': 'שוויצרי',
               'mosaic': 'פסיפס', 'night': 'לילה', 'pastel': 'פסטל', 'retro': 'רטרו', 'natural': 'טבעי'}


# ---------------------------------------------------------------- config
def config():
    c = load_json(CONFIG) if os.path.isfile(CONFIG) else {}
    changed = False
    if not c.get('access_code'):
        c['access_code'] = f'{secrets.randbelow(10 ** 6):06d}'
        changed = True
    if not c.get('relay_key'):
        c['relay_key'] = secrets.token_urlsafe(32)  # proves to the workers.dev relay that this is the family's computer
        changed = True
    if not c.get('albums_place'):
        c['albums_place'] = os.path.join(os.path.expanduser('~'), 'Pictures')
        changed = True
    if changed:
        save_json(CONFIG, c)
    return c


def albums_root():
    return os.path.join(config()['albums_place'], ALBUMS)


def book_dir(name):
    if not name or '/' in name or '\\' in name or name.startswith('.') or name == IMPORTS:
        raise ValueError('bad album name')
    return os.path.join(albums_root(), name)


def work_of(name):
    return os.path.join(book_dir(name), WORKDIR)


def safe_folder_name(s):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', ' ', s).strip(' .')
    return re.sub(r'\s+', ' ', s)[:60]


# ---------------------------------------------------------------- engine calls
def engine(step, *args, log=None):
    """Runs an engine script, streaming its lines into `log`. Returns (returncode, output)."""
    env = dict(os.environ, REGA_NO_OPEN='1', PYTHONIOENCODING='utf-8')
    p = subprocess.Popen([sys.executable, os.path.join(SCRIPTS, step + '.py'), *args], stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', env=env)
    out = []
    for line in p.stdout:
        out.append(line.rstrip())
        if log:
            log(line.rstrip())
    p.wait()
    return p.returncode, '\n'.join(out)


# ---------------------------------------------------------------- background jobs
class Jobs:
    def __init__(self):
        self.jobs, self.lock = {}, threading.Lock()

    def get(self, album):
        return self.jobs.get(album) or {'state': 'idle'}

    def start(self, album, kind, fn):
        with self.lock:
            if self.get(album).get('state') == 'running':
                raise RuntimeError('busy')
            job = {'state': 'running', 'kind': kind, 'step': '', 'log': [], 'started': time.time(), 'result': None}
            self.jobs[album] = job

        def log(line):
            job['log'] = (job['log'] + [line])[-200:]

        def step(text):
            job['step'] = text
            log('▸ ' + text)

        def run():
            try:
                job['result'] = fn(log, step)
                job['state'] = 'done'
            except Exception as e:  # shown to the user, with the details in the log
                log(traceback.format_exc()[-3000:])
                job['state'], job['error'] = 'error', str(e)[:500]
            job['ended'] = time.time()
        threading.Thread(target=run, daemon=True).start()
        return job


JOBS = Jobs()


# ---------------------------------------------------------------- album state
def stage_of(work):
    brief = load_json(wpath(work, 'brief.json')) if os.path.isfile(wpath(work, 'brief.json')) else {}
    has = lambda f: os.path.isfile(wpath(work, f))  # noqa: E731
    zooma = os.path.join(os.path.dirname(work), 'לזומה', 'zooma.json')
    if os.path.isfile(zooma):
        return 'ready'
    if has('book.pdf'):
        return 'built'
    if brief.get('confirmed'):
        return 'designed'
    if has('groups.json'):
        return 'scanned'
    return 'new'


def count_imports(name):
    d = os.path.join(book_dir(name), IMPORTS)
    if not os.path.isdir(d):
        return 0
    return sum(1 for f in os.listdir(d) if not f.startswith('.') and not f.endswith(('.json', '.part')))


def album_summary(name):
    work = work_of(name)
    brief = load_json(wpath(work, 'brief.json'))
    cover = None
    if os.path.isfile(wpath(work, 'selection.json')):
        cover = load_json(wpath(work, 'selection.json')).get('cover')
    return {'id': name, 'name': name, 'title': (brief.get('book') or {}).get('title') or name, 'stage': stage_of(work),
            'imports': count_imports(name), 'cover': cover, 'job': {k: v for k, v in JOBS.get(name).items() if k != 'log'}}


def days_view(work):
    """The days for the phone: date, places, counts, a few thumbnails, the family's words, the route."""
    if not os.path.isfile(wpath(work, 'groups.json')):
        return []
    groups = load_json(wpath(work, 'groups.json'))
    scan = {i['id']: i for i in load_json(wpath(work, 'scan.json'))['items']}
    story = (load_json(wpath(work, 'brief.json')).get('story') or {})
    out = []
    for d in groups['days']:
        ids = [i for i in d['ids'] if i in scan and scan[i]['kind'] == 'photo']
        best = sorted(ids, key=lambda i: -(scan[i].get('score') or 0))[:6]
        best.sort(key=lambda i: scan[i]['taken'])
        out.append({'date': d['key'], 'n': d['n'], 'weekday': d.get('weekday'), 'count': d['count'],
                    'candidates': d.get('candidates'),
                    'places': [{'name': p['name'], 'lat': p['lat'], 'lon': p['lon'], 'count': p['count']} for p in d.get('places', [])],
                    'track': d.get('track') or [], 'thumbs': best,
                    'text': (story.get('days') or {}).get(d['key'], ''),
                    'star': d['key'] in (story.get('highlight_days') or []),
                    'skip': d['key'] in (story.get('skip_days') or [])})
    return out


def page_options(work):
    from .zooma import COVERS, PRODUCTS
    brief = load_json(wpath(work, 'brief.json'))
    pr = brief.get('print') or {}
    lo, hi = COVERS.get(pr.get('cover', 'hard'), COVERS['hard'])[1:]
    code, out = engine('brief', '--work', work, '--options')
    opts = []
    for m in re.finditer(r'^\s+(\d+) pages\s+~(\d+) photos.*?(compact|standard|rich)( \(recommended\))?', out, re.M):
        pages = min(hi, max(lo, -(-int(m.group(1)) // 4) * 4))
        if pages not in [o['pages'] for o in opts]:
            opts.append({'pages': pages, 'photos': int(m.group(2)), 'kind': m.group(3), 'recommended': bool(m.group(4))})
    if not opts:
        opts = [{'pages': 24, 'photos': 0, 'kind': 'standard', 'recommended': True}]
    return opts


# ---------------------------------------------------------------- the steps
def create_album(name):
    name = safe_folder_name(name)
    if not name:
        raise ValueError('צריך שם לאלבום')
    if os.path.isdir(book_dir(name)):
        raise ValueError('כבר יש אלבום בשם הזה')
    imports = os.path.join(book_dir(name), IMPORTS)
    os.makedirs(imports)
    code, out = engine('brief', '--init', imports, '--albums', config()['albums_place'], '--name', name, '--lang', 'he')
    if code or not os.path.isfile(wpath(work_of(name), 'brief.json')):
        shutil.rmtree(book_dir(name), ignore_errors=True)
        raise RuntimeError(out[-500:])
    brief = load_json(wpath(work_of(name), 'brief.json'))
    brief['book'] = dict(brief.get('book') or {}, title=name, lang='he', kind='trip', chapters='day')
    save_json(wpath(work_of(name), 'brief.json'), brief)
    return name


def scan_job(name):
    def fn(log, step):
        work = work_of(name)
        brief = load_json(wpath(work, 'brief.json'))
        folders = [f for f in brief.get('folders', []) if os.path.isdir(f)]
        step('סורק את התמונות')
        code, _ = engine('scan', *folders, '--work', work, log=log)
        if code:
            raise RuntimeError('הסריקה נכשלה')
        tls = sorted(glob.glob(os.path.join(work, 'timeline', '*.json')))
        geo = None
        if tls:
            step('מחזיר מיקומים מציר הזמן')
            from .geotag import geotag
            geo = geotag(work, tls)
            log(f"places from the timeline: {geo['tagged']}")
        step('מחלק לימים ולמקומות')
        code, _ = engine('group', '--work', work, '--geocode', '--lang', 'he', log=log)
        if code:
            code, _ = engine('group', '--work', work, log=log)  # no network for place names: carry on without them
        if code:
            raise RuntimeError('החלוקה לימים נכשלה')
        return {'geo': geo}
    return JOBS.start(name, 'scan', fn)


def gphotos_job(name):
    from . import gphotos
    token = os.path.join(gphotos.CONFIG_DIR, 'token.json')
    if not os.path.isfile(token):
        raise PermissionError('צריך להתחבר לגוגל פעם אחת במחשב: py run.py google-login')
    http = gphotos.authorized_session(interactive=False)
    picker = gphotos.Picker(http)
    session = picker.create()

    def fn(log, step):
        step('מחכה שתבחרו תמונות ב־Google Photos')
        s = picker.wait(session)
        if not s:
            picker.delete(session['id'])
            raise RuntimeError('לא נבחרו תמונות בזמן')
        step('מוריד את התמונות')
        try:
            st = gphotos.download_all(picker, http, s['id'], os.path.join(book_dir(name), IMPORTS), log=log,
                                      progress=lambda done, total: JOBS.get(name).update(step=f'מוריד תמונות: {done} מתוך {total}'))
        finally:
            picker.delete(session['id'])
        log(f"downloaded {st['downloaded']}, failed {st['failed']}")
        return st
    JOBS.start(name, 'gphotos', fn)
    return session['pickerUri'] + '/autoclose'


def save_settings(name, s):
    from .zooma import COVERS, PRODUCTS, engine_format
    work = work_of(name)
    brief = load_json(wpath(work, 'brief.json'))
    product = s.get('product') or (brief.get('print') or {}).get('product') or 'deluxe-30'
    cover = s.get('cover') or (brief.get('print') or {}).get('cover') or 'hard'
    if product not in PRODUCTS or cover not in COVERS or cover not in PRODUCTS[product][3]:
        raise ValueError('המוצר או הכריכה לא קיימים בזומה')
    lo, hi = COVERS[cover][1:]
    pages = int(s.get('pages') or (brief.get('format') or {}).get('pages') or lo)
    if not lo <= pages <= hi or pages % 4:
        raise ValueError(f'מספר עמודים: {lo}–{hi}, בכפולות של 4')
    style = s.get('style') or (brief.get('design') or {}).get('style') or 'nordic'
    if style not in STYLE_NAMES:
        raise ValueError('סגנון לא מוכר')
    brief['print'] = {'printer': 'other', 'name': 'Zooma', 'product': product, 'cover': cover}
    brief['format'] = dict(engine_format(product), pages=pages, min_pages=lo, max_pages=hi)
    brief['design'] = {'structure': s.get('structure') or 'journal', 'style': style, 'palette': 'style',
                       'elements': {'route_map': True, 'illustrations': True, 'badges': True, 'callouts': False, 'qr': False},
                       'logo': None}
    book = brief.get('book') or {}
    book.update(title=(s.get('title') or book.get('title') or name).strip()[:40], lang='he')
    book.setdefault('kind', 'trip'); book.setdefault('chapters', 'day')
    brief['book'] = book
    brief.setdefault('scope', {'from': None, 'to': None, 'days': None, 'places': None, 'topic': None})
    if s.get('confirm', True):
        brief['confirmed'] = True
    save_json(wpath(work, 'brief.json'), brief)
    engine('group', '--work', work)  # quotas for the new page count
    return brief


def build_job(name):
    def fn(log, step):
        from . import ai_select, zooma
        work = work_of(name)
        brief = load_json(wpath(work, 'brief.json'))
        if not brief.get('confirmed'):
            raise RuntimeError('קודם בוחרים גודל ועיצוב')
        step('Claude בוחר את התמונות וכותב כותרות')
        r = ai_select.select(work, log=log)
        step('מעמד ומכין PDF')
        code, _ = engine('render', '--work', work, log=log)
        if code:
            raise RuntimeError('יצירת ה־PDF נכשלה')
        step('בודק כל עמוד')
        code, out = engine('check', '--work', work, '--previews', log=log)
        step('מכין קבצים לזומה')
        pr = brief['print']
        _, info = zooma.export(work, pr['product'], pr.get('cover', 'hard'))
        engine('deliver', '--work', work, log=log)
        return {'select': r, 'check_ok': 'Ready for the printer' in out, 'zooma': info}
    return JOBS.start(name, 'build', fn)


def styles_job(name):
    def fn(log, step):
        step('מכין דוגמאות של הסגנונות על התמונות שלכם')
        work = work_of(name)
        before = time.time()
        code, out = engine('sample', '--work', work, '--gallery', '--no-open', log=log)
        if code:  # no moment with 3 good photos: give it the strongest photos of the trip instead
            bad = {'dup', 'blur', 'dark', 'copy', 'screenshot', 'small', 'error', 'whatsapp', 'undated', 'live'}
            items = [i for i in load_json(wpath(work, 'scan.json'))['items']
                     if i['kind'] == 'photo' and not set(i.get('flags', [])) & bad]
            best = [i['id'] for i in sorted(items, key=lambda i: -(i.get('score') or 0))[:7]]
            if len(best) >= 3:
                code, out = engine('sample', '--work', work, '--gallery', '--no-open', '--cover', str(best[0]),
                                   '--photos', ','.join(map(str, best[1:])), log=log)
        pngs = [p for p in glob.glob(os.path.join(work, 'samples', '*.png')) if os.path.getmtime(p) >= before - 1]
        if code or not pngs:
            raise RuntimeError('לא הצלחתי להכין דוגמאות: ' + (out.strip().splitlines() or [''])[-1][:200])
        return {'image': os.path.basename(max(pngs, key=os.path.getmtime))}
    return JOBS.start(name, 'styles', fn)


def zooma_zip(name):
    folder = os.path.join(book_dir(name), 'לזומה')
    if not os.path.isdir(folder):
        raise FileNotFoundError
    fd, path = tempfile.mkstemp(suffix='.zip')
    os.close(fd)
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_STORED) as z:  # JPGs don't compress
        for root, _, files in os.walk(folder):
            for f in sorted(files):
                full = os.path.join(root, f)
                z.write(full, os.path.relpath(full, folder))
    return path


# ---------------------------------------------------------------- the web app
def create_app():
    from fastapi import Body, FastAPI, File, HTTPException, Request, UploadFile
    from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
    from starlette.background import BackgroundTask

    app = FastAPI(title='Family Album', docs_url=None, redoc_url=None)

    FORWARDED = ('x-album-relay', 'cf-connecting-ip', 'x-forwarded-for', 'x-forwarded-host', 'forwarded', 'tailscale-funnel-request', 'tailscale-user-login')

    def is_local(req):
        # Cloudflare and Tailscale both reach this server from this machine too, so loopback alone proves nothing:
        # a request is local only if it names localhost itself and no proxy forwarded it
        host = req.headers.get('host', '').rsplit(':', 1)[0].strip('[]').lower()
        return (bool(req.client) and req.client.host in ('127.0.0.1', '::1') and host in ('localhost', '127.0.0.1', '::1')
                and not any(h in req.headers for h in FORWARDED))

    def client_ip(req):
        relay = req.headers.get('x-album-relay')
        if relay and secrets.compare_digest(relay, config()['relay_key']) and req.headers.get('x-album-ip'):
            return req.headers['x-album-ip']  # through our own relay, which passes on the phone's address
        if req.headers.get('cf-connecting-ip'):
            return req.headers['cf-connecting-ip']
        xff = [x.strip() for x in req.headers.get('x-forwarded-for', '').split(',') if x.strip()]
        return xff[-1] if xff else (req.client.host if req.client else '?')  # the proxy appends the real address last

    @app.middleware('http')
    async def guard(req: Request, call_next):
        path = req.url.path
        if path in ('/login', '/manifest.json', '/icon.svg', '/fonts.css') or path.startswith('/fonts/') or is_local(req):
            return await call_next(req)
        if secrets.compare_digest(req.cookies.get('fa_code', ''), config()['access_code']):
            return await call_next(req)
        if path.startswith('/api/'):
            return JSONResponse({'error': 'צריך קוד גישה'}, status_code=401)
        return FileResponse(os.path.join(WEB, 'login.html'), headers={'Cache-Control': 'no-store'})

    fails = {}  # ip -> [count, first failure time]: 10 wrong codes lock that address for 15 minutes
    total = [0, time.time()]  # 30 wrong codes from anywhere in an hour lock remote logins for the rest of that hour

    @app.get('/login')
    def login(req: Request, code: str = ''):
        ip = client_ip(req)
        n, t0 = fails.get(ip, [0, time.time()])
        if time.time() - t0 > 900:
            n, t0 = 0, time.time()
        if time.time() - total[1] > 3600:
            total[:] = [0, time.time()]
        if n >= 10 or (total[0] >= 30 and not is_local(req)):
            return JSONResponse({'error': 'יותר מדי ניסיונות. נסו שוב מאוחר יותר.'}, status_code=429)
        if not secrets.compare_digest(code.strip(), config()['access_code']):
            fails[ip] = [n + 1, t0]
            total[0] += 1
            return RedirectResponse('/?bad=1', status_code=303)
        fails.pop(ip, None)
        r = RedirectResponse('/', status_code=303, headers={'Cache-Control': 'no-store'})
        r.set_cookie('fa_code', code.strip(), max_age=180 * 86400, httponly=True, samesite='lax', secure=False)
        return r

    def err(e):
        if isinstance(e, HTTPException):
            raise e
        if isinstance(e, RuntimeError) and str(e) == 'busy':
            raise HTTPException(409, 'יש פעולה שרצה כרגע באלבום הזה')
        if isinstance(e, PermissionError):
            raise HTTPException(412, str(e))
        if isinstance(e, (ValueError, RuntimeError)):
            raise HTTPException(400, str(e))
        if isinstance(e, FileNotFoundError):
            raise HTTPException(404, 'לא נמצא')
        raise e

    def need(name):
        try:
            if not os.path.isfile(wpath(work_of(name), 'brief.json')):
                raise HTTPException(404, 'אין אלבום כזה')
        except ValueError:
            raise HTTPException(404, 'אין אלבום כזה')
        return work_of(name)

    @app.get('/api/albums')
    def albums():
        root = albums_root()
        out = []
        if os.path.isdir(root):
            for n in sorted(os.listdir(root), key=lambda n: -os.path.getmtime(os.path.join(root, n))):
                if os.path.isfile(os.path.join(root, n, WORKDIR, 'brief.json')):
                    out.append(album_summary(n))
        return {'albums': out, 'place': config()['albums_place']}

    @app.post('/api/albums')
    def new_album(body: dict = Body(...)):
        try:
            return album_summary(create_album(body.get('name', '')))
        except Exception as e:
            err(e)

    @app.get('/api/albums/{name}')
    def album(name: str):
        work = need(name)
        brief = load_json(wpath(work, 'brief.json'))
        d = album_summary(name)
        d.update(days=days_view(work), brief={k: brief.get(k) for k in ('book', 'print', 'format', 'design', 'story', 'confirmed')},
                 timelines=[os.path.basename(p) for p in glob.glob(os.path.join(work, 'timeline', '*.json'))],
                 previews=sorted(os.path.basename(p) for p in glob.glob(os.path.join(work, 'previews', 'spread-*.png'))),
                 zooma=load_json(os.path.join(book_dir(name), 'לזומה', 'zooma.json')) if d['stage'] == 'ready' else None)
        return d

    @app.get('/api/albums/{name}/job')
    def job(name: str):
        need(name)
        j = JOBS.get(name)
        return dict(j, log=j.get('log', [])[-30:])

    @app.post('/api/albums/{name}/upload')
    async def upload(name: str, files: list[UploadFile] = File(...)):
        need(name)
        dest = os.path.join(book_dir(name), IMPORTS)
        n = 0
        for f in files:
            fn = safe_folder_name(os.path.basename(f.filename or 'photo.jpg')) or 'photo.jpg'
            stem, ext = os.path.splitext(fn)
            if ext.lower() not in ('.jpg', '.jpeg', '.png', '.heic', '.heif', '.webp', '.mp4', '.mov'):
                continue
            k, target = 1, os.path.join(dest, fn)
            while os.path.exists(target):
                k += 1
                target = os.path.join(dest, f'{stem}_{k}{ext}')
            with open(target, 'wb') as out:
                shutil.copyfileobj(f.file, out, 1 << 20)
            n += 1
        return {'saved': n, 'imports': count_imports(name)}

    @app.post('/api/albums/{name}/timeline')
    async def timeline(name: str, file: UploadFile = File(...)):
        work = need(name)
        from .timeline import Timeline
        raw = await file.read()
        try:
            tl = Timeline(); tl.add(json.loads(raw.decode('utf-8-sig'))); tl.finish()
        except Exception:
            raise HTTPException(400, 'זה לא קובץ ציר זמן של Google Maps')
        os.makedirs(os.path.join(work, 'timeline'), exist_ok=True)
        fn = datetime.now().strftime('%Y%m%d-%H%M%S') + '.json'
        with open(os.path.join(work, 'timeline', fn), 'wb') as f:
            f.write(raw)
        span = tl.span()
        return {'file': fn, 'points': len(tl.points), 'visits': len(tl.visits),
                'from': span[0].date().isoformat() if span else None, 'to': span[1].date().isoformat() if span else None}

    @app.post('/api/albums/{name}/gphotos')
    def gphotos_start(name: str):
        need(name)
        try:
            return {'pickerUri': gphotos_job(name)}
        except Exception as e:
            err(e)

    @app.post('/api/albums/{name}/scan')
    def scan(name: str):
        need(name)
        if not count_imports(name) and len(load_json(wpath(work_of(name), 'brief.json')).get('folders', [])) <= 1:
            raise HTTPException(400, 'עוד אין תמונות באלבום')
        try:
            scan_job(name)
            return {'ok': True}
        except Exception as e:
            err(e)

    @app.put('/api/albums/{name}/story')
    def story(name: str, body: dict = Body(...)):
        work = need(name)
        brief = load_json(wpath(work, 'brief.json'))
        st = brief.get('story') or {}
        days = dict(st.get('days') or {})
        for k, v in (body.get('days') or {}).items():
            if re.match(r'^\d{4}-\d{2}-\d{2}$', k):
                v = str(v).strip()[:1000]
                days.pop(k, None) if not v else days.__setitem__(k, v)
        st['days'] = days
        for key in ('highlight_days', 'skip_days'):
            if key in body:
                st[key] = [d for d in body[key] if re.match(r'^\d{4}-\d{2}-\d{2}$', str(d))]
        for key in ('best',):
            if key in body:
                st[key] = str(body[key]).strip()[:80] or None
        if 'people' in body:
            st['people'] = [{'name': str(p.get('name', ''))[:40], 'looks': str(p.get('looks', ''))[:200]}
                            for p in body['people'] if p.get('name')]
        st.setdefault('moments', [])
        brief['story'] = st
        skip = set(st.get('skip_days') or [])
        brief['scope'] = dict(brief.get('scope') or {}, days=None)
        if skip and os.path.isfile(wpath(work, 'groups.json')):
            keep = [d['key'] for d in load_json(wpath(work, 'groups.json'))['days'] if d['key'] not in skip]
            brief['scope']['days'] = keep or None
        save_json(wpath(work, 'brief.json'), brief)
        return {'ok': True}

    @app.get('/api/zooma-products')
    def products():
        from .zooma import COVERS, PRODUCTS, RECOMMENDED
        return {'products': [{'key': k, 'name': v[0], 'w': v[1], 'h': v[2], 'covers': list(v[3]), 'recommended': k in RECOMMENDED}
                             for k, v in PRODUCTS.items()],
                'covers': {k: {'name': v[0], 'min': v[1], 'max': v[2]} for k, v in COVERS.items()},
                'styles': [{'key': k, 'name': v} for k, v in STYLE_NAMES.items()]}

    @app.get('/api/albums/{name}/pages')
    def pages(name: str):
        return {'options': page_options(need(name))}

    @app.put('/api/albums/{name}/settings')
    def settings(name: str, body: dict = Body(...)):
        need(name)
        try:
            b = save_settings(name, body)
            return {'ok': True, 'format': b['format'], 'print': b['print'], 'design': b['design']}
        except Exception as e:
            err(e)

    @app.post('/api/albums/{name}/styles')
    def styles(name: str):
        need(name)
        try:
            styles_job(name)
            return {'ok': True}
        except Exception as e:
            err(e)

    @app.post('/api/albums/{name}/build')
    def build(name: str):
        need(name)
        try:
            build_job(name)
            return {'ok': True}
        except Exception as e:
            err(e)

    def send(path, media=None):
        if not os.path.isfile(path):
            raise HTTPException(404, 'לא נמצא')
        return FileResponse(path, media_type=media, headers={'Cache-Control': 'private, max-age=300'})

    @app.get('/api/albums/{name}/thumb/{pid}')
    def thumb(name: str, pid: int):
        work = need(name)
        for it in load_json(wpath(work, 'scan.json'))['items']:
            if it['id'] == pid and it.get('thumb'):
                return send(it['thumb'], 'image/jpeg')
        raise HTTPException(404, 'לא נמצא')

    @app.get('/api/albums/{name}/preview/{fn}')
    def preview(name: str, fn: str):
        if not re.match(r'^spread-\d+\.png$', fn):
            raise HTTPException(404)
        return send(os.path.join(need(name), 'previews', fn), 'image/png')

    @app.get('/api/albums/{name}/sample/{fn}')
    def sample(name: str, fn: str):
        if not re.match(r'^[\w.-]+\.png$', fn):
            raise HTTPException(404)
        return send(os.path.join(need(name), 'samples', fn), 'image/png')

    @app.get('/api/albums/{name}/zooma.zip')
    def download(name: str):
        need(name)
        try:
            path = zooma_zip(name)
        except FileNotFoundError:
            raise HTTPException(404, 'עוד אין קבצים לזומה')
        from urllib.parse import quote
        return FileResponse(path, media_type='application/zip', background=BackgroundTask(os.remove, path),
                            headers={'Content-Disposition': f"attachment; filename=\"album-zooma.zip\"; filename*=UTF-8''{quote(name)}-zooma.zip"})

    @app.get('/api/connect')
    def connect(req: Request):
        if not is_local(req):
            return {'remote': True}
        c = config()
        url = c.get('public_url')
        qr = None
        if url:
            import segno
            qr = segno.make(f"{url}/login?code={c['access_code']}", error='m').svg_inline(scale=5)
        return {'url': url, 'code': c['access_code'], 'qr': qr, 'place': c['albums_place']}

    @app.get('/fonts/{fn}')
    def fonts(fn: str):
        if not re.match(r'^[\w-]+\.ttf$', fn):
            raise HTTPException(404)
        return send(os.path.join(ENGINE, 'assets', 'fonts', fn), 'font/ttf')

    @app.get('/manifest.json')
    def manifest():
        return send(os.path.join(WEB, 'manifest.json'), 'application/manifest+json')

    @app.get('/{path:path}')
    def static(path: str):
        f = os.path.normpath(os.path.join(WEB, path or 'index.html'))
        if not f.startswith(WEB) or not os.path.isfile(f):
            f = os.path.join(WEB, 'index.html')
        return FileResponse(f, headers={'Cache-Control': 'no-store' if f.endswith('.html') else 'no-cache'})

    return app


# ---------------------------------------------------------------- serving
def tailscale_exe():
    exe = shutil.which('tailscale')
    if not exe and os.name == 'nt':
        guess = os.path.join(os.environ.get('ProgramFiles', r'C:\Program Files'), 'Tailscale', 'tailscale.exe')
        exe = guess if os.path.isfile(guess) else None
    return exe


def tailscale_url(status):
    """The fixed https address of this computer, from `tailscale status --json`, or None while logged out."""
    if (status or {}).get('BackendState') != 'Running':
        return None
    name = ((status.get('Self') or {}).get('DNSName') or '').rstrip('.')
    return f'https://{name}' if name.endswith('.ts.net') else None


def start_tailscale(port, public=False):
    """Serves this app at https://<computer>.<tailnet>.ts.net, a fixed address; returns it, or None.

    Private (the default): only devices signed in to your Tailscale network can open it.
    public=True uses Tailscale Funnel instead: any phone can open it, and the access code is what protects it."""
    exe = tailscale_exe()
    if not exe:
        print('Tailscale is not installed: winget install --id Tailscale.Tailscale  (then sign in once)')
        return None
    try:
        st = json.loads(subprocess.run([exe, 'status', '--json'], capture_output=True, text=True, timeout=20).stdout or '{}')
    except (OSError, ValueError, subprocess.TimeoutExpired):
        st = {}
    url = tailscale_url(st)
    if not url:
        print('Tailscale is not signed in. Open Tailscale from the taskbar, sign in, then run start.bat again.')
        return None
    # the first time, Tailscale may print a link to approve HTTPS (or Funnel) for this computer and wait for it:
    # its output goes straight to this window so that link can be seen and opened
    subprocess.run([exe, 'serve', 'reset'], capture_output=True, timeout=30)
    try:
        r = subprocess.run([exe, 'funnel' if public else 'serve', '--bg', str(port)], timeout=300)
    except subprocess.TimeoutExpired:
        r = None
    if not r or r.returncode != 0:
        print('  Tailscale could not serve the app. The app still works on this computer.')
        return None
    return url


def normalize_relay(url):
    url = url.strip().rstrip('/')
    if not url.startswith('https://'):
        url = 'https://' + url.removeprefix('http://')
    if not re.match(r'^https://[a-z0-9.-]+\.[a-z]{2,}$', url):
        raise ValueError(f'not a web address: {url}')
    return url


def register_relay(relay, tunnel_url, key):
    """Tells the fixed workers.dev relay where this computer is now. Returns an error message, or None."""
    import urllib.error
    import urllib.request
    req = urllib.request.Request(relay + '/__relay/register', method='POST',
                                 data=json.dumps({'url': tunnel_url, 'key': key}).encode(),
                                 headers={'content-type': 'application/json', 'user-agent': 'family-album'})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return None if json.load(r).get('ok') else 'unexpected answer'
        except urllib.error.HTTPError as e:
            if e.code == 403:
                return 'the relay belongs to another computer (its D1 table "relay" must be cleared to move it)'
            err = f'HTTP {e.code}'
        except (OSError, ValueError) as e:
            err = str(e)
        time.sleep(2 + attempt * 3)
    return err


def start_tunnel(port, tries=2):
    """Starts a Cloudflare quick tunnel to this server; returns its https URL, or None."""
    import queue
    exe = shutil.which('cloudflared')
    if not exe:
        print('cloudflared is not installed: the app opens only on this computer.')
        print('  Install it once: winget install --id Cloudflare.cloudflared')
        return None
    for attempt in range(tries):
        p = subprocess.Popen([exe, 'tunnel', '--no-autoupdate', '--url', f'http://127.0.0.1:{port}'],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
        lines = queue.Queue()
        threading.Thread(target=lambda: [lines.put(l) for l in p.stdout], daemon=True).start()  # also keeps it drained
        deadline = time.time() + 40
        while time.time() < deadline and p.poll() is None:
            try:
                m = re.search(r'https://[a-z0-9-]+\.trycloudflare\.com', lines.get(timeout=1))
            except queue.Empty:
                continue
            if m:
                return m.group(0)
        p.kill()
        print('  The phone link could not be made' + (', trying again…' if attempt + 1 < tries else '.'))
    print('  The app still works on this computer. Restart start.bat later to get a phone link.')
    return None


def main(a):
    import uvicorn
    c = config()
    import socket
    with socket.socket() as probe:
        if probe.connect_ex((a.host, a.port)) == 0:
            print(f'\n  The app is already running in another window (port {a.port} is taken).')
            print('  Close the other Family Album window first, or open http://localhost:%d' % a.port)
            return 1
    url = None
    relay = c.get('relay')
    if a.tailscale or (a.phone and not relay and tailscale_exe()):
        url = start_tailscale(a.port, public=a.public)
        if not url and a.phone:
            print('  Using a temporary Cloudflare link for now.')
    if not url and (a.tunnel or a.phone):
        url = start_tunnel(a.port)
        if url and relay:
            problem = register_relay(relay, url, c['relay_key'])
            if problem:
                print(f'  The fixed address {relay} could not be updated: {problem}')
                print('  For now use the temporary link below.')
            else:
                url = relay
    c['public_url'] = url
    save_json(CONFIG, c)
    print(f'\n  Family Album · on this computer: http://localhost:{a.port}')
    if url:
        print(f'  From the phone: {url}   access code: {c["access_code"]}')
        try:
            import segno
            segno.make(f"{url}/login?code={c['access_code']}", error='m').terminal(compact=True)
        except Exception:
            pass
    print(f'  Albums folder: {albums_root()}\n')
    uvicorn.run(create_app(), host=a.host, port=a.port, log_level='warning')
