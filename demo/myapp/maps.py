"""The road route of each trip, for the maps. The way itself is found with Dijkstra's algorithm in roads.py."""
from cities.models import City
from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .borders import route_of
from .dashboard import HOME_PAGE_LIMIT, last_seen
from .fuel import KM_PER_MILE, distance_unit, show_miles
from .models import Trips, TripStep, Warehouse
from .office import OwnCompanyField, company_of, find_towns
from .permissions import InCompany, IsOffice
from .roads import find_road, metres
from .stops import MOST_DEGREES, find_stops, in_view
from .views import trips_for

OFF_THE_ROAD = 50_000  # metres: a truck further than this from the route is not placed on it


def in_unit(length, company):
    unit = distance_unit(company)
    return {'value': round(show_miles(length / 1000 / float(KM_PER_MILE), unit)), 'unit': unit}


def progress(trip, road):
    """How many points of the route are behind the truck, and how many metres are left. None when nobody knows."""
    points = road['points']
    if trip.status == Trips.Status.PLANNED:
        return 0, road['metres']
    if trip.status == Trips.Status.COMPLETED or any(step.kind == TripStep.Kind.DELIVERED for step in trip.steps.all()):
        return len(points) - 1, 0
    seen = last_seen(trip)
    if not seen['at']:
        return None, None
    far, place = min((metres(seen['lng'], seen['lat'], lng, lat), number) for number, (lat, lng) in enumerate(points))
    if far > OFF_THE_ROAD:
        return None, None
    # The drawn line cuts some bends, so its share of the whole line is used for the real length
    pieces = [metres(one[1], one[0], other[1], other[0]) for one, other in zip(points, points[1:])]
    return place, round(road['metres'] * sum(pieces[place:]) / (sum(pieces) or 1))


def road_of(trip):
    codes, _, is_chosen = route_of(trip)  # the countries the office chose, if it did
    road = find_road(trip.pickup_location, trip.drop_off_location, codes if is_chosen else ())
    if not road:
        return {'points': []}
    done, left = progress(trip, road)
    return {
        'points': road['points'], 'done': done, 'has_ferry': road['has_ferry'],
        'distance': in_unit(road['metres'], trip.company), 'left': None if left is None else in_unit(left, trip.company),
    }


@api_view(['GET'])
@permission_classes([InCompany])
def api_trip_route(request, trip_id):
    trip = get_object_or_404(trips_for(request.user).select_related('company__country').prefetch_related('steps'), id=trip_id)
    return Response(road_of(trip))


@api_view(['GET'])
@permission_classes([InCompany])
def api_trip_stops(request, trip_id):
    """Fuel, rest areas and truck parking beside the trip's road. at is how far from the pickup."""
    trip = get_object_or_404(trips_for(request.user).select_related('company__country'), id=trip_id)
    codes, _, is_chosen = route_of(trip)
    unit = distance_unit(trip.company)
    size = 1000 * (float(KM_PER_MILE) if unit == 'miles' else 1)
    stops = find_stops(trip.pickup_location, trip.drop_off_location, codes if is_chosen else ())
    return Response({
        'unit': unit, 'stops': [{**stop, 'at': round(stop['at'] / size, 1), 'off': round(stop['off'] / size, 1)} for stop in stops],
    })


@api_view(['GET'])
@permission_classes([InCompany])
def api_map(request):
    """What the map can show for this person."""
    return Response({'has_traffic': bool(settings.TOMTOM_KEY), 'unit': distance_unit(request.user.membership.company)})


@api_view(['GET'])
@permission_classes([InCompany])
def api_map_towns(request):
    """Towns to move the map to."""
    towns = find_towns(request.query_params.get('q', ''), request.user.membership.company)
    places = City.objects.in_bulk([town['id'] for town in towns])
    return Response([{**town, 'lat': places[town['id']].location.y, 'lng': places[town['id']].location.x} for town in towns])


class ViewSerializer(serializers.Serializer):
    west = serializers.FloatField(min_value=-180, max_value=180)
    east = serializers.FloatField(min_value=-180, max_value=180)
    south = serializers.FloatField(min_value=-90, max_value=90)
    north = serializers.FloatField(min_value=-90, max_value=90)

    def validate(self, view):
        # Written this way round so "nan", which is never smaller or bigger than anything, is refused too
        if not (0 <= view['east'] - view['west'] <= MOST_DEGREES and 0 <= view['north'] - view['south'] <= MOST_DEGREES):
            raise serializers.ValidationError('Zoom in to see stops.')
        return view


@api_view(['GET'])
@permission_classes([InCompany])
def api_stops(request):
    """The stops in the part of the world someone is looking at."""
    serializer = ViewSerializer(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    return Response(in_view(**serializer.validated_data))


@api_view(['GET'])
@permission_classes([IsOffice])
def api_routes(request):
    """The routes of every trip on the road, for the control room. The same trips as on its board."""
    trips = company_of(request).trips.filter(status=Trips.Status.IN_PROGRESS).select_related('company__country').prefetch_related(
        'steps', 'crossings__leaves', 'crossings__enters',
    ).order_by('drop_off_time', 'id')[:HOME_PAGE_LIMIT]
    return Response([{'id': trip.id, **road_of(trip)} for trip in trips])


class TownsSerializer(serializers.Serializer):
    start = serializers.PrimaryKeyRelatedField(queryset=City.objects.all(), required=False)
    end = serializers.PrimaryKeyRelatedField(queryset=City.objects.all(), required=False)
    # An exact place counts more than the town (see warehouses.py)
    start_site = OwnCompanyField(queryset=Warehouse.objects.all(), required=False)
    end_site = OwnCompanyField(queryset=Warehouse.objects.all(), required=False)

    def validate(self, data):
        found = {name: data.get(f'{name}_site') or data.get(name) for name in ('start', 'end')}
        for name, place in found.items():
            if not place:
                raise serializers.ValidationError({name: 'Choose a town from the list.'})
        return found


@api_view(['GET'])
@permission_classes([IsOffice])
def api_road(request):
    """How far it is between two towns or exact places, for the trip form."""
    serializer = TownsSerializer(data=request.query_params, context={'company': company_of(request)})
    serializer.is_valid(raise_exception=True)
    road = find_road(*(serializer.validated_data[name].location for name in ('start', 'end')))
    return Response({'distance': in_unit(road['metres'], company_of(request)) if road else None, 'has_ferry': bool(road and road['has_ferry'])})
