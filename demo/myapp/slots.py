"""
Dock appointments: the time a warehouse gave a truck, and whether the truck will make it.

The office books with the warehouse as always, by phone or on the warehouse's own website, and writes the answer here.
The app does not talk to any warehouse's system. A slot belongs to one stop of a trip, at one of the company's own
places (see warehouses.py). Moving it keeps the old one, because "they moved us twice" matters when waiting is billed.

When the driver arrives, steps.py copies the slot to the arrival. Waiting then counts from the booked time.
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .eta import expect
from .models import DockSlot, Trips, TripStep
from .office import company_of, person_name
from .permissions import InCompany, IsOffice
from .places import nearest_place
from .views import CLOSED, refuse, trips_for

STOPS = DockSlot.Stop.values
LONGEST, FURTHEST = timedelta(hours=24), timedelta(days=366)
OFF_PLAN = timedelta(hours=1)  # the trip may be planned this much before its slot
SHOW_AHEAD, BOOK_AHEAD = timedelta(days=30), timedelta(days=7)
STILL_SHOWN = timedelta(days=2)  # a missed slot, until someone moves it
MOST = 200
ARRIVED = {'pickup': TripStep.Kind.ARRIVED_PICKUP, 'drop_off': TripStep.Kind.ARRIVED_DROP_OFF}
ORDER = TripStep.Kind.values


def site_of(trip, stop):
    return trip.pickup_site if stop == 'pickup' else trip.drop_off_site


def planned_for(trip, stop):
    return trip.pickup_time if stop == 'pickup' else trip.drop_off_time


def is_reached(trip, stop):
    """Also when the driver forgot to press "arrived", and pressed a later step."""
    return any(ORDER.index(step.kind) >= ORDER.index(ARRIVED[stop]) for step in trip.steps.all())


def judge(slot, trip, now):
    """
    {state, at}. The states: in_time and late once the truck arrived; missed when the slot is over without an arrival;
    will_miss, close and on_time from the arrival time we work out on the road; booked when it is too early to say;
    unknown when a step was not recorded.
    """
    arrived = next((step for step in trip.steps.all() if step.kind == ARRIVED[slot.stop]), None)
    if arrived:
        return {'state': 'in_time' if arrived.happened_at <= slot.ends_at else 'late', 'at': arrived.happened_at}
    if is_reached(trip, slot.stop) or not trip.is_open:
        return {'state': 'unknown', 'at': None}
    expected = expect(trip, now) if slot.stop == 'drop_off' else None
    known = expected if expected and 'to' in expected else None
    if slot.ends_at < now:
        return {'state': 'missed', 'at': known and known['at']}
    if not known:
        return {'state': 'booked', 'at': None}
    # Nobody is told it will miss the slot while it may still make it
    surely = known['from'] if known['is_wide'] else known['at']
    state = 'will_miss' if surely > slot.ends_at else 'close' if known['to'] > slot.ends_at else 'on_time'
    return {'state': state, 'at': known['at']}


def show_slot(slot):
    return {name: getattr(slot, name) for name in ('id', 'starts_at', 'ends_at', 'reference', 'dock')}


def current(company):
    """Slots that count, of trips that are not closed."""
    return DockSlot.objects.filter(trip__company=company, ended_at=None).exclude(
        trip__status__in=[Trips.Status.COMPLETED, Trips.Status.CANCELLED])


def same_time(slot):
    """Other trips of this company that are due at the same place then. A place may well have two docks, so it only says so."""
    others = current(slot.trip.company_id).filter(site=slot.site_id, starts_at__lt=slot.ends_at, ends_at__gt=slot.starts_at)
    return list(others.exclude(trip=slot.trip_id).order_by('trip_id').values_list('trip_id', flat=True).distinct()[:5])


def show(trip, user):
    trip = Trips.objects.select_related('pickup_site', 'drop_off_site', 'driver', 'co_driver', 'company').prefetch_related('steps', 'slots').get(id=trip.id)
    now, is_office = timezone.now(), user.membership.is_office
    stops = []
    for stop in STOPS:
        site = site_of(trip, stop)
        if not site:
            continue
        slots = [slot for slot in trip.slots.all() if slot.stop == stop]
        slot = next((one for one in slots if not one.ended_at), None)
        reached, planned = is_reached(trip, stop), planned_for(trip, stop)
        stops.append({
            'stop': stop, 'place': site.name, 'phone': site.phone, 'needs_booking': site.needs_booking,
            'how_to_book': site.how_to_book if is_office else '', 'planned_at': planned,
            'can_change': is_office and trip.is_open and not reached,
            'slot': slot and {
                **show_slot(slot), **judge(slot, trip, now),
                'off_plan': not reached and not slot.starts_at - OFF_PLAN <= planned <= slot.ends_at,
                'same_time': same_time(slot) if is_office and trip.is_open and not reached else [],
            },
            'earlier': [show_slot(one) for one in slots if one.ended_at and one.site_id == site.id],
        })
    return Response({'stops': stops})


class StopSerializer(serializers.Serializer):
    stop = serializers.ChoiceField(choices=STOPS)


class NewSlotSerializer(StopSerializer):
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    reference = serializers.CharField(max_length=60, required=False, allow_blank=True, default='')
    dock = serializers.CharField(max_length=40, required=False, allow_blank=True, default='')

    def validate(self, data):
        now = timezone.now()
        if data['ends_at'] <= data['starts_at']:
            raise serializers.ValidationError({'ends_at': 'The slot must end after it starts.'})
        if data['ends_at'] - data['starts_at'] > LONGEST:
            raise serializers.ValidationError({'ends_at': 'A slot can be 24 hours long at most.'})
        if data['ends_at'] <= now:
            raise serializers.ValidationError({'ends_at': 'This time has passed.'})
        if data['starts_at'] > now + FURTHEST:
            raise serializers.ValidationError({'starts_at': 'This is more than a year away. Please check the date.'})
        return data


@api_view(['GET', 'POST', 'DELETE'])
@permission_classes([InCompany])
def api_trip_slots(request, trip_id):
    """GET for everyone on the trip. The office books or moves a slot with POST, and gives it back with DELETE."""
    trip = get_object_or_404(trips_for(request.user), id=trip_id)
    if request.method == 'GET':
        return show(trip, request.user)
    if not request.user.membership.is_office:
        return Response({'detail': 'Only the office can book a slot.'}, status=403)
    serializer = (NewSlotSerializer if request.method == 'POST' else StopSerializer)(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    with transaction.atomic():
        locked = Trips.objects.select_for_update().get(id=trip.id)  # a double press waits its turn
        site = site_of(locked, data['stop'])
        if not locked.is_open:
            return refuse(CLOSED)
        if not site:
            return refuse('Choose one of your places for this stop first. You can do that by editing the trip.')
        if is_reached(locked, data['stop']):
            return refuse('The truck has already arrived there, so its slot can no longer change.')
        old = locked.slots.filter(stop=data['stop'], ended_at=None).first()
        if request.method == 'POST' and old and all(getattr(old, name) == value for name, value in data.items()):
            return show(trip, request.user)
        if old and request.method == 'POST' and (old.starts_at, old.ends_at) == (data['starts_at'], data['ends_at']):
            old.reference, old.dock = data['reference'], data['dock']  # the same time, so it was not moved
            old.save(update_fields=['reference', 'dock'])
            return show(trip, request.user)
        if old:
            old.ended_at = timezone.now()
            old.save(update_fields=['ended_at'])
        if request.method == 'POST':
            DockSlot.objects.create(trip=locked, site=site, booked_by=request.user, **data)
    return show(trip, request.user)


# --- For the whole company ---

def with_trip(slots):
    return slots.select_related('site', 'trip__driver', 'trip__co_driver', 'trip__vehicle__registration_country', 'trip__client', 'trip__company').prefetch_related('trip__steps')


def coming(company, now):
    """[(slot, what we think of it)] of trucks that did not arrive yet, the first slot first."""
    slots = with_trip(current(company).filter(ends_at__gt=now - STILL_SHOWN, starts_at__lt=now + SHOW_AHEAD))
    return [(slot, judge(slot, slot.trip, now)) for slot in slots.order_by('starts_at', 'id')[:MOST] if not is_reached(slot.trip, slot.stop)]


def in_trouble(company, now):
    return [(slot, found) for slot, found in coming(company, now) if found['state'] in ('missed', 'will_miss')]


def not_booked(company, now):
    """[(trip, stop)] that go to a place where trucks need a slot, in the next days, and have none."""
    trips = company.trips.filter(
        Q(pickup_site__needs_booking=True, pickup_time__range=(now, now + BOOK_AHEAD))
        | Q(drop_off_site__needs_booking=True, drop_off_time__range=(now, now + BOOK_AHEAD)),
        status__in=[Trips.Status.PLANNED, Trips.Status.IN_PROGRESS],
    ).select_related('pickup_site', 'drop_off_site', 'driver', 'vehicle', 'client').prefetch_related('steps', 'slots')
    found = [
        (trip, stop) for trip in trips.order_by('pickup_time', 'id')[:MOST] for stop in STOPS
        if site_of(trip, stop) and site_of(trip, stop).needs_booking and now < planned_for(trip, stop) < now + BOOK_AHEAD
        and not is_reached(trip, stop) and not any(slot.stop == stop and not slot.ended_at for slot in trip.slots.all())
    ]
    return sorted(found, key=lambda one: (planned_for(*one), one[0].id))


def show_line(trip, stop):
    return {
        'trip': trip.id, 'stop': stop, 'place': site_of(trip, stop).name, 'truck': trip.vehicle and trip.vehicle.registration_number,
        'driver': person_name(trip.driver), 'client': trip.client.company_name if trip.client else '',
        'pickup': nearest_place(trip.pickup_location), 'drop_off': nearest_place(trip.drop_off_location),
    }


@api_view(['GET'])
@permission_classes([IsOffice])
def api_slots(request):
    company, now = company_of(request), timezone.now()
    return Response({
        'slots': [{**show_line(slot.trip, slot.stop), 'place': slot.site.name, **show_slot(slot), **found} for slot, found in coming(company, now)],
        'to_book': [{**show_line(trip, stop), 'planned_at': planned_for(trip, stop)} for trip, stop in not_booked(company, now)],
        'has_places': company.warehouses.exists(),
    })
