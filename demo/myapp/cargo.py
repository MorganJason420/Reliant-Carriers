"""
Counting the cargo: drivers count it at the pickup and the delivery, with photos and the seal number. The rules are in goods.py.

Photos are private, like fuel receipts: only the office and the drivers of the trip can open them. Drivers see the same
comparison as the office, so nobody is blamed for something they can't see.
"""
from collections import defaultdict

from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .goods import Stop, differences, is_signed, latest, seal_before
from .models import CargoCheck, CargoPhoto, Trips, TripStep
from .office import company_of, person_name
from .permissions import InCompany, IsOffice
from .pumps import read_photo
from .serializers import MaybeLateSerializer
from .views import CLOSED, my_trip, refuse, trips_for

MOST_PHOTOS, MOST_CHECKS, MOST_LINES = 4, 20, 50
MOST_ITEMS = 2_147_483_647  # the same as for cargo on a trip


def planned_for(trip):
    """{name: how many}. The same goods on two lines are counted together."""
    planned = defaultdict(int)
    for item in trip.cargo.all():
        planned[item.description] += item.quantity
    return dict(planned)


def next_stop(trip, checks):
    """What the driver probably wants to count now. They can still choose another."""
    done = {step.kind for step in trip.steps.all()}
    if TripStep.Kind.ARRIVED_DROP_OFF in done or TripStep.Kind.DELIVERED in done:
        return Stop.DROP_OFF
    return Stop.ON_WAY if latest(checks, Stop.PICKUP) and TripStep.Kind.LEFT_PICKUP in done else Stop.PICKUP


def show(trip, me, status=200):
    checks = list(trip.cargo_checks.select_related('driver', 'settled_by').order_by('checked_at', 'id'))
    photos = defaultdict(list)
    for photo_id, check_id in CargoPhoto.objects.filter(check_made__in=checks).values_list('id', 'check_made'):
        photos[check_id].append(photo_id)
    planned, pickup = planned_for(trip), latest(checks, Stop.PICKUP)
    found = {one.check.id: one.texts for one in differences(checks)}
    counting = {check.id for check in (pickup, latest(checks, Stop.DROP_OFF)) if check}
    return Response({
        'can_add': trip.is_open and me is not None, 'next': next_stop(trip, checks), 'seal': seal_before(checks), 'most_photos': MOST_PHOTOS,
        'planned': [{'name': name, 'count': count} for name, count in planned.items()],
        'loaded': [{'name': line['name'], 'count': line['counted'], 'damaged': line['damaged']} for line in pickup.lines] if pickup else None,
        'checks': [{
            **{name: getattr(check, name) for name in ('id', 'stop', 'lines', 'seal', 'note', 'place', 'checked_at', 'sent_at', 'settled_at', 'outcome')},
            'by': check.driver and person_name(check.driver), 'photos': photos[check.id], 'problems': found.get(check.id, []),
            # Counted again later at the same stop. A new seal on the way is never replaced.
            'is_old': check.stop != Stop.ON_WAY and check.id not in counting,
            'is_signed': is_signed(trip, check) if check.stop == Stop.DROP_OFF else None,
            'settled_by': check.settled_by and (check.settled_by.get_full_name() or check.settled_by.username),
        } for check in checks],
    }, status=status)


class LineSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200)
    counted = serializers.IntegerField(min_value=0, max_value=MOST_ITEMS)
    damaged = serializers.IntegerField(min_value=0, max_value=MOST_ITEMS, default=0)

    def validate(self, line):
        if line['damaged'] > line['counted']:
            raise serializers.ValidationError(f"{line['name']}: more are damaged than there are.")
        return line


class NewCheckSerializer(MaybeLateSerializer):
    stop = serializers.ChoiceField(choices=Stop.choices)
    lines = LineSerializer(many=True, required=False, max_length=MOST_LINES)
    seal = serializers.CharField(max_length=60, required=False, allow_blank=True)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)
    photos = serializers.ListField(child=serializers.CharField(), required=False, max_length=MOST_PHOTOS)
    phone_key = serializers.CharField(max_length=40, required=False)

    def validate_lines(self, lines):
        names = [line['name'] for line in lines]
        if len(set(names)) != len(names):
            raise serializers.ValidationError('Write each kind of goods once.')
        return lines

    def validate_photos(self, photos):
        return [read_photo(photo) for photo in photos]

    def validate(self, data):
        if data['stop'] == Stop.ON_WAY:
            if not data.get('seal'):
                raise serializers.ValidationError({'seal': 'Write the number of the new seal.'})
            if not data.get('note'):
                raise serializers.ValidationError({'note': 'Write who opened it, and why.'})
            data['lines'] = []
        elif not data.get('lines'):
            raise serializers.ValidationError({'lines': 'Count the goods first.'})
        return super().validate(data)


@api_view(['GET', 'POST'])
@permission_classes([InCompany])
def api_trip_cargo(request, trip_id):
    """GET gives the checks and what does not match. POST adds a check for the driver logged in. Checks are never rewritten."""
    trip, me = my_trip(request, trip_id)
    if request.method == 'GET':
        return show(trip, me)
    key = request.data.get('phone_key')
    if key and trip.cargo_checks.filter(driver=me, phone_key=key).exists():
        return show(trip, me)  # sent twice, which happens when the signal is poor
    serializer = NewCheckSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    photos = data.pop('photos', [])
    data['checked_at'], data['sent_at'] = serializer.moment(data.pop('seconds_ago'))
    with transaction.atomic():
        # Locking the trip makes a double press wait its turn
        locked = Trips.objects.select_for_update().get(id=trip.id)
        if key and locked.cargo_checks.filter(driver=me, phone_key=key).exists():
            return show(trip, me)
        if not locked.is_open:
            return refuse(CLOSED)
        if locked.cargo_checks.count() >= MOST_CHECKS:
            return refuse(f'A trip can have {MOST_CHECKS} cargo checks at most.')
        planned = planned_for(locked)
        data['lines'] = [{'name': line['name'], 'planned': planned.get(line['name']), 'counted': line['counted'], 'damaged': line['damaged']} for line in data['lines']]
        check = CargoCheck.objects.create(trip=locked, driver=me, **data)
        CargoPhoto.objects.bulk_create(CargoPhoto(check_made=check, photo=photo) for photo in photos)
    return show(trip, me, status=201)


@api_view(['GET'])
@permission_classes([InCompany])
def api_cargo_photo(request, photo_id):
    photo = get_object_or_404(CargoPhoto, id=photo_id, check_made__trip__in=trips_for(request.user))
    return HttpResponse(bytes(photo.photo), content_type='image/jpeg', headers={
        'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'private, no-store', 'Content-Disposition': 'inline; filename="cargo.jpg"',
    })


class OutcomeSerializer(serializers.Serializer):
    outcome = serializers.CharField(max_length=300)


@api_view(['POST'])
@permission_classes([IsOffice])
def api_settle_cargo(request, trip_id, check_id):
    """The office writes how a difference ended. Their name and words stay with the check, and the driver sees them."""
    trip = get_object_or_404(company_of(request).trips, id=trip_id)
    serializer = OutcomeSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    with transaction.atomic():
        Trips.objects.select_for_update().get(id=trip.id)
        one = next((one for one in differences(list(trip.cargo_checks.all())) if one.check.id == check_id), None)
        if not one:
            return refuse('This check has no open difference any more. Please refresh the page.')
        if one.check.settled_at:
            return refuse('Someone has already closed this one.')
        one.check.settled_by, one.check.settled_at, one.check.outcome = request.user, timezone.now(), serializer.validated_data['outcome']
        one.check.save(update_fields=['settled_by', 'settled_at', 'outcome'])
    return show(trip, None)
