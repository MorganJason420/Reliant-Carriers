"""
Return loads: finds cargo for trucks that would otherwise drive back empty.

After a trip, a truck goes to its next pickup, or back to where the trip began. That empty drive is a "leg" here. A load
is worth showing when taking it means fewer empty kilometres than that, and when the truck, its papers, its driver's
hours and its next trip all allow it. Loads come from clients' open requests, and from planned trips without a truck.

It follows fixed rules, not AI, and only ever looks inside one company. The office decides.
"""
from datetime import datetime, time, timedelta
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Count
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .maps import in_unit
from .matcher import Diary, by_road, day, is_delivered, minutes_for, straight, try_out
from .models import Trips
from .office import CLOSED, DOCUMENTS, company_of, person_name
from .permissions import IsOffice
from .places import nearest_place
from .rest import speed_in
from .sites import usual_loading

AHEAD = timedelta(days=14)
STILL_THERE = timedelta(days=3)  # after a completed trip, the truck may still be waiting for work
LONGEST_WAIT = timedelta(days=3)  # nobody parks a truck for a week to save one empty drive
SHORTEST = 50_000  # metres. A shorter empty drive is not worth a phone call.
TRIED, SHOWN, LEGS = 6, 3, 40
NEAR = 0.6  # degrees, about 65 km
YEAR = timedelta(days=365)


def zone_of(town):
    try:
        return ZoneInfo(town.timezone)
    except (AttributeError, KeyError, TypeError, ValueError):
        return ZoneInfo('UTC')


class Leg:
    """One empty drive: where a truck ends up after a trip, and where it has to go from there."""

    def __init__(self, trip, next_trip, free_at):
        self.trip, self.next, self.free_at = trip, next_trip, free_at
        self.place = trip.drop_off_location
        self.goal = next_trip.pickup_location if next_trip else trip.pickup_location
        self.metres = 0


class Load:
    """A request or a planned trip without a truck, in one shape. latest is the last moment to be at the pickup."""

    def __init__(self, record, kind, name, pickup, drop_off, start, latest, end, weight, client_id):
        self.record, self.kind, self.name, self.pickup, self.drop_off = record, kind, name, pickup, drop_off
        self.start, self.latest, self.end, self.weight, self.client_id = start, latest, end, weight, client_id


def legs_of(company, now):
    """(every empty drive that is coming up, the soonest first; all open trips)"""
    trips = company.trips.select_related(
        'vehicle__registration_country', 'driver', 'client', 'company__country').prefetch_related('steps')
    still_open = list(trips.exclude(status__in=CLOSED).order_by('pickup_time', 'id'))
    done = trips.exclude(vehicle=None).filter(status=Trips.Status.COMPLETED, drop_off_time__gt=now - STILL_THERE).order_by('vehicle', '-drop_off_time').distinct('vehicle')
    by_truck = {}
    for trip in still_open:
        if trip.vehicle_id:
            by_truck.setdefault(trip.vehicle_id, []).append(trip)
    found = []
    for trip in done:  # only a truck that is not already on its way somewhere
        others = by_truck.get(trip.vehicle_id, [])
        if not any(one.status == Trips.Status.IN_PROGRESS for one in others):
            found.append(Leg(trip, next((one for one in others if one.pickup_time > now), None), max(trip.drop_off_time, now)))
    for trip in [one for one in still_open if one.vehicle_id]:
        free_at = now if is_delivered(trip) else trip.drop_off_time
        if not now <= free_at <= now + AHEAD:
            continue  # late, so nobody knows when it is free
        later = [one for one in by_truck[trip.vehicle_id] if one.id != trip.id and one.pickup_time >= min(free_at, trip.drop_off_time)]
        found.append(Leg(trip, later[0] if later else None, free_at))
    worth = []
    for leg in sorted(found, key=lambda one: (one.free_at, one.trip.id)):
        if straight(leg.place, leg.goal) >= SHORTEST / 2:
            leg.metres = by_road(leg.place, leg.goal)
            if leg.metres >= SHORTEST:
                worth.append(leg)
    return worth[:LEGS], still_open


def loads_of(company, now):
    today = timezone.localdate()
    found = []
    requests = company.load_requests.filter(status='open', pickup_date__gte=today - timedelta(days=1)).exclude(
        pickup_town=None).exclude(drop_off_town=None).select_related('pickup_town', 'drop_off_town')
    by_email = {client.email.lower(): client.id for client in company.clients.exclude(email='')}
    for one in requests:
        here, there = zone_of(one.pickup_town), zone_of(one.drop_off_town)
        found.append(Load(
            one, 'request', one.company_name, one.pickup_town.location, one.drop_off_town.location,
            datetime.combine(one.pickup_date, time(8), here), datetime.combine(one.pickup_date, time(18), here),
            one.drop_off_date and datetime.combine(one.drop_off_date, time(23, 59), there), one.weight_kg or 0, by_email.get(one.email.lower()),
        ))
    planned = company.trips.filter(status=Trips.Status.PLANNED, vehicle=None, pickup_time__gt=now)
    for trip in planned.select_related('client').prefetch_related('cargo'):
        found.append(Load(
            trip, 'trip', trip.client.company_name if trip.client else f'Trip {trip.id}', trip.pickup_location, trip.drop_off_location,
            trip.pickup_time, trip.pickup_time, trip.drop_off_time, sum(item.weight_kg or 0 for item in trip.cargo.all()), trip.client_id,
        ))
    return found


def form_link(load, leg, start, arrival):
    """The trip form, filled in. Nothing is saved until the office presses Save."""
    fill = {'driver': leg.trip.driver_id, 'truck': leg.trip.vehicle_id}
    if load.kind == 'trip':
        return f'/trips/{load.record.id}/edit?{urlencode(fill)}'
    fill['at'] = f'{start.astimezone(ZoneInfo("UTC")):%Y%m%dT%H%M}'
    if not load.end:
        fill['to'] = f'{arrival.astimezone(ZoneInfo("UTC")):%Y%m%dT%H%M}'
    return f'/trips/new?request={load.record.id}&{urlencode(fill)}'


def try_load(leg, load, still_open, company, now):
    """(the option, None), (None, why not), or (None, None) if this load is simply not on the way."""
    truck, driver = leg.trip.vehicle, leg.trip.driver
    if load.latest < leg.free_at or load.start > leg.free_at + LONGEST_WAIT:
        return None, None
    # Straight lines first, because finding roads takes longer
    if straight(leg.place, load.pickup) + straight(load.drop_off, leg.goal) >= straight(leg.place, leg.goal) * 1.1:
        return None, None
    before, after = by_road(leg.place, load.pickup), by_road(load.drop_off, leg.goal)
    saved = leg.metres - before - after
    if saved <= 0:
        return None, None

    if load.weight and truck.capacity_kg and truck.capacity_kg < load.weight:
        return None, f'{truck.registration_number} can only carry {truck.capacity_kg:,} kg'
    if not driver.user or not driver.user.is_active:
        return None, f'{person_name(driver)} has no login to the app' if not driver.user else f'{person_name(driver)} no longer has access'
    start = max(load.start, leg.free_at)
    # Overlaps are checked with the real arrival below, so only the start matters here
    last_done = leg.trip if leg.trip.status == Trips.Status.COMPLETED else None
    mine = [one for one in still_open if one.vehicle_id == truck.id]
    theirs = [one for one in still_open if driver.id in (one.driver_id, one.co_driver_id) and one != load.record]
    truck_diary, driver_diary = (Diary(trips, last_done, start, start + timedelta(minutes=1), now) for trips in (mine, theirs))
    if truck_diary.why_not or truck_diary.last != leg.trip:
        return None, f'{truck.registration_number} {truck_diary.why_not or "has another trip before that"}'
    if driver_diary.why_not:
        return None, f'{person_name(driver)} {driver_diary.why_not}'

    length = by_road(load.pickup, load.drop_off)
    loading = usual_loading(company, load.client_id, load.pickup, now)
    _, at_pickup, arrival = try_out(
        truck, truck_diary, driver, driver_diary, {'pickup': load.pickup, 'start': start, 'metres': length, 'loading': loading}, now)
    if at_pickup > load.latest:
        return None, f'{person_name(driver)} cannot be there in time, with every rest'
    if load.end and arrival > load.end:
        return None, f'{person_name(driver)} would deliver too late, with every rest'
    last_day = timezone.localdate(arrival)
    old = [f'{label} on {day(getattr(truck, name))}' for name, label in DOCUMENTS.items() if getattr(truck, name) and getattr(truck, name) < last_day]
    if old:
        return None, f"{truck.registration_number} has papers that run out first: {', '.join(old)}"
    if driver.licence_expiry and driver.licence_expiry < last_day:
        return None, f'{person_name(driver)} has a licence that runs out on {day(driver.licence_expiry)}'
    speed, check = speed_in(truck.registration_country.code).usual, []
    for diary, name in ((truck_diary, truck.registration_number), (driver_diary, person_name(driver))):
        if diary.next and arrival + timedelta(minutes=minutes_for(straight(load.drop_off, diary.next.pickup_location), speed)) > diary.next.pickup_time:
            return None, f'{name} would miss trip {diary.next.id} afterwards'
    if driver_diary.last != leg.trip:
        check.append(f'{person_name(driver)} has another trip in between, so check that they are with the truck.')
    if load.weight and not truck.capacity_kg:
        check.append(f'How much {truck.registration_number} can carry is not recorded.')
    if not load.weight:
        check.append('The weight of the load is not given.')
    missing = [label for name, label in DOCUMENTS.items() if not getattr(truck, name)]
    if missing:
        check.append(f"No date recorded for {truck.registration_number}: {', '.join(missing)}.")
    if not driver.licence_expiry:
        check.append(f"{person_name(driver)}'s licence date is not recorded.")
    if load.kind == 'trip' and load.record.driver_id != driver.id:
        check.append(f'This trip is planned for {person_name(load.record.driver)} now, so tell them if you change it.')
    begin = max(at_pickup, start)
    return {
        'kind': load.kind, 'id': load.record.id, 'name': load.name, 'pickup': nearest_place(load.pickup), 'drop_off': nearest_place(load.drop_off),
        'start': begin, 'arrival': arrival, 'weight_kg': load.weight, 'saved_metres': saved,
        'saved': in_unit(saved, company), 'loaded': in_unit(length, company), 'empty': in_unit(before + after, company),
        'check': check, 'link': form_link(load, leg, begin, arrival),
    }, None


def clients_near(company, leg, now):
    """Clients who had cargo collected near where the truck ends up. Only those someone can write to."""
    near = company.trips.filter(pickup_time__gt=now - YEAR, pickup_location__dwithin=(leg.place, NEAR)).exclude(client=None).exclude(
        status=Trips.Status.CANCELLED)
    counts = dict(near.order_by().values_list('client').annotate(Count('id')))
    clients = [client for client in company.clients.filter(id__in=counts) if client.phone or client.email]
    return sorted(((client, counts[client.id]) for client in clients), key=lambda one: (-one[1], one[0].id))[:SHOWN]


def ask_text(company, client, leg):
    """What to write to a client. It says nothing about the other client whose cargo is on the truck now."""
    truck, zone = leg.trip.vehicle, ZoneInfo('UTC')
    place, goal = nearest_place(leg.place) or 'your area', nearest_place(leg.goal)
    carries = f', which can carry {truck.capacity_kg:,} kg,' if truck.capacity_kg else ''
    link = company.client_links.filter(trip=None, ended_at=None).first()
    return (
        f'Hello {client.contact_person or client.company_name},\n\nWe have an empty truck{carries} in {place} from {day(leg.free_at.astimezone(zone))}'
        f"{f', going towards {goal}' if goal else ''}. Do you have a load for it, or for somewhere on the way?\n\n"
        + (f'You can send us the details here:\n{settings.FRONTEND_URL}/request#{link.code}\n\n' if link else '')
        + f'Thank you,\n{company.name}'
    )


def find_returns(company, now=None):
    """[(leg, its options with the most saved first, [why other loads on the way do not fit])]"""
    now = now or timezone.now()
    legs, still_open = legs_of(company, now)
    loads = loads_of(company, now) if legs else []
    found = []
    for leg in legs:
        options, missed = [], []
        on_the_way = sorted(loads, key=lambda load: straight(leg.place, load.pickup) + straight(load.drop_off, leg.goal))
        for load in on_the_way:
            if len(options) + len(missed) >= TRIED:
                break
            option, why = try_load(leg, load, still_open, company, now)
            if option:
                options.append(option)
            elif why:
                missed.append({'name': f'{load.name}, {nearest_place(load.pickup)} to {nearest_place(load.drop_off)}', 'why': why})
        options.sort(key=lambda one: -one['saved_metres'])
        found.append((leg, options[:SHOWN], missed))
    return found


@api_view(['GET'])
@permission_classes([IsOffice])
def api_returns(request):
    company, now = company_of(request), timezone.now()
    lines, empty = [], 0
    for leg, options, missed in find_returns(company, now):
        empty += leg.metres
        lines.append({
            'trip': leg.trip.id, 'truck': leg.trip.vehicle.registration_number, 'driver': person_name(leg.trip.driver),
            'place': nearest_place(leg.place), 'goal': nearest_place(leg.goal), 'free_at': leg.free_at, 'is_there': leg.free_at <= now,
            'next_trip': leg.next and leg.next.id, 'empty': in_unit(leg.metres, company), 'missed': missed,
            'options': [{name: value for name, value in option.items() if name != 'saved_metres'} for option in options],
            'clients': [] if options else [
                {'name': client.company_name, 'contact': {'name': client.contact_person or client.company_name, 'phone': client.phone, 'email': client.email},
                 'loads': count, 'message': ask_text(company, client, leg)}
                for client, count in clients_near(company, leg, now)
            ],
        })
    return Response({'legs': lines, 'empty': in_unit(empty, company)})
