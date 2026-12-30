"""
Where a truck can stop, anywhere in the world: fuel, rest areas, service areas and truck parking.

The places are from OpenStreetMap, in world_stops.bin.gz, so no place of a customer goes to another company. See the
build_stops command for how the file is made. Volunteers map these, so some places are missing and some have closed.
"""
import gzip
import json
import sys
from array import array
from bisect import bisect_left, bisect_right
from functools import lru_cache
from math import cos, floor, hypot, radians
from pathlib import Path
from threading import Lock

from .roads import find_road, metres

FILE = Path(__file__).with_name('world_stops.bin.gz')
KINDS = ['fuel', 'rest', 'services', 'parking']
# Things known about a place, one bit each
FACTS = ['trucks', 'always_open', 'toilets', 'shower']
CELL = 10  # cells to a degree. The file is sorted by cell, so the places near a point are next to each other.
SCALE = 100_000
NEAR_ROAD = 2_500  # metres: the roads in the file are drawn a little off, so this cannot be much smaller
BUCKET = 5_000  # metres of road that show a few stops at most, or towns would fill the list
EACH_BUCKET = {'fuel': 3, 'other': 2}
MOST_BUCKETS = 200
BOX_GRID, MOST_DEGREES = 18, 6  # how a map view is thinned out, and how wide it may be


def cell_of(lng, lat):
    return floor((lat + 90) * CELL) * 360 * CELL + min(floor((lng + 180) * CELL), 360 * CELL - 1)


class Places:
    """The places in a file made by save_places(). Also used by warehouses.py, for another file."""
    FILE, KINDS, FACTS = FILE, KINDS, FACTS

    def __init__(self):
        with gzip.open(self.FILE) as file:
            about = json.loads(file.readline())
            for name, kind, length in about['parts']:
                part = array(kind)
                part.frombytes(file.read(length * part.itemsize))
                if sys.byteorder == 'big' and part.itemsize > 1:
                    part.byteswap()
                setattr(self, name, part)
            self.names = file.read()  # all names together, in UTF-8
        self.cells = array('i', (cell_of(lng / SCALE, lat / SCALE) for lng, lat in zip(self.lngs, self.lats)))

    def inside(self, west, south, east, north):
        for row in range(floor((south + 90) * CELL), floor((north + 90) * CELL) + 1):
            start = row * 360 * CELL
            first = bisect_left(self.cells, start + max(floor((west + 180) * CELL), 0))
            last = bisect_right(self.cells, start + min(floor((east + 180) * CELL), 360 * CELL - 1))
            for stop in range(first, last):
                if west <= self.lngs[stop] / SCALE <= east and south <= self.lats[stop] / SCALE <= north:
                    yield stop

    def show(self, stop):
        name = self.names[self.name_starts[stop]:self.name_starts[stop + 1]].decode()
        return {
            'id': stop, 'kind': self.KINDS[self.kinds[stop]], 'name': name, 'lat': self.lats[stop] / SCALE, 'lng': self.lngs[stop] / SCALE,
            **{fact: bool(self.facts[stop] >> bit & 1) for bit, fact in enumerate(self.FACTS)},
        }

    def worth(self, stop):
        """The best first: places known to take trucks, then places with more known about them."""
        return -(self.facts[stop] & 1), self.kinds[stop] == 0, -self.facts[stop].bit_count(), stop


def save_places(file, rows):
    """rows are (lng, lat, kind, facts, name), with lng and lat already times SCALE. Returns how many were saved."""
    rows = sorted(rows, key=lambda row: (cell_of(row[0] / SCALE, row[1] / SCALE), row))
    starts, names = array('i', [0]), bytearray()
    for row in rows:
        names += row[4].encode()
        starts.append(len(names))
    parts = {
        'lngs': array('i', (row[0] for row in rows)), 'lats': array('i', (row[1] for row in rows)),
        'kinds': array('B', (row[2] for row in rows)), 'facts': array('B', (row[3] for row in rows)), 'name_starts': starts,
    }
    about = {'source': '(c) OpenStreetMap contributors, ODbL 1.0', 'parts': [[name, part.typecode, len(part)] for name, part in parts.items()]}
    with gzip.GzipFile(file, 'wb', mtime=0) as out:
        out.write(json.dumps(about).encode() + b'\n')
        for part in parts.values():
            out.write(part.tobytes())
        out.write(names)
    return len(rows)


_stops, _loading = None, Lock()


def all_stops():
    """Loaded the first time someone needs it, and then kept."""
    global _stops
    with _loading:
        if _stops is None:
            _stops = Places()
    return _stops


def in_view(west, south, east, north, stops=None):
    """The stops in a map view, spread out so a city does not hide the rest."""
    stops = stops or all_stops()
    wide, high = (east - west) / BOX_GRID or 1, (north - south) / BOX_GRID or 1
    best = {}
    for stop in stops.inside(west, south, east, north):
        square = floor((stops.lngs[stop] / SCALE - west) / wide), floor((stops.lats[stop] / SCALE - south) / high)
        if square not in best or stops.worth(stop) < stops.worth(best[square]):
            best[square] = stop
    return [stops.show(stop) for stop in best.values()]


@lru_cache(maxsize=2000)
def nearest_fuel(lng, lat, within):
    """The closest place that sells fuel, with how many metres away it is, or None. Don't change what it returns: it is kept."""
    stops, high = all_stops(), within / 110_574
    wide = high / max(cos(radians(lat)), 0.05)
    near = (
        (metres(lng, lat, stops.lngs[stop] / SCALE, stops.lats[stop] / SCALE), stop)
        for stop in stops.inside(lng - wide, lat - high, lng + wide, lat + high) if KINDS[stops.kinds[stop]] in ('fuel', 'services')
    )
    away, stop = min(near, default=(within + 1, None))
    return {**stops.show(stop), 'metres': away} if away <= within else None


def nearest_on(piece, lng, lat):
    """(metres away, share of the piece passed) for the closest place on a straight piece of road."""
    lat1, lng1, lat2, lng2 = piece
    east, north = 111_320 * cos(radians(lat)), 110_574
    x1, y1, x2, y2 = (lng1 - lng) * east, (lat1 - lat) * north, (lng2 - lng) * east, (lat2 - lat) * north
    dx, dy = x2 - x1, y2 - y1
    share = min(max(-(x1 * dx + y1 * dy) / (dx * dx + dy * dy or 1), 0), 1)
    return hypot(x1 + share * dx, y1 + share * dy), share


def along(road):
    """The stops beside a route from roads.py, in the order a truck passes them, each with metres from the start."""
    stops, points, found, passed = all_stops(), road['points'], {}, 0
    for (lat1, lng1), (lat2, lng2) in zip(points, points[1:]):
        length = metres(lng1, lat1, lng2, lat2)
        if abs(lng2 - lng1) > 180:  # over the date line
            passed += length
            continue
        parts = max(int(length // 10_000) + 1, 1)  # short pieces, so each only looks at places close to it
        for part in range(parts):
            piece = [one + (other - one) * share for share in (part / parts, (part + 1) / parts) for one, other in ((lat1, lat2), (lng1, lng2))]
            high = NEAR_ROAD / 110_574
            wide = high / max(cos(radians(piece[0])), 0.05)
            for stop in stops.inside(min(piece[1], piece[3]) - wide, min(piece[0], piece[2]) - high, max(piece[1], piece[3]) + wide, max(piece[0], piece[2]) + high):
                off, share = nearest_on(piece, stops.lngs[stop] / SCALE, stops.lats[stop] / SCALE)
                if off <= NEAR_ROAD and off < found.get(stop, (NEAR_ROAD + 1,))[0]:
                    found[stop] = off, passed + length * (part + share) / parts
        passed += length
    # The drawn line cuts some bends, so its places are stretched to the real length
    stretch = road['metres'] / (passed or 1)
    size, buckets = max(BUCKET, passed / MOST_BUCKETS), {}
    for stop, (off, at) in found.items():
        buckets.setdefault((int(at // size), 'other' if stops.kinds[stop] else 'fuel'), []).append((stops.worth(stop)[0], off, at, stop))
    kept = [stop for (_, group), near in buckets.items() for stop in sorted(near)[:EACH_BUCKET[group]]]
    return [{**stops.show(stop), 'at': at * stretch, 'off': off} for _, off, at, stop in sorted(kept, key=lambda one: one[2])]


@lru_cache(maxsize=200)
def _find(start_lng, start_lat, end_lng, end_lat, through):
    from django.contrib.gis.geos import Point
    road = find_road(Point(start_lng, start_lat), Point(end_lng, end_lat), through)
    return along(road) if road else []


def find_stops(start, end, through=()):
    """The stops on the way that find_road gives for the same two places. Don't change what it returns: it is kept."""
    return _find(round(start.x, 3), round(start.y, 3), round(end.x, 3), round(end.y, 3), tuple(sorted(set(through))))
