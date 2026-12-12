"""Give photos without GPS their place back, from the Google Maps Timeline.

Runs after the engine's scan: reads WORK/scan.json, and for each photo or video that has no GPS finds where the
phone was when it was taken. It writes lat/lon into scan.json only (marked "geo_source": "timeline"), so the
photo folders are never touched. Then run the engine's group.py as usual.

    python -m album geotag --work WORK --timeline Timeline.json [--max-gap 30]
"""
from datetime import datetime

from .timeline import Timeline, local_to_utc
from .util import load_json, save_json, wpath


def utc_of(item, tz):
    """The moment a file was taken, in seconds since 1970 UTC, or None if its time is not trustworthy."""
    if item.get('takeout_utc'):  # Google Photos / Takeout: exact UTC
        return local_to_utc(datetime.fromisoformat(item['takeout_utc']), 0)
    if item.get('date_source') in (None, 'file_time', 'whatsapp'):
        return None  # the day it arrived, not the moment it was taken
    offset = item.get('offset', tz)
    return local_to_utc(datetime.fromisoformat(item['taken']), offset)


def geotag(work, timeline_paths, max_gap_min=30, overwrite=False):
    scan_path = wpath(work, 'scan.json')
    scan = load_json(scan_path)
    tl = Timeline.load(timeline_paths)
    tz = scan.get('tz') or 0.0
    stats = {'had_gps': 0, 'tagged': 0, 'no_time': 0, 'not_found': 0, 'by_source': {}}
    for it in scan['items']:
        if it.get('lat') is not None and it.get('geo_source') != 'timeline' and not overwrite:
            stats['had_gps'] += 1
            continue
        t = utc_of(it, tz)
        if t is None:
            stats['no_time'] += 1
            continue
        fix = tl.locate(t, max_gap_s=max_gap_min * 60)
        if fix is None:
            stats['not_found'] += 1
            for k in ('lat', 'lon', 'geo_source', 'geo_how'):
                if it.get('geo_source') == 'timeline':
                    it.pop(k, None)
            continue
        it['lat'], it['lon'] = fix.lat, fix.lon
        it['geo_source'], it['geo_how'] = 'timeline', fix.source
        stats['tagged'] += 1
        stats['by_source'][fix.source] = stats['by_source'].get(fix.source, 0) + 1
    save_json(scan_path, scan)
    span = tl.span()
    stats['timeline_span'] = [span[0].isoformat(), span[1].isoformat()] if span else None
    return stats


def main(a):
    s = geotag(a.work, a.timeline, a.max_gap, a.overwrite)
    print(f"Timeline covers: {s['timeline_span'][0][:10]} .. {s['timeline_span'][1][:10]}" if s['timeline_span'] else 'The timeline is empty.')
    print(f"Places found from the timeline: {s['tagged']:,} {s['by_source'] or ''}")
    print(f"Already had GPS: {s['had_gps']:,} · no reliable time: {s['no_time']:,} · the timeline doesn't know: {s['not_found']:,}")
    print('Next: run the engine group step (python -m album group --work WORK).')
