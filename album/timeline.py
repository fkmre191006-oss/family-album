"""Where were we at a given moment? Reads Google Maps Timeline exports.

Google Photos strips GPS from the photos it hands to apps, but keeps the time taken. The Google Maps
Timeline knows where the phone was at every moment, so matching the two gives each photo its place back.

Formats read (any number of files, mixed):
  * the on-device export from Android (Settings > Location > Timeline > Export): {"semanticSegments": [...],
    "rawSignals": [...]}, coordinates as "32.0853°, 34.7818°";
  * the iPhone export: a list of segments, coordinates as "geo:32.0853,34.7818";
  * the old Google Takeout "Records.json" ({"locations": [...latitudeE7...]});
  * the old Takeout "Semantic Location History" monthly files ({"timelineObjects": [...]}).
"""
import bisect
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

_NUM = r'(-?\d+(?:\.\d+)?)'
_DEG = re.compile(_NUM + r'°?\s*,\s*' + _NUM + r'°?')


def parse_latlng(v):
    """'32.08°, 34.78°', 'geo:32.08,34.78', {'latitudeE7':..}, {'latE7':..}, {'latLng': ...} -> (lat, lon) or None."""
    if v is None:
        return None
    if isinstance(v, dict):
        for a, b in (('latitudeE7', 'longitudeE7'), ('latE7', 'lngE7')):
            if v.get(a) is not None and v.get(b) is not None:
                return _ok(v[a] / 1e7, v[b] / 1e7)
        for k in ('latLng', 'LatLng', 'point', 'placeLocation', 'location'):
            if k in v:
                return parse_latlng(v[k])
        return None
    if isinstance(v, str):
        m = _DEG.search(v.replace('geo:', ''))
        return _ok(float(m.group(1)), float(m.group(2))) if m else None
    return None


def _ok(lat, lon):
    if lat > 90 or lat < -90:  # very old Takeout files sometimes overflow the E7 integers
        lat -= 2 ** 32 / 1e7 if lat > 0 else -(2 ** 32 / 1e7)
    if lon > 180 or lon < -180:
        lon -= 2 ** 32 / 1e7 if lon > 0 else -(2 ** 32 / 1e7)
    if -90 <= lat <= 90 and -180 <= lon <= 180 and (lat, lon) != (0.0, 0.0):
        return round(lat, 6), round(lon, 6)
    return None


def parse_time(v):
    """An ISO time with an offset or a 'Z', or milliseconds since 1970 -> seconds since 1970 (UTC)."""
    if v is None:
        return None
    if isinstance(v, (int, float)) or (isinstance(v, str) and v.isdigit()):
        return int(v) / 1000.0
    s = v.strip().replace('Z', '+00:00')
    s = re.sub(r'\.(\d{6})\d+', r'.\1', s)  # Python reads at most microseconds
    try:
        t = datetime.fromisoformat(s)
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.timestamp()


@dataclass
class Visit:
    start: float
    end: float
    lat: float
    lon: float
    name: str = ''


@dataclass
class Fix:
    lat: float
    lon: float
    source: str      # 'visit' (we were at a place), 'path' (between two recorded points) or 'nearest'
    gap_s: float     # how far in time the nearest recorded point is; 0 for a visit
    name: str = ''


class Timeline:
    def __init__(self):
        self.visits = []      # Visit
        self.points = []      # (t, lat, lon), sorted after finish()

    # ------------------------------------------------------------ reading
    @classmethod
    def load(cls, paths):
        tl = cls()
        for p in paths:
            with open(p, encoding='utf-8') as f:
                tl.add(json.load(f))
        tl.finish()
        return tl

    def add(self, data):
        if isinstance(data, dict) and 'semanticSegments' in data:
            for seg in data['semanticSegments']:
                self._segment(seg)
            for sig in data.get('rawSignals') or []:
                pos = sig.get('position') or {}
                self._point(parse_time(pos.get('timestamp')), parse_latlng(pos.get('LatLng') or pos.get('latLng')))
        elif isinstance(data, list):  # iPhone export
            for seg in data:
                if isinstance(seg, dict):
                    self._segment(seg)
        elif isinstance(data, dict) and 'locations' in data:  # old Records.json
            for loc in data['locations']:
                t = parse_time(loc.get('timestamp') or loc.get('timestampMs'))
                acc = loc.get('accuracy')
                if acc is not None and acc > 2000:  # a cell-tower guess, kilometres off
                    continue
                self._point(t, parse_latlng(loc))
        elif isinstance(data, dict) and 'timelineObjects' in data:  # old Semantic Location History
            for obj in data['timelineObjects']:
                if 'placeVisit' in obj:
                    pv = obj['placeVisit']
                    d = pv.get('duration') or {}
                    loc = pv.get('location') or {}
                    self._visit(parse_time(d.get('startTimestamp') or d.get('startTimestampMs')),
                                parse_time(d.get('endTimestamp') or d.get('endTimestampMs')),
                                parse_latlng(loc), loc.get('name') or '')
                elif 'activitySegment' in obj:
                    a = obj['activitySegment']
                    d = a.get('duration') or {}
                    t0 = parse_time(d.get('startTimestamp') or d.get('startTimestampMs'))
                    t1 = parse_time(d.get('endTimestamp') or d.get('endTimestampMs'))
                    self._point(t0, parse_latlng(a.get('startLocation')))
                    self._point(t1, parse_latlng(a.get('endLocation')))
        else:
            raise ValueError('Not a Google Maps Timeline export that this tool knows')

    def _segment(self, seg):
        t0, t1 = parse_time(seg.get('startTime')), parse_time(seg.get('endTime'))
        if 'visit' in seg:
            top = (seg['visit'] or {}).get('topCandidate') or {}
            self._visit(t0, t1, parse_latlng(top.get('placeLocation')), top.get('semanticType') or '')
        if 'activity' in seg:
            a = seg['activity'] or {}
            self._point(t0, parse_latlng(a.get('start')))
            self._point(t1, parse_latlng(a.get('end')))
        for pt in seg.get('timelinePath') or []:
            t = parse_time(pt.get('time'))
            if t is None and t0 is not None and pt.get('durationMinutesOffsetFromStartTime') is not None:
                t = t0 + 60 * float(pt['durationMinutesOffsetFromStartTime'])
            self._point(t, parse_latlng(pt.get('point')))

    def _visit(self, t0, t1, ll, name=''):
        if t0 is not None and t1 is not None and ll and t1 >= t0:
            self.visits.append(Visit(t0, t1, ll[0], ll[1], name))
            self._point(t0, ll)
            self._point(t1, ll)

    def _point(self, t, ll):
        if t is not None and ll:
            self.points.append((t, ll[0], ll[1]))

    def finish(self):
        self.points.sort()
        self.visits.sort(key=lambda v: v.start)
        self._times = [p[0] for p in self.points]
        self._vstarts = [v.start for v in self.visits]
        return self

    # ------------------------------------------------------------ asking
    def span(self):
        if not self.points:
            return None
        return (datetime.fromtimestamp(self.points[0][0], timezone.utc), datetime.fromtimestamp(self.points[-1][0], timezone.utc))

    def locate(self, t, max_gap_s=1800):
        """Where we were at `t` (seconds since 1970, UTC), or None when the timeline does not know well enough.

        A visit that covers the moment wins. Otherwise the place is interpolated between the recorded points
        just before and after, as long as both are within `max_gap_s`; else the nearest point within it.
        """
        i = bisect.bisect_right(self._vstarts, t) - 1
        best = None
        for v in self.visits[max(0, i - 3): i + 1]:  # a short visit can sit inside a long one: prefer the shortest
            if v.start <= t <= v.end and (best is None or v.end - v.start < best.end - best.start):
                best = v
        if best:
            return Fix(best.lat, best.lon, 'visit', 0.0, best.name)
        if not self.points:
            return None
        j = bisect.bisect_left(self._times, t)
        before = self.points[j - 1] if j > 0 else None
        after = self.points[j] if j < len(self.points) else None
        if before and after and t - before[0] <= max_gap_s and after[0] - t <= max_gap_s:
            span = after[0] - before[0]
            f = 0.0 if span == 0 else (t - before[0]) / span
            return Fix(round(before[1] + f * (after[1] - before[1]), 6), round(before[2] + f * (after[2] - before[2]), 6),
                       'path', max(t - before[0], after[0] - t))
        near = min((p for p in (before, after) if p), key=lambda p: abs(p[0] - t))
        gap = abs(near[0] - t)
        return Fix(near[1], near[2], 'nearest', gap) if gap <= max_gap_s else None


def local_to_utc(local, offset_hours):
    """A naive local datetime and its UTC offset in hours -> seconds since 1970."""
    return (local - timedelta(hours=offset_hours)).replace(tzinfo=timezone.utc).timestamp()
