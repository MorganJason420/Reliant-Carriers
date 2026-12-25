"""The road route of each trip, for the maps. The way itself is found with Dijkstra's algorithm in roads.py."""
from cities.models import City
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .borders import route_of
from .dashboard import HOME_PAGE_LIMIT, last_seen
from .fuel import KM_PER_MILE, distance_unit, show_miles
from .models import Trips, TripStep
from .office import company_of
from .permissions import InCompany, IsOffice
from .roads import find_road, metres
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
@permission_classes([IsOffice])
def api_routes(request):
    """The routes of every trip on the road, for the control room. The same trips as on its board."""
    trips = company_of(request).trips.filter(status=Trips.Status.IN_PROGRESS).select_related('company__country').prefetch_related(
        'steps', 'crossings__leaves', 'crossings__enters',
    ).order_by('drop_off_time', 'id')[:HOME_PAGE_LIMIT]
    return Response([{'id': trip.id, **road_of(trip)} for trip in trips])


class TownsSerializer(serializers.Serializer):
    start = serializers.PrimaryKeyRelatedField(queryset=City.objects.all())
    end = serializers.PrimaryKeyRelatedField(queryset=City.objects.all())


@api_view(['GET'])
@permission_classes([IsOffice])
def api_road(request):
    """How far it is between two towns, for the trip form."""
    serializer = TownsSerializer(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    road = find_road(*(serializer.validated_data[name].location for name in ('start', 'end')))
    return Response({'distance': in_unit(road['metres'], company_of(request)) if road else None, 'has_ferry': bool(road and road['has_ferry'])})
