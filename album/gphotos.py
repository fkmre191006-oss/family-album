"""Import photos and videos the user picks in Google Photos (Google Photos Picker API).

The user picks in Google's own window (on the computer or the phone); we download the originals into a folder
of ours, WORK/../imports/<name>, never anywhere else. Google removes the GPS from these files but keeps the time
taken, so we write a Google-Takeout-style .json beside each file with that exact time; the engine's scan reads it,
and `geotag` then gives the photos their places back from the Google Maps Timeline.

One-time setup (see docs/google-setup.md): a Google Cloud project with the "Photos Picker API" enabled and an
OAuth client; its JSON goes to %USERPROFILE%\\.family-album\\client_secret.json. The login token is kept next to it,
never in the repository.

    python -m album import-gphotos --dest "D:\\Albums\\imports\\iceland" [--max 2000]
"""
import os
import re
import sys
import time
import webbrowser
from datetime import datetime, timezone

from .util import load_json, save_json

API = 'https://photospicker.googleapis.com/v1'
SCOPES = ['https://www.googleapis.com/auth/photospicker.mediaitems.readonly']
CONFIG_DIR = os.environ.get('FAMILY_ALBUM_HOME') or os.path.join(os.path.expanduser('~'), '.family-album')


# ---------------------------------------------------------------- login
def authorized_session(config_dir=CONFIG_DIR, interactive=True):
    """A requests session signed in to the user's Google account (a browser opens the first time).

    interactive=False (the server): never open a browser; fail if the saved login cannot be refreshed."""
    from google.auth.transport.requests import AuthorizedSession, Request
    from google.oauth2.credentials import Credentials
    secret = os.path.join(config_dir, 'client_secret.json')
    token = os.path.join(config_dir, 'token.json')
    if not os.path.isfile(secret):
        sys.exit(f'Missing {secret}. Follow docs/google-setup.md (once).')
    creds = Credentials.from_authorized_user_file(token, SCOPES) if os.path.isfile(token) else None
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception:
            creds = None
    if (not creds or not creds.valid) and not interactive:
        raise PermissionError('צריך להתחבר לגוגל מחדש במחשב: py run.py google-login')
    if not creds or not creds.valid:
        from google_auth_oauthlib.flow import InstalledAppFlow
        creds = InstalledAppFlow.from_client_secrets_file(secret, SCOPES).run_local_server(port=0, open_browser=True)
    os.makedirs(config_dir, exist_ok=True)
    with open(token, 'w', encoding='utf-8') as f:
        f.write(creds.to_json())
    return AuthorizedSession(creds)


# ---------------------------------------------------------------- the API
def _seconds(duration, default=5.0):
    try:
        return float(str(duration).rstrip('s'))
    except (TypeError, ValueError):
        return default


class Picker:
    def __init__(self, http):
        self.http = http  # anything with .get/.post/.delete like requests.Session, already authorized

    def _json(self, r):
        r.raise_for_status()
        return r.json() if r.content else {}

    def create(self, max_items=2000):
        return self._json(self.http.post(f'{API}/sessions', json={'pickingConfig': {'maxItemCount': str(max_items)}}))

    def get(self, sid):
        return self._json(self.http.get(f'{API}/sessions/{sid}'))

    def delete(self, sid):
        try:
            self._json(self.http.delete(f'{API}/sessions/{sid}'))
        except Exception:
            pass  # the session expires by itself anyway

    def wait(self, session, sleep=time.sleep, clock=time.monotonic, on_tick=None):
        """Poll until the user pressed Done in Google Photos. Returns the session, or None if it timed out."""
        start = clock()
        while True:
            s = self.get(session['id'])
            if s.get('mediaItemsSet'):
                return s
            pc = s.get('pollingConfig') or {}
            timeout = _seconds(pc.get('timeoutIn'), 1800)
            if timeout <= 0 or clock() - start > 3 * 3600:
                return None
            if on_tick:
                on_tick()
            sleep(min(_seconds(pc.get('pollInterval')), 30))

    def items(self, sid):
        token = None
        while True:
            params = {'sessionId': sid, 'pageSize': 100}
            if token:
                params['pageToken'] = token
            d = self._json(self.http.get(f'{API}/mediaItems', params=params))
            yield from d.get('mediaItems') or []
            token = d.get('nextPageToken')
            if not token:
                return


# ---------------------------------------------------------------- files
_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_name(name):
    return _BAD.sub('_', name or 'photo').strip(' .') or 'photo'


def sidecar(created_rfc3339, title):
    """Google-Takeout-style metadata: the engine reads photoTakenTime (UTC) from it."""
    t = datetime.fromisoformat(created_rfc3339.replace('Z', '+00:00'))
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return {'title': title, 'photoTakenTime': {'timestamp': str(int(t.timestamp()))}, 'source': 'google-photos-picker'}


def download_all(picker, http, sid, dest, log=print):
    """Download every picked item into `dest`. Already-downloaded items (by Google id) are skipped, so it resumes."""
    os.makedirs(dest, exist_ok=True)
    man_path = os.path.join(dest, '.manifest.json')
    manifest = load_json(man_path) if os.path.isfile(man_path) else {}
    used = {v['file'].lower() for v in manifest.values()}
    got = skipped = failed = 0
    for it in picker.items(sid):
        if it['id'] in manifest and os.path.isfile(os.path.join(dest, manifest[it['id']]['file'])):
            skipped += 1
            continue
        mf = it.get('mediaFile') or {}
        is_video = it.get('type') == 'VIDEO'
        if is_video:
            status = ((mf.get('mediaFileMetadata') or {}).get('videoMetadata') or {}).get('processingStatus')
            if status not in (None, 'READY'):
                log(f"  skipped a video still being processed by Google: {mf.get('filename')}")
                failed += 1
                continue
        name = safe_name(mf.get('filename'))
        stem, ext = os.path.splitext(name)
        n = 1
        while name.lower() in used:  # two phones can both have IMG_0001.JPG
            n += 1
            name = f'{stem}_{n}{ext}'
        url = mf['baseUrl'] + ('=dv' if is_video else '=d')
        try:
            r = http.get(url, stream=True, timeout=120)
            r.raise_for_status()
            tmp = os.path.join(dest, name + '.part')
            with open(tmp, 'wb') as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
            os.replace(tmp, os.path.join(dest, name))
        except Exception as e:
            log(f'  failed: {name}: {e}')
            failed += 1
            continue
        if it.get('createTime'):
            save_json(os.path.join(dest, name + '.json'), sidecar(it['createTime'], name))
        used.add(name.lower())
        manifest[it['id']] = {'file': name, 'createTime': it.get('createTime'), 'type': it.get('type')}
        got += 1
        if got % 25 == 0:
            save_json(man_path, manifest)
            log(f'  {got} downloaded…')
    save_json(man_path, manifest)
    return {'downloaded': got, 'skipped': skipped, 'failed': failed, 'total': len(manifest)}


def main(a):
    http = authorized_session()
    picker = Picker(http)
    s = picker.create(a.max)
    uri = s['pickerUri']
    print('Pick the photos in Google Photos, then press Done there.')
    print(f'Link (open it on the phone or here): {uri}')
    if not a.no_browser:
        webbrowser.open(uri)
    sid = s['id']
    s = picker.wait(s, on_tick=lambda: print('.', end='', flush=True))
    print()
    if not s:
        picker.delete(sid)
        sys.exit('Nothing was picked in time. Run again to start a new pick.')
    try:
        st = download_all(picker, http, s['id'], a.dest)
    finally:
        picker.delete(s['id'])
    print(f"Done: {st['downloaded']} new, {st['skipped']} already here, {st['failed']} failed. Folder: {a.dest}")
