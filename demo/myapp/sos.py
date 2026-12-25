"""
The SOS button. A driver presses it, and the whole office sees it on every page until someone closes it.

The app is not an emergency service: the driver's page puts the police and ambulance first. A phone without a signal
keeps the alert and sends it as soon as it can, and says so until then. The place is only followed while an alert is
open. All of this keeps working after a free trial has ended.
"""
import re

from cities.models import Country
from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from .borders import country_at, route_of
from .dashboard import last_seen
from .emergency import CHECKED, NUMBERS, SOURCES
from .models import Driver, SosAlert, Trips
from .office import company_of, person_name
from .permissions import InCompanyAnytime, IsOfficeAnytime
from .places import nearest_place
from .serializers import MaybeLateSerializer, WithLocationSerializer

PAST = 20
CLOSED = 'Your office has closed this alert. Send a new one if you need help.'


def name_of(user):
    driver = Driver.objects.filter(user=user).first()
    return person_name(driver) if driver else user.get_full_name() or user.username


def trip_now(user):
    """The trip this driver is on. The one that started last, if the office forgot to close another."""
    trips = Trips.objects.filter(company=user.membership.company, status=Trips.Status.IN_PROGRESS)
    mine = trips.filter(driver__user=user) | trips.filter(co_driver__user=user)
    return mine.order_by('-pickup_time', '-id').first()


def numbers_for(company, trip, point):
    """The country they are probably in comes first, then the others on their route. Near a border it can be either."""
    codes = []
    here = point and country_at(point)
    if here:
        codes.append(here.code)
    if trip:
        codes += route_of(trip)[0]
        ends = country_at(trip.pickup_location), country_at(trip.drop_off_location)
        codes += [country.code for country in ends if country]
    if company.country:
        codes.append(company.country.code)
    codes = list(dict.fromkeys(codes))
    names = dict(Country.objects.filter(code__in=codes).values_list('code', 'name'))
    return [
        {'code': code, 'country': names[code], 'police': NUMBERS.get(code, (None, None))[0], 'ambulance': NUMBERS.get(code, (None, None))[1]}
        for code in codes if code in names
    ]


def newest_place(alert, trip):
    """(point, town, when, whether it came with the alert). The last trip record is better than nothing."""
    if alert and alert.last_location:
        return alert.last_location, alert.last_place, alert.located_at, True
    if trip:
        seen = last_seen(trip)
        if seen['at']:
            return Point(seen['lng'], seen['lat'], srid=4326), seen['place'], seen['at'], False
    return None, '', None, False


# --- For the driver ---

def for_driver(user):
    company, trip = user.membership.company, trip_now(user)
    alert = user.sos_alerts.filter(closed_at=None).select_related('taken_by').first()
    point = newest_place(alert, trip)[0]
    truck = trip and trip.vehicle
    return Response({
        'now': timezone.now(), 'is_demo': company.is_demo, 'office_phone': company.emergency_phone, 'name': name_of(user),
        'truck': truck and truck.registration_number, 'numbers': numbers_for(company, trip, point), 'kinds': SosAlert.Kind.choices,
        'checked': CHECKED, 'sources': [{'name': name, 'url': url} for name, url in SOURCES],
        'alert': alert and {
            'id': alert.id, 'kind': alert.kind, 'note': alert.note, 'raised_at': alert.raised_at, 'safe_at': alert.safe_at,
            'taken_by': alert.taken_by and (alert.taken_by.get_full_name() or alert.taken_by.username), 'taken_at': alert.taken_at,
            'place': alert.last_place, 'located_at': alert.located_at,
        },
    })


def only_drivers(user):
    if user.membership.is_office:
        raise PermissionDenied('Only drivers can do this. The office answers alerts.')


def move(alert, location, at):
    """An older place, which a slow connection can bring later, never replaces a newer one."""
    if location and (not alert.located_at or at >= alert.located_at):
        alert.last_location, alert.last_place, alert.located_at = location, nearest_place(location) or '', at


class SosSerializer(MaybeLateSerializer):
    phone_key = serializers.CharField(max_length=40, required=False, allow_blank=True)


class SosChangeSerializer(WithLocationSerializer):
    kind = serializers.ChoiceField(choices=SosAlert.Kind.choices, required=False)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)
    is_safe = serializers.BooleanField(required=False)


@api_view(['GET', 'POST'])
@permission_classes([InCompanyAnytime])
def api_sos(request):
    """GET gives the numbers to call, and the open alert if there is one. POST asks for help."""
    user = request.user
    only_drivers(user)
    if request.method == 'GET':
        return for_driver(user)
    serializer = SosSerializer(data=request.data)
    if not serializer.is_valid():
        # Help matters more than the details, so a strange location or key never stops an alert
        serializer = SosSerializer(data={})
        serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    key = data.get('phone_key', '')
    raised_at, sent_at = serializer.moment(data['seconds_ago'])
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(id=user.id)  # a double press waits its turn
        if key and user.sos_alerts.filter(phone_key=key).exists():
            return for_driver(user)  # sent twice, which happens when the signal is poor
        alert = user.sos_alerts.filter(closed_at=None).first() or SosAlert(
            company=user.membership.company, user=user, trip=trip_now(user), raised_at=raised_at, sent_at=sent_at,
            phone_key=key, location=data['location'])
        alert.safe_at = None  # if they press again, they are not safe
        move(alert, data['location'], raised_at)
        alert.save()
    return for_driver(user)


@api_view(['POST'])
@permission_classes([InCompanyAnytime])
def api_sos_change(request, alert_id):
    """What is happening, where they are now, or that they are safe. It never closes the alert."""
    only_drivers(request.user)
    serializer = SosChangeSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data, now = serializer.validated_data, timezone.now()
    with transaction.atomic():
        alert = get_object_or_404(request.user.sos_alerts.select_for_update(), id=alert_id)
        if alert.closed_at:
            return Response({'detail': CLOSED}, status=400)
        for name in ('kind', 'note'):
            if name in data:
                setattr(alert, name, data[name])
        if 'is_safe' in data:
            alert.safe_at = now if data['is_safe'] else None
        move(alert, data['location'], now)
        alert.save()
    return for_driver(request.user)


# --- For the office ---

def words_for_police(alert, name, phone, trip, point, place, at):
    """Short lines someone can read out on the phone."""
    truck = trip and trip.vehicle
    lines = [
        f'A truck driver of {alert.company.name} needs help.',
        f'What happened: {alert.get_kind_display()}.' if alert.kind else 'We do not know yet what happened.',
        f"Driver: {name}{f', phone {phone}' if phone else ''}.",
    ]
    if truck:
        lines.append(f'Truck: {truck.registration_number}, {truck.make} {truck.model}, registered in {truck.registration_country.name}.')
    if point:
        lines.append(f"Last known place: {f'near {place}, ' if place else ''}{point.y:.5f}, {point.x:.5f}, at {at:%H:%M} UTC on {at:%d %b}.")
    if trip:
        lines.append(f"On the way from {nearest_place(trip.pickup_location) or 'the pickup'} to {nearest_place(trip.drop_off_location) or 'the drop-off'}.")
    return '\n'.join(lines)


def for_office(alert):
    trip, driver = alert.trip, Driver.objects.filter(user=alert.user).first()
    name, phone = name_of(alert.user), driver and driver.phone or ''
    point, place, at, is_from_alert = newest_place(alert, trip)
    partner = trip and (trip.co_driver if trip.driver.user_id == alert.user_id else trip.driver)
    person = lambda user: user and (user.get_full_name() or user.username)
    return {
        **{field: getattr(alert, field) for field in ('id', 'note', 'raised_at', 'sent_at', 'safe_at', 'taken_at')},
        'kind': alert.get_kind_display() if alert.kind else '', 'name': name, 'phone': phone, 'taken_by': person(alert.taken_by),
        'partner': partner and {'name': person_name(partner), 'phone': partner.phone or ''}, 'trip': trip and trip.id,
        'truck': trip and trip.vehicle and f'{trip.vehicle.registration_number}, {trip.vehicle.make} {trip.vehicle.model}',
        'cargo': [item.description for item in trip.cargo.all()] if trip else [],
        'where': point and {'lat': round(point.y, 5), 'lng': round(point.x, 5), 'place': place, 'at': at, 'is_from_alert': is_from_alert},
        'numbers': numbers_for(alert.company, trip, point), 'words': words_for_police(alert, name, phone, trip, point, place, at),
    }


def office_answer(user):
    company = user.membership.company
    alerts = company.sos_alerts.select_related('user', 'taken_by', 'closed_by', 'company__country', 'trip__vehicle__registration_country', 'trip__driver', 'trip__co_driver')
    return Response({
        'now': timezone.now(), 'phone': company.emergency_phone,
        # The ones nobody has answered first, and of those the one that waits longest
        'open': [for_office(alert) for alert in sorted(alerts.filter(closed_at=None), key=lambda one: (one.taken_at is not None, one.raised_at))],
        'past': [
            {
                'id': alert.id, 'name': name_of(alert.user), 'kind': alert.get_kind_display() if alert.kind else '', 'raised_at': alert.raised_at,
                'place': alert.last_place, 'taken_at': alert.taken_at, 'closed_at': alert.closed_at, 'outcome': alert.outcome,
                'closed_by': alert.closed_by and (alert.closed_by.get_full_name() or alert.closed_by.username),
            } for alert in alerts.exclude(closed_at=None)[:PAST]
        ],
    })


@api_view(['GET'])
@permission_classes([IsOfficeAnytime])
def api_office_sos(request):
    return office_answer(request.user)


class AnswerSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=['take', 'close'])
    outcome = serializers.CharField(max_length=500, required=False)

    def validate(self, data):
        if data['action'] == 'close' and not data.get('outcome'):
            raise serializers.ValidationError({'outcome': 'Write how it ended.'})
        return data


@api_view(['POST'])
@permission_classes([IsOfficeAnytime])
def api_office_sos_change(request, alert_id):
    """take tells the driver and the others who is helping. close ends it, with how it ended."""
    serializer = AnswerSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data, now = serializer.validated_data, timezone.now()
    with transaction.atomic():
        alert = get_object_or_404(company_of(request).sos_alerts.select_for_update(), id=alert_id)
        if alert.closed_at:
            return Response({'detail': 'Someone has already closed this alert.'}, status=400)
        if data['action'] == 'take':
            alert.taken_by, alert.taken_at = request.user, now
        else:
            alert.closed_by, alert.closed_at, alert.outcome = request.user, now, data['outcome']
        alert.save()
    return office_answer(request.user)


class PhoneSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=20, allow_blank=True)

    def validate_phone(self, phone):
        if phone and not re.fullmatch(r'\+\d[\d ()-]{5,18}', phone):
            raise serializers.ValidationError('Write it with the country code, like +254 711 000 111, so it also works from abroad.')
        return phone


@api_view(['POST'])
@permission_classes([IsOfficeAnytime])
def api_sos_phone(request):
    """The number drivers can call or text, also without internet."""
    serializer = PhoneSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    company = company_of(request)
    company.emergency_phone = serializer.validated_data['phone']
    company.save(update_fields=['emergency_phone'])
    return office_answer(request.user)
