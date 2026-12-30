"""
Stop scorecards: how long each pickup and drop-off really holds trucks, and what drivers say about it.

A site is one client, one town, and whether it is their pickup or drop-off. The times come from the steps drivers
recorded (see steps.py), never from a guess: a visit with a missed step counts as a visit, but not in the times.
A company only ever sees its own visits and its own drivers' answers, and the answers are shown without a name.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from statistics import median

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .models import StopRating, Trips, TripStep
from .office import company_of
from .permissions import InCompany, IsOffice
from .places import nearest_place
from .serializers import MaybeLateSerializer
from .steps import ORDER, STOPS, stops
from .views import my_trip, refuse

LOOK_BACK = timedelta(days=365)
ENOUGH = 3  # timed visits before the app calls a site quick or slow
LATE = 15  # minutes after the planned time that count as our truck being late
SHOWN, NOTES = 100, 3
QUESTIONS = ('is_safe', 'has_parking', 'has_toilet', 'is_respectful')


def point_of(trip, stop):
    return trip.pickup_location if stop == 'pickup' else trip.drop_off_location


def key_of(trip, stop):
    """Trips are planned between towns, so the same town is the same place. Two decimals is about a kilometre."""
    point = point_of(trip, stop)
    return trip.client_id, stop, round(point.x, 2), round(point.y, 2)


def past_trips(company, now):
    return company.trips.filter(pickup_time__gt=now - LOOK_BACK).exclude(client=None).exclude(steps=None).exclude(
        status=Trips.Status.CANCELLED).select_related('client', 'pickup_site', 'drop_off_site').prefetch_related('steps', 'stop_ratings').order_by('pickup_time', 'id')


def level_of(known, over):
    if known < ENOUGH:
        return 'new'
    return 'slow' if over * 2 > known else 'mixed' if over * 4 >= known else 'quick'


def site_name(trip, stop):
    site = trip.pickup_site if stop == 'pickup' else trip.drop_off_site
    return site.name if site else ''


def card(key, visits):
    """visits is [(trip, stop as in steps.py)], oldest first."""
    client, stop = visits[-1][0].client, key[1]
    known = [one for _, one in visits if one['waited_minutes'] is not None and not one['is_running']]
    over = [one['over_minutes'] for one in known if one['over_minutes'] > 0]
    ratings = sorted(
        (rating for trip, _ in visits for rating in trip.stop_ratings.all() if rating.stop == stop), key=lambda one: one.rated_at, reverse=True)
    answers = {name: [getattr(rating, name) for rating in ratings if getattr(rating, name) is not None] for name in QUESTIONS}
    return {
        'client': {'id': client.id, 'name': client.company_name}, 'stop': stop, 'point': point_of(visits[-1][0], stop), 'name': site_name(visits[-1][0], stop),
        'visits': len(visits), 'known': len(known), 'level': level_of(len(known), len(over)),
        'usual_minutes': round(median(one['waited_minutes'] for one in known)) if known else None,
        'worst_minutes': max((one['waited_minutes'] for one in known), default=None),
        'over_visits': len(over), 'lost_minutes': sum(over), 'free_minutes': client.free_waiting_minutes,
        'late_visits': sum(one['late_minutes'] >= LATE for _, one in visits), 'last_visit': visits[-1][1]['arrived_at'],
        'answers': {name: {'yes': sum(given), 'total': len(given)} for name, given in answers.items()},
        'notes': [{'note': rating.note, 'rated_at': rating.rated_at} for rating in ratings if rating.note][:NOTES],
    }


def group(trips, now):
    found = defaultdict(list)
    for trip in trips:
        for stop in stops(trip, now):
            found[key_of(trip, stop['stop'])].append((trip, stop))
    return found


def scorecards(company, now):
    """Every site of the last year, the one that cost the most time first."""
    cards = [card(key, visits) for key, visits in group(past_trips(company, now), now).items()]
    return sorted(cards, key=lambda one: (-one['lost_minutes'], -one['visits'], one['client']['name']))


def site_for(company, client_id, stop, point, now, skip=None):
    """The scorecard of one place, without the trip that is asking. None if nobody was there."""
    if not client_id:
        return None
    name = 'pickup_location' if stop == 'pickup' else 'drop_off_location'
    trips = past_trips(company, now).filter(client=client_id, **{f'{name}__dwithin': (point, 0.02)}).exclude(id=skip)
    wanted = (client_id, stop, round(point.x, 2), round(point.y, 2))
    visits = group(trips, now).get(wanted)
    return card(wanted, visits) if visits else None


def usual_loading(company, client_id, point, now, skip=None):
    """How long loading usually takes here, or None if there are too few visits to say."""
    site = site_for(company, client_id, 'pickup', point, now, skip)
    return timedelta(minutes=max(site['usual_minutes'], 15)) if site and site['level'] != 'new' else None


def without_point(site):
    return site and {name: value for name, value in site.items() if name != 'point'}


@api_view(['GET'])
@permission_classes([IsOffice])
def api_sites(request):
    """What the waiting could have been charged at is for owners only, like all money."""
    company, now = company_of(request), timezone.now()
    cards = scorecards(company, now)
    rates = {client.id: client for client in company.clients.all()} if request.user.membership.is_owner else {}
    shown = []
    for one in cards[:SHOWN]:
        line = {**without_point(one), 'place': nearest_place(one['point'])}
        client = rates.get(one['client']['id'])
        if client:
            line['has_rate'] = client.waiting_rate is not None
            line['worth'] = client.waiting_rate is not None and one['lost_minutes'] > 0 and {
                'amount': round(client.waiting_rate * Decimal(one['lost_minutes']) / 60, 2), 'currency': client.waiting_currency} or None
        shown.append(line)
    return Response({
        'sites': shown, 'total': len(cards), 'enough': ENOUGH,
        'lost_minutes': sum(one['lost_minutes'] for one in cards), 'visits': sum(one['visits'] for one in cards),
    })


# --- One trip: what to expect at its two stops, and what the driver found there ---

class RatingSerializer(MaybeLateSerializer):
    stop = serializers.ChoiceField(choices=list(STOPS))
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)
    is_safe = serializers.BooleanField(required=False, allow_null=True)
    has_parking = serializers.BooleanField(required=False, allow_null=True)
    has_toilet = serializers.BooleanField(required=False, allow_null=True)
    is_respectful = serializers.BooleanField(required=False, allow_null=True)

    def validate(self, data):
        data = super().validate(data)
        if not data.get('note') and all(data.get(name) is None for name in QUESTIONS):
            raise serializers.ValidationError({'note': 'Answer at least one question.'})
        return data


def has_arrived(trip, stop):
    begins = ORDER.index(STOPS[stop][0])
    return any(ORDER.index(step.kind) >= begins for step in trip.steps.all())


def show(trip, me):
    now = timezone.now()
    mine = {rating.stop: rating for rating in trip.stop_ratings.filter(driver=me)} if me else {}
    return Response({
        'has_client': trip.client_id is not None, 'can_rate': me is not None and trip.status != Trips.Status.CANCELLED,
        'stops': [
            {
                'stop': stop, 'place': nearest_place(point_of(trip, stop)), 'has_arrived': has_arrived(trip, stop),
                'site': without_point(site_for(trip.company, trip.client_id, stop, point_of(trip, stop), now, trip.id)),
                'mine': {name: getattr(mine[stop], name) for name in (*QUESTIONS, 'note', 'rated_at')} if stop in mine else None,
            } for stop in STOPS
        ],
    })


@api_view(['GET', 'POST'])
@permission_classes([InCompany])
def api_trip_sites(request, trip_id):
    """POST saves what the driver logged in says about one stop. A second time replaces the first."""
    trip, me = my_trip(request, trip_id)
    if request.method == 'GET':
        return show(trip, me)
    serializer = RatingSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    with transaction.atomic():
        trip = Trips.objects.select_for_update().get(id=trip.id)
        if trip.status == Trips.Status.CANCELLED:
            return refuse('This trip was cancelled.')
        if not has_arrived(trip, data['stop']):
            return refuse('You can answer this once you have arrived there.')
        rated_at, sent_at = serializer.moment(data['seconds_ago'])
        StopRating.objects.update_or_create(trip=trip, driver=me, stop=data['stop'], defaults={
            **{name: data.get(name) for name in QUESTIONS}, 'note': data.get('note', ''), 'rated_at': rated_at, 'sent_at': sent_at,
        })
    return show(trip, me)
