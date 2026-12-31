"""
Warehouses and other places where trucks load and deliver.

There are two kinds, and they are never mixed up:
  the world's   warehouses, logistics sites and ports on OpenStreetMap, in world_warehouses.bin.gz. Volunteers map them, so many
                have no name, some have closed, and nothing is known about their gates, free space or prices.
  a company's   places the office added, with the exact gate, hours, phone and what drivers should know. No other company sees them.

A trip can use a company's place for its pickup or drop-off (see office.py). Its map point is then the gate itself, so
the arrival a driver records can be compared with it.
"""
from pathlib import Path
from threading import Lock

from django.contrib.gis.geos import Point
from django.db import transaction
from django.db.models import Count, Prefetch
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .asking import bring_up_to_date
from .maps import ViewSerializer
from .models import Client, Company, Trips, Warehouse, WarehousePhoto
from .office import OwnCompanyField, company_of
from .permissions import InCompany, IsOffice
from .places import nearest_place
from .pumps import read_photo
from .roads import metres
from .serializers import WithLocationSerializer
from .stops import SCALE, Places, in_view
from .views import refuse, trips_for

WORLD_FILE = Path(__file__).with_name('world_warehouses.bin.gz')
MOST, MOST_PHOTOS = 1000, 4  # places in a company, and photos of one place
FOUND = 20  # results of a search


# --- The world's, from OpenStreetMap ---

class World(Places):
    FILE, KINDS, FACTS = WORLD_FILE, ['warehouse', 'logistics', 'port'], []

    def __init__(self):
        super().__init__()
        self.named = [
            (self.names[start:end].decode().casefold(), number)
            for number, (start, end) in enumerate(zip(self.name_starts, self.name_starts[1:])) if start != end
        ]

    def worth(self, place):
        """The best first: the ones with a name, then ports and logistics sites, which are bigger."""
        return self.name_starts[place] == self.name_starts[place + 1], -self.kinds[place], place

    def search(self, words, lat=None, lng=None):
        """Every word must be in the name. The nearest first, or else the shortest names, which fit best."""
        words = words.casefold().split()
        found = [(name, number) for name, number in self.named if all(word in name for word in words)]
        if lat is None:
            found.sort(key=lambda one: (len(one[0]), one))
        else:
            found.sort(key=lambda one: metres(lng, lat, self.lngs[one[1]] / SCALE, self.lats[one[1]] / SCALE))
        return [self.show(number) for _, number in found[:FOUND]]


_world, _loading = None, Lock()


def world():
    """Loaded the first time someone needs it, and then kept."""
    global _world
    with _loading:
        if _world is None:
            _world = World()
    return _world


@api_view(['GET'])
@permission_classes([InCompany])
def api_world_warehouses(request):
    """The ones in the part of the world someone is looking at."""
    serializer = ViewSerializer(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    return Response(in_view(**serializer.validated_data, stops=world()))


class SearchSerializer(WithLocationSerializer):
    q = serializers.CharField(min_length=2, max_length=60)


@api_view(['GET'])
@permission_classes([IsOffice])
def api_find_warehouses(request):
    """By name, near the middle of the map if the page sends that."""
    serializer = SearchSerializer(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    near = serializer.validated_data['location']
    found = world().search(serializer.validated_data['q'], near and near.y, near and near.x)
    return Response([{**place, 'place': nearest_place(point_at(place))} for place in found])


def point_at(place):
    return Point(place['lng'], place['lat'], srid=4326)


# --- A company's own ---

FIELDS = ['name', 'kind', 'address', 'phone', 'hours', 'directions', 'has_parking', 'has_toilet']


def show_place(place):
    """For the office, and for the drivers of a trip that goes there."""
    return {
        'id': place.id, **{name: getattr(place, name) for name in FIELDS}, 'kind_name': place.get_kind_display(),
        'lat': place.location.y, 'lng': place.location.x, 'photos': [photo.id for photo in place.photos.all()],
    }


def without_files(places):
    """The photos themselves stay in the database until someone opens one."""
    return places.prefetch_related(Prefetch('photos', queryset=WarehousePhoto.objects.defer('photo')))


def show_for_office(place):
    return {
        **show_place(place), 'needs_booking': place.needs_booking, 'how_to_book': place.how_to_book, 'is_closed': place.is_closed, 'client': place.client_id, 'client_name': place.client.company_name if place.client else '',
        'town': nearest_place(place.location), 'trips': getattr(place, 'trips_in', 0) + getattr(place, 'trips_out', 0),
    }


def places_of(company):
    return without_files(company.warehouses.select_related('client').annotate(
        trips_in=Count('drop_offs', distinct=True), trips_out=Count('pickups', distinct=True)).order_by('is_closed', 'name', 'id'))


class WarehouseSerializer(serializers.ModelSerializer):
    lat = serializers.FloatField(min_value=-90, max_value=90, write_only=True)
    lng = serializers.FloatField(min_value=-180, max_value=180, write_only=True)
    client = OwnCompanyField(queryset=Client.objects.all(), required=False, allow_null=True)

    class Meta:
        model = Warehouse
        fields = [*FIELDS, 'needs_booking', 'how_to_book', 'client', 'is_closed', 'lat', 'lng']

    def validate_name(self, name):
        same = self.context['company'].warehouses.filter(name__iexact=name)
        if same.exclude(id=self.instance.id if self.instance else None).exists():
            raise serializers.ValidationError('You already have a place with this name.')
        return name

    def validate(self, data):
        place = WithLocationSerializer().validate({name: data.pop(name) for name in ('lat', 'lng') if name in data})
        return {**data, 'location': place['location']} if place['location'] else data


@api_view(['GET', 'POST'])
@permission_classes([IsOffice])
def api_warehouses(request):
    company = company_of(request)
    if request.method == 'POST':
        serializer = WarehouseSerializer(data=request.data, context={'company': company})
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            Company.objects.select_for_update().get(id=company.id)  # so a double press can't add it twice
            serializer.validate_name(serializer.validated_data['name'])
            if company.warehouses.count() >= MOST:
                return refuse(f'A company can have {MOST:,} places at most. Remove some that you don\'t use.')
            place = serializer.save(company=company, added_by=request.user)
        return Response(show_for_office(places_of(company).get(id=place.id)), status=201)
    return Response({'kinds': Warehouse.Kind.choices, 'places': [show_for_office(place) for place in places_of(company)]})


@api_view(['GET', 'PATCH', 'DELETE'])
@permission_classes([IsOffice])
def api_warehouse(request, place_id):
    company = company_of(request)
    place = get_object_or_404(company.warehouses, id=place_id)
    if request.method == 'DELETE':
        if place.pickups.exists() or place.drop_offs.exists():
            return refuse('Trips have used this place, so their records still need it. Mark it as not used any more instead.')
        place.delete()
        return Response(status=204)
    if request.method == 'PATCH':
        serializer = WarehouseSerializer(place, data=request.data, partial=True, context={'company': company})
        serializer.is_valid(raise_exception=True)
        before = place.location.coords
        with transaction.atomic():
            place = serializer.save()
            if place.location.coords != before:
                move_trips(place, request.user)
    return Response(show_for_office(places_of(company).get(id=place_id)))


def move_trips(place, user):
    """The gate was put in the right spot, so trips that did not start yet go there. Older ones keep what was true then."""
    for trip in Trips.objects.select_for_update().filter(company=place.company_id, status=Trips.Status.PLANNED, pickup_site=place):
        trip.pickup_location = trip.current_location = place.location
        trip.save(update_fields=['pickup_location', 'current_location'])
        bring_up_to_date(trip, user)
    for trip in Trips.objects.select_for_update().filter(company=place.company_id, status=Trips.Status.PLANNED, drop_off_site=place):
        trip.drop_off_location = place.location
        trip.save(update_fields=['drop_off_location'])
        bring_up_to_date(trip, user)


class NewPhotoSerializer(serializers.Serializer):
    photo = serializers.CharField()

    def validate_photo(self, text):
        return read_photo(text)


@api_view(['POST'])
@permission_classes([IsOffice])
def api_add_warehouse_photo(request, place_id):
    company = company_of(request)
    get_object_or_404(company.warehouses, id=place_id)
    serializer = NewPhotoSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    with transaction.atomic():
        place = Warehouse.objects.select_for_update().get(id=place_id)
        if place.photos.count() >= MOST_PHOTOS:
            return refuse(f'A place can have {MOST_PHOTOS} photos at most. Remove one first.')
        WarehousePhoto.objects.create(warehouse=place, photo=serializer.validated_data['photo'])
    return Response(show_for_office(places_of(company).get(id=place_id)), status=201)


@api_view(['GET', 'DELETE'])
@permission_classes([InCompany])
def api_warehouse_photo(request, photo_id):
    """The office can open every photo of its own places, and drivers those of the trips they can see."""
    photos = WarehousePhoto.objects.filter(warehouse__company=company_of(request))
    if not request.user.membership.is_office:
        if request.method == 'DELETE':
            return Response({'detail': 'Only the office can remove a photo.'}, status=403)
        mine = trips_for(request.user)
        photos = photos.filter(warehouse__in={*mine.values_list('pickup_site', flat=True), *mine.values_list('drop_off_site', flat=True)} - {None})
    photo = get_object_or_404(photos, id=photo_id)
    if request.method == 'DELETE':
        photo.delete()
        return Response(status=204)
    return HttpResponse(bytes(photo.photo), content_type='image/jpeg', headers={
        'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'private, no-store', 'Content-Disposition': 'inline; filename="gate.jpg"',
    })
