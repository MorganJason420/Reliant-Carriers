"""
Makes world_stops.bin.gz, the places a truck can stop at. It only has to run again for newer data:

    python manage.py build_stops path/to/fuel.csv path/to/rest.csv

Both files come from OpenStreetMap through https://overpass-api.de/api/interpreter, with this at the start:

    [out:csv(::type,::lat,::lon,amenity,highway,name,brand,opening_hours,hgv,"fuel:diesel","fuel:HGV_diesel",toilets,shower,access;false;"\\t")][timeout:500];

and then, for fuel.csv:  nwr[amenity=fuel];out center;
and for rest.csv:        (nwr[highway~"^(rest_area|services)$"];nwr[amenity=parking][hgv~"^(yes|designated|only)$"];);out center;

The data is (c) OpenStreetMap contributors under the Open Database Licence: name them wherever it is shown, and share
world_stops.bin.gz under the same licence with anyone who asks for it.
"""
import csv
import gzip
import json
from array import array

from django.core.management.base import BaseCommand

from myapp.stops import FILE, SCALE, cell_of

YES = {'yes', 'designated', 'only'}
KIND_OF = {'rest_area': 1, 'services': 2}


class Command(BaseCommand):
    help = 'Makes the file of fuel, rest areas and truck parking from OpenStreetMap.'

    def add_arguments(self, parser):
        parser.add_argument('files', nargs='+')

    def handle(self, *args, files, **options):
        places = {}
        for path in files:
            with open(path, encoding='utf-8', newline='') as file:
                for row in csv.reader(file, delimiter='\t', quoting=csv.QUOTE_NONE):
                    if len(row) != 14:
                        continue
                    _, lat, lng, amenity, highway, name, brand, hours, hgv, diesel, hgv_diesel, toilets, shower, access = row
                    if not lat or access in ('private', 'no') or hgv == 'no' or diesel == 'no':
                        continue
                    kind = 0 if amenity == 'fuel' else KIND_OF.get(highway, 3)
                    trucks = hgv in YES or hgv_diesel == 'yes'
                    facts = trucks | (hours == '24/7') << 1 | (toilets in YES) << 2 | (shower not in ('', 'no')) << 3
                    lng, lat = round(float(lng) * SCALE), round(float(lat) * SCALE)
                    label = ' '.join((name or brand).split())[:60]
                    key = kind, lng // 20, lat // 20  # about 20 m: the same place drawn twice
                    if key not in places or bool(label) > bool(places[key][4]):
                        places[key] = lng, lat, kind, facts, label
        rows = sorted(places.values(), key=lambda row: (cell_of(row[0] / SCALE, row[1] / SCALE), row))
        starts, names = array('i', [0]), bytearray()
        for row in rows:
            names += row[4].encode()
            starts.append(len(names))
        parts = {
            'lngs': array('i', (row[0] for row in rows)), 'lats': array('i', (row[1] for row in rows)),
            'kinds': array('B', (row[2] for row in rows)), 'facts': array('B', (row[3] for row in rows)), 'name_starts': starts,
        }
        about = {'source': '(c) OpenStreetMap contributors, ODbL 1.0', 'parts': [[name, part.typecode, len(part)] for name, part in parts.items()]}
        with gzip.GzipFile(FILE, 'wb', mtime=0) as file:
            file.write(json.dumps(about).encode() + b'\n')
            for part in parts.values():
                file.write(part.tobytes())
            file.write(names)
        self.stdout.write(f'Saved {len(rows):,} places, {FILE.stat().st_size / 1e6:.1f} MB')
