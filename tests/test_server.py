import json
import os
import shutil
import time

import pytest


@pytest.fixture()
def client(tmp_path, monkeypatch, trip):
    home = tmp_path / 'home'; home.mkdir()
    (home / 'config.json').write_text(json.dumps({'albums_place': str(tmp_path / 'place'), 'access_code': '424242'}))
    monkeypatch.setenv('FAMILY_ALBUM_HOME', str(home))
    import importlib
    from album import server
    importlib.reload(server)
    from fastapi.testclient import TestClient
    c = TestClient(server.create_app())
    c.trip = trip
    return c


def wait(c, name):
    for _ in range(240):
        j = c.get(f'/api/albums/{name}/job').json()
        if j['state'] in ('done', 'error'):
            return j
        time.sleep(0.5)
    raise AssertionError('job did not finish')


def test_remote_needs_code(client):
    remote = {'cf-connecting-ip': '198.51.100.7'}
    assert client.get('/api/albums', headers=remote).status_code == 401
    page = client.get('/', headers=remote)
    assert 'קוד הגישה' in page.text and page.headers['cache-control'] == 'no-store'
    r = client.get('/login?code=000000', headers=remote, follow_redirects=False)
    assert 'bad=1' in r.headers['location']
    r = client.get('/login?code=424242', headers=remote, follow_redirects=False)
    assert r.status_code == 303 and 'fa_code=424242' in r.headers['set-cookie']
    client.cookies.set('fa_code', '424242')
    assert client.get('/api/albums', headers=remote).status_code == 200
    assert client.get('/api/connect', headers=remote).json() == {'remote': True}
    guesser = {'cf-connecting-ip': '192.0.2.99'}
    codes = [client.get(f'/login?code={k:06d}', headers=guesser, follow_redirects=False).status_code for k in range(11)]
    assert codes[:10] == [303] * 10 and codes[10] == 429
    assert client.get('/login?code=424242', headers=guesser, follow_redirects=False).status_code == 429  # locked out


def test_album_flow(client):
    client.cookies.set('fa_code', '424242')  # the test client is not 127.0.0.1
    r = client.post('/api/albums', json={'name': 'טיול/בדיקה'})
    assert r.status_code == 200
    name = r.json()['id']
    assert '/' not in name
    assert client.post('/api/albums', json={'name': 'טיול/בדיקה'}).status_code == 400  # exists
    assert client.post(f'/api/albums/{name}/scan').status_code == 400  # no photos yet
    photos = sorted(os.listdir(client.trip['photos']))
    files = [('files', (f, open(os.path.join(client.trip['photos'], f), 'rb'), 'image/jpeg')) for f in photos]
    files.append(('files', ('notes.txt', b'x', 'text/plain')))
    r = client.post(f'/api/albums/{name}/upload', files=files)
    assert r.json() == {'saved': len(photos), 'imports': len(photos)}
    assert client.post(f'/api/albums/{name}/timeline', files={'file': ('t.json', b'{"x":1}')}).status_code == 400
    tl = {'semanticSegments': [{'startTime': '2024-07-10T08:00:00Z', 'endTime': '2024-07-10T20:00:00Z',
                                'visit': {'topCandidate': {'placeLocation': {'latLng': '41.9°, 12.5°'}}}}]}
    assert client.post(f'/api/albums/{name}/timeline', files={'file': ('t.json', json.dumps(tl).encode())}).json()['visits'] == 1
    assert client.post(f'/api/albums/{name}/scan').status_code == 200
    assert client.post(f'/api/albums/{name}/scan').status_code == 409  # already running
    assert wait(client, name)['state'] == 'done'
    a = client.get(f'/api/albums/{name}').json()
    assert a['stage'] == 'scanned' and len(a['days']) == 3 and all(d['places'] for d in a['days'])
    d0 = a['days'][0]['date']
    assert client.put(f'/api/albums/{name}/story', json={'days': {d0: 'יום ראשון', 'bad': 'x'}, 'highlight_days': [d0]}).status_code == 200
    a = client.get(f'/api/albums/{name}').json()
    assert a['days'][0]['text'] == 'יום ראשון' and a['days'][0]['star']
    assert client.put(f'/api/albums/{name}/settings', json={'product': 'deluxe-30', 'cover': 'hard', 'pages': 26}).status_code == 400
    assert client.put(f'/api/albums/{name}/settings', json={'product': 'notebook', 'cover': 'premium', 'pages': 24}).status_code == 400
    r = client.put(f'/api/albums/{name}/settings', json={'product': 'deluxe-30', 'cover': 'hard', 'pages': 24, 'style': 'nordic', 'confirm': False})
    assert r.status_code == 200 and client.get(f'/api/albums/{name}').json()['brief']['confirmed'] is not True
    opts = client.get(f'/api/albums/{name}/pages').json()['options']
    assert opts and all(o['pages'] % 4 == 0 and 24 <= o['pages'] <= 140 for o in opts)
    assert client.get(f'/api/albums/{name}/thumb/1').headers['content-type'] == 'image/jpeg'
    for bad in (f'/api/albums/{name}/preview/..%2Fbrief.json', f'/api/albums/{name}/sample/..%2F..%2Fbrief.json',
                '/api/albums/..%2F..%2Fetc', '/fonts/..%2F..%2F..%2Fscripts%2Fcommon.py', '/..%2F..%2Falbum%2Fserver.py'):
        r = client.get(bad)
        assert r.status_code == 404 or '<!DOCTYPE html>' in r.text, bad  # never a work file or source code
        assert '"folders"' not in r.text and 'import' not in r.text
    assert client.get(f'/api/albums/{name}/zooma.zip').status_code == 404


def test_proxied_requests_are_never_local(client):
    """Tailscale and cloudflared connect from this very machine: only a plain localhost request skips the code."""
    from fastapi.testclient import TestClient
    from album import server
    local = TestClient(server.create_app(), base_url='http://localhost:8765', client=('127.0.0.1', 50000))
    assert local.get('/api/albums').status_code == 200
    assert local.get('/api/connect').json()['code'] == '424242'
    for headers in ({'x-forwarded-for': '100.64.0.5'}, {'host': 'pc.tail1234.ts.net'},
                    {'tailscale-funnel-request': '?1'}, {'tailscale-user-login': 'a@b.c'}, {'cf-connecting-ip': '1.2.3.4'}):
        assert local.get('/api/albums', headers=headers).status_code == 401, headers
        assert local.get('/api/connect', headers=headers).status_code == 401


def test_many_guessers_lock_remote_logins(client):
    codes = [client.get('/login?code=000000', headers={'x-forwarded-for': f'203.0.113.{i}'},
                        follow_redirects=False).status_code for i in range(31)]
    assert codes[:30] == [303] * 30 and codes[30] == 429
    # a spoofed first X-Forwarded-For entry does not dodge the per-address limit: the proxy's last entry counts
    spoof = [client.get('/login?code=000000', headers={'x-forwarded-for': f'10.0.0.{i}, 198.51.100.1'},
                        follow_redirects=False).status_code for i in range(2)]
    assert spoof == [429, 429]


def test_tailscale_address(tmp_path, monkeypatch):
    from album import server
    assert server.tailscale_url({'BackendState': 'Running', 'Self': {'DNSName': 'family-pc.tail1234.ts.net.'}}) \
        == 'https://family-pc.tail1234.ts.net'
    assert server.tailscale_url({'BackendState': 'NeedsLogin', 'Self': {'DNSName': 'x.tail1.ts.net.'}}) is None
    assert server.tailscale_url({}) is None
    log = tmp_path / 'calls.txt'
    fake = tmp_path / 'tailscale'
    fake.write_text(f'''#!/bin/sh
echo "$@" >> {log}
[ "$1" = status ] && echo '{{"BackendState":"Running","Self":{{"DNSName":"family-pc.tail1234.ts.net."}}}}'
exit 0
''')
    fake.chmod(0o755)
    monkeypatch.setenv('PATH', f'{tmp_path}:{os.environ["PATH"]}')
    assert server.start_tailscale(8765) == 'https://family-pc.tail1234.ts.net'
    assert server.start_tailscale(8765, public=True) == 'https://family-pc.tail1234.ts.net'
    assert log.read_text().split('\n')[:6] == ['status --json', 'serve reset', 'serve --bg 8765',
                                               'status --json', 'serve reset', 'funnel --bg 8765']


def test_relay_passes_the_phone_address(client):
    """Through our workers.dev relay all phones arrive from Cloudflare; the relay key unlocks the real address."""
    from album import server
    key = server.config()['relay_key']
    via = lambda ip, k=key: {'x-album-relay': k, 'x-album-ip': ip, 'cf-connecting-ip': '172.70.1.1'}
    for _ in range(10):
        client.get('/login?code=000000', headers=via('198.51.100.20'), follow_redirects=False)
    assert client.get('/login?code=000000', headers=via('198.51.100.20'), follow_redirects=False).status_code == 429
    assert client.get('/login?code=424242', headers=via('198.51.100.21'), follow_redirects=False).status_code == 303
    # with a wrong relay key the claimed address is ignored and Cloudflare's own address is counted instead
    assert client.get('/login?code=000000', headers=via('198.51.100.22', 'x' * 43), follow_redirects=False).status_code == 303
    assert server.normalize_relay('album.example.workers.dev/') == 'https://album.example.workers.dev'
    with pytest.raises(ValueError):
        server.normalize_relay('not a url')
