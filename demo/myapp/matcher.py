"""
The load matcher: which truck and driver could best take a load, and why. The office chooses.

It follows fixed rules, not AI, in three steps:
  1. leave out what cannot do it: busy, too small, papers or licence that run out first. Each gets a reason.
  2. put the rest in order of how far they drive empty to reach the load.
  3. drive the best ones on paper, with their recorded hours and every rest, to see when they would arrive.

There is no live tracking, so where a truck is comes from its trips and the last things its driver recorded.
"""
from collections import defaultdict
from datetime import timedelta
from math import isfinite

from cities.models import City
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .asking import terms_of
from .hours import DutyChange, drive, periods_of, rules_for
from .maps import in_unit, progress
from .models import TripOffer, Trips, TripStep, Vehicle, Warehouse
from .office import OwnCompanyField, CLOSED, DOCUMENTS, company_of, person_name
from .permissions import IsOffice
from .rest import speed_in, way_of
from .roads import find_road, metres
from .sites import usual_loading
from .truck_care import look_after, off_road, open_problems

SHOWN = 3
TRIED = 12  # pairs driven on paper, which is the slow part
NEAREST = 60  # trucks and drivers looked at
BENDS = 1.3  # a road is about this much longer than a straight line
LOADING = timedelta(hours=1)  # where we do not know how long it usually takes (see sites.py)
TOGETHER = 25_000  # metres
SAME_TOWN = 5_000
NEVER = timedelta(days=60)
RECENT = timedelta(days=30)
# In metres of empty driving, to put pairs in order. Not knowing is worse than a detour, but does not rule anyone out.
UNKNOWN_TRUCK, UNKNOWN_DRIVER, UNKNOWN_PAPER = 300_000, 100_000, 50_000
Duty = DutyChange.Status


def straight(one, other):
    return metres(one.x, one.y, other.x, other.y) * BENDS


def by_road(one, other):
    if straight(one, other) < SAME_TOWN:
        return 0  # the roads we know only start at the nearest main road
    road = find_road(one, other)
    return road['metres'] if road else straight(one, other)


def day(date):
    return f'{date.day} {date:%b %Y}'


def minutes_for(length, speed):
    return int(length / 1000 / speed * 60)


def is_delivered(trip):
    return any(step.kind == TripStep.Kind.DELIVERED for step in trip.steps.all())


class Diary:
    """What one truck or driver has to do around a load, and where that leaves them."""

    def __init__(self, trips, last_done, start, end, now):
        self.why_not, self.next = '', None
        delivered = [trip for trip in trips if is_delivered(trip)]
        still = sorted((trip for trip in trips if trip not in delivered), key=lambda trip: trip.pickup_time)
        self.before = [trip for trip in still if now < trip.drop_off_time <= start]
        for trip in still:
            if trip.status == Trips.Status.IN_PROGRESS and trip.drop_off_time <= now:
                self.why_not = f'is late on trip {trip.id}, so nobody knows when it ends'
            elif trip.pickup_time < end and trip.drop_off_time > start:
                self.why_not = f'is on trip {trip.id} then'
            elif trip.pickup_time >= end and not self.next:
                self.next = trip
        done = max([*delivered, *filter(None, [last_done])], key=lambda trip: trip.drop_off_time, default=None)
        self.last = self.before[-1] if self.before else done
        self.place = self.last and self.last.drop_off_location
        self.free_from = self.before[-1].drop_off_time if self.before else now

    def tight(self, drop_off, end, speed):
        """A warning if there may be no time to reach the trip after this one."""
        if self.next and end + timedelta(minutes=minutes_for(straight(drop_off, self.next.pickup_location), speed)) > self.next.pickup_time:
            return f'may not reach trip {self.next.id} in time afterwards'
        return ''


def look_at_trucks(company, load, diary_of):
    good, left_out, broken = [], [], off_road(company)
    for truck in company.vehicles.select_related('registration_country'):
        diary = diary_of(vehicle=truck)
        old = [f'{label} on {day(getattr(truck, name))}' for name, label in DOCUMENTS.items()
               if getattr(truck, name) and getattr(truck, name) < load['last_day']]
        if load['type'] and truck.vehicle_type != load['type']:
            continue  # asked for, so not worth a line
        if truck.id in load['unsafe_trucks']:
            why = 'was called unsafe by a driver for this trip'
        elif truck.id in broken:
            why = f'is off the road until it is repaired: {broken[truck.id]}'
        elif diary.why_not:
            why = diary.why_not
        elif old:
            why = f"has papers that run out first: {', '.join(old)}"
        elif load['weight'] and truck.capacity_kg and truck.capacity_kg < load['weight']:
            why = f'can only carry {truck.capacity_kg:,} kg'
        else:
            missing = [label for name, label in DOCUMENTS.items() if not getattr(truck, name)]
            cost = straight(diary.place, load['pickup']) if diary.place else UNKNOWN_TRUCK
            good.append((cost + UNKNOWN_PAPER * len(missing), truck, diary, missing))
            continue
        left_out.append({'name': truck.registration_number, 'why': why})
    usual = load.get('usual', {}).get('truck')  # kept even when others are nearer
    return sorted(good, key=lambda one: (one[1].id != usual, one[0], one[1].id))[:NEAREST], left_out


def look_at_drivers(company, load, diary_of, now):
    recorded = {
        one.driver_id: one for one in DutyChange.objects.filter(driver__company=company).exclude(location=None)
        .order_by('driver', '-started_at').distinct('driver')
    }
    good, left_out = [], []
    recent = Count('trips', filter=Q(trips__pickup_time__gt=now - RECENT, trips__pickup_time__lte=now), distinct=True)
    for driver in company.drivers.select_related('user').annotate(recent_trips=recent):
        if driver.user and not driver.user.is_active:
            continue
        diary = diary_of(driver=driver)
        if driver.id in load['no_thanks']:
            why = load['no_thanks'][driver.id]
        elif diary.why_not:
            why = diary.why_not
        elif driver.licence_expiry and driver.licence_expiry < load['last_day']:
            why = f'has a licence that runs out on {day(driver.licence_expiry)}'
        else:
            seen = recorded.get(driver.id)
            if seen and not diary.before:
                diary.place = seen.location
            good.append((driver, diary))
            continue
        left_out.append({'name': person_name(driver), 'why': why})
    # The nearest first, and between equals whoever had the fewest trips lately, so work is shared fairly
    usual = load.get('usual', {}).get('driver')
    good.sort(key=lambda one: (
        one[0].id != usual, straight(one[1].place, load['pickup']) if one[1].place else UNKNOWN_TRUCK, one[0].recent_trips, one[0].id))
    return good[:NEAREST], left_out


def on_paper(rules, periods, now, length, speed):
    """drive(), or without rests for a country whose rules we do not have. Far too long counts as never."""
    needed = minutes_for(length, speed)
    if not rules:
        return now + timedelta(minutes=needed), periods
    return drive(rules, periods, now, needed) or (now + NEVER, periods)


def rest_until(periods, now, time):
    return (time, [*periods, (Duty.OFF_DUTY, now, time)]) if time > now else (now, periods)


def try_out(truck, truck_diary, driver, driver_diary, load, now):
    """When this pair could be at the pickup and at the drop-off, after what they still have to do."""
    code = truck.registration_country.code
    _, rules = rules_for(code)
    speed = speed_in(code).usual
    clock, periods = now, periods_of(driver, now)
    for trip in driver_diary.before:
        clock, periods = rest_until(periods, clock, trip.pickup_time)
        road, _ = way_of(trip)
        length = road['metres'] if road else straight(trip.pickup_location, trip.drop_off_location)
        if road and trip.status == Trips.Status.IN_PROGRESS:
            left = progress(trip, road)[1]
            length = length if left is None else left
        clock, periods = on_paper(rules, periods, clock, length, speed)
        clock, periods = rest_until(periods, clock, trip.drop_off_time)
    clock, periods = rest_until(periods, clock, truck_diary.free_from)
    empty = by_road(truck_diary.place, load['pickup']) if truck_diary.place else None
    clock, periods = on_paper(rules, periods, clock, empty or 0, speed)
    at_pickup = clock
    clock, periods = rest_until(periods, clock, load['start'])
    loading = load['loading'] or LOADING
    periods = [*periods, (Duty.ON_DUTY, clock, clock + loading)]
    arrival, _ = on_paper(rules, periods, clock + loading, load['metres'], speed)
    return empty, at_pickup, arrival


def care_notes(company, trucks, last_day):
    """{truck id: what to check first}: open problems that are not unsafe, and services that are due before the trip ends."""
    notes = defaultdict(list)
    for problem in open_problems(company):
        notes[problem.vehicle_id].append(f'{problem.vehicle.registration_number} has an open problem: {problem.get_part_display().lower()}.')
    cared = look_after(trucks)
    for truck in trucks:
        for service in cared[truck.id].services:
            if service.status == 'expired' or (service.first and service.first <= last_day):
                notes[truck.id].append(f"{truck.registration_number} {'needs' if service.status == 'expired' else 'will need'} a service: {service.plan.name}.")
    return notes


def explain(pair, load, company, now, notes):
    """One line of the answer: the pair, the good reasons, and what to check first."""
    truck, truck_diary, missing, driver, driver_diary = pair
    empty, at_pickup, arrival = try_out(truck, truck_diary, driver, driver_diary, load, now)
    code, name = truck.registration_country.code, person_name(driver)
    number = truck.registration_number
    written = lambda length: f"{in_unit(length, company)['value']:,} {in_unit(length, company)['unit']}"
    good, check = [], []

    if empty is None:
        check.append(f'We do not know where {number} is, so check that it can reach the pickup.')
    else:
        good.append(f'{number} is already in the pickup town' if empty == 0 else f'{number} drives {written(empty)} empty to the pickup')
    if truck_diary.before:
        good.append(f'{number} is free after trip {truck_diary.before[-1].id}')
    if not driver_diary.place:
        check.append(f'We do not know where {name} is.')
    elif truck_diary.place:
        apart = straight(driver_diary.place, truck_diary.place)
        if apart > TOGETHER:
            check.append(f'{name} is about {written(apart)} away from {number}.')
    if load['weight'] and truck.capacity_kg:
        good.append(f"Carries {truck.capacity_kg:,} kg, and the load is {load['weight']:,.0f} kg")
    elif load['weight']:
        check.append(f'How much {number} can carry is not recorded.')
    if missing:
        check.append(f"No date recorded for {number}: {', '.join(missing)}.")
    else:
        good.append('Truck papers are valid for the whole trip')
    check += notes.get(truck.id, [])
    if driver.licence_expiry:
        good.append('Licence is valid for the whole trip')
    else:
        check.append(f"{name}'s licence date is not recorded.")
    good.append(f"{name} had {driver.recent_trips} {'trip' if driver.recent_trips == 1 else 'trips'} in the last 30 days")
    speed = speed_in(code).usual
    end = max(load['end'], arrival)
    for who, diary in ((number, truck_diary), (name, driver_diary)):
        warning = diary.tight(load['drop_off'], end, speed)
        if warning:
            check.append(f'{who} {warning}.')
    if not rules_for(code)[0]:
        check.append(f'We do not have the driving rules for {truck.registration_country.name}, so the arrival is without rests.')
    if not load['has_road']:
        check.append('We know no road between these towns, so the arrival is a rough guess.')
    late_start = max(at_pickup - load['start'], timedelta())
    late = max(arrival - load['end'], timedelta()) if load['has_end'] else timedelta()
    return {
        'truck': {'id': truck.id, 'name': number, 'model': f'{truck.make} {truck.model}'},
        'driver': {'id': driver.id, 'name': name},
        'empty': None if empty is None else in_unit(empty, company),
        'arrival': arrival if arrival < now + NEVER else None,
        'late_start_minutes': int(late_start.total_seconds() // 60), 'late_minutes': int(late.total_seconds() // 60),
        'good': good, 'check': check,
    }


def foresee(trip, driver):
    """
    For the driver who is asked: does this trip fit them? None for what cannot be known, and always with a co-driver,
    because two people can take turns.
    """
    now = timezone.now()
    road, _ = way_of(trip)
    load = {
        'loading': usual_loading(trip.company, trip.client_id, trip.pickup_location, now, trip.id),
        'pickup': trip.pickup_location, 'start': trip.pickup_time, 'metres': road['metres'] if road else straight(trip.pickup_location, trip.drop_off_location),
    }
    others = trip.company.trips.exclude(id=trip.id).exclude(status__in=CLOSED).select_related('company__country').prefetch_related('steps')
    # Not the ones they said no to themselves
    theirs = others.filter(Q(driver=driver) | Q(co_driver=driver)).exclude(
        offers__in=TripOffer.objects.filter(driver=driver, is_current=True, status=TripOffer.Status.DECLINED))
    diary = Diary(list(theirs), None, trip.pickup_time, trip.drop_off_time, now)
    found = {'metres': load['metres'], 'clash': diary.why_not, 'arrival': None, 'late_minutes': None, 'has_rules': False, 'is_team': bool(trip.co_driver_id)}
    if not trip.vehicle or trip.co_driver_id:
        return found
    truck = Diary(list(others.filter(vehicle=trip.vehicle)), None, trip.pickup_time, trip.drop_off_time, now)
    truck.place = None  # the empty drive is for the office to plan
    _, _, arrival = try_out(trip.vehicle, truck, driver, diary, load, now)
    if arrival < now + NEVER:
        found.update(arrival=arrival, late_minutes=int(max(arrival - trip.drop_off_time, timedelta()).total_seconds() // 60))
    return {**found, 'has_rules': bool(rules_for(trip.vehicle.registration_country.code)[0])}


def load_of(trip, for_another=False):
    """A saved trip as a load to match. for_another leaves out whoever has it now."""
    road, _ = way_of(trip)
    no_thanks = {
        offer.driver_id: 'said no to this trip' for offer in trip.offers.filter(status=TripOffer.Status.DECLINED, terms=terms_of(trip))}
    if for_another:
        no_thanks.setdefault(trip.driver_id, 'already has this trip')
    if trip.co_driver_id:
        no_thanks[trip.co_driver_id] = 'is the co-driver on this trip'
    return {
        'pickup': trip.pickup_location, 'drop_off': trip.drop_off_location, 'start': trip.pickup_time, 'end': trip.drop_off_time, 'has_end': True,
        'metres': road['metres'] if road else straight(trip.pickup_location, trip.drop_off_location), 'has_road': bool(road),
        'last_day': timezone.localdate(trip.drop_off_time), 'weight': sum(item.weight_kg or 0 for item in trip.cargo.all()),
        'loading': usual_loading(trip.company, trip.client_id, trip.pickup_location, timezone.now(), trip.id),
        'type': None, 'no_thanks': no_thanks,
        'unsafe_trucks': set(trip.offers.filter(
            status=TripOffer.Status.DECLINED, reason=TripOffer.Reason.TRUCK).values_list('vehicle', flat=True)),
    }


def find_matches(company, load, skip_trip=None):
    now = timezone.now()
    trips = company.trips.exclude(id=skip_trip).select_related('company__country').prefetch_related('steps')
    still_open = list(trips.exclude(status__in=CLOSED))
    done = trips.filter(status=Trips.Status.COMPLETED)
    last_by_truck = {trip.vehicle_id: trip for trip in done.exclude(vehicle=None).order_by('vehicle', '-drop_off_time').distinct('vehicle')}
    last_by_driver = {trip.driver_id: trip for trip in done.order_by('driver', '-drop_off_time').distinct('driver')}

    def diary_of(vehicle=None, driver=None):
        if vehicle:
            mine, last = [trip for trip in still_open if trip.vehicle_id == vehicle.id], last_by_truck.get(vehicle.id)
        else:
            mine, last = [trip for trip in still_open if driver.id in (trip.driver_id, trip.co_driver_id)], last_by_driver.get(driver.id)
        return Diary(mine, last, load['start'], load['end'], now)

    trucks, trucks_out = look_at_trucks(company, load, diary_of)
    drivers, drivers_out = look_at_drivers(company, load, diary_of, now)

    usual = load.get('usual', {})  # who a regular trip goes to first (see regular.py)
    pairs = []
    for cost, truck, truck_diary, missing in trucks:
        for order, (driver, driver_diary) in enumerate(drivers):
            known = driver_diary.place and truck_diary.place
            apart = straight(driver_diary.place, truck_diary.place) if known else UNKNOWN_DRIVER
            others = sum(bool(usual.get(kind)) and usual[kind] != one.id for kind, one in (('truck', truck), ('driver', driver)))
            pairs.append(((others, cost + (apart if apart > TOGETHER else 0)), order, truck.id, (truck, truck_diary, missing, driver, driver_diary)))
    pairs.sort(key=lambda one: one[:3])

    notes = care_notes(company, [truck for _, truck, _, _ in trucks], load['last_day'])

    # A few partners for each truck and driver, because the nearest driver may have no hours left
    tried, used = [], {}
    for cost, _, _, pair in pairs:
        keys = (('truck', pair[0].id), ('driver', pair[3].id))
        if any(used.get(key, 0) >= SHOWN for key in keys):
            continue
        for key in keys:
            used[key] = used.get(key, 0) + 1
        tried.append((cost, explain(pair, load, company, now, notes)))
        if len(tried) == TRIED:
            break
    tried.sort(key=lambda one: (one[1]['late_start_minutes'] > 0, one[1]['late_minutes'] > 0, one[1]['late_minutes'], one[0]))

    options, seen = [], set()
    for _, option in tried:  # each truck and driver once, so the three are real alternatives
        keys = {('truck', option['truck']['id']), ('driver', option['driver']['id'])}
        if len(options) < SHOWN and not keys & seen:
            options.append(option)
            seen |= keys
    return {
        'options': options, 'left_out': (trucks_out + drivers_out)[:40],
        'has_trucks': bool(trucks), 'has_drivers': bool(drivers),
        'loading': {'minutes': int((load['loading'] or LOADING).total_seconds() // 60), 'is_known': load['loading'] is not None},
    }


class LoadSerializer(serializers.Serializer):
    pickup = serializers.PrimaryKeyRelatedField(queryset=City.objects.all(), required=False)
    drop_off = serializers.PrimaryKeyRelatedField(queryset=City.objects.all(), required=False)
    # An exact place counts more than the town (see warehouses.py)
    pickup_site = OwnCompanyField(queryset=Warehouse.objects.all(), required=False)
    drop_off_site = OwnCompanyField(queryset=Warehouse.objects.all(), required=False)
    start = serializers.DateTimeField()
    end = serializers.DateTimeField(required=False)
    weight = serializers.FloatField(required=False, min_value=0, max_value=1_000_000)
    type = serializers.ChoiceField(choices=Vehicle.Type.choices, required=False)
    trip = serializers.IntegerField(required=False, min_value=1, max_value=2**63 - 1)  # when changing a trip
    client = serializers.IntegerField(required=False, min_value=1, max_value=2**63 - 1)  # for how long they usually take to load
    another = serializers.BooleanField(default=False)  # someone other than who has the trip now

    def validate_weight(self, weight):
        if not isfinite(weight):  # "nan" counts as a number in Python
            raise serializers.ValidationError('A valid number is required.')
        return weight

    def validate(self, data):
        for name in ('pickup', 'drop_off'):
            if f'{name}_site' in data:
                data[name] = data[f'{name}_site']
            if name not in data and 'trip' not in data:
                raise serializers.ValidationError({name: 'Choose a town from the list.'})
        now = timezone.now()
        if not now - timedelta(days=1) <= data['start'] <= now + timedelta(days=366):
            raise serializers.ValidationError({'start': 'Choose a pickup time from today, within a year.'})
        if 'end' in data and not data['start'] < data['end'] <= data['start'] + timedelta(days=366):
            raise serializers.ValidationError({'end': 'The drop-off must be after the pickup.'})
        return data


@api_view(['GET'])
@permission_classes([IsOffice])
def api_match(request):
    serializer = LoadSerializer(data=request.query_params, context={'company': company_of(request)})
    serializer.is_valid(raise_exception=True)
    data, company = serializer.validated_data, company_of(request)
    trip = get_object_or_404(company.trips, id=data['trip']) if 'trip' in data else None
    if trip and data['another']:
        found = find_matches(company, load_of(trip, for_another=True), trip.id)
        return Response(found)
    pickup = data['pickup'].location if 'pickup' in data else trip.pickup_location
    drop_off = data['drop_off'].location if 'drop_off' in data else trip.drop_off_location
    road = find_road(pickup, drop_off)
    length = road['metres'] if road else straight(pickup, drop_off)
    # Without a drop-off time, enough days to drive it at a normal pace. Only used to see who is busy and which papers last.
    end = data.get('end') or data['start'] + timedelta(hours=12 + length / 1000 / 25)
    found = find_matches(company, {
        'pickup': pickup, 'drop_off': drop_off, 'metres': length, 'has_road': bool(road), 'start': data['start'], 'end': end, 'has_end': 'end' in data,
        'loading': usual_loading(company, data.get('client'), pickup, timezone.now(), trip and trip.id),
        'last_day': timezone.localdate(end), 'weight': data.get('weight', 0), 'type': data.get('type'),
        **({name: load_of(trip)[name] for name in ('no_thanks', 'unsafe_trucks')} if trip else {'no_thanks': {}, 'unsafe_trucks': set()}),
    }, trip and trip.id)
    return Response({**found, 'distance': in_unit(length, company)})
