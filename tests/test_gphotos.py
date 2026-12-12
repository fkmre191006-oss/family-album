import json
import os

from album.gphotos import Picker, download_all, sidecar


class Resp:
    def __init__(self, data=None, body=b''):
        self.data, self.content = data, (json.dumps(data).encode() if data is not None else body)

    def raise_for_status(self):
        pass

    def json(self):
        return self.data

    def iter_content(self, n):
        yield self.content


class FakeHttp:
    def __init__(self):
        self.polls = 0
        self.deleted = []

    def post(self, url, json=None):
        return Resp({'id': 's1', 'pickerUri': 'https://photos.google.com/picker/s1', 'mediaItemsSet': False})

    def get(self, url, params=None, stream=False, timeout=None):
        if url.endswith('/sessions/s1'):
            self.polls += 1
            return Resp({'id': 's1', 'mediaItemsSet': self.polls >= 3, 'pollingConfig': {'pollInterval': '0.01s', 'timeoutIn': '600s'}})
        if url.endswith('/mediaItems'):
            if not params.get('pageToken'):
                return Resp({'mediaItems': [
                    {'id': 'A', 'type': 'PHOTO', 'createTime': '2024-07-01T09:15:00Z',
                     'mediaFile': {'baseUrl': 'https://x/A', 'filename': 'IMG_0001.JPG'}},
                    {'id': 'B', 'type': 'PHOTO', 'createTime': '2024-07-01T09:16:00Z',
                     'mediaFile': {'baseUrl': 'https://x/B', 'filename': 'IMG_0001.JPG'}}], 'nextPageToken': 'p2'})
            return Resp({'mediaItems': [
                {'id': 'C', 'type': 'VIDEO', 'createTime': '2024-07-01T10:00:00Z',
                 'mediaFile': {'baseUrl': 'https://x/C', 'filename': 'clip:1.mp4',
                               'mediaFileMetadata': {'videoMetadata': {'processingStatus': 'READY'}}}},
                {'id': 'D', 'type': 'VIDEO', 'createTime': '2024-07-01T10:00:00Z',
                 'mediaFile': {'baseUrl': 'https://x/D', 'filename': 'new.mp4',
                               'mediaFileMetadata': {'videoMetadata': {'processingStatus': 'PROCESSING'}}}}]})
        assert url.endswith(('=d', '=dv')), url
        self.flaky = getattr(self, 'flaky', 0) + 1
        if self.flaky == 1:  # the first download is refused once, as Google does under load
            r = Resp(body=b''); r.status_code = 429; r.close = lambda: None
            return r
        return Resp(body=url.encode())

    def delete(self, url):
        self.deleted.append(url)
        return Resp({})


def test_pick_wait_download_resume(tmp_path):
    http = FakeHttp()
    p = Picker(http)
    s = p.create()
    s = p.wait(s, sleep=lambda _: None)
    assert s['mediaItemsSet'] and http.polls == 3
    dest = str(tmp_path / 'imports')
    st = download_all(p, http, 's1', dest, log=lambda *_: None)
    assert st == {'downloaded': 3, 'skipped': 0, 'failed': 1, 'total': 3}
    files = sorted(f for f in os.listdir(dest) if not f.startswith('.'))
    assert files == ['IMG_0001.JPG', 'IMG_0001.JPG.json', 'IMG_0001_2.JPG', 'IMG_0001_2.JPG.json', 'clip_1.mp4', 'clip_1.mp4.json']
    assert open(os.path.join(dest, 'clip_1.mp4'), 'rb').read() == b'https://x/C=dv'
    meta = json.load(open(os.path.join(dest, 'IMG_0001.JPG.json')))
    assert meta['photoTakenTime']['timestamp'] == '1719825300'
    # a second run downloads nothing again
    st = download_all(p, http, 's1', dest, log=lambda *_: None)
    assert (st['downloaded'], st['skipped']) == (0, 3)


def test_sidecar_is_read_by_engine(tmp_path):
    import sys
    from album.util import SCRIPTS
    sys.path.insert(0, SCRIPTS)
    from common import sidecar_info
    f = tmp_path / 'a.jpg'; f.write_bytes(b'x')
    (tmp_path / 'a.jpg.json').write_text(json.dumps(sidecar('2024-07-01T09:15:00Z', 'a.jpg')))
    assert sidecar_info(str(f))['takeout_utc'] == '2024-07-01 09:15:00'
