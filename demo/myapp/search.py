"""The search box above every office page: trips, trucks, drivers, clients, places and invoices of this company."""
from django.db.models import Q
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .models import Membership
from .office import company_of, person_name
from .permissions import IsOffice
from .places import nearest_place

EACH = 5  # results of one kind


class SearchSerializer(serializers.Serializer):
    q = serializers.CharField(min_length=2, max_length=60)


def every_word(words, *names):
    """Each word has to be somewhere in the record, in any of these fields."""
    query = Q()
    for word in words:
        either = Q()
        for name in names:
            either |= Q(**{f'{name}__icontains': word})
        query &= either
    return query


def trips(company, words):
    query = every_word(words, 'vehicle__registration_number', 'client__company_name', 'driver__firstname', 'driver__lastname',
                       'driver__user__username', 'pickup_site__name', 'drop_off_site__name')
    number = words[-1].lstrip('#')
    if number.isdecimal() and number.isascii() and len(number) < 10 and words[:-1] in ([], ['trip']):
        query |= Q(id=int(number))
    found = company.trips.filter(query).select_related('vehicle', 'client', 'driver__user').order_by('-pickup_time')
    for trip in found[:EACH]:
        ends = [nearest_place(point) for point in (trip.pickup_location, trip.drop_off_location)]
        facts = [trip.get_status_display(), trip.vehicle and trip.vehicle.registration_number, person_name(trip.driver), trip.client and trip.client.company_name]
        yield 'Trip', f'{ends[0]} to {ends[1]}' if all(ends) else f'Trip {trip.id}', ', '.join(filter(None, facts)), f'/trips/{trip.id}'


def trucks(company, words):
    for truck in company.vehicles.filter(every_word(words, 'registration_number', 'make', 'model')).order_by('registration_number')[:EACH]:
        yield 'Truck', truck.registration_number, f'{truck.make} {truck.model}', f'/maintenance/{truck.id}'


def drivers(company, words):
    for driver in company.drivers.filter(every_word(words, 'firstname', 'lastname', 'user__username')).select_related('user')[:EACH]:
        yield 'Driver', person_name(driver), driver.phone or '', '/drivers'


def clients(company, words):
    for client in company.clients.filter(every_word(words, 'company_name', 'contact_person')).order_by('company_name')[:EACH]:
        yield 'Client', client.company_name, client.contact_person or '', '/clients'


def places(company, words):
    for place in company.warehouses.filter(every_word(words, 'name', 'address')).order_by('is_closed', 'name')[:EACH]:
        yield 'Place', place.name, place.address, '/warehouses'


def invoices(company, words):
    query, number = every_word(words, 'client_name'), words[-1].removeprefix('inv-')
    if len(words) == 1 and number.isdecimal() and number.isascii() and len(number) < 10:
        query |= Q(number=int(number))
    for invoice in company.invoices.filter(query).order_by('-number')[:EACH]:
        yield 'Invoice', f'INV-{invoice.number:04}', invoice.client_name, f'/invoices/{invoice.id}'


@api_view(['GET'])
@permission_classes([IsOffice])
def api_search(request):
    serializer = SearchSerializer(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    words, company = serializer.validated_data['q'].lower().split(), company_of(request)
    kinds = [trips, trucks, drivers, clients, places]
    if request.user.membership.role == Membership.Role.OWNER:
        kinds.append(invoices)  # money is only for owners
    return Response([
        {'kind': kind, 'name': name, 'text': text, 'link': link}
        for find in kinds for kind, name, text, link in find(company, words)
    ])
