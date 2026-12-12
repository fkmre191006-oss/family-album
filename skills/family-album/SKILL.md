---
name: family-album
description: Family Album. Turns a trip's or family event's photos, from Google Photos, a phone, WhatsApp or a camera, into a finished album printed at Zooma (zooma.co.il). The route comes back from the Google Maps Timeline even though Google Photos strips GPS. Use it whenever someone wants an album, a photo book or a trip book, even if they only say "אלבום", "תעשה לי אלבום מהטיול", "ספר תמונות" or "אלבום לזומה".
license: MIT. The engine in engine/rega is Rega by Tamir Gur (MIT); see NOTICE.md
compatibility: Windows, macOS or Linux with Python 3.9+, the packages in requirements.txt, and Chrome or Edge. Network for Google Photos and, optionally, place names.
---

# Family Album

This skill is a thin layer on the Rega engine. **Read `<root>/engine/rega/SKILL.md` first and follow it**: its iron rules,
its ten stages, its way of talking to the user and its reference files all apply. This file only says what is different.

`<root>` is `${CLAUDE_SKILL_DIR}/../..` (the repository folder). Run every engine script through the runner:
`python "<root>/run.py" <step> ...` in place of `python <skill>/scripts/<step>.py ...`
(steps: doctor, brief, scan, group, sheets, sample, layout, render, check, deliver, maps, clips, looks, printer).
Use `py` or `python3` if `python` is not found (Windows usually has `py`).

## What is different

### Stage 1 · Start: where the photos come from
Ask where the photos are. Three sources, any mix:
1. **Google Photos** (most of the family's photos are there):
   `python "<root>/run.py" import-gphotos --dest "<albums>/ייבוא/<book name>"`
   It opens Google Photos' own picker; the user selects the trip's photos (up to 2,000 per round; run again for more) and
   presses Done. It works on the phone too: give the printed link (`--no-browser`) and the user picks there. The files go
   to the imports folder only. The first time, it needs `client_secret.json` (`<root>/docs/google-setup.md`, once).
2. **A folder on the computer** (camera, GoPro, a WhatsApp export): read in place, as in the engine.
3. **Google Takeout** zip, extracted: read in place; it carries the GPS in its .json files.
Then pass all the folders to `brief --init` and `scan` as usual.

### Stage 2 · Scan, then the places
Photos from Google Photos have **no GPS** (Google removes it), so the days have no places and no route.
Ask once for the **Google Maps Timeline export** (the steps are in `<root>/docs/timeline.md`: on Android, Settings >
Location > Location services > Timeline > Export Timeline data; on iPhone, Google Maps > Settings > Personal content >
Export Timeline data). The file goes to the computer (email it to yourself, or Google Drive). With the file:
`python "<root>/run.py" geotag --work "<work>" --timeline "<Timeline.json>"`, then `group` as usual.
It writes places into scan.json only. Say in one line how many photos got a place. Without a timeline, carry on: the
book works with dates only; the user can name the places per day in the story round, and you may write them in
groups.json ("name"). Never guess a place from a photo onto paper without the user's yes.

### Stage 4 · Print and size: Zooma
The printer is **Zooma** unless the user says otherwise. Do not run `printer.py`. List the products:
`python "<root>/run.py" zooma-products`. Recommend a square or portrait size, because the styles are made for those:
**מהודר 30×30** (the default), **כיס 22×22** or **קלאסי 22×30**. Covers: soft or hard (24–140 pages), premium
(24–80, flat spreads). Pages: **a multiple of 4**, within the range. Write:
`"print": {"printer": "other", "name": "Zooma", "product": "<key>", "cover": "<soft|hard|premium>"}` and
`"format": {"size": "zooma-<key>", "w": <mm>, "h": <mm>, "pages": N, "min_pages": 24, "max_pages": 140}` (the mm
from `zooma-products`). The family has a coupon code: never ask for it; it is typed in at Zooma's checkout.

### Stage 5 · Design: Canva (optional)
Only if the user asks for an illustrated cover or a drawing: if Canva tools are connected, make it with Canva
(generate an image in the book's palette), save it into the imports folder, scan again so it gets an id, and use it like
any photo. Never put a made-up scene in place of a real photo of people.

### Stage 9 · Print files: Zooma
`python "<root>/run.py" zooma --work "<work>" --product <key> --cover <cover>`
It writes the "לזומה" folder next to the book: one JPG per inside page (001, 002...), the front and back cover, and
"הוראות.txt", the steps in Zooma's editor (the "אלבום ריק" theme, one full-page photo per page). No mirroring is
needed. If it reports a page-count problem, change `format.pages` and lay out again. **The first time**, ask the user to
check one page in Zooma's editor (`docs/zooma.md`): if the editor crops the edges, export again with `--bleed 3`.
Tell the user: look through Zooma's preview before paying, and order one copy first.

## Privacy, in addition to the engine's
The Google login token stays in `%USERPROFILE%\.family-album` on this computer. Downloaded photos stay in the
imports folder. Nothing is uploaded except the thumbnails the model looks at, as in the engine.
