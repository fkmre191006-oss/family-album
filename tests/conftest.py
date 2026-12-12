import os
import subprocess
import sys

import pytest
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

PLACES = [(41.89, 12.49), (43.77, 11.25), (45.43, 12.33)]


def _dms(v):
    v = abs(v)
    d = int(v); m = int((v - d) * 60); s = round(((v - d) * 60 - m) * 60, 2)
    return (d, m, s)


def make_photo(path, when, latlon=None, seed=0):
    im = Image.new('RGB', (1600, 1200), (40 + seed * 20 % 200, 90, 150 - seed * 7 % 120))
    dr = ImageDraw.Draw(im)
    for k in range(12):  # some texture, so it is not judged blurry or flat
        dr.rectangle([k * 130, (seed * 37 + k * 53) % 900, k * 130 + 90, (seed * 37 + k * 53) % 900 + 250],
                     fill=((seed * 50 + k * 20) % 255, (k * 40) % 255, (seed * 90) % 255))
    ex = Image.Exif()
    ex[0x010F], ex[0x0110] = 'TestCam', 'One'
    ex.get_ifd(0x8769)[0x9003] = when
    if latlon:
        g = ex.get_ifd(0x8825)
        g[1], g[2], g[3], g[4] = 'N', _dms(latlon[0]), 'E', _dms(latlon[1])
    im.save(path, exif=ex.tobytes(), quality=90)


@pytest.fixture(scope='session')
def trip(tmp_path_factory):
    """A small real project: 3 days, 6 photos a day, scanned and grouped by the engine."""
    base = tmp_path_factory.mktemp('trip')
    photos = base / 'photos'; photos.mkdir()
    n = 0
    for day in range(3):
        for k in range(6):
            n += 1
            make_photo(str(photos / f'IMG_{n:04d}.JPG'), f'2024:07:{10 + day:02d} {9 + k * 2:02d}:00:00',
                       (PLACES[day][0] + k * 0.002, PLACES[day][1]), seed=n)
    run = lambda *a: subprocess.run([sys.executable, os.path.join(ROOT, 'run.py'), *a], check=True,  # noqa: E731
                                    capture_output=True, text=True, encoding='utf-8')
    (base / 'albums').mkdir()
    run('brief', '--init', str(photos), '--albums', str(base / 'albums'), '--name', 'trip', '--lang', 'he')
    work = base / 'albums' / 'אלבומים' / 'trip' / 'קבצי עבודה'
    run('scan', str(photos), '--work', str(work))
    return {'base': base, 'photos': photos, 'work': work, 'run': run}
