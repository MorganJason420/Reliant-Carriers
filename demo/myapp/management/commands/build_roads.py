"""
Makes world_roads.bin.gz, the road network that roads.py searches. It only has to run again for newer data:

    python manage.py build_roads path/to/ne_10m_roads.shp path/to/ne_10m_admin_0_countries.shp

Both files are from naturalearthdata.com and are in the public domain. The roads were drawn for maps, not for finding
the way, so many pieces stop just short of each other. This joins those, and leaves out points that hardly bend.
"""
import gzip
import json
from array import array
from collections import defaultdict
from math import cos, floor, radians

from django.contrib.gis.gdal import DataSource
from django.contrib.gis.geos import Point
from django.core.management.base import BaseCommand

from myapp.roads import FERRY, FILE, KINDS, metres

SAME_PLACE = 3  # decimals: points within about 100 m are one crossing
DEAD_END_GAP, ISLAND_GAP = 3_000, 6_000  # metres
BEND = 0.0025  # degrees: a point this close to the straight line is left out
KIND_OF = {
    'Major Highway': 0, 'Beltway': 0, 'Bypass': 0, 'Secondary Highway': 1, 'Road': 2, 'Unknown': 2, 'Track': 3,
    'Ferry Route': FERRY, 'Ferry, seasonal': FERRY,
}
JOIN = 2  # the kind of the short pieces that close a gap


class Grid:
    """Finds the points near a place without looking at all of them."""
    def __init__(self, nodes, size=0.06):
        self.size, self.cells = size, defaultdict(list)
        for node in nodes:
            self.cells[floor(node[0] / size), floor(node[1] / size)].append(node)

    def near(self, node, limit):
        x, y = floor(node[0] / self.size), floor(node[1] / self.size)
        wide = min(int(limit / 111_000 / self.size / max(cos(radians(node[1])), 0.1)) + 1, 12)
        for column in range(x - wide, x + wide + 1):
            for row in (y - 1, y, y + 1):
                for other in self.cells.get((column, row), ()):
                    far = metres(*node, *other)
                    if far <= limit:
                        yield far, other


class Command(BaseCommand):
    help = 'Makes the road network file from Natural Earth roads and countries.'

    def add_arguments(self, parser):
        parser.add_argument('roads')
        parser.add_argument('countries')

    def handle(self, *args, roads, countries, **options):
        self.links = defaultdict(dict)  # {point: {next point: kind}}
        for feature in DataSource(roads)[0]:
            if feature.geom is None:
                continue
            shape = feature.geom.coords
            for line in (shape if isinstance(shape[0][0], tuple) else [shape]):
                points = [(round(lng, SAME_PLACE), round(lat, SAME_PLACE)) for lng, lat, *_ in line]
                for one, other in zip(points, points[1:]):
                    self.join(one, other, KIND_OF[feature.get('type')])
        self.stdout.write(f'{len(self.links):,} points')
        self.stdout.write(f'{self.close_dead_ends():,} dead ends joined')
        self.stdout.write(f'{self.connect_islands():,} separate pieces joined')
        self.straighten()
        self.save(self.countries_of(DataSource(countries)[0]))

    def join(self, one, other, kind):
        if one != other:
            kind = min(kind, self.links[one].get(other, kind))
            self.links[one][other] = self.links[other][one] = kind

    def close_dead_ends(self):
        """A road that just stops is joined to the closest other road, but not to itself further back."""
        grid, joined = Grid(self.links), 0
        ends = [node for node, links in self.links.items() if len(links) == 1 and FERRY not in links.values()]
        for end in ends:
            own, edge = {end: 0}, [end]
            while edge:
                node = edge.pop()
                for other in self.links[node]:
                    far = own[node] + metres(*node, *other)
                    if far < DEAD_END_GAP * 3 and far < own.get(other, float('inf')):
                        own[other] = far
                        edge.append(other)
            closest = min((found for found in grid.near(end, DEAD_END_GAP) if found[1] not in own), default=None)
            if closest:
                self.join(end, closest[1], JOIN)
                joined += 1
        return joined

    def connect_islands(self):
        """Pieces of road that still touch nothing are joined where they come closest, the shortest gaps first."""
        piece = {}
        for start in self.links:
            if start in piece:
                continue
            piece[start], edge = start, [start]
            while edge:
                for other in self.links[edge.pop()]:
                    if other not in piece:
                        piece[other] = start
                        edge.append(other)
        sizes = defaultdict(int)
        for name in piece.values():
            sizes[name] += 1
        biggest = max(sizes, key=sizes.get)
        grid, gaps = Grid(self.links), {}
        for node, name in piece.items():
            if name == biggest:
                continue
            for far, other in grid.near(node, ISLAND_GAP):
                pair = tuple(sorted((name, piece[other])))
                if pair[0] != pair[1] and far < gaps.get(pair, (ISLAND_GAP + 1,))[0]:
                    gaps[pair] = (far, node, other)
        for _, node, other in gaps.values():
            self.join(node, other, JOIN)
        return len(gaps)

    def straighten(self):
        """Leaves out the points between two crossings that lie almost on a straight line."""
        kept, done = defaultdict(dict), set()

        def is_crossing(node):
            return len(self.links[node]) != 2 or len(set(self.links[node].values())) > 1

        def add(line, kind):
            first, last = line[0], line[-1]
            stack, keep = [(0, len(line) - 1)], {0, len(line) - 1}
            while stack:
                start, end = stack.pop()
                (x1, y1), (x2, y2) = line[start], line[end]
                dx, dy = x2 - x1, y2 - y1
                size = (dx * dx + dy * dy) ** 0.5
                worst, place = 0, None
                for number in range(start + 1, end):
                    x, y = line[number][0] - x1, line[number][1] - y1
                    off = abs(dx * y - dy * x) / size if size else (x * x + y * y) ** 0.5
                    if off > worst:
                        worst, place = off, number
                if worst > BEND or (first == last and place and (start, end) == (0, len(line) - 1)):
                    keep.add(place)
                    stack += [(start, place), (place, end)]
            # The real length is kept, so leaving out bends does not make roads shorter
            order = sorted(keep)
            for start, end in zip(order, order[1:]):
                far = sum(metres(*line[number], *line[number + 1]) for number in range(start, end))
                one, other = line[start], line[end]
                if one != other and far < kept[one].get(other, (float('inf'),))[0]:
                    kept[one][other] = kept[other][one] = (far, kind)

        for start in self.links:
            if not is_crossing(start):
                continue
            for step, kind in self.links[start].items():
                if (start, step) in done:
                    continue
                line = [start, step]
                while not is_crossing(line[-1]):
                    line.append(next(node for node in self.links[line[-1]] if node != line[-2]))
                done |= {(line[0], line[1]), (line[-1], line[-2])}
                add(line, kind)
        self.links = kept
        self.nodes = list(kept)

    def countries_of(self, layer):
        """The country of each point. Ferries at sea get none."""
        shapes = []
        for feature in layer:
            code = feature.get('ISO_A2_EH')
            if len(code) == 2:
                geom = feature.geom.geos
                for part in (geom if geom.geom_type == 'MultiPolygon' else [geom]):
                    shapes.append((part.extent, part.prepared, code))
        cells = defaultdict(list)  # which shapes could hold the points of each square degree
        for shape in shapes:
            (x1, y1, x2, y2), _, _ = shape
            for x in range(floor(x1), floor(x2) + 1):
                for y in range(floor(y1), floor(y2) + 1):
                    cells[x, y].append(shape)
        found = []
        for lng, lat in self.nodes:
            point = Point(lng, lat)
            found.append(next((
                code for (x1, y1, x2, y2), shape, code in cells.get((floor(lng), floor(lat)), ())
                if x1 <= lng <= x2 and y1 <= lat <= y2 and shape.contains(point)
            ), ''))
        return found

    def save(self, countries):
        number = {node: index for index, node in enumerate(self.nodes)}
        codes = sorted(set(countries))
        starts, ends, lengths, kinds = array('i', [0]), array('i'), array('i'), array('B')
        for node in self.nodes:
            for other, (far, kind) in self.links[node].items():
                ends.append(number[other])
                lengths.append(max(round(far), 1))
                kinds.append(kind)
            starts.append(len(ends))
        parts = {
            'lngs': array('i', (round(node[0] * 1000) for node in self.nodes)),
            'lats': array('i', (round(node[1] * 1000) for node in self.nodes)),
            'countries': array('B', (codes.index(code) for code in countries)),
            'starts': starts, 'ends': ends, 'lengths': lengths, 'kinds': kinds,
        }
        about = {'codes': codes, 'kinds': KINDS, 'parts': [[name, part.typecode, len(part)] for name, part in parts.items()]}
        with gzip.GzipFile(FILE, 'wb', mtime=0) as file:
            file.write(json.dumps(about).encode() + b'\n')
            for part in parts.values():
                file.write(part.tobytes())
        self.stdout.write(f'Saved {len(self.nodes):,} points and {len(ends) // 2:,} roads, {FILE.stat().st_size / 1e6:.1f} MB')
