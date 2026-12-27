"""
Price estimates for load requests: what a job should cost, so the owner can choose a price. Only owners see any of it.

Each figure comes from the company's own records where there are enough of them, unless the owner typed their usual
figure. All of them can be changed for one job. This file supplies the figures and keeps the answers. The sum itself
is done on the page (estimate.js), so it changes while the owner types.

It follows fixed rules, not AI. A figure nobody knows stays empty and the page says so, instead of being guessed.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .fuel import KM_PER_MILE, LITRES_PER_UK_GALLON, LITRES_PER_US_GALLON, METRIC, UNITS
from .maps import in_unit
from .models import Company, Expense, FillUp, LoadRequest, Trips
from .money import CENT, CurrencyField, currency_list
from .office import company_of
from .permissions import IsOwner
from .pump_prices import Official, describe, update_soon
from .portal import ALREADY, Status, requests_of
from .rest import speed_in
from .roads import find_road
from .sites import site_for
from .views import refuse

NEAR = 0.6  # degrees, about 65 km: close enough to be the same route
LAST_FILLS = 5  # an average of months would hide that fuel became dearer
FUEL_PRICE_DAYS, FUEL_USE_DAYS, YEAR = timedelta(days=90), timedelta(days=180), timedelta(days=365)
ENOUGH_KM = 300  # driven between full tanks, before fuel use means anything
ENOUGH_TRIPS = 3  # before the costs of past trips say anything about the next
START_PROFIT = 15  # percent. Only a place to start, and the page says so.
LOADING_HOURS = Decimal(1)  # at each end, when nobody has recorded how long it takes
WORKING_HOURS = 10  # of driving and loading in a day, which leaves time for the rests every law asks for
SHOWN = 3
MOST = Decimal(1_000_000_000)

# What an owner can save for every job, and which of them are amounts of money
USUAL = ('consumption', 'fuel_price', 'road_rate', 'truck_rate', 'day_rate', 'empty_percent', 'profit_percent')
MONEY = ('fuel_price', 'road_rate', 'truck_rate', 'day_rate')


def units_of(company):
    return UNITS.get(company.country.code, METRIC) if company.country else METRIC


def volume_per_gallon(units):
    """For miles per gallon: how much of what the pump sells is in that gallon. None for litres per 100 km."""
    if units is METRIC:
        return None
    return (LITRES_PER_US_GALLON if units.volume == 'US gallons' else LITRES_PER_UK_GALLON) / units.litres


def page_units(units):
    """For the sum in estimate.js"""
    return {'distance': units.distance, 'volume': units.volume[:-1], 'consumption': units.consumption, 'volume_per_gallon': volume_per_gallon(units)}


def working_day(company, units):
    speed = speed_in(company.country.code if company.country else None).usual
    return {'speed': round(speed / float(units.km)), 'working_hours': WORKING_HOURS}


def number(value, places='0.01'):
    """Like 185.5, never 185.50 or 1.9E+2"""
    return f'{Decimal(value).quantize(Decimal(places)).normalize():f}'


def fuel_use(company, units, now):
    """(what the company's trucks really burn, how many kilometres that comes from), each measured between full tanks"""
    trucks = defaultdict(list)
    for one in FillUp.objects.filter(vehicle__company=company, filled_at__gt=now - FUEL_USE_DAYS).order_by('odometer_km', 'id'):
        trucks[one.vehicle_id].append(one)
    km = litres = Decimal(0)
    for fills in trucks.values():
        full = [place for place, one in enumerate(fills) if one.full_tank]
        if len(full) > 1:
            km += fills[full[-1]].odometer_km - fills[full[0]].odometer_km
            litres += sum(one.litres for one in fills[full[0] + 1:full[-1] + 1])
    if km < ENOUGH_KM or not litres:
        return None, 0
    if units is METRIC:
        return litres / km * 100, round(km)
    gallons = litres / (volume_per_gallon(units) * units.litres)
    return km / KM_PER_MILE / gallons, round(km)


def from_records(company, currency, units, now):
    """{figure: (its value, what it is based on)} for everything the records can answer, in one currency."""
    found = {}
    used, km = fuel_use(company, units, now)
    if used:
        found['consumption'] = number(used), f'{round(km / units.km):,} {units.distance} between full tanks'

    fills = FillUp.objects.filter(vehicle__company=company, currency=currency, cost__gt=0, filled_at__gt=now - FUEL_PRICE_DAYS).order_by('-filled_at', '-id')[:LAST_FILLS]
    paid = [(one.cost, one.litres) for one in fills]
    if paid:
        a_litre = sum(cost for cost, _ in paid) / sum(litres for _, litres in paid)
        found['fuel_price'] = number(a_litre * units.litres, '0.001'), 'your last fill-up' if len(paid) == 1 else f'your last {len(paid)} fill-ups'

    # Trips where nobody wrote down any cost would make the road look free
    trips = company.trips.filter(status=Trips.Status.COMPLETED, estimated_distance_miles__gt=0, drop_off_time__gt=now - YEAR)
    km, spent, counted = Decimal(0), defaultdict(Decimal), 0
    for trip in trips.prefetch_related('expenses'):
        expenses = trip.expenses.all()
        if not expenses or any(one.currency != currency for one in expenses):
            continue
        counted += 1
        km += Decimal(trip.estimated_distance_miles) * KM_PER_MILE
        for one in expenses:
            spent['truck_rate' if one.kind == Expense.Kind.REPAIR else 'road_rate'] += one.amount
    if counted >= ENOUGH_TRIPS:
        for name, amount in spent.items():
            found[name] = number(amount / km * units.km, '0.001'), f'the expenses of {counted} trips'
    return found


def usual_figures(company, currency, units, now, official=None):
    """{name: {value, source, note}}. source is yours, official (a FuelPrice in this currency), records, start (only a place to begin) or none."""
    saved, records = company.usual_costs, from_records(company, currency, units, now)
    fits = {
        name: saved.get('units') == units.consumption and (name not in MONEY or saved.get('currency') == currency)
        for name in USUAL
    }  # figures typed in another currency, or in miles, would be wrong here
    fits['empty_percent'] = fits['profit_percent'] = True
    start = {'empty_percent': '100', 'profit_percent': str(START_PROFIT)}
    figures = {}
    for name in USUAL:
        if fits[name] and saved.get(name) is not None:
            now_costs = f'Official price: {number(official.price * units.litres)} ({describe(official)})' if name == 'fuel_price' and official else ''
            figures[name] = {'value': saved[name], 'source': 'yours', 'note': now_costs}
        elif name == 'fuel_price' and official:
            paid = f". You paid {records[name][0]} on {records[name][1]}" if name in records else ''
            figures[name] = {'value': number(official.price * units.litres, '0.001'), 'source': 'official', 'note': describe(official) + paid}
        elif name in records:
            figures[name] = {'value': records[name][0], 'source': 'records', 'note': records[name][1]}
        else:
            figures[name] = {'value': start.get(name, ''), 'source': 'start' if name in start else 'none', 'note': ''}
    return figures


def time_at_stops(one, company, client_id, now):
    """Hours for loading and unloading together, from earlier visits when there are enough."""
    hours, known = Decimal(0), 0
    for stop, town in (('pickup', one.pickup_town), ('drop_off', one.drop_off_town)):
        site = town and site_for(company, client_id, stop, town.location, now)
        if site and site['level'] != 'new':
            hours += Decimal(site['usual_minutes']) / 60
            known += 1
        else:
            hours += LOADING_HOURS
    return {'value': number(hours, '0.1'), 'source': 'records' if known else 'start', 'note': 'earlier visits' if known == 2 else 'earlier visits to one of the stops' if known else ''}


def paid_before(company, one):
    """What this route was sold for lately, to anyone."""
    if not one.pickup_town or not one.drop_off_town:
        return []
    trips = company.trips.exclude(price=None).exclude(status=Trips.Status.CANCELLED).filter(
        pickup_location__dwithin=(one.pickup_town.location, NEAR), drop_off_location__dwithin=(one.drop_off_town.location, NEAR),
    ).select_related('client').order_by('-pickup_time', '-id')[:SHOWN]
    return [{
        'trip': trip.id, 'client': trip.client.company_name if trip.client else 'No client', 'day': trip.pickup_time,
        'price': trip.price, 'currency': trip.price_currency,
    } for trip in trips]


def litres_for(company, distance, empty_percent, used):
    """Litres for a job, from figures in the company's own units. The same sum as in estimate.js, or None if something is unknown."""
    if not distance or not used or Decimal(used) <= 0:
        return None
    units = units_of(company)
    total, gallon = Decimal(distance) * (1 + Decimal(empty_percent or 0) / 100), volume_per_gallon(units)
    return total / Decimal(used) * gallon * units.litres if gallon else total * Decimal(used) / 100


def show_estimate(one, currency=None):
    company, now, units = one.company, timezone.now(), units_of(one.company)
    saved = one.estimate if one.price is not None and one.estimate.get('units') == units.consumption else None
    home = company.country.currency if company.country else None
    currency = currency or (one.price_currency if saved else company.usual_costs.get('currency') or home) or 'USD'
    road = one.pickup_town and one.drop_off_town and find_road(one.pickup_town.location, one.drop_off_town.location)
    client = company.clients.filter(email__iexact=one.email).first() if one.email else None
    today = timezone.localdate()
    official = Official(today).for_job(company, one.pickup_town, one.pickup_town and one.pickup_town.location, today, currency)
    return Response({
        'units': page_units(units), **working_day(company, units),
        'currency': currency, 'currencies': currency_list(),
        'distance': in_unit(road['metres'], company)['value'] if road else None, 'has_ferry': bool(road and road['has_ferry']),
        'figures': {**usual_figures(company, currency, units, now, official), 'stop_hours': time_at_stops(one, company, client and client.id, now)},
        'has_usual': any(name in company.usual_costs for name in USUAL),
        'saved': {**saved, 'price': one.price} if saved and one.price_currency == currency else None,
        'before': paid_before(company, one),
    })


# --- Saving ---

def figure(most=MOST, least=0):
    return serializers.DecimalField(max_digits=14, decimal_places=3, min_value=Decimal(least), max_value=Decimal(most), required=False, allow_null=True)


class FiguresSerializer(serializers.Serializer):
    """Empty means that it isn't counted, or for usual figures that the records are used."""
    currency = CurrencyField()
    consumption = figure(1000, '0.1')
    fuel_price = figure()
    road_rate = figure()
    truck_rate = figure()
    day_rate = figure()
    empty_percent = figure(200)
    profit_percent = figure(90)  # of the price, so 100 would need a price without an end


class JobSerializer(FiguresSerializer):
    distance = figure(50_000, '0.1')
    stop_hours = figure(1000)
    days = figure(365)
    extra = figure()
    price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=CENT)


def as_text(data, names):
    """For a JSON column, which has no exact numbers"""
    return {name: number(data[name], '0.001') for name in names if data.get(name) is not None}


@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([IsOwner])
def api_estimate(request, request_id):
    """A saved price goes onto the trip once the request is accepted (see portal.py). The client is never told by the app."""
    one = get_object_or_404(requests_of(request).select_related('company__country', 'pickup_town', 'drop_off_town'), id=request_id)
    if request.method == 'GET':
        update_soon()
        currency = request.query_params.get('currency')
        return show_estimate(one, currency if currency in currency_list() else None)
    data = None
    if request.method == 'PUT':
        serializer = JobSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
    with transaction.atomic():
        locked = LoadRequest.objects.select_for_update().get(id=one.id)
        if locked.status != Status.OPEN:
            return refuse(ALREADY)
        one.price, one.price_currency, one.estimate = None, '', {}
        if data:
            one.price, one.price_currency = data['price'], data['currency']
            one.estimate = {'units': units_of(one.company).consumption, 'priced_on': str(timezone.localdate()), **as_text(data, (*USUAL, 'distance', 'stop_hours', 'days', 'extra'))}
        one.save(update_fields=['price', 'price_currency', 'estimate'])
    return show_estimate(one)


@api_view(['PUT', 'DELETE'])
@permission_classes([IsOwner])
def api_usual_costs(request):
    """The owner's usual figures for every job. Without them, the records are used."""
    company = company_of(request)
    costs = {}
    if request.method == 'PUT':
        serializer = FiguresSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        costs = as_text(serializer.validated_data, USUAL)
        if costs:
            costs.update(currency=serializer.validated_data['currency'], units=units_of(company).consumption)
            old = company.usual_costs
            if old.get('currency') != costs['currency'] and not any(name in costs for name in MONEY):
                # Only a percentage was changed on a job in other money, so their usual amounts stay
                costs.update({name: old[name] for name in (*MONEY, 'currency') if name in old})
    Company.objects.filter(id=company.id).update(usual_costs=costs)
    return Response({'has_usual': bool(costs)})
