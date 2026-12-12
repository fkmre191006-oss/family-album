import json
import re
from types import SimpleNamespace

from album import ai_select
from album.util import load_json, save_json


def prepare(trip):
    w = trip['work']
    b = load_json(str(w / 'brief.json'))
    b.update({'book': {'title': 'איטליה', 'lang': 'he', 'kind': 'trip', 'chapters': 'day'},
              'format': {'size': 'zooma-deluxe-30', 'w': 300, 'h': 300, 'pages': 24, 'min_pages': 24, 'max_pages': 140},
              'print': {'printer': 'other', 'name': 'Zooma'},
              'design': {'structure': 'journal', 'style': 'nordic', 'palette': 'style', 'elements': {}},
              'story': {'days': {'2024-07-11': 'אכלנו גלידה ליד הדואומו'}, 'highlight_days': ['2024-07-11']},
              'scope': {'from': None, 'to': None}, 'confirmed': True})
    save_json(str(w / 'brief.json'), b)
    trip['run']('group', '--work', str(w))


def test_select_with_fake_claude(trip, monkeypatch):
    prepare(trip)
    seen_prompt = {}

    def fake_ask(cl, messages, rules):
        content = messages[0]['content']
        seen_prompt['text'] = content[0]['text']
        seen_prompt['images'] = sum(1 for c in content if c['type'] == 'image')
        ids = [int(x) for c in content if c['type'] == 'text' and c['text'].startswith('Sheet')
               for x in re.findall(r'\d+', c['text'].split('ids:')[1])]
        days = [ids[0:6], ids[6:12], ids[12:18]]
        sel = {'title': 'איטליה', 'cover': days[0][0], 'closing': 9999, 'no_people': ids + [9999],
               'chapters': [{'day': f'2024-07-1{k}', 'title': t, 'photos': d + [9999], 'highlights': [d[1], 7777],
                             'quiet': [], 'details': [], 'story': 'אכלנו גלידה' if k == 1 else ''}
                            for k, (t, d) in enumerate(zip(['רומא', 'פירנצה', 'ונציה'], days))]}
        usage = SimpleNamespace(input_tokens=1000, output_tokens=200)
        return sel, SimpleNamespace(usage=usage, content=[])

    monkeypatch.setattr(ai_select, 'client', lambda: None)
    monkeypatch.setattr(ai_select, 'ask', fake_ask)
    r = ai_select.select(str(trip['work']), log=lambda *_: None)
    sel = load_json(str(trip['work'] / 'selection.json'))
    assert seen_prompt['images'] >= 1
    assert 'אכלנו גלידה ליד הדואומו' in seen_prompt['text'] and '★' in seen_prompt['text']
    assert [c['title'] for c in sel['chapters']] == ['רומא', 'פירנצה', 'ונציה']
    all_ids = [i for c in sel['chapters'] for i in c['photos']]
    assert 9999 not in all_ids and 9999 not in sel['no_people'] and len(all_ids) == len(set(all_ids)) == 18
    assert all(7777 not in c['highlights'] for c in sel['chapters'])
    assert sel['chapters'][1]['story'] == 'אכלנו גלידה' and 'story' not in sel['chapters'][0]
    assert sel['closing'] is None
    assert r['layout_ok'] and r['photos'] == 18
