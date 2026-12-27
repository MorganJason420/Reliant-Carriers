"""
Regular trips: the same trip on the same weekdays, such as every Monday and Thursday from Nairobi to Mombasa.

The office sets it once. For each coming day the agent then looks for a truck and driver who are free, rested and have
valid papers (see matcher.py), and a person approves it, changes it or skips that day. Nothing is planned by itself.

A day that was dealt with has one RegularTripDay, so the same day is never planned twice. Times are kept as the clock
in the pickup and drop-off town, so 08:00 stays 08:00 when summer time starts.
"""
import copy
import math
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from cities.models import City, Country
from django.contrib.gis.db.models.functions import Distance
from django.db import transaction
from django.db.models import Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .asking import bring_up_to_date
from .matcher import find_matches, straight, usual_loading
from .models import Cargo, Client, Company, Driver, RegularTrip, RegularTripDay, Trips, Vehicle
from .office import OfficeTripSerializer, OwnCompanyField, company_of, person_name, save
from .permissions import IsOffice
from .roads import find_road
from .views import refuse

SHOWN_DAYS, LOOK_AHEAD = 6, timedelta(days=60)
AT_ONCE = 10  # days the agent prepares at the same time. The others follow as these are decided.
REPEAT_BACK, REPEAT_TIMES, STILL_GOING = timedelta(days=42), 4, timedelta(days=10)
NEAR = 0.05  # degrees, about 5 km: the same place
SOON, YEARS = timedelta(hours=24), timedelta(days=5 * 365)
METRES_PER_MILE = 1609.344
WEEKDAYS = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')
DEALT_WITH = 'This day was already planned or skipped.'


# --- Days and times ---

def zone_of(name):
    try:
        return ZoneInfo(name)
    except (KeyError, TypeError, ValueError, OSError):  # a town without a known time zone
        return ZoneInfo('UTC')


def times_on(regular, day):
    pickup = datetime.combine(day, regular.pickup_clock, zone_of(regular.pickup_zone))
    drop_off = datetime.combine(day + timedelta(days=regular.drop_off_days), regular.drop_off_clock, zone_of(regular.drop_off_zone))
    return pickup, drop_off


def runs_on(regular, day):
    if day < regular.starts_on or (regular.ends_on and day > regular.ends_on) or day.weekday() not in regular.weekdays:
        return False
    first_monday = regular.starts_on - timedelta(days=regular.starts_on.weekday())
    return (day - first_monday).days // 7 % regular.every_weeks == 0


def coming(regular, now, until):
    """The days from now on, also the ones that were dealt with: (day, pickup, drop-off)."""
    if regular.is_paused:
        return
    day = max(now.astimezone(zone_of(regular.pickup_zone)).date(), regular.starts_on)
    while True:
        pickup, drop_off = times_on(regular, day)
        if pickup > until or (regular.ends_on and day > regular.ends_on):
            return
        if pickup > now and runs_on(regular, day):
            yield day, pickup, drop_off
        day += timedelta(days=1)


# --- For the agent ---

def to_prepare(company, now):
    """Days that need a truck and driver soon, the first pickup first."""
    found = []
    for regular in company.regular_trips.filter(is_paused=False).select_related('client', 'driver', 'vehicle', 'company__country').prefetch_related('days'):
        done = {one.day for one in regular.days.all()}
        found += [(regular, *one) for one in coming(regular, now, now + timedelta(days=regular.prepare_days)) if one[0] not in done]
    return sorted(found, key=lambda one: (one[2], one[0].id))[:AT_ONCE]


def match(regular, pickup, drop_off, now):
    """The best pair who can be on time at both ends, or None, and why the usual ones are not in it."""
    road = find_road(regular.pickup_location, regular.drop_off_location)
    found = find_matches(regular.company, {
        'pickup': regular.pickup_location, 'drop_off': regular.drop_off_location, 'start': pickup, 'end': drop_off, 'has_end': True,
        'metres': road['metres'] if road else straight(regular.pickup_location, regular.drop_off_location), 'has_road': bool(road),
        'last_day': timezone.localdate(drop_off), 'weight': regular.weight_kg or 0, 'type': None, 'no_thanks': {}, 'unsafe_trucks': set(),
        'loading': usual_loading(regular.company, regular.client_id, regular.pickup_location, now),
        'usual': {'driver': regular.driver_id, 'truck': regular.vehicle_id},
    })
    best = next((one for one in found['options'] if one['arrival'] and not one['late_minutes'] and not one['late_start_minutes']), None)
    why = {one['name']: one['why'] for one in found['left_out']}
    notes = []
    for kind, usual, name in (
        ('driver', regular.driver, regular.driver and person_name(regular.driver)),
        ('truck', regular.vehicle, regular.vehicle and regular.vehicle.registration_number),
    ):
        if usual and not (best and best[kind]['id'] == usual.id):
            notes.append(f'Your usual {kind} {name} {why[name]}.' if name in why else f'Your usual {kind} {name} would not be on time.')
    return best, notes


def make_trip(regular, day, driver, vehicle, by):
    """Use it inside a transaction, with the company locked."""
    pickup, drop_off = times_on(regular, day)
    road = find_road(regular.pickup_location, regular.drop_off_location)
    trip = Trips.objects.create(
        company=regular.company, driver=driver, vehicle=vehicle, client=regular.client, current_cycle_used_hrs=0,
        pickup_location=regular.pickup_location, current_location=regular.pickup_location, drop_off_location=regular.drop_off_location,
        pickup_time=pickup, drop_off_time=drop_off, price=regular.price, price_currency=regular.price_currency,
        estimated_distance_miles=road['metres'] / METRES_PER_MILE if road else None,
    )
    if regular.cargo:
        Cargo.objects.create(trip=trip, description=regular.cargo, quantity=regular.quantity, weight_kg=regular.weight_kg, notes=regular.notes)
    regular.days.create(day=day, trip=trip, decided_by=by)
    bring_up_to_date(trip, by, ask=regular.ask_driver)
    return trip


def skip(regular, day, by):
    """False when the day was already dealt with."""
    _, is_new = regular.days.get_or_create(day=day, defaults={'decided_by': by})
    return is_new


# --- Trips that people keep typing again ---

def town_at(point):
    return City.objects.filter(location__dwithin=(point, 0.5)).order_by(Distance('location', point), '-population').first()


def repeated(company, now):
    """[(latest trip, weekdays, how many trips)] for routes that went out on the same weekday in four of the last six weeks."""
    groups = defaultdict(list)
    trips = company.trips.exclude(client=None).exclude(status=Trips.Status.CANCELLED).filter(
        regular_days=None, pickup_time__gt=now - REPEAT_BACK, pickup_time__lte=now).select_related('client').order_by('pickup_time', 'id')
    for trip in trips:
        ends = [round(number, 2) for point in (trip.pickup_location, trip.drop_off_location) for number in (point.x, point.y)]
        groups[(trip.client_id, *ends)].append(trip)
    known, found = list(company.regular_trips.all()), []
    for (client, *_), ones in groups.items():
        last = ones[-1]
        if len(ones) < REPEAT_TIMES or any(
            one.client_id == client and one.pickup_location.distance(last.pickup_location) < NEAR
            and one.drop_off_location.distance(last.drop_off_location) < NEAR for one in known):
            continue
        town = town_at(last.pickup_location)
        days = {trip.id: trip.pickup_time.astimezone(zone_of(town and town.timezone)).date() for trip in ones}
        by_weekday = defaultdict(set)
        for day in days.values():
            by_weekday[day.weekday()].add(day)
        weekdays = sorted(
            number for number, dates in by_weekday.items() if len(dates) >= REPEAT_TIMES and max(dates) >= now.date() - STILL_GOING)
        if weekdays:
            same = [trip for trip in ones if days[trip.id].weekday() in weekdays]
            found.append((same[-1], weekdays, len(same)))
    return found


# --- What React sends and gets back ---

class RegularTripSerializer(serializers.ModelSerializer):
    pickup_town = serializers.PrimaryKeyRelatedField(queryset=City.objects.all(), write_only=True)
    drop_off_town = serializers.PrimaryKeyRelatedField(queryset=City.objects.all(), write_only=True)
    weekdays = serializers.ListField(child=serializers.IntegerField(min_value=0, max_value=6), allow_empty=False, max_length=7)
    client = OwnCompanyField(queryset=Client.objects.all(), required=False, allow_null=True)
    driver = OwnCompanyField(queryset=Driver.objects.select_related('user'), required=False, allow_null=True)
    vehicle = OwnCompanyField(queryset=Vehicle.objects.all(), required=False, allow_null=True)

    class Meta:
        model = RegularTrip
        fields = [
            'id', 'pickup_town', 'drop_off_town', 'weekdays', 'every_weeks', 'starts_on', 'ends_on', 'pickup_clock', 'drop_off_days', 'drop_off_clock',
            'client', 'driver', 'vehicle', 'cargo', 'quantity', 'weight_kg', 'notes', 'price', 'price_currency', 'prepare_days', 'ask_driver', 'is_paused',
        ]

    def get_fields(self):
        fields = super().get_fields()
        if not self.context['is_owner']:  # what clients pay is for owners only
            del fields['price'], fields['price_currency']
        return fields

    def validate_weekdays(self, days):
        return sorted(set(days))

    def validate_weight_kg(self, weight):
        if weight is not None and not math.isfinite(weight):  # "nan" counts as a number in Python
            raise serializers.ValidationError('A valid number is required.')
        return weight

    def validate_price_currency(self, currency):
        if currency and not Country.objects.filter(currency=currency).exists():
            raise serializers.ValidationError('Choose a currency from the list.')
        return currency

    def validate(self, data):
        for stop in ('pickup', 'drop_off'):
            town = data.pop(f'{stop}_town', None)
            if town:
                data.update({
                    f'{stop}_town': town, f'{stop}_name': str(town.name), f'{stop}_location': town.location, f'{stop}_zone': str(zone_of(town.timezone)),
                })
        old = self.instance
        whole = copy.copy(old) if old else RegularTrip()
        for name, value in data.items():
            setattr(whole, name, value)
        latest = timezone.localdate() + YEARS
        for name in ('starts_on', 'ends_on'):
            if data.get(name) and data[name] > latest:
                raise serializers.ValidationError({name: 'Choose a day within five years.'})
        if whole.ends_on and whole.ends_on < whole.starts_on:
            raise serializers.ValidationError({'ends_on': 'The last day must be after the first.'})
        if whole.price is not None and not whole.price_currency or whole.price is None and whole.price_currency:
            raise serializers.ValidationError({'price_currency': 'A price needs both an amount and a currency.'})
        if 'price' in data and (not old or (old.price, old.price_currency) != (whole.price, whole.price_currency)):
            data['priced_on'] = timezone.localdate() if whole.price is not None else None
        pickup, drop_off = times_on(whole, whole.starts_on)
        if drop_off.astimezone(ZoneInfo('UTC')) <= pickup.astimezone(ZoneInfo('UTC')):
            raise serializers.ValidationError({'drop_off_clock': 'The drop-off must be after the pickup.'})
        driver = data.get('driver')
        if driver and driver != (old and old.driver) and driver.user and not driver.user.is_active:
            raise serializers.ValidationError({'driver': f'{person_name(driver)} no longer has access.'})
        return data

    def to_representation(self, regular):
        now, dealt = timezone.now(), {one.day: one for one in regular.days.all()}
        days = []
        for day, pickup, drop_off in coming(regular, now, now + LOOK_AHEAD):
            if len(days) == SHOWN_DAYS:
                break
            one = dealt.get(day)
            trip = one and one.trip
            days.append({
                'day': day, 'pickup_time': pickup, 'drop_off_time': drop_off, 'trip': trip and trip.id, 'driver': trip and person_name(trip.driver),
                'truck': trip and trip.vehicle and trip.vehicle.registration_number,
                'state': 'waiting' if not one else trip.status if trip else 'skipped',
                'is_preparing': not one and pickup <= now + timedelta(days=regular.prepare_days),
            })
        return {
            **super().to_representation(regular),
            'pickup': {'id': regular.pickup_town_id, 'name': regular.pickup_name}, 'drop_off': {'id': regular.drop_off_town_id, 'name': regular.drop_off_name},
            'client_name': regular.client and regular.client.company_name, 'driver_name': regular.driver and person_name(regular.driver),
            'truck_name': regular.vehicle and regular.vehicle.registration_number, 'days': days,
        }


def regulars_of(request):
    # Only the days that can still be shown, not years of old ones
    recent = RegularTripDay.objects.filter(day__gte=timezone.localdate() - timedelta(days=2)).select_related('trip__driver', 'trip__vehicle')
    return company_of(request).regular_trips.select_related('client', 'driver', 'vehicle', 'company__country').prefetch_related(Prefetch('days', queryset=recent))


def context_of(request):
    return {'company': company_of(request), 'user': request.user, 'is_owner': request.user.membership.is_owner}


@api_view(['GET', 'POST'])
@permission_classes([IsOffice])
def api_regular_trips(request):
    context = context_of(request)
    if request.method == 'GET':
        return Response(RegularTripSerializer(regulars_of(request).order_by('is_paused', 'pickup_name', 'id'), many=True, context=context).data)
    serializer = RegularTripSerializer(data=request.data, context=context)
    serializer.is_valid(raise_exception=True)
    serializer.save(company=context['company'])
    return Response(serializer.data, status=201)


@api_view(['GET', 'PATCH'])
@permission_classes([IsOffice])
def api_regular_trip(request, regular_id):
    """Changes count for the days that are not planned yet. Trips that were already made stay as they are."""
    regular = get_object_or_404(regulars_of(request), id=regular_id)
    if request.method == 'PATCH':
        serializer = RegularTripSerializer(regular, data=request.data, partial=True, context=context_of(request))
        serializer.is_valid(raise_exception=True)
        serializer.save()
        regular = regulars_of(request).get(id=regular_id)
    return Response(RegularTripSerializer(regular, context=context_of(request)).data)


@api_view(['GET'])
@permission_classes([IsOffice])
def api_regular_from(request, trip_id):
    """A trip that exists, as the start of a regular one. Nothing is saved."""
    trip = get_object_or_404(company_of(request).trips.select_related('company'), id=trip_id)

    towns = {'pickup': town_at(trip.pickup_location), 'drop_off': town_at(trip.drop_off_location)}
    start, end = (time.astimezone(zone_of(town and town.timezone)) for time, town in zip((trip.pickup_time, trip.drop_off_time), towns.values()))
    cargo = list(trip.cargo.all())
    weights = [item.weight_kg for item in cargo if item.weight_kg]
    return Response({
        **{name: {'id': town.id, 'name': town.name} if town else None for name, town in towns.items()},
        'weekdays': [start.weekday()], 'pickup_clock': f'{start:%H:%M}', 'drop_off_clock': f'{end:%H:%M}',
        'drop_off_days': min(max((end.date() - start.date()).days, 0), 14), 'client': trip.client_id, 'driver': trip.driver_id, 'vehicle': trip.vehicle_id,
        'cargo': ', '.join(item.description for item in cargo)[:200], 'quantity': sum(item.quantity for item in cargo) or 1,
        'weight_kg': sum(weights) if weights else None,
        **({'price': trip.price, 'price_currency': trip.price_currency} if request.user.membership.is_owner else {}),
    })


@api_view(['GET', 'POST', 'DELETE'])
@permission_classes([IsOffice])
def api_regular_day(request, regular_id, day):
    """
    One day. GET gives it filled in for the trip form, POST saves that form, or skips the day with {"skip": true}.
    DELETE brings a day back that was skipped, or whose trip was cancelled.
    """
    get_object_or_404(regulars_of(request), id=regular_id)
    try:
        day = parse_date(day)
    except ValueError:  # like 2026-02-31
        day = None
    now = timezone.now()
    with transaction.atomic():
        Company.objects.select_for_update().get(id=company_of(request).id)  # one decision at a time, also with the agent's
        regular = company_of(request).regular_trips.select_related('company', 'client').get(id=regular_id)
        if not day or not runs_on(regular, day) or regular.is_paused or times_on(regular, day)[0] <= now:
            raise Http404
        done = regular.days.select_related('trip').filter(day=day).first()
        if request.method == 'DELETE':
            if not done or done.trip and done.trip.status != Trips.Status.CANCELLED:
                return refuse('Only a skipped day, or one with a cancelled trip, can be brought back.')
            # The old answer stays in the agent's history, and the agent may ask again
            for key in (f'regular:{regular.id}:{day}', f'regular_stuck:{regular.id}:{day}'):
                regular.company.suggestions.filter(key=key).update(key=f'{key}:{done.id}')
            done.delete()
            return Response(status=204)
        if done:
            return refuse(DEALT_WITH)
        if request.method == 'POST' and request.data.get('skip') is True:
            skip(regular, day, request.user)
            return Response(status=201)
        if request.method == 'POST':
            serializer = OfficeTripSerializer(data=request.data, context=context_of(request))
            trip = save(serializer, company=regular.company, price=regular.price, price_currency=regular.price_currency)
            regular.days.create(day=day, trip=trip, decided_by=request.user)
            return Response(serializer.data, status=201)
    pickup, drop_off = times_on(regular, day)
    return Response({
        'pickup': {'id': regular.pickup_town_id, 'name': regular.pickup_name}, 'drop_off': {'id': regular.drop_off_town_id, 'name': regular.drop_off_name},
        'pickup_time': pickup, 'drop_off_time': drop_off, 'client': regular.client_id, 'driver': regular.driver_id, 'vehicle': regular.vehicle_id,
        'ask_driver': regular.ask_driver, 'day': day,
        'cargo': [{'description': regular.cargo, 'quantity': regular.quantity, 'weight_kg': regular.weight_kg, 'notes': regular.notes}] if regular.cargo else [],
    })
