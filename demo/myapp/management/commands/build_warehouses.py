"""
Makes world_warehouses.bin.gz, the warehouses, logistics sites and ports of the world. It only has to run again for newer data:

    python manage.py build_warehouses path/to/logistics.csv path/to/warehouse.csv

Both files come from OpenStreetMap through https://overpass-api.de/api/interpreter, with this at the start:

    [out:csv(::type,::id,::lat,::lon,building,industrial,landuse,office,aeroway,name,"name:en",operator,opening_hours,access,disused,abandoned;false;"\\t")][timeout:500];

for warehouse.csv:  nwr[building=warehouse];out center;
and for logistics.csv:
    (nwr[industrial~"^(warehouse|logistics|distributor|distribution|container_terminal|port|storage|container_yard|freight|cold_storage|depot)$"];
    nwr[office=logistics];nwr[aeroway=cargo];nwr[landuse=port];
    nwr[landuse=industrial][name~"logisti|warehous|distribution cent|freight|container|godown|cold stor|entrep",i];);out center;

The data is (c) OpenStreetMap contributors under the Open Database Licence: name them wherever it is shown, and share
world_warehouses.bin.gz under the same licence with anyone who asks for it.
"""
import csv
import re

from django.core.management.base import BaseCommand

from myapp.stops import SCALE, save_places
from myapp.warehouses import WORLD_FILE

PORTS = {'port', 'container_terminal', 'container_yard'}
# Most depots on the map are for buses, councils or trains, so only those that say they are for goods are kept
FOR_GOODS = re.compile(r'logisti|freight|cargo|container|warehous|distribut|godown|haul|transport|\bcfs\b|\bicd\b', re.I)
NOT_FOR_GOODS = re.compile(r'\bbus|coach|tram|metro|taxi|fire|school|railway|autob', re.I)
NOT_FOR_TRUCKS = re.compile('탄약|ammunition|munition|self.?storage|public storage|shurgard|extra space', re.I)


class Command(BaseCommand):
    help = 'Makes the file of warehouses, logistics sites and ports from OpenStreetMap.'

    def add_arguments(self, parser):
        parser.add_argument('files', nargs='+')

    def handle(self, *args, files, **options):
        places = {}
        for path in files:
            with open(path, encoding='utf-8', newline='') as file:
                for row in csv.reader(file, delimiter='\t', quoting=csv.QUOTE_NONE):
                    if len(row) != 16:
                        continue
                    _, _, lat, lng, building, industrial, landuse, office, aeroway, name, english, operator, _, _, disused, abandoned = row
                    label = ' '.join((name or english or operator).replace('"', '').split())[:60]
                    if not lat or 'yes' in (disused, abandoned) or NOT_FOR_TRUCKS.search(label):
                        continue
                    if industrial == 'depot' and building != 'warehouse' and (not FOR_GOODS.search(label) or NOT_FOR_GOODS.search(label)):
                        continue
                    kind = 2 if industrial in PORTS or landuse == 'port' else 0 if building == 'warehouse' or industrial in ('warehouse', 'cold_storage', 'storage') else 1
                    lng, lat = round(float(lng) * SCALE), round(float(lat) * SCALE)
                    key = lng // 40, lat // 40  # about 40 m: the same place drawn twice
                    if key not in places or bool(label) > bool(places[key][4]):
                        places[key] = lng, lat, kind, 0, label
        count = save_places(WORLD_FILE, places.values())
        self.stdout.write(f'Saved {count:,} places, {sum(bool(row[4]) for row in places.values()):,} with a name, {WORLD_FILE.stat().st_size / 1e6:.1f} MB')
