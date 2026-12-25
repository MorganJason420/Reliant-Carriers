"""
Border papers and border times for trips that go to another country.

The app suggests the countries a trip passes through, and the office can change them. The papers for that route come
from border_rules.py. The office marks each one, and the agent and the bell speak up about what is not ready. Drivers
record when they reach and leave each border, which shows how long the crossings take.
"""
import secrets
from datetime import timedelta
from itertools import pairwise

from cities.models import City, Country
from django.contrib.gis.db.models.functions import Distance
from django.db import transaction
from django.db.models import Avg, Count, F
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .border_rules import CHECKED, DRIVER, SEA_LINKS, SOURCES, TRUCK, is_well_known, papers_for
from .models import BorderCrossing, TripPaper, Trips
from .office import company_of, person_name
from .permissions import InCompany, IsOffice
from .roads import find_road
from .serializers import MaybeLateSerializer
from .steps import minutes
from .views import CLOSED, my_trip, refuse

MOST_COUNTRIES = 12
MOST_OWN_PAPERS = 30
LOOK_BACK = timedelta(days=180)  # for the usual time at a border
Status = TripPaper.Status


# --- The route ---

def country_at(point):
    """The country of the nearest town, or None out at sea or far from any town."""
    town = City.objects.filter(location__dwithin=(point, 0.5)).order_by(Distance('location', point)).select_related('country').first()
    return town and town.country


def ends_of(trip):
    return country_at(trip.pickup_location), country_at(trip.drop_off_location)


def neighbours():
    """Which countries touch, or have a bridge, tunnel or truck ferry between them."""
    found = {}
    rows = Country.neighbours.through.objects.values_list('from_country__code', 'to_country__code')
    for one, other in [*rows, *SEA_LINKS]:
        found.setdefault(one, set()).add(other)
        found.setdefault(other, set()).add(one)
    return found


def capitals(codes):
    towns = City.objects.filter(country__code__in=codes, name=F('country__capital')).order_by('population')
    return {code: point for code, point in towns.values_list('country__code', 'location')}


def fewest_borders(start, end):
    """For when no road is known: the fewest countries from one to the other. Just the two if there is no way by land."""
    touching, came_from, edge = neighbours(), {start: None}, [start]
    while edge and end not in came_from:
        edge = [
            came_from.setdefault(code, one) and code
            for one in edge for code in sorted(touching.get(one, ())) if code not in came_from
        ]
    if end not in came_from:
        return [start, end]
    way = [end]
    while came_from[way[-1]]:
        way.append(came_from[way[-1]])
    return way[::-1]


def usual_waits(company, now):
    """{(from, to): (the average time there, how many times)} from what this company's own drivers recorded."""
    return {
        (one, other): (average, count) for one, other, average, count in BorderCrossing.objects.filter(
            trip__company=company, left_at__gt=now - LOOK_BACK,
        ).values_list('leaves__code', 'enters__code').annotate(average=Avg(F('left_at') - F('arrived_at')), count=Count('id'))
    }


def suggest_route(start, end, start_point=None, end_point=None):
    """
    The countries along the main roads between two places, or between two capitals when no places are given.
    It is a first guess that the office can change.
    """
    if not start_point or not end_point:
        points = capitals({start.code, end.code})
        start_point, end_point = points.get(start.code), points.get(end.code)
    road = find_road(start_point, end_point) if start_point and end_point else None
    codes = road['countries'] if road else []
    if 1 < len(codes) <= MOST_COUNTRIES and (codes[0], codes[-1]) == (start.code, end.code):
        return codes
    return fewest_borders(start.code, end.code)


def route_of(trip):
    """(country codes in order, the saved crossings or [], whether the office saved this route)"""
    crossings = list(trip.crossings.all())
    start, end = ends_of(trip)
    if crossings:
        saved = [crossings[0].leaves.code, *(crossing.enters.code for crossing in crossings)]
        is_same = start and end and (saved[0], saved[-1]) == (start.code, end.code)
        # A border already reached stays true, even if the towns are changed later
        if is_same or crossings[0].arrived_at:
            return saved, crossings, True
    if not start or not end or start == end:
        return [], [], False
    return suggest_route(start, end, trip.pickup_location, trip.drop_off_location), [], False


def save_route(trip, codes):
    countries = {country.code: country for country in Country.objects.filter(code__in=codes)}
    trip.crossings.all().delete()
    return BorderCrossing.objects.bulk_create(
        BorderCrossing(trip=trip, position=number, leaves=countries[one], enters=countries[other])
        for number, (one, other) in enumerate(pairwise(codes))
    )


# --- The papers ---

def country_names(codes):
    return dict(Country.objects.filter(code__in=codes).values_list('code', 'name'))


def rule_source(paper):
    name, url = SOURCES.get(paper.source, ('', ''))
    return {'source': name, 'url': url, 'is_official': paper.official}


def trip_papers(trip, codes):
    """Every paper for this trip, with what the office said about it."""
    if not codes:
        return []
    home = trip.vehicle.registration_country.code if trip.vehicle else codes[0]
    marks = {mark.key: mark for mark in trip.papers.all()}
    last_day = timezone.localdate(trip.drop_off_time)
    people = [person for person in (trip.driver, trip.co_driver) if person]
    lines = []

    def line(key, paper, owner, record):
        mark, expiry = marks.get(key), getattr(record, paper.expiry, None) if paper.expiry and record else None
        status = mark.status if mark else None
        runs_out = expiry if expiry and expiry < last_day and status != Status.NOT_NEEDED else None
        return {
            'key': key, 'who': paper.who, 'owner': owner, 'name': paper.name, 'why': paper.why, 'depends': paper.depends,
            **rule_source(paper), 'status': status, 'runs_out': runs_out, 'is_own': False,
            # Papers for some loads only count once someone says they are missing
            'is_open': bool(runs_out) or status == Status.MISSING or (status is None and not paper.depends),
        }

    for paper in papers_for(codes, home, country_names({*codes, home})):
        if paper.who == DRIVER:
            lines += [line(f'{paper.code}@driver{person.id}', paper, person_name(person), person) for person in people]
        elif paper.who == TRUCK:
            truck = trip.vehicle
            lines.append(line(f'{paper.code}@truck{truck.id if truck else 0}', paper, truck.registration_number if truck else '', truck))
        else:
            lines.append(line(paper.code, paper, '', None))
    lines += [
        {
            'key': mark.key, 'who': 'own', 'owner': '', 'name': mark.name, 'why': 'Added by your office.', 'depends': False,
            'source': '', 'url': '', 'is_official': False, 'status': mark.status, 'runs_out': None, 'is_own': True,
            'is_open': mark.status == Status.MISSING,
        } for mark in marks.values() if mark.name
    ]
    return lines


def not_ready(trips, now, within):
    """(trip, country codes, papers not ready) for trips abroad that leave soon or have not reached their border yet."""
    trips = trips.filter(
        status__in=[Trips.Status.PLANNED, Trips.Status.IN_PROGRESS], pickup_time__lt=now + within, drop_off_time__gt=now,
    ).exclude(crossings__arrived_at__isnull=False).select_related(
        'driver', 'co_driver', 'vehicle__registration_country',
    ).prefetch_related('papers', 'crossings__leaves', 'crossings__enters').order_by('pickup_time', 'id')
    for trip in trips:
        codes = route_of(trip)[0]
        missing = [paper for paper in trip_papers(trip, codes) if paper['is_open']]
        if missing:
            yield trip, codes, missing


# --- Pages ---

def next_moment(crossings, count):
    """The border a driver has to record next, as (position, 'arrived' or 'left')."""
    for crossing in crossings:
        if not crossing.arrived_at:
            return crossing.position, 'arrived'
        if not crossing.left_at:
            return crossing.position, 'left'
    return None if crossings or not count else (0, 'arrived')


def show(trip, me, is_office):
    codes, crossings, is_saved = route_of(trip)
    now = timezone.now()
    if not codes:
        return Response({'countries': [], 'now': now})
    names, papers, count = country_names(codes), trip_papers(trip, codes), len(codes) - 1
    counted = [paper for paper in papers if paper['is_open'] or paper['status'] == Status.READY]
    todo = next_moment(crossings, count) if me and trip.is_open else None
    by_position = {crossing.position: crossing for crossing in crossings}

    def times(position):
        crossing = by_position.get(position)
        if not crossing:
            return {'arrived_at': None, 'left_at': None, 'minutes': None, 'place': '', 'was_late': False}
        arrived, left = crossing.arrived_at, crossing.left_at
        end = left or (now if trip.is_open else None)
        return {
            'arrived_at': arrived, 'left_at': left, 'place': crossing.place,
            'minutes': minutes(end - arrived) if arrived and end else None,
            'was_late': bool(crossing.arrived_sent_at or crossing.left_sent_at),
        }
    return Response({
        'now': now,
        'countries': [{'code': code, 'name': names[code]} for code in codes],
        'is_saved': is_saved, 'is_well_known': is_well_known(codes), 'checked': CHECKED,
        'can_change': is_office and trip.is_open,
        'can_change_route': is_office and trip.is_open and not any(crossing.arrived_at for crossing in crossings),
        'crossings': [
            {'position': position, 'leaves': names[one], 'enters': names[other], **times(position)}
            for position, (one, other) in enumerate(pairwise(codes))
        ],
        'next': todo and {'position': todo[0], 'moment': todo[1]},
        'papers': papers, 'ready': sum(not paper['is_open'] for paper in counted), 'counted': len(counted),
    })


class BorderMomentSerializer(MaybeLateSerializer):
    position = serializers.IntegerField(min_value=0, max_value=MOST_COUNTRIES)
    moment = serializers.ChoiceField(choices=['arrived', 'left'])


@api_view(['GET', 'POST'])
@permission_classes([InCompany])
def api_trip_border(request, trip_id):
    """GET gives the route, papers and times. POST saves that the driver logged in reached or left a border."""
    trip, me = my_trip(request, trip_id)
    is_office = request.user.membership.is_office
    if request.method == 'GET':
        return show(trip, me, is_office)
    serializer = BorderMomentSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    with transaction.atomic():
        locked = Trips.objects.select_for_update().get(id=trip.id)  # a double press waits its turn
        if not locked.is_open:
            return refuse(CLOSED)
        codes, crossings, _ = route_of(locked)
        if not crossings:
            crossings = save_route(locked, codes) if codes else []
        crossing = next((one for one in crossings if one.position == data['position']), None)
        if not crossing:
            return refuse('This border is not on the trip any more. Please refresh the page.')
        name = f"{data['moment']}_at"
        if not getattr(crossing, name):  # sent twice, which happens when the signal is poor
            if next_moment(crossings, len(crossings)) != (data['position'], data['moment']):
                return refuse('Please record the borders in order.')
            before = [time for one in crossings for time in (one.arrived_at, one.left_at) if time]
            happened_at, sent_at = serializer.moment(data['seconds_ago'], max(before, default=None))
            setattr(crossing, name, happened_at)
            setattr(crossing, f"{data['moment']}_sent_at", sent_at)
            crossing.driver = me
            if data.get('location'):
                crossing.location, crossing.place = data['location'], ''  # the nearest town is found when it is saved
            crossing.save()
            if locked.status != Trips.Status.IN_PROGRESS:
                locked.status = Trips.Status.IN_PROGRESS
                locked.save(update_fields=['status'])
    trip.status = locked.status
    return show(trip, me, is_office)


def office_trip(request, trip_id):
    trips = company_of(request).trips.select_related('driver', 'co_driver', 'vehicle__registration_country')
    return get_object_or_404(trips, id=trip_id)


class RouteSerializer(serializers.Serializer):
    countries = serializers.ListField(child=serializers.CharField(max_length=2), min_length=2, max_length=MOST_COUNTRIES)

    def validate_countries(self, codes):
        if any(one == other for one, other in pairwise(codes)):
            raise serializers.ValidationError('The same country is there twice in a row.')
        if Country.objects.filter(code__in=codes).count() != len(set(codes)):
            raise serializers.ValidationError('Please choose each country from the list.')
        return codes


@api_view(['PUT'])
@permission_classes([IsOffice])
def api_border_route(request, trip_id):
    """The office changes the countries on the way. The first and last follow from the towns of the trip."""
    trip = office_trip(request, trip_id)
    serializer = RouteSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    codes = serializer.validated_data['countries']
    with transaction.atomic():
        locked = Trips.objects.select_for_update().get(id=trip.id)
        if not locked.is_open:
            return refuse(CLOSED)
        if locked.crossings.filter(arrived_at__isnull=False).exists():
            return refuse('A driver has already reached a border, so the route can no longer change.')
        if [codes[0], codes[-1]] != [end and end.code for end in ends_of(locked)]:
            return refuse('The first and last country follow from the towns. Change the towns of the trip instead.')
        save_route(locked, codes)
    return show(trip, None, True)


class PaperSerializer(serializers.Serializer):
    """Either {key, status} for a paper on the list, or {name} to add one."""
    key = serializers.CharField(max_length=80, required=False)
    status = serializers.ChoiceField(choices=[*Status.choices, ('', 'No answer')], required=False)
    name = serializers.CharField(max_length=100, required=False)

    def validate(self, data):
        if ('name' in data) == ('key' in data and 'status' in data):
            raise serializers.ValidationError('Please send a paper and its status, or the name of a new one.')
        return data


@api_view(['POST'])
@permission_classes([IsOffice])
def api_border_paper(request, trip_id):
    trip = office_trip(request, trip_id)
    serializer = PaperSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    with transaction.atomic():
        locked = Trips.objects.select_for_update().get(id=trip.id)
        if not locked.is_open:
            return refuse(CLOSED)
        codes = route_of(trip)[0]
        if 'name' in data:
            if not codes:
                return refuse('This trip does not cross a border.')
            if trip.papers.exclude(name='').count() >= MOST_OWN_PAPERS:
                return refuse(f'You can add up to {MOST_OWN_PAPERS} papers of your own.')
            trip.papers.create(key=f'own:{secrets.token_hex(8)}', name=data['name'], updated_by=request.user)
        else:
            known = next((paper for paper in trip_papers(trip, codes) if paper['key'] == data['key']), None)
            if not known:
                return refuse('This paper is not on the list any more. Please refresh the page.')
            if data['status']:
                trip.papers.update_or_create(key=data['key'], defaults={'status': data['status'], 'updated_by': request.user})
            else:  # no answer: back to how it was. A paper the office added is taken off the list.
                trip.papers.filter(key=data['key']).delete()
    return show(office_trip(request, trip_id), None, True)


@api_view(['GET'])
@permission_classes([IsOffice])
def api_borders(request):
    """
    Looks up the papers between any two countries, without a trip: ?from=KE&to=UG. Give the whole route with
    ?route=KE,UG,RW instead, and the truck's country with &truck=KE. Also says how long your own trucks waited.
    """
    ask = request.query_params
    codes = [code for code in ask.get('route', '').upper().split(',') if code]
    if not codes:
        ends = {country.code: country for country in Country.objects.filter(code__in=[ask.get('from', ''), ask.get('to', '')])}
        start, end = ends.get(ask.get('from')), ends.get(ask.get('to'))
        if not start or not end or start == end:
            return refuse('Please choose two different countries.')
        codes = suggest_route(start, end)
    serializer = RouteSerializer(data={'countries': codes})
    serializer.is_valid(raise_exception=True)
    home = ask.get('truck') or codes[0]
    names = country_names({*codes, home})
    if home not in names:
        return refuse('Please choose where the truck is registered.')
    waits = usual_waits(company_of(request), timezone.now())
    touching = neighbours()
    crossings = []
    for one, other in pairwise(codes):
        average, count = waits.get((one, other), (None, 0))
        crossings.append({
            'leaves': names[one], 'enters': names[other], 'times': count, 'minutes': average and minutes(average),
            'is_neighbour': other in touching.get(one, ()),
        })
    return Response({
        'countries': [{'code': code, 'name': names[code]} for code in codes], 'truck': home, 'crossings': crossings,
        'is_well_known': is_well_known(codes), 'checked': CHECKED,
        'papers': [
            {'key': paper.code, 'who': paper.who, 'name': paper.name, 'why': paper.why, 'depends': paper.depends, **rule_source(paper)}
            for paper in papers_for(codes, home, names)
        ],
    })
