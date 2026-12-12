import json
import os

import pytest

from album.geotag import geotag
from album.timeline import Timeline, parse_latlng, parse_time

ANDROID = {"semanticSegments": [
    {"startTime": "2024-07-01T09:00:00.000+00:00", "endTime": "2024-07-01T11:00:00.000+00:00",
     "visit": {"topCandidate": {"placeLocation": {"latLng": "64.3271°, -20.1199°"}, "semanticType": "UNKNOWN"}}},
    {"startTime": "2024-07-01T11:00:00.000+00:00", "endTime": "2024-07-01T12:00:00.000+00:00",
     "timelinePath": [{"point": "64.3271°, -20.1199°", "time": "2024-07-01T11:00:00.000+00:00"},
                      {"point": "64.20°, -20.40°", "time": "2024-07-01T12:00:00.000+00:00"}]},
], "rawSignals": [{"position": {"LatLng": "64.15°, -21.90°", "timestamp": "2024-07-02T08:00:00.000+00:00"}}]}

IPHONE = [{"startTime": "2024-07-03T10:00:00.000+00:00", "endTime": "2024-07-03T12:00:00.000+00:00",
           "visit": {"topCandidate": {"placeLocation": "geo:63.4186,-19.0060"}}},
          {"startTime": "2024-07-03T12:00:00.000+00:00", "endTime": "2024-07-03T13:00:00.000+00:00",
           "timelinePath": [{"point": "geo:63.40,-19.10", "durationMinutesOffsetFromStartTime": "30"}]}]

RECORDS = {"locations": [{"latitudeE7": 640000000, "longitudeE7": -210000000, "timestamp": "2024-07-04T10:00:00Z"},
                         {"latitudeE7": 650000000, "longitudeE7": -200000000, "timestampMs": "1720090800000", "accuracy": 5000}]}


def test_parse_basics():
    assert parse_latlng("64.3271°, -20.1199°") == (64.3271, -20.1199)
    assert parse_latlng("geo:63.4186,-19.0060") == (63.4186, -19.006)
    assert parse_latlng({"latitudeE7": 320853000, "longitudeE7": 347818000}) == (32.0853, 34.7818)
    assert parse_time("1970-01-01T00:00:10Z") == 10
    assert parse_time("1970-01-01T02:00:10.123456789+02:00") == pytest.approx(10.123456)


def test_visit_path_and_gaps():
    tl = Timeline()
    tl.add(ANDROID); tl.add(IPHONE); tl.add(RECORDS); tl.finish()
    f = tl.locate(parse_time("2024-07-01T10:00:00Z"))
    assert (f.source, f.lat) == ('visit', 64.3271)
    f = tl.locate(parse_time("2024-07-01T11:30:00Z"))  # halfway along the drive
    assert f.source == 'path' and f.lat == pytest.approx(64.26355) and f.lon == pytest.approx(-20.25995)
    f = tl.locate(parse_time("2024-07-03T12:30:00Z"))  # iPhone offset-in-minutes point
    assert f.lat == pytest.approx(63.40)
    assert tl.locate(parse_time("2024-07-02T08:10:00Z")).source == 'nearest'
    assert tl.locate(parse_time("2024-07-02T20:00:00Z")) is None  # nothing recorded near then
    # the inaccurate record was dropped
    assert all(p[1] != 65.0 for p in tl.points)


def test_geotag_writes_only_scan_json(tmp_path):
    tlp = tmp_path / "Timeline.json"
    tlp.write_text(json.dumps(ANDROID), encoding='utf-8')
    work = tmp_path / "work"; work.mkdir()
    items = [
        {"path": "a.jpg", "taken": "2024-07-01T10:30:00", "date_source": "exif", "offset": 0},          # in the visit
        {"path": "b.jpg", "taken": "2024-07-01T14:30:00", "date_source": "exif", "offset": 3},          # UTC 11:30, on the road
        {"path": "c.jpg", "taken": "2024-07-01T10:30:00", "date_source": "exif", "lat": 1.0, "lon": 2.0},  # has GPS
        {"path": "d.jpg", "taken": "2024-07-01T10:30:00", "date_source": "whatsapp"},                   # no reliable time
        {"path": "e.jpg", "taken": "2099-01-01T00:00:00", "takeout_utc": "2024-07-01T09:15:00", "date_source": "exif"},
    ]
    (work / "scan.json").write_text(json.dumps({"tz": 0, "items": items}), encoding='utf-8')
    s = geotag(str(work), [str(tlp)])
    out = {i['path']: i for i in json.loads((work / "scan.json").read_text(encoding='utf-8'))['items']}
    assert out['a.jpg']['lat'] == 64.3271 and out['a.jpg']['geo_how'] == 'visit'
    assert out["b.jpg"]["lat"] == pytest.approx(64.26355)
    assert out['c.jpg']['lat'] == 1.0 and 'geo_source' not in out['c.jpg']
    assert 'lat' not in out['d.jpg']
    assert out['e.jpg']['lat'] == 64.3271  # the exact UTC time from Google Photos wins
    assert (s['tagged'], s['had_gps'], s['no_time']) == (3, 1, 1)
