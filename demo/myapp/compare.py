"""
What a job was expected to cost beside what it really cost, so the next price is better. Only owners see it.

Receipts can't simply be added up: a driver may fill the tank for the next trip, and the way back is often not recorded.
So the figures behind the price are compared instead, and the page does the same sum again with the real ones (estimate.js).
A figure nobody recorded is unknown, never zero.
"""
from datetime import timedelta
from decimal import Decimal
from statistics import median

from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .fuel import KM_PER_MILE, consumption
from .models import Expense, Trips
from .money import is_finished, trip_with_company
from .permissions import IsOwner
from .prices import USUAL, from_records, number, page_units, units_of, working_day
from .steps import stops

LATELY, LOOKED_AT, LAST = timedelta(days=90), 10, 5  # trips
ENOUGH = 3
CLEARLY, SLIGHTLY = Decimal('0.1'), Decimal('0.05')  # how far off a figure has to be
LEARNED = {
    'fuel_price': 'fuel price', 'consumption': 'fuel use', 'road_rate': 'road costs',
}  # repairs come rarely and all at once, so a few trips say nothing about them


def real_figures(trip, currency, units, distance, extra=Decimal(0)):
    """Only what is known. extra is what was expected on top, like a border fee, so it isn't counted twice."""
    found = {}
    fills = list(trip.fill_ups.all())
    if fills and all(one.currency == currency for one in fills) and sum(one.cost for one in fills):
        found['fuel_price'] = sum(one.cost for one in fills) / sum(one.litres for one in fills) * units.litres
    used = consumption(trip, units) if fills else None
    if used and used['value'] > 0:
        found['consumption'] = Decimal(str(used['value']))
    expenses = list(trip.expenses.all())
    if expenses and distance and all(one.currency == currency for one in expenses):
        spent = sum((one.amount for one in expenses if one.kind != Expense.Kind.REPAIR), Decimal(0))
        found['extra'] = min(extra, spent)
        found['road_rate'] = (spent - found['extra']) / distance
        found['repairs'] = sum((one.amount for one in expenses if one.kind == Expense.Kind.REPAIR), Decimal(0))
    return found


def hours_at_stops(trip, now):
    clocks = stops(trip, now)
    if len(clocks) < 2 or any(not clock['ended_at'] for clock in clocks):
        return None
    seconds = sum(max((clock['ended_at'] - clock['counts_from']).total_seconds(), 0) for clock in clocks)
    return Decimal(seconds) / 3600


@api_view(['GET'])
@permission_classes([IsOwner])
def api_compare(request, trip_id):
    trip = trip_with_company(request, trip_id)
    units = units_of(trip.company)
    asked = trip.load_requests.exclude(price=None).order_by('-decided_at', '-id').first()
    if not asked or asked.estimate.get('units') != units.consumption or not asked.estimate.get('distance'):
        return Response({'expected': None})
    expected, currency = asked.estimate, asked.price_currency
    real = {}
    if is_finished(trip):
        real = real_figures(trip, currency, units, Decimal(expected['distance']), Decimal(expected.get('extra') or 0))
        hours = hours_at_stops(trip, timezone.now())
        if hours is not None:
            real['stop_hours'] = hours
    same_money = trip.price is not None and trip.price_currency == currency
    return Response({
        'expected': {name: expected.get(name, '') for name in (*USUAL, 'distance', 'stop_hours', 'days', 'extra')},
        'real': {name: number(value, '0.1' if name in ('stop_hours', 'consumption') else '0.001') for name, value in real.items()},
        'price': trip.price if same_money else asked.price, 'currency': currency, 'is_finished': is_finished(trip),
        'units': page_units(units), **working_day(trip.company, units),
    })


# --- For the agent: figures the owner typed that no longer match what happens ---

def old_figures(company, now):
    """[(name, typed, from the records, how many of the last trips, out of how many)]. Figures from the records follow by themselves."""
    saved, units = company.usual_costs, units_of(company)
    names = [name for name in LEARNED if saved.get(name) and Decimal(saved[name]) > 0]
    if not names or saved.get('units') != units.consumption:
        return []
    currency = saved.get('currency')
    trips = company.trips.filter(
        status=Trips.Status.COMPLETED, drop_off_time__gt=now - LATELY, drop_off_time__lte=now,
    ).select_related('vehicle').prefetch_related('fill_ups', 'expenses').order_by('-drop_off_time', '-id')[:LOOKED_AT]
    real = []
    for trip in trips:
        miles = trip.estimated_distance_miles
        real.append(real_figures(trip, currency, units, Decimal(miles) * KM_PER_MILE / units.km if miles else None))
    records, found = from_records(company, currency, units, now), []
    for name in names:
        typed, last = Decimal(saved[name]), [one[name] for one in real if name in one][:LAST]
        if len(last) < ENOUGH or name not in records:
            continue
        better = Decimal(records[name][0])
        side = 1 if median(last) > typed else -1
        off = sum((value - typed) * side >= typed * CLEARLY for value in last)
        # One odd trip is allowed, and the records as a whole have to agree
        if off >= ENOUGH and off >= len(last) - 1 and (better - typed) * side >= typed * SLIGHTLY:
            found.append((name, saved[name], records[name][0], off, len(last)))
    return found


def follow_records(company, name):
    """Forgets one typed figure. company has to be locked."""
    company.usual_costs = {key: value for key, value in company.usual_costs.items() if key != name}
    company.save(update_fields=['usual_costs'])
