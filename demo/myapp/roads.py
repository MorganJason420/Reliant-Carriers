"""
Finds the way by road between two places, with Dijkstra's algorithm.

The roads are the main roads of the world from Natural Earth (public domain), in world_roads.bin.gz. The search runs
here, so no place of a customer goes to another company. See the build_roads command for how the file is made.

Think of the roads as points joined by lines. Dijkstra's algorithm starts at the pickup and always goes on from the
closest point it has not finished yet, so the first time it takes the drop-off, no other way can be shorter. "Closest"
is the length of the road, made a little longer on small roads, so trucks stay on highways.

What it does not know: small streets, traffic, closed roads, and limits on height or weight.
"""
import gzip
import heapq
import json
import sys
from array import array
from functools import lru_cache
from itertools import groupby
from math import asin, cos, radians, sin, sqrt
from pathlib import Path
from threading import Lock

FILE = Path(__file__).with_name('world_roads.bin.gz')
KINDS = ['highway', 'main road', 'road', 'track', 'ferry']
FERRY = KINDS.index('ferry')
# How much longer a kilometre feels on each kind of road
EFFORT = [1, 1.1, 1.25, 2, 2]
FAR_FROM_ROAD = 60_000  # metres: further than this from any road, there is no answer
NOT_CHOSEN = 20  # how much longer a road feels in a country the office did not choose. Never closed: some borders need it.
SHORT_VISIT = 25_000  # metres: a road that runs along a border may cross the line for a moment


def metres(lng1, lat1, lng2, lat2):
    """Straight over the ground between two points."""
    high1, high2 = radians(lat1), radians(lat2)
    part = sin((high2 - high1) / 2) ** 2 + cos(high1) * cos(high2) * sin(radians(lng2 - lng1) / 2) ** 2
    return 12_742_000 * asin(sqrt(min(part, 1)))


class Network:
    """The roads in memory. Point number 5 leads to the points in ends[starts[5]:starts[6]]."""
    def __init__(self):
        with gzip.open(FILE) as file:
            about = json.loads(file.readline())
            for name, kind, length in about['parts']:
                part = array(kind)
                part.frombytes(file.read(length * part.itemsize))
                if sys.byteorder == 'big' and part.itemsize > 1:
                    part.byteswap()
                setattr(self, name, part)
        self.codes = about['codes']
        self.cells = {}  # the points in each square degree
        for point in range(len(self.lngs)):
            self.cells.setdefault((self.lngs[point] // 1000, self.lats[point] // 1000), []).append(point)

    def place(self, point):
        return self.lngs[point] / 1000, self.lats[point] / 1000

    def country(self, point):
        return self.codes[self.countries[point]]

    def closest(self, lng, lat):
        """(metres, point) for the nearest point on land roads, or None."""
        found = None
        wide = min(int(FAR_FROM_ROAD / 111_000 / max(cos(radians(lat)), 0.05)) + 1, 12)
        for column in range(int(lng // 1) - wide, int(lng // 1) + wide + 1):
            for row in range(int(lat // 1) - 1, int(lat // 1) + 2):
                for point in self.cells.get((column, row), ()):
                    if not self.country(point):
                        continue
                    far = metres(lng, lat, *self.place(point))
                    if far <= FAR_FROM_ROAD and (not found or far < found[0]):
                        found = far, point
        return found

    def dijkstra(self, start, end, chosen=None):
        """The points of the easiest way from start to end, or None if no road joins them. chosen: country numbers."""
        effort, came_from, finished = {start: 0}, {}, set()
        waiting = [(0, start)]  # a heap: the closest one always comes out first
        while waiting:
            so_far, point = heapq.heappop(waiting)
            if point == end:
                way = [end]
                while way[-1] != start:
                    way.append(came_from[way[-1]])
                return way[::-1]
            if point in finished:
                continue
            finished.add(point)
            for road in range(self.starts[point], self.starts[point + 1]):
                other = self.ends[road]
                if other in finished:
                    continue
                extra = NOT_CHOSEN if chosen and self.countries[other] not in chosen else 1
                total = so_far + self.lengths[road] * EFFORT[self.kinds[road]] * extra
                if total < effort.get(other, float('inf')):
                    effort[other], came_from[other] = total, point
                    heapq.heappush(waiting, (total, other))
        return None

    def road(self, one, other):
        """(metres, kind) of the road between two points next to each other."""
        return next((self.lengths[road], self.kinds[road]) for road in range(self.starts[one], self.starts[one + 1]) if self.ends[road] == other)


_network, _loading = None, Lock()


def network():
    """Loaded the first time someone needs it, and then kept."""
    global _network
    with _loading:
        if _network is None:
            _network = Network()
    return _network


@lru_cache(maxsize=500)
def _find(start_lng, start_lat, end_lng, end_lat, through):
    roads = network()
    start, end = roads.closest(start_lng, start_lat), roads.closest(end_lng, end_lat)
    if not start or not end:
        return None
    way = roads.dijkstra(start[1], end[1], through and {roads.codes.index(code) for code in ('', *through) if code in roads.codes})
    if not way:
        return None
    pieces = [roads.road(one, other) for one, other in zip(way, way[1:])]
    # The countries in order, without the moments a road just touches a border
    visits, far = [], 0
    for number, point in enumerate(way):
        piece = pieces[number - 1][0] if number else 0
        far += piece
        visits.append((roads.country(point), far))
    stretches = []
    for code, group in groupby((visit for visit in visits if visit[0]), key=lambda visit: visit[0]):
        group = list(group)
        stretches.append([code, group[0][1], group[-1][1]])
    ends = {stretches[0][0], stretches[-1][0]} if stretches else set()
    kept = [
        code for number, (code, came, left) in enumerate(stretches)
        if number in (0, len(stretches) - 1) or left - came >= SHORT_VISIT
        or (code not in ends and sum(b - a for other, a, b in stretches if other == code) >= SHORT_VISIT)
    ]
    return {
        'points': [[start_lat, start_lng], *([roads.lats[point] / 1000, roads.lngs[point] / 1000] for point in way), [end_lat, end_lng]],
        'metres': round(start[0] + sum(length for length, _ in pieces) + end[0]),
        'has_ferry': any(kind == FERRY for _, kind in pieces),
        'countries': [code for code, _ in groupby(kept)],
    }


def find_road(start, end, through=()):
    """
    The way by road between two map points, or None. through makes it stay in those countries where it can, when the
    office chose them. Gives points as [lat, lng], metres, has_ferry and countries. Don't change what it returns: it is kept.
    """
    return _find(round(start.x, 3), round(start.y, 3), round(end.x, 3), round(end.y, 3), tuple(sorted(set(through))))
