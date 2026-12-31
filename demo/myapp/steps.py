"""
The steps of a trip, from arriving at the pickup to a signature at the drop-off, and the waiting time they prove.

The clock at each stop starts when the driver arrives, or at the planned time if they are early, and stops when
they leave the pickup or the delivery is signed for. A booked dock slot (see slots.py) counts before the plan: the clock
starts at its start, and the truck is only late after its end. The planned time and the free time agreed with the client are
copied when the driver arrives, so changing the trip or the client later can't change what is on a report.
"""
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .models import FREE_WAITING_MINUTES, Trips, TripStep
from .permissions import InCompany
from .roads import metres
from .serializers import MaybeLateSerializer
from .views import CLOSED, my_trip, refuse

Kind = TripStep.Kind
ORDER = list(Kind.values)
# For each stop: the step that starts its clock, and the one that ends it
STOPS = {'pickup': (Kind.ARRIVED_PICKUP, Kind.LEFT_PICKUP), 'drop_off': (Kind.ARRIVED_DROP_OFF, Kind.DELIVERED)}
MAX_SIGNATURE_POINTS = 5000
AT_PICKUP = (Kind.ARRIVED_PICKUP, Kind.LOADED, Kind.LEFT_PICKUP)


def minutes(time):
    return max(int(time.total_seconds() // 60), 0)


def stops(trip, now):
    """How long the truck was held at each stop. None where a step was missed: never a guess."""
    saved = {step.kind: step for step in trip.steps.all()}
    found = []
    for name, (starts, ends) in STOPS.items():
        arrived, ended = saved.get(starts), saved.get(ends)
        if not arrived:
            continue
        missed = any(ORDER.index(kind) > ORDER.index(ends) for kind in saved)
        is_running = not ended and not missed and trip.is_open
        end = ended.happened_at if ended else now if is_running else None
        counts_from = max(arrived.happened_at, arrived.planned_at)
        waited = None if end is None else minutes(end - counts_from)
        found.append({
            'stop': name, 'arrived_at': arrived.happened_at, 'planned_at': arrived.planned_at,
            'booked_until': arrived.booked_until, 'late_minutes': minutes(arrived.happened_at - (arrived.booked_until or arrived.planned_at)),
            'counts_from': counts_from, 'ended_at': ended and ended.happened_at, 'is_running': is_running,
            'free_minutes': arrived.free_minutes, 'waited_minutes': waited,
            'over_minutes': None if waited is None else max(waited - arrived.free_minutes, 0),
        })
    return found


def stage(trip, now):
    """For the dispatch board: the last step, and the clock if the truck is being held somewhere."""
    done = list(trip.steps.all())
    return {
        'step': done[-1].kind if done else None,
        'waiting': next((stop for stop in stops(trip, now) if stop['is_running']), None),
    }


def gate_of(trip, step):
    """How far from the gate the phone was, when the office chose an exact place. It is only what the phone said."""
    site = trip.pickup_site if step.kind in AT_PICKUP else trip.drop_off_site
    if not site or not step.location:
        return None
    return {'name': site.name, 'metres': round(metres(step.location.x, step.location.y, site.location.x, site.location.y))}


def show(trip, me):
    now, done = timezone.now(), list(trip.steps.select_related('driver'))
    last = ORDER.index(done[-1].kind) if done else -1
    can_add = trip.is_open and me is not None
    return Response({
        'now': now,
        'company': trip.company.name,
        # The next step first, then the ones after it, for a driver who forgot to press a button
        'left': ORDER[last + 1:] if can_add else [],
        'steps': [
            {
                'kind': step.kind, 'happened_at': step.happened_at, 'sent_at': step.sent_at, 'place': step.place,
                'lat': step.location and step.location.y, 'lng': step.location and step.location.x,
                'by': step.driver and f'{step.driver.firstname} {step.driver.lastname}',
                'receiver_name': step.receiver_name, 'signature': step.signature, 'gate': gate_of(trip, step),
            }
            for step in done
        ],
        'stops': stops(trip, now),
    })


class NewStepSerializer(MaybeLateSerializer):
    """The server's clock sets the time, even when the phone sends it later. The last step also needs who received the cargo."""
    kind = serializers.ChoiceField(choices=Kind.choices)
    receiver_name = serializers.CharField(max_length=100, required=False)
    # Lines drawn with a finger, as [[[x, y], ...], ...] on a box of 600 by 200
    signature = serializers.ListField(
        child=serializers.ListField(
            child=serializers.ListField(child=serializers.IntegerField(min_value=0, max_value=600), min_length=2, max_length=2),
            min_length=1, max_length=MAX_SIGNATURE_POINTS,
        ),
        required=False, max_length=200,
    )
    could_not_sign = serializers.BooleanField(default=False)

    def validate_signature(self, lines):
        if sum(len(line) for line in lines) > MAX_SIGNATURE_POINTS:
            raise serializers.ValidationError('That signature is too long. Please clear it and sign again.')
        return lines

    def validate(self, data):
        data = super().validate(data)
        could_not_sign = data.pop('could_not_sign')
        if data['kind'] != Kind.DELIVERED:
            return {name: data[name] for name in ('kind', 'location', 'seconds_ago')}
        if not data.get('receiver_name'):
            raise serializers.ValidationError({'receiver_name': 'Who received the cargo?'})
        if could_not_sign:
            data['signature'] = []
        elif not data.get('signature'):
            raise serializers.ValidationError({'signature': 'Please ask them to sign, or tick that they could not.'})
        return data


@api_view(['GET', 'POST'])
@permission_classes([InCompany])
def api_trip_steps(request, trip_id):
    """GET gives the steps and waiting time. POST adds one for the driver logged in. Steps are never rewritten."""
    trip, me = my_trip(request, trip_id)
    if request.method == 'GET':
        return show(trip, me)
    serializer = NewStepSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    with transaction.atomic():
        # Locking the trip makes a double press, or the co-driver's, wait its turn
        locked = Trips.objects.select_for_update().get(id=trip.id)
        last = locked.steps.last()
        if locked.steps.filter(kind=data['kind']).exists():
            return show(trip, me)  # sent twice, which happens when the signal is poor
        if not locked.is_open:
            return refuse(CLOSED)
        if last and ORDER.index(data['kind']) < ORDER.index(last.kind):
            return refuse('A later step has already been saved.')
        data['happened_at'], data['sent_at'] = serializer.moment(data.pop('seconds_ago'), last and last.happened_at)
        if data['kind'] == Kind.ARRIVED_PICKUP:
            data['planned_at'] = locked.pickup_time
        elif data['kind'] == Kind.ARRIVED_DROP_OFF:
            data['planned_at'] = locked.drop_off_time
        if 'planned_at' in data:
            slot = locked.slots.filter(stop='pickup' if data['kind'] == Kind.ARRIVED_PICKUP else 'drop_off', ended_at=None).first()
            if slot:
                data['planned_at'], data['booked_until'] = slot.starts_at, slot.ends_at
            data['free_minutes'] = locked.client.free_waiting_minutes if locked.client else FREE_WAITING_MINUTES
        TripStep.objects.create(trip=locked, driver=me, **data)
        if locked.status != Trips.Status.IN_PROGRESS:
            locked.status = Trips.Status.IN_PROGRESS
            locked.save(update_fields=['status'])
    trip.status = locked.status
    return show(trip, me)
