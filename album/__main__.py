"""Family Album command line.

    python -m album doctor                         check the computer
    python -m album import-gphotos --dest DIR      pick in Google Photos and download
    python -m album geotag --work W --timeline F   places from the Google Maps Timeline
    python -m album zooma-products                 Zooma sizes, covers and page ranges
    python -m album zooma --work W --product P     page images for Zooma's editor
    python -m album google-login                   sign in to Google Photos (once)
    python -m album select --work W                Claude chooses the photos (API key)
    python -m album relay album.<sub>.workers.dev   the fixed phone address (once)
    python -m album serve [--phone|--tailscale [--public]|--tunnel]   the app, also from the phone
    python -m album <engine step> ...              any engine script: brief, scan, group, sheets, sample,
                                                   layout, render, check, deliver, maps, clips, looks, doctor
"""
import argparse
import os
import subprocess
import sys

from .util import SCRIPTS

ENGINE_STEPS = sorted(f[:-3] for f in os.listdir(SCRIPTS) if f.endswith('.py') and f != 'common.py')


def engine(step, args):
    return subprocess.call([sys.executable, os.path.join(SCRIPTS, step + '.py'), *args])


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if sys.stdout.encoding and sys.stdout.encoding.lower() not in ('utf-8', 'utf8'):
        try:
            sys.stdout.reconfigure(encoding='utf-8')  # Hebrew in a Windows console
        except Exception:
            pass
    if argv and argv[0] in ENGINE_STEPS and argv[0] not in ('zooma',):
        return engine(argv[0], argv[1:])

    ap = argparse.ArgumentParser(prog='python -m album', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)

    g = sub.add_parser('import-gphotos', help='pick photos in Google Photos and download them')
    g.add_argument('--dest', required=True, help='a new folder for this album\'s imports')
    g.add_argument('--max', type=int, default=2000)
    g.add_argument('--no-browser', action='store_true', help='only print the link (to open it on the phone)')

    t = sub.add_parser('geotag', help='places from the Google Maps Timeline, after the scan')
    t.add_argument('--work', required=True)
    t.add_argument('--timeline', required=True, nargs='+', help='Timeline.json (or old Takeout location files)')
    t.add_argument('--max-gap', type=float, default=30, help='minutes: how far from a recorded point a guess may be')
    t.add_argument('--overwrite', action='store_true', help='also replace places found by an earlier geotag')

    sub.add_parser('google-login', help='sign in to Google Photos once, on this computer')

    s = sub.add_parser('select', help='Claude chooses the photos (needs an Anthropic API key)')
    s.add_argument('--work', required=True)

    v = sub.add_parser('serve', help='the app for the phone and the computer')
    v.add_argument('--port', type=int, default=8765)
    v.add_argument('--host', default='127.0.0.1')
    v.add_argument('--tunnel', action='store_true', help='reach it from the phone through a Cloudflare quick tunnel (new link each time)')
    v.add_argument('--tailscale', action='store_true', help='reach it from the phone at a fixed Tailscale address')
    v.add_argument('--public', action='store_true', help='with --tailscale: open it to any phone (Funnel), protected by the access code')
    v.add_argument('--phone', action='store_true', help='Tailscale if it is installed and signed in, else a Cloudflare quick tunnel')

    r = sub.add_parser('relay', help='set the fixed address of the workers.dev relay (once)')
    r.add_argument('url', help='e.g. album.<your-subdomain>.workers.dev')

    sub.add_parser('zooma-products', help='list Zooma sizes and covers')

    z = sub.add_parser('zooma', help='export page images for Zooma')
    z.add_argument('--work', required=True)
    z.add_argument('--product', required=True)
    z.add_argument('--cover', default='hard', choices=['soft', 'hard', 'premium'])
    z.add_argument('--dpi', type=int, default=300)
    z.add_argument('--bleed', type=float, default=0.0, help='mm around each page, if the editor wants it')
    z.add_argument('--pdf', default='book.pdf')
    z.add_argument('--out')
    z.add_argument('--reverse', action='store_true', help='last page first (only if the editor turns out to need it)')

    a = ap.parse_args(argv)
    if a.cmd == 'import-gphotos':
        from . import gphotos
        return gphotos.main(a)
    if a.cmd == 'geotag':
        from . import geotag
        return geotag.main(a)
    if a.cmd == 'google-login':
        from . import gphotos
        gphotos.authorized_session()
        print('Signed in to Google Photos. The login is kept in ' + gphotos.CONFIG_DIR)
        return 0
    if a.cmd == 'select':
        from . import ai_select
        return ai_select.main(a)
    if a.cmd == 'serve':
        from . import server
        return server.main(a)
    if a.cmd == 'relay':
        from . import server
        from .util import save_json
        c = server.config()
        c['relay'] = server.normalize_relay(a.url)
        save_json(server.CONFIG, c)
        print(f'Fixed address saved: {c["relay"]}. start.bat will use it from now on.')
        return
    if a.cmd == 'zooma-products':
        from .zooma import COVERS, PRODUCTS, RECOMMENDED
        for k, (name, w, h, covers) in PRODUCTS.items():
            star = '  (recommended)' if k in RECOMMENDED else ''
            print(f'{k:20} {name:12} {w / 10:g}x{h / 10:g} cm   covers: ' +
                  ', '.join(f'{c} {COVERS[c][1]}-{COVERS[c][2]}p' for c in covers) + star)
        return 0
    if a.cmd == 'zooma':
        from . import zooma
        return zooma.main(a)


if __name__ == '__main__':
    sys.exit(main() or 0)
