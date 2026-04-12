import os
from django.contrib.gis.utils import LayerMapping
from .models import Countries


countries_mapping = {
    'countries': 'countries',
    'cities': 'cities',
    'postal_code':'postal_code',
    'geom': 'MULTIPOLYGON',
}
country = os.path .abspath(os.path.join(os.path.dirname(__file__),'data/countries'))

def run(verbose=True):
    lm = LayerMapping(Countries, Countries, countries_mapping, transform=False, encoding='iso-8859-1')
    lm.save(strict=True,verbose=verbose)