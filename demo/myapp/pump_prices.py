"""
Official diesel prices, so estimates follow what fuel costs now and not what it cost two months ago.

  Kenya   EPRA, the highest price allowed in each town, from the 15th of each month (epra.go.ke/pump-prices)
  EU      European Commission, Weekly Oil Bulletin, the average in each country (CC BY 4.0, so it has to be named)
  UK      the government's weekly road fuel prices, the average (Open Government Licence)

They include VAT, like the receipts drivers add. Nothing about a company is ever sent: the same public files are read for
everyone. A source that is down or has changed its page leaves the last good prices, and the page shows how old they are.

To add a country: write a function like united_kingdom() below, then add it to SOURCES.
"""
import csv
import io
import logging
import re
import zipfile
from collections import namedtuple
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from html import unescape
from threading import Thread
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from cities.models import City
from django.conf import settings
from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.geos import Point
from django.core.cache import cache
from django.db import close_old_connections
from django.db.models import Max
from django.utils import timezone

from .models import FuelPrice
from .roads import metres

log = logging.getLogger(__name__)
TIMEOUT, BIGGEST = 40, 30_000_000  # seconds, bytes
HISTORY = timedelta(days=400)
FRESH = timedelta(hours=20)
ASK_AGAIN = 6 * 60 * 60  # seconds, also after a source failed
TOO_OLD = timedelta(days=60)
NEAR_TOWN = 100_000  # metres, for a country with a price in each town
CHEAPEST, DEAREST = Decimal('0.2'), Decimal('6')  # euros for a litre. Outside this, a column has moved.

Found = namedtuple('Found', 'country price currency starts_on town lat_lng', defaults=('', None))


class Unreadable(Exception):
    """The source answered with something else than prices."""


def read(url):
    with urlopen(Request(url, headers={'User-Agent': 'fuel-price-reader/1.0'}), timeout=TIMEOUT) as response:
        body = response.read(BIGGEST + 1)
    if len(body) > BIGGEST:
        raise Unreadable('too big')
    return body


# --- The sources ---

def town_places(names):
    """{name: (lat, lng)} for Kenyan towns. A name that could be several places is left out."""
    found = {}
    for name, population, point in City.objects.filter(country__code='KE', name__in=names).order_by('-population').values_list('name', 'population', 'location'):
        if name not in found:
            found[name] = population, point
        elif found[name] and not found[name][0] and metres(*found[name][1].coords, *point.coords) > 20_000:
            found[name] = None
    return {name: (one[1].y, one[1].x) for name, one in found.items() if one}


def kenya():
    page = read('https://epra.go.ke/pump-prices').decode('utf-8', 'replace')
    rows = []
    for row in re.findall(r'(?s)<tr[^>]*>(.*?)</tr>', page):
        cells = {name: ' '.join(unescape(text).split()) for name, text in re.findall(r'(?s)<td[^>]*views-field-field-([\w-]+)"[^>]*>([^<]*)</td>', row)}
        if {'from', 'pump-town', 'diesel-ago'} <= set(cells):
            try:
                rows.append((cells['pump-town'], Decimal(cells['diesel-ago']), datetime.strptime(cells['from'], '%d-%m-%Y').date()))
            except (InvalidOperation, ValueError):
                continue  # one bad line
    places = town_places({town for town, _, _ in rows})
    return [Found('KE', price, 'KES', day, town, places.get(town)) for town, price, day in rows if 20 < price < 2000]


EU_NAMES = {
    'Austria': 'AT', 'Belgium': 'BE', 'Bulgaria': 'BG', 'Croatia': 'HR', 'Cyprus': 'CY', 'Czechia': 'CZ', 'Denmark': 'DK', 'Estonia': 'EE', 'Finland': 'FI',
    'France': 'FR', 'Germany': 'DE', 'Greece': 'GR', 'Hungary': 'HU', 'Ireland': 'IE', 'Italy': 'IT', 'Latvia': 'LV', 'Lithuania': 'LT', 'Luxembourg': 'LU',
    'Malta': 'MT', 'Netherlands': 'NL', 'Poland': 'PL', 'Portugal': 'PT', 'Romania': 'RO', 'Slovakia': 'SK', 'Slovenia': 'SI', 'Spain': 'ES', 'Sweden': 'SE',
}
OWN_MONEY = {'CZ': 'CZK', 'DK': 'DKK', 'HU': 'HUF', 'PL': 'PLN', 'RO': 'RON', 'SE': 'SEK'}
SHEET = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'


def sheet_cells(body):
    """{'A1': 'text or number'} of the first sheet"""
    with zipfile.ZipFile(io.BytesIO(body)) as book:
        if sum(one.file_size for one in book.infolist()) > BIGGEST:
            raise Unreadable('too big')
        texts = [''.join(part.text or '' for part in one.iter(f'{SHEET}t')) for one in ElementTree.fromstring(book.read('xl/sharedStrings.xml'))]
        cells = {}
        for cell in ElementTree.fromstring(book.read('xl/worksheets/sheet1.xml')).iter(f'{SHEET}c'):
            value = cell.find(f'{SHEET}v')
            if value is not None and value.text:
                cells[cell.get('r')] = texts[int(value.text)] if cell.get('t') == 's' else value.text
        return cells


def euro_rates():
    """{'SEK': 11.2}: what one euro is worth, by the European Central Bank"""
    page = read('https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml').decode()
    return {code: Decimal(rate) for code, rate in re.findall(r"""currency=['"](\w{3})['"]\s+rate=['"]([\d.]+)['"]""", page)}


def european_union():
    site = 'https://energy.ec.europa.eu'
    page = read(f'{site}/data-and-analysis/weekly-oil-bulletin_en').decode('utf-8', 'replace')
    link = next((one for one in re.findall(r'href="(/document/download/[^"]+\.xlsx)"', page) if re.search(r'(?i)prices%20with%20tax', one)), None)
    if not link:
        raise Unreadable('no file on the page')
    cells = sheet_cells(read(site + unescape(link)))
    if cells.get('A1') != 'in EUR' or 'Automotive gas oil' not in cells.get('C1', '') or cells.get('C2') != '1000 l':
        raise Unreadable('the columns have moved')
    day = date.fromisoformat(cells['A2'][:10])
    try:
        rates = euro_rates()
    except (OSError, ValueError):
        rates = {}  # then only the countries with the euro
    found = []
    for row in range(3, 60):
        code = EU_NAMES.get(cells.get(f'A{row}', '').strip())
        if not code or not cells.get(f'C{row}'):
            continue
        litre, currency = Decimal(cells[f'C{row}']) / 1000, OWN_MONEY.get(code, 'EUR')
        if CHEAPEST < litre < DEAREST and (currency == 'EUR' or currency in rates):
            found.append(Found(code, litre * rates.get(currency, 1), currency, day))
    return found


def united_kingdom():
    page = read('https://www.gov.uk/government/statistics/weekly-road-fuel-prices').decode('utf-8', 'replace')
    links = set(re.findall(r'https://assets\.publishing\.service\.gov\.uk/media/[^"]+\.csv', page))
    found = []
    for link in links:
        for line in csv.DictReader(io.StringIO(read(link).decode('utf-8-sig'))):
            diesel = next((value for name, value in line.items() if name and 'ULSD' in name and 'Pump price' in name), None)
            try:
                price, day = Decimal(diesel or '') / 100, datetime.strptime(line['Date'], '%d/%m/%Y').date()
            except (InvalidOperation, KeyError, ValueError):
                continue
            if CHEAPEST < price < DEAREST:
                found.append(Found('GB', price, 'GBP', day))
    return found


# The countries, how to read them, the fewest prices a good answer has, and what we call the source
Source = namedtuple('Source', 'countries read fewest name is_most')
SOURCES = (
    Source(('KE',), kenya, 100, 'EPRA', True),
    Source(tuple(EU_NAMES.values()), european_union, 15, 'European Commission, Weekly Oil Bulletin', False),
    Source(('GB',), united_kingdom, 50, 'UK government', False),
)
SOURCE_OF = {code: source for source in SOURCES for code in source.countries}
# Whose money it is, when only one country with prices uses it
COUNTRY_OF_MONEY = {'KES': 'KE', 'GBP': 'GB', **{money: code for code, money in OWN_MONEY.items()}}


# --- Keeping them ---

def update(source):
    """Returns how many prices were saved."""
    found = source.read()
    if len(found) < source.fewest:
        raise Unreadable(f'only {len(found)} prices')
    today, now = timezone.localdate(), timezone.now()
    rows = {
        (one.country, one.town, one.starts_on): FuelPrice(
            country=one.country, town=one.town, starts_on=one.starts_on, price=round(one.price, 4), currency=one.currency, fetched_at=now,
            location=Point(one.lat_lng[1], one.lat_lng[0], srid=4326) if one.lat_lng else None)
        for one in found if today - HISTORY < one.starts_on <= today + timedelta(days=7)
    }
    if not rows:
        raise Unreadable('no recent prices')
    FuelPrice.objects.bulk_create(
        rows.values(), batch_size=1000, update_conflicts=True, unique_fields=['country', 'town', 'starts_on'],
        update_fields=['price', 'currency', 'location', 'fetched_at'])
    return len(rows)


def update_all():
    """{source: how many were saved, or None when it failed}"""
    result = {}
    for source in SOURCES:
        try:
            result[source.name] = update(source)
        except Exception as error:  # whatever another website does, the app goes on with the prices it has
            log.warning('Fuel prices from %s were not updated: %s: %s', source.name, type(error).__name__, error)
            result[source.name] = None
    return result


def update_soon():
    """Reads the sources again when they are a day old, without making anyone wait. The next page has the new prices."""
    if not settings.READ_FUEL_PRICES or not cache.add('fuel-prices-asked', True, ASK_AGAIN):
        return
    last = dict(FuelPrice.objects.values_list('country').annotate(last=Max('fetched_at')))
    if all(any(last.get(code, timezone.now() - 2 * FRESH) > timezone.now() - FRESH for code in source.countries) for source in SOURCES):
        return

    def work():
        try:
            update_all()
        finally:
            close_old_connections()
    Thread(target=work, daemon=True, name='fuel-prices').start()


# --- Using them ---

@lru_cache(maxsize=4096)
def country_at(lng, lat):
    point = Point(lng, lat, srid=4326)
    town = City.objects.filter(location__dwithin=(point, 0.5)).order_by(Distance('location', point)).select_related('country').first()
    return town and town.country.code


class Official:
    """Looks prices up, and asks the database only once for each country."""

    def __init__(self, since):
        self.since, self.known = since - TOO_OLD, {}

    def on(self, code, point, day):
        """The FuelPrice that counted on a day at a place, or None"""
        if code not in SOURCE_OF:
            return None
        if code not in self.known:
            self.known[code] = list(FuelPrice.objects.filter(country=code, starts_on__gte=self.since).order_by('starts_on'))
        valid = [one for one in self.known[code] if day - TOO_OLD < one.starts_on <= day]
        if not valid:
            return None
        newest = [one for one in valid if one.starts_on == valid[-1].starts_on]
        if not newest[0].town:
            return newest[0]
        far, best = min(((metres(*one.location.coords, *point.coords), one) for one in newest if one.location), key=lambda pair: pair[0], default=(0, None)) if point else (0, None)
        return best if best and far <= NEAR_TOWN else None

    def paid_at(self, currency, point, day):
        """The same for a fill-up, where only the money and the place on the map are known"""
        code = COUNTRY_OF_MONEY.get(currency) or (country_at(round(point.x, 2), round(point.y, 2)) if currency == 'EUR' else None)
        found = self.on(code, point, day)
        return found if found and found.currency == currency else None

    def for_job(self, company, town, point, day, currency=None):
        """Where the load is picked up, or else in the company's own country"""
        for code in (town and town.country.code, company.country and company.country.code):
            found = self.on(code, point, day)
            if found and currency in (None, found.currency):
                return found
        return None


def is_most(price):
    """Whether it is the highest price allowed, and not an average"""
    return SOURCE_OF[price.country].is_most


def day_of(date):
    return f'{date.day} {date:%b %Y}'


def describe(price):
    where = f'the most allowed in {price.town}' if is_most(price) else 'the average in the country'
    changed = ', changed from euros' if price.country in OWN_MONEY else ''
    return f'{SOURCE_OF[price.country].name}, {where}, from {day_of(price.starts_on)}, with VAT{changed}'
