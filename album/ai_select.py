"""Claude chooses the photos: the step a person did in chat with the original engine, done here through the API.

Reads the brief, groups.json and the contact sheets (engine sheets.py), sends the sheets to Claude with the engine's
own craft rules (references/rules.md), and writes WORK/selection.json. Then the layout runs; if a design rule fails,
Claude gets the report once and fixes its choice.

Needs an Anthropic API key: ANTHROPIC_API_KEY in the environment, or in %USERPROFILE%\\.family-album\\.env
(or `ant auth login`).
"""
import base64
import json
import os
import re
import subprocess
import sys

from .util import ENGINE, SCRIPTS, load_json, save_json, wpath

MODEL = 'claude-opus-5-5'

SCHEMA = {
    'type': 'object',
    'properties': {
        'title': {'type': 'string'},
        'cover': {'type': 'integer'},
        'closing': {'type': 'integer'},
        'no_people': {'type': 'array', 'items': {'type': 'integer'}},
        'chapters': {'type': 'array', 'items': {
            'type': 'object',
            'properties': {
                'day': {'type': 'string'},
                'title': {'type': 'string'},
                'photos': {'type': 'array', 'items': {'type': 'integer'}},
                'highlights': {'type': 'array', 'items': {'type': 'integer'}},
                'quiet': {'type': 'array', 'items': {'type': 'integer'}},
                'details': {'type': 'array', 'items': {'type': 'integer'}},
                'story': {'type': 'string'},
            },
            'required': ['day', 'title', 'photos', 'highlights', 'quiet', 'details', 'story'],
            'additionalProperties': False,
        }},
    },
    'required': ['title', 'cover', 'closing', 'no_people', 'chapters'],
    'additionalProperties': False,
}

SYSTEM = """You choose the photos for a printed family photo book, as a careful album designer.
You see contact sheets: numbered thumbnails (#id), moment by moment, a row per moment with its time and place;
KEY marks a key moment, B another frame of the same burst, W a WhatsApp file (date = day received), V a video.

Rules of the craft (from the engine):
{rules}

Your output is the selection, as JSON:
- one chapter per day of the book, in date order, with "day" = the date (YYYY-MM-DD) and a 1-3 word "title" in the
  book's language: a place or the main event, from the places and the family's words. No puns, no clichés.
- "photos": the ids in story order, about the day's quota (more for days the family marked as highlights).
- "highlights": the best frame of each key moment or moment the family named (1-3 a day).
- "quiet": tender moments that want air around them (often none). "details": documents, tickets, signs (often none).
- "story": one real sentence in the family's voice (first person plural) only where the family told a story for that
  day; otherwise "". Never invent facts or feelings.
- "cover": the strongest photo of the trip (people looking good, or a defining view); "closing": a good last photo.
- "no_people": every chosen id with no person in it (landscapes, food, signs), so it may be cropped.
Never choose an id you did not see on a sheet. Each id once in the whole book (the cover may repeat inside)."""


def client():
    import anthropic
    home = os.environ.get('FAMILY_ALBUM_HOME') or os.path.join(os.path.expanduser('~'), '.family-album')
    # Notepad likes to save ".env" as ".env.txt", sometimes with a BOM: accept both
    for env in (os.path.join(home, '.env'), os.path.join(home, '.env.txt')):
        if os.environ.get('ANTHROPIC_API_KEY') or not os.path.isfile(env):
            continue
        for line in open(env, encoding='utf-8-sig', errors='replace'):
            k, _, v = line.strip().removeprefix('export ').partition('=')
            v = v.strip().strip('"').strip("'")
            if k.strip() == 'ANTHROPIC_API_KEY' and v:
                os.environ['ANTHROPIC_API_KEY'] = v
    if not os.environ.get('ANTHROPIC_API_KEY'):
        raise PermissionError('לא נמצא מפתח Claude. צריך קובץ .env בתיקייה ' + home +
                              ' ובו שורה אחת: ANTHROPIC_API_KEY=המפתח (ואז להפעיל מחדש את start.bat)')
    return anthropic.Anthropic()


def make_sheets(work):
    """Runs the engine's sheets.py; returns [(path, [ids])]."""
    out = subprocess.run([sys.executable, os.path.join(SCRIPTS, 'sheets.py'), '--work', work],
                         capture_output=True, text=True, encoding='utf-8')
    if out.returncode:
        raise RuntimeError(out.stderr[-2000:])
    sheets = []
    for line in out.stdout.splitlines():
        m = re.match(r'(.+\.jpg)\s+ids:\s*(.*)$', line.strip())
        if m:
            sheets.append((m.group(1), [int(x) for x in re.findall(r'\d+', m.group(2))]))
    return sheets


def describe(work):
    """The text the model reads: the book, the family's story and each day's facts."""
    brief = load_json(wpath(work, 'brief.json'))
    groups = load_json(wpath(work, 'groups.json'))
    book, story, fmt = brief.get('book') or {}, brief.get('story') or {}, brief.get('format') or {}
    scope = brief.get('scope') or {}
    lines = [f"Book language: {book.get('lang', 'he')}. Working title: {book.get('title') or '-'}. Kind: {book.get('kind', 'trip')}.",
             f"Inside pages: {fmt.get('pages', '?')}. Photos in the whole book: about {groups.get('photos', '?')}."]
    if story.get('people'):
        lines.append('People: ' + '; '.join(f"{p.get('name')}: {p.get('looks', '')}" for p in story['people']))
    if story.get('best'):
        lines.append(f"Must always look their best: {story['best']}")
    if story.get('moments'):
        lines.append('Moments the family named: ' + '; '.join(story['moments']))
    days_text = story.get('days') or {}
    stars = set(story.get('highlight_days') or [])
    skip = set(story.get('skip_days') or [])
    for d in groups['days']:
        if skip and d['key'] in skip:
            continue
        if scope.get('from') and d['key'] < scope['from'] or scope.get('to') and d['key'] > scope['to']:
            continue
        places = ', '.join(p['name'] or f"({p['lat']:.3f},{p['lon']:.3f})" for p in d.get('places', [])) or 'unknown'
        keys = [m['id'] for m in d.get('moments', []) if m.get('key')]
        lines.append(f"Day {d['n']} · {d['key']} · places: {places} · quota ≈ {d.get('quota')} photos"
                     + (' · ★ the family marked this day as a highlight' if d['key'] in stars else '')
                     + (f" · key moments: {', '.join(keys)}" if keys else '')
                     + (f"\n  The family says: {days_text[d['key']]}" if days_text.get(d['key']) else ''))
    return '\n'.join(lines), brief, groups


def _image(path):
    with open(path, 'rb') as f:
        return {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg',
                                            'data': base64.standard_b64encode(f.read()).decode()}}


def ask(cl, messages, rules):
    resp = cl.beta.messages.create(
        model=MODEL, max_tokens=16000,
        system=SYSTEM.format(rules=rules),
        thinking={'type': 'adaptive'},
        output_config={'effort': 'high', 'format': {'type': 'json_schema', 'schema': SCHEMA}},
        betas=['server-side-fallback-2026-07-01'], fallbacks='default',
        messages=messages,
    )
    if resp.stop_reason == 'refusal':
        raise RuntimeError('Claude declined this request.')
    if resp.stop_reason == 'max_tokens':
        raise RuntimeError('The answer was cut off; try again.')
    text = next(b.text for b in resp.content if b.type == 'text')
    return json.loads(text), resp


def clean(sel, seen_ids, valid_days):
    """Keep only ids that were on the sheets, each once; turn the model's answer into the engine's selection.json."""
    used, chapters = set(), []
    for ch in sel['chapters']:
        photos = [i for i in ch['photos'] if i in seen_ids and i not in used]
        used.update(photos)
        if not photos:
            continue
        keep = lambda xs: [i for i in xs if i in photos]  # noqa: E731
        c = {'title': ch['title'].strip() or ch['day'], 'photos': photos, 'highlights': keep(ch['highlights']),
             'quiet': keep(ch['quiet']), 'details': keep(ch['details'])}
        if ch.get('story', '').strip():
            c['story'] = ch['story'].strip()
        chapters.append(c)
    if not chapters:
        raise RuntimeError('No usable photos were chosen.')
    allp = [i for c in chapters for i in c['photos']]
    cover = sel['cover'] if sel['cover'] in seen_ids else chapters[0]['photos'][0]
    closing = sel['closing'] if sel['closing'] in seen_ids else None
    if closing is not None and closing in allp and closing != allp[-1]:
        closing = None  # the engine wants each photo once inside; the last photo then closes the book
    return {'title': sel['title'].strip(), 'subtitle': None, 'cover': cover, 'closing': closing,
            'no_people': sorted(set(i for i in sel['no_people'] if i in seen_ids)), 'pass': None, 'chapters': chapters}


def run_layout(work):
    out = subprocess.run([sys.executable, os.path.join(SCRIPTS, 'layout.py'), '--work', work, '--pad'],
                         capture_output=True, text=True, encoding='utf-8')
    text = out.stdout + out.stderr
    fails = [l for l in text.splitlines() if l.startswith('RULE')]
    return out.returncode, text, fails


def select(work, log=print):
    cl = client()
    rules = open(os.path.join(ENGINE, 'references', 'rules.md'), encoding='utf-8').read()
    log('Making contact sheets…')
    sheets = make_sheets(work)
    if not sheets:
        raise RuntimeError('No contact sheets: run scan and group first.')
    facts, brief, groups = describe(work)
    seen = {i for _, ids in sheets for i in ids}
    content = [{'type': 'text', 'text': facts + f'\n\nThere are {len(sheets)} contact sheets.'}]
    for k, (path, ids) in enumerate(sheets, 1):
        content.append({'type': 'text', 'text': f'Sheet {k} ({os.path.basename(path)}), ids: {", ".join(map(str, ids))}'})
        content.append(_image(path))
    content.append({'type': 'text', 'text': 'Choose the photos for the book now.'})
    messages = [{'role': 'user', 'content': content}]
    log(f'Claude is looking at {len(sheets)} sheets ({len(seen)} photos)…')
    sel, resp = ask(cl, messages, rules)
    usage = [resp.usage]
    days = {d['key'] for d in groups['days']}
    selection = clean(sel, seen, days)
    save_json(wpath(work, 'selection.json'), selection)
    code, text, fails = run_layout(work)
    if fails:
        log('A design rule failed; asking Claude to fix the choice…')
        messages += [{'role': 'assistant', 'content': resp.content},
                     {'role': 'user', 'content': 'The layout reported:\n' + '\n'.join(fails) +
                      '\nFix the selection so every rule passes (for "photos fill the page", choose more photos for '
                      'that chapter or mark a photo quiet). Answer with the whole selection again.'}]
        sel, resp = ask(cl, messages, rules)
        usage.append(resp.usage)
        selection = clean(sel, seen, days)
        save_json(wpath(work, 'selection.json'), selection)
        code, text, fails = run_layout(work)
    tokens_in = sum(u.input_tokens for u in usage)
    tokens_out = sum(u.output_tokens for u in usage)
    return {'chapters': len(selection['chapters']), 'photos': sum(len(c['photos']) for c in selection['chapters']),
            'rules_failed': fails, 'layout_ok': code == 0, 'tokens_in': tokens_in, 'tokens_out': tokens_out}


def main(a):
    r = select(a.work)
    print(f"Chosen: {r['photos']} photos in {r['chapters']} chapters. Tokens: {r['tokens_in']:,} in, {r['tokens_out']:,} out.")
    for f in r['rules_failed']:
        print('  ' + f)
