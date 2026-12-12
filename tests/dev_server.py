"""Run the app with a stand-in for Claude (no API key, no cost): for UI tests and demos.

    FAMILY_ALBUM_HOME=/tmp/fa python tests/dev_server.py [port]
"""
import os
import re
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from album import ai_select, server  # noqa: E402
from album.util import load_json, wpath  # noqa: E402


def fake_ask(cl, messages, rules):
    """Picks the best-scoring photos of each day, up to the quota, the way a person would at a glance."""
    text = messages[0]['content'][0]['text']
    work = os.environ['FA_FAKE_WORK']
    scan = {i['id']: i for i in load_json(wpath(work, 'scan.json'))['items']}
    groups = load_json(wpath(work, 'groups.json'))
    shown = {int(x) for c in messages[0]['content'] if c['type'] == 'text' and c['text'].startswith('Sheet')
             for x in re.findall(r'\d+', c['text'].split('ids:')[1])}
    chapters = []
    for d in groups['days']:
        if f"· {d['key']} ·" not in text:
            continue
        ids = [i for i in d['ids'] if i in shown]
        ids = sorted(sorted(ids, key=lambda i: -(scan[i].get('score') or 0))[:max(1, d.get('quota') or 4)], key=lambda i: scan[i]['taken'])
        if ids:
            places = [p['name'] for p in d.get('places', []) if p.get('name')]
            chapters.append({'day': d['key'], 'title': (places[0] if places else f"יום {d['n']}")[:24], 'photos': ids,
                             'highlights': ids[:1], 'quiet': [], 'details': [], 'story': ''})
    allp = [i for c in chapters for i in c['photos']]
    sel = {'title': 'טיול', 'cover': allp[0], 'closing': allp[-1], 'no_people': allp, 'chapters': chapters}
    return sel, SimpleNamespace(usage=SimpleNamespace(input_tokens=0, output_tokens=0), content=[])


_select = ai_select.select


def select(work, log=print):
    os.environ['FA_FAKE_WORK'] = work
    return _select(work, log)


ai_select.client = lambda: None
ai_select.ask = fake_ask
ai_select.select = select

if __name__ == '__main__':
    import uvicorn
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    uvicorn.run(server.create_app(), host='127.0.0.1', port=port, log_level='warning')
