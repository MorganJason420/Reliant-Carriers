"""
What a company's clients can do without an account: ask for a truck, and follow one trip.

Both work with a private link that the office can switch off. The code in the link is after a # in the browser and in
the body of each request here, so it never ends up in a web server's log. A client only ever gets what the two public
answers below list: no prices, no phone numbers, no driver names, and town names instead of exact places.
"""
from datetime import timedelta
from math import isfinite

from cities.models import City
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .authentication import address_of, count
from .dashboard import is_late, last_seen
from .eta import expect, late_by
from .models import Client, ClientLink, LoadRequest, Trips, TripStep
from .office import OfficeTripSerializer, company_of, find_towns, save
from .payments import client_of, pay_records
from .permissions import IsOffice
from .places import nearest_place
from .views import CLOSED, refuse

HOUR, DAY = 60 * 60, 24 * 60 * 60
REQUESTS_PER_ADDRESS = 5  # each hour
REQUESTS_PER_COMPANY = 200  # each day
SEARCHES_PER_ADDRESS = 600  # each hour
WORKS_AFTER_TRIP = timedelta(days=30)
PER_PAGE = 30
BAD_LINK = 'This link does not work any more. Please ask the trucking company for a new one.'
TOO_MANY = 'You have sent several requests. Please try again in an hour, or contact the company.'
Status = LoadRequest.Status


# --- Links ---

def find_link(request, **wanted):
    code = request.data.get('code')
    if not isinstance(code, str) or not code:
        return None
    return ClientLink.objects.filter(code=code, ended_at=None, **wanted).select_related('company', 'trip').first()


def bad_link():
    return Response({'detail': BAD_LINK}, status=404)


def switch(request, trip=None):
    """GET gives the code of the link, POST switches it on, DELETE switches it off for good. A new one has a new code."""
    links = ClientLink.objects.filter(company=company_of(request), trip=trip, ended_at=None)
    if request.method == 'DELETE':
        links.update(ended_at=timezone.now())
    elif request.method == 'POST' and not links.exists():
        try:
            with transaction.atomic():
                ClientLink.objects.create(company=company_of(request), trip=trip, created_by=request.user)
        except IntegrityError:
            pass  # pressed twice: the first one made it
    link = links.first()
    return Response({'code': link and link.code})


@api_view(['GET', 'POST', 'DELETE'])
@permission_classes([IsOffice])
def api_request_link(request):
    return switch(request)


@api_view(['GET', 'POST', 'DELETE'])
@permission_classes([IsOffice])
def api_share_link(request, trip_id):
    """The office also gets what the client sees about the arrival."""
    trip = get_object_or_404(company_of(request).trips, id=trip_id)
    answer = switch(request, trip)
    now = timezone.now()
    answer.data.update(now=now, expected=expect(trip, now))
    return answer


# --- For clients: following a trip ---

def progress(trip, seen, is_delivered):
    """From 0 to 1, for the drawing of the road. Not the exact place."""
    if is_delivered or trip.status == Trips.Status.COMPLETED:
        return 1
    if trip.status != Trips.Status.IN_PROGRESS or not seen['at']:
        return 0
    done = ((seen['lng'] - trip.pickup_location.x) ** 2 + (seen['lat'] - trip.pickup_location.y) ** 2) ** 0.5
    left = ((seen['lng'] - trip.drop_off_location.x) ** 2 + (seen['lat'] - trip.drop_off_location.y) ** 2) ** 0.5
    return round(done / (done + left), 2) if done + left else 0


@api_view(['POST'])
@permission_classes([AllowAny])
def api_follow(request):
    link = find_link(request, trip__isnull=False)
    if not link:
        return bad_link()
    now, trip = timezone.now(), link.trip
    if not trip.is_open and trip.drop_off_time < now - WORKS_AFTER_TRIP:
        return bad_link()
    steps, seen = list(trip.steps.all()), last_seen(trip)
    delivered = next((step for step in steps if step.kind == TripStep.Kind.DELIVERED), None)
    is_moving = trip.status == Trips.Status.IN_PROGRESS and not delivered
    expected = expect(trip, now)
    return Response({
        'company': link.company.name, 'trip': trip.id, 'status': trip.status, 'now': now,
        'pickup': nearest_place(trip.pickup_location), 'drop_off': nearest_place(trip.drop_off_location),
        'pickup_time': trip.pickup_time, 'drop_off_time': trip.drop_off_time,
        'is_late': trip.is_open and (is_late(trip, now) or late_by(expected) > 0), 'expected': expected, 'progress': progress(trip, seen, bool(delivered)),
        'truck': trip.vehicle and trip.vehicle.registration_number,
        'last_seen': {'place': seen['place'], 'at': seen['at']} if is_moving and seen['at'] and seen['place'] else None,
        'cargo': [{'description': item.description, 'quantity': item.quantity} for item in trip.cargo.all()],
        'steps': [{'kind': step.kind, 'happened_at': step.happened_at, 'place': step.place} for step in steps],
        'delivery': delivered and {
            'receiver_name': delivered.receiver_name, 'happened_at': delivered.happened_at, 'signature': delivered.signature,
        },
    })


# --- For clients: asking for a truck ---

class NewLoadRequestSerializer(serializers.ModelSerializer):
    pickup_town = serializers.PrimaryKeyRelatedField(queryset=City.objects.all())
    drop_off_town = serializers.PrimaryKeyRelatedField(queryset=City.objects.all())

    class Meta:
        model = LoadRequest
        fields = [
            'company_name', 'contact_person', 'phone', 'email', 'pickup_town', 'drop_off_town', 'pickup_date', 'drop_off_date',
            'cargo', 'quantity', 'weight_kg', 'notes',
        ]
        extra_kwargs = {
            'contact_person': {'required': True, 'allow_blank': False}, 'notes': {'max_length': 1000},
            'weight_kg': {'max_value': 1_000_000},
        }

    def validate_pickup_date(self, day):
        # It may still be yesterday, or already tomorrow, where the client is
        if not timezone.localdate() - timedelta(days=1) <= day <= timezone.localdate() + timedelta(days=366):
            raise serializers.ValidationError('Choose a day from today, within a year.')
        return day

    def validate_weight_kg(self, weight):
        if weight is not None and not isfinite(weight):  # "nan" counts as a number, but can't be shown again
            raise serializers.ValidationError('A valid number is required.')
        return weight

    def validate(self, data):
        if not data.get('phone') and not data.get('email'):
            raise serializers.ValidationError({'phone': 'Give a phone number or an email, so the company can answer.'})
        last = data.get('drop_off_date')
        if last and not data['pickup_date'] <= last <= data['pickup_date'] + timedelta(days=366):
            raise serializers.ValidationError({'drop_off_date': 'This must be on or after the pickup day, within a year.'})
        if data['pickup_town'] == data['drop_off_town']:
            raise serializers.ValidationError({'drop_off_town': 'Choose a different town from the pickup.'})
        return data


def takes_requests(request):
    link = find_link(request, trip=None)
    return link if link and link.company.can_change else None


@api_view(['POST'])
@permission_classes([AllowAny])
def api_ask(request):
    """With only a code, says whose form this is. With the form filled in, saves the request."""
    link = takes_requests(request)
    if not link:
        return bad_link()
    if set(request.data) == {'code'}:
        return Response({'company': link.company.name})
    serializer = NewLoadRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    if (
        count(f'load:{address_of(request)}', HOUR) > REQUESTS_PER_ADDRESS
        or count(f'load:company:{link.company_id}', DAY) > REQUESTS_PER_COMPANY
    ):
        return Response({'detail': TOO_MANY}, status=429)
    data = serializer.validated_data
    saved = serializer.save(
        company=link.company, pickup_name=str(data['pickup_town'].name), drop_off_name=str(data['drop_off_town'].name),
    )
    return Response({'company': link.company.name, 'reference': saved.id}, status=201)


@api_view(['POST'])
@permission_classes([AllowAny])
def api_ask_towns(request):
    link = takes_requests(request)
    if not link:
        return bad_link()
    if count(f'towns:{address_of(request)}', HOUR) > SEARCHES_PER_ADDRESS:
        return Response({'detail': 'Too many searches. Please try again in an hour.'}, status=429)
    return Response(find_towns(str(request.data.get('q', ''))[:100], link.company))


# --- For the office: answering requests ---

def show(one, user=None):
    """Give user only for the office. The price is left out for everyone but owners."""
    by = one.decided_by
    client, is_sure = client_of(one)
    is_owner = bool(user and user.membership.is_owner)
    return {
        **{name: getattr(one, name) for name in (
            'id', 'status', 'company_name', 'contact_person', 'phone', 'email', 'pickup_date', 'drop_off_date', 'cargo',
            'quantity', 'weight_kg', 'notes', 'created_at', 'decided_at',
        )},
        'pickup': {'id': one.pickup_town_id, 'name': one.pickup_name},
        'drop_off': {'id': one.drop_off_town_id, 'name': one.drop_off_name},
        'trip': one.trip_id, 'decided_by': by and (by.get_full_name() or by.username),
        **({
            'price': one.price, 'price_currency': one.price_currency,
            'payments': pay_records(one.company, client=client).get(client.id) if client and one.status == Status.OPEN else None,
        } if is_owner else {}),
        # Anyone with the link can type any name, so a client is only recognised by email
        'client': client.id if client and is_sure else None,
        'same_name': bool(client) and not is_sure,
    }


def requests_of(request):
    return company_of(request).load_requests.select_related('company', 'decided_by')


@api_view(['GET'])
@permission_classes([IsOffice])
def api_load_requests(request):
    if request.query_params.get('show') == 'closed':
        found = requests_of(request).exclude(status=Status.OPEN).order_by('-decided_at', '-id')
    else:
        found = requests_of(request).filter(status=Status.OPEN).order_by('pickup_date', 'id')
    try:
        page = min(max(int(request.query_params.get('page', 1)), 1), 100_000)
    except ValueError:
        page = 1
    lines = list(found[(page - 1) * PER_PAGE:page * PER_PAGE + 1])
    return Response({'requests': [show(one, request.user) for one in lines[:PER_PAGE]], 'more': len(lines) > PER_PAGE})


@api_view(['GET'])
@permission_classes([IsOffice])
def api_load_request(request, request_id):
    return Response(show(get_object_or_404(requests_of(request), id=request_id), request.user))


def decide(request, one, status, trip=None):
    one.status, one.trip, one.decided_by, one.decided_at = status, trip, request.user, timezone.now()
    one.save(update_fields=['status', 'trip', 'decided_by', 'decided_at'])


ALREADY = 'Someone has already answered this request.'


@api_view(['POST'])
@permission_classes([IsOffice])
def api_decline_request(request, request_id):
    get_object_or_404(requests_of(request), id=request_id)
    with transaction.atomic():
        one = LoadRequest.objects.select_for_update().get(id=request_id)
        if one.status != Status.OPEN:
            return refuse(ALREADY)
        decide(request, one, Status.DECLINED)
    return Response(show(one, request.user))


@api_view(['POST'])
@permission_classes([IsOffice])
def api_accept_request(request, request_id):
    """Takes the same form as a new trip. new_client also saves the sender as a client."""
    get_object_or_404(requests_of(request), id=request_id)
    company = company_of(request)
    with transaction.atomic():  # the trip, the client and the answer are saved together, or not at all
        one = LoadRequest.objects.select_for_update().get(id=request_id)
        if one.status != Status.OPEN:
            return refuse(ALREADY)
        serializer = OfficeTripSerializer(data=request.data, context={'company': company, 'user': request.user})
        serializer.is_valid(raise_exception=True)
        extra = {'company': company}
        if one.price is not None:  # chosen by an owner earlier. A dispatcher who accepts does not see it.
            extra.update(price=one.price, price_currency=one.price_currency)
        if request.data.get('new_client') is True:
            extra['client'] = Client.objects.create(
                company=company, company_name=one.company_name, contact_person=one.contact_person, phone=one.phone, email=one.email,
            )
        trip = save(serializer, **extra)
        decide(request, one, Status.ACCEPTED, trip)
    return Response(serializer.data, status=201)
