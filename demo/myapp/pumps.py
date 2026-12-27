"""
Fuel receipts and fuel stop checks: does a fill-up fit the place, the time, the price and what the truck burns?

Each check only compares what is known, and says so when something is missing. A result is never an accusation: maps miss
stations, and people forget buttons. "check" means that a person in the office should look, and what they decide is kept.
The driver sees the same checks as the office. Photos are private: only the office and the drivers of the trip can open them.
"""
import base64
import binascii
import hashlib
from bisect import bisect_right
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from statistics import median

from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .fuel import units_for
from .models import DutyChange, FillUp, FuelReceipt
from .office import company_of, person_name
from .pump_prices import Official, SOURCE_OF, day_of, is_most
from .permissions import InCompany, IsOffice
from .roads import metres
from .serializers import WithLocationSerializer
from .stops import nearest_fuel
from .views import refuse, trips_for

BIGGEST = 1_500_000  # bytes. The page makes photos much smaller than this.
MOST_PHOTOS = 3
AT_STATION, SEARCHED = 300, 1000  # metres. Phones are often off by a hundred.
SAME_PLACE = 500  # metres
FASTEST_PUMP = 130  # litres in a minute, for the big pumps made for trucks
LONGEST_STOP, LOG_LASTS = timedelta(hours=12), timedelta(hours=14)
PRICES = timedelta(days=90)
ODD_PRICE, ODD_USE, FAR_TOO_LITTLE = 0.2, 0.35, 0.5
ABOVE_MOST = 0.05  # over the highest price allowed. A little, because the nearest town may have another price.
ENOUGH_PRICES, ENOUGH_KM, ENOUGH_TANKS = 3, 100, 3
LISTED, PER_PAGE = timedelta(days=60), 30


# --- Photos ---

def read_photo(text):
    """The bytes of a JPEG sent as text, the way the page sends it."""
    start = 'data:image/jpeg;base64,'
    if not text.startswith(start) or len(text) > BIGGEST * 4 / 3 + 100:
        raise serializers.ValidationError('Please choose a photo.' if len(text) < BIGGEST else 'This photo is too big.')
    try:
        photo = base64.b64decode(text[len(start):], validate=True)
    except (binascii.Error, ValueError):
        raise serializers.ValidationError('This photo could not be read. Please take it again.')
    if not photo.startswith(b'\xff\xd8\xff') or b'\xff\xd9' not in photo[-32:]:  # how every JPEG begins and ends
        raise serializers.ValidationError('This photo could not be read. Please take it again.')
    return photo


def keep_photo(fill_up, photo, user):
    return FuelReceipt.objects.create(fill_up=fill_up, photo=photo, fingerprint=hashlib.sha256(photo).hexdigest(), added_by=user)


# --- The checks ---

def long(time):
    total = int(time.total_seconds() // 60)
    return f'{total // 60}h {total % 60}m' if total >= 60 else f'{total} min' if total else 'a moment'


class Looker:
    """Loads everything once, so a page of fill-ups needs a few questions to the database and not a few for each."""

    def __init__(self, company, fill_ups):
        self.fills = fill_ups
        ids = [one.id for one in fill_ups]
        ours = FillUp.objects.filter(vehicle__company=company)
        self.receipts, self.same_photo, self.same_number = defaultdict(list), set(), set()
        self.prices, self.trucks, self.duty, self.good_places = defaultdict(list), defaultdict(list), defaultdict(list), []
        if not ids:
            return
        self.official = Official(timezone.localdate(min(one.filled_at for one in fill_ups)))
        first, last = min(one.filled_at for one in fill_ups), max(one.filled_at for one in fill_ups)
        for receipt in FuelReceipt.objects.filter(fill_up__in=ids).defer('photo').order_by('id'):
            self.receipts[receipt.fill_up_id].append(receipt)
        prints = {receipt.fingerprint for found in self.receipts.values() for receipt in found}
        users = defaultdict(set)
        for fingerprint, fill_up in FuelReceipt.objects.filter(
                fill_up__vehicle__company=company, fingerprint__in=prints).values_list('fingerprint', 'fill_up'):
            users[fingerprint].add(fill_up)
        self.same_photo = {fingerprint for fingerprint, found in users.items() if len(found) > 1}
        numbers = defaultdict(set)
        for number, currency, fill_up in ours.filter(
                receipt_number__in={one.receipt_number for one in fill_ups if one.receipt_number}).values_list('receipt_number', 'currency', 'id'):
            numbers[number, currency].add(fill_up)
        self.same_number = {key for key, found in numbers.items() if len(found) > 1}
        for one, currency, cost, litres in ours.filter(
                filled_at__gt=first - PRICES, filled_at__lt=last + PRICES, cost__gt=0).values_list('id', 'currency', 'cost', 'litres'):
            self.prices[currency].append((one, cost / litres))
        for truck, one, km, litres, is_full in ours.filter(vehicle__in={one.vehicle_id for one in fill_ups}).order_by(
                'odometer_km', 'id').values_list('vehicle', 'id', 'odometer_km', 'litres', 'full_tank'):
            self.trucks[truck].append((one, km, litres, is_full))
        for driver, started, status in DutyChange.objects.filter(
                driver__in={one.driver_id for one in fill_ups if one.driver_id}, started_at__gt=first - LOG_LASTS,
                started_at__lt=last + LONGEST_STOP).order_by('started_at').values_list('driver', 'started_at', 'status'):
            self.duty[driver].append((started, status))
        # Such as the company's own tank, which no map knows
        self.good_places = list(ours.exclude(checked_at=None).exclude(location=None).values_list('id', 'location'))

    def look(self, one):
        found = [self.receipt(one), self.place(one), self.stay(one), self.price(one), self.use(one)]
        return [{'about': about, 'level': level, 'text': text} for about, level, text in filter(None, found)]

    def receipt(self, one):
        photos = self.receipts.get(one.id, [])
        if any(photo.fingerprint in self.same_photo for photo in photos):
            return 'receipt', 'check', 'The same photo is on another fill-up.'
        if one.receipt_number and (one.receipt_number, one.currency) in self.same_number:
            return 'receipt', 'check', f'Receipt number {one.receipt_number} is on another fill-up too.'
        return ('receipt', 'ok', 'There is a photo of the receipt.') if photos else ('receipt', 'missing', 'No receipt yet.')

    def place(self, one):
        if not one.location:
            return 'place', 'unknown', 'The phone did not share its place.'
        if one.arrived_location and metres(*one.arrived_location.coords, *one.location.coords) > SAME_PLACE:
            return 'place', 'check', 'The truck moved between stopping and saving. The fuel may have been added somewhere else.'
        station = nearest_fuel(one.location.x, one.location.y, SEARCHED)
        if station and station['metres'] <= AT_STATION:
            return 'place', 'ok', f"At {station['name'] or 'a fuel station'}, by the phone's place."
        if any(other != one.id and metres(*spot.coords, *one.location.coords) <= SAME_PLACE for other, spot in self.good_places):
            return 'place', 'ok', 'At a place your office has checked before.'
        if station:
            return 'place', 'ok', f"About {round(station['metres'], -2):.0f} m from {station['name'] or 'a fuel station'}."
        return 'place', 'check', 'We know no fuel station within 1 km. The map misses some, and it may be a private tank.'

    def stay(self, one):
        log = self.duty.get(one.driver_id, [])
        after = bisect_right(log, (one.filled_at, '~'))
        left = next((started for started, status in log[after:] if status == DutyChange.Status.DRIVING), None)
        start = one.arrived_at
        if not start:
            if not after or one.filled_at - log[after - 1][0] > LOG_LASTS:
                return 'stay', 'unknown', 'Nobody recorded how long the truck stopped.'
            if log[after - 1][1] == DutyChange.Status.DRIVING:
                return 'stay', 'unknown', 'The duty log says driving at that time. They may have forgotten to record the stop.'
            start = log[after - 1][0]
            for started, status in reversed(log[:after]):
                if status == DutyChange.Status.DRIVING:
                    break
                start = started
        if left and left - one.filled_at > LONGEST_STOP:
            left = None
        time = (left or one.filled_at) - start
        words = f"Stopped for {'' if left or time < timedelta(minutes=1) else 'at least '}{long(time)}"
        if (one.arrived_at or left) and time.total_seconds() / 60 < float(one.litres) / FASTEST_PUMP:
            return 'stay', 'check', f'{words}, which is too short for this much fuel. They may have pressed a button late.'
        return 'stay', 'ok', f'{words}.'

    def price(self, one):
        official = one.location and one.cost and self.official.paid_at(one.currency, one.location, timezone.localdate(one.filled_at))
        if official:
            change = float(one.cost / one.litres / official.price) - 1
            kind = 'the highest price allowed' if is_most(official) else 'the official average'
            words = f"{kind}{f' in {official.town}' if official.town else ''} (from {day_of(official.starts_on)}, {SOURCE_OF[official.country].name})"
            if change > (ABOVE_MOST if is_most(official) else ODD_PRICE) or change < -ODD_PRICE:
                return 'price', 'check', f"The price is {abs(change):.0%} {'above' if change > 0 else 'below'} {words}. Compare it with the receipt."
            return 'price', 'ok', f'The price fits {words}.'
        others = [price for other, price in self.prices.get(one.currency, []) if other != one.id]
        if len(others) < ENOUGH_PRICES or not one.cost:
            return None
        change = float(one.cost / one.litres / median(others)) - 1
        if abs(change) <= ODD_PRICE:
            return 'price', 'ok', 'The price is close to what you usually pay.'
        return 'price', 'check', f"The price is {abs(change):.0%} {'higher' if change > 0 else 'lower'} than you usually pay. Compare it with the receipt."

    def use(self, one):
        """Fuel since the last full tank, against what this truck burns the rest of the time."""
        if not one.full_tank:
            return None
        since, last_full, mine, others = Decimal(0), None, None, []
        for other, odometer, amount, is_full in self.trucks.get(one.vehicle_id, []):
            since += amount
            if not is_full:
                continue
            if last_full is not None and odometer - last_full >= ENOUGH_KM:
                if other == one.id:
                    mine = since / (odometer - last_full)
                else:
                    others.append(since / (odometer - last_full))
            last_full, since = odometer, Decimal(0)
        if mine is None or len(others) < ENOUGH_TANKS:
            return None
        # The middle one, so a single mistyped odometer does not make every other fill-up look wrong
        change = float(mine / median(others)) - 1
        if change > ODD_USE:
            return 'use', 'check', f'That is {change:.0%} more fuel than this truck usually burns over the same distance.'
        if change < -FAR_TOO_LITTLE:
            return 'use', 'check', 'That is far too little fuel for the distance. The odometer may have been typed wrong.'
        return 'use', 'ok', 'The amount fits the distance driven.'


def needs_look(checks):
    return any(check['level'] == 'check' for check in checks)


def has_no_receipt(checks):
    return any(check['level'] == 'missing' for check in checks)


def about(one, looker):
    """What drivers and the office both see beside a fill-up"""
    return {
        'checks': looker.look(one), 'receipts': [receipt.id for receipt in looker.receipts.get(one.id, [])], 'receipt_number': one.receipt_number,
        'checked': one.checked_at and {'by': one.checked_by and (one.checked_by.get_full_name() or one.checked_by.username), 'at': one.checked_at, 'note': one.check_note},
    }


def lately(company, now, time=LISTED):
    return list(FillUp.objects.filter(vehicle__company=company, filled_at__gt=now - time, filled_at__lte=now).select_related(
        'vehicle__registration_country', 'driver', 'checked_by', 'trip').order_by('-filled_at', '-id'))


# --- For drivers ---

@api_view(['GET'])
@permission_classes([InCompany])
def api_station_here(request):
    """Which fuel station the phone is at, while the driver stands there."""
    serializer = WithLocationSerializer(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    point = serializer.validated_data['location']
    station = point and nearest_fuel(point.x, point.y, SEARCHED)
    return Response({'station': station and {'name': station['name'], 'metres': round(station['metres'], -1)}})


def seen_fill_ups(user):
    if user.membership.is_office:
        return FillUp.objects.filter(vehicle__company=user.membership.company)
    return FillUp.objects.filter(Q(trip__in=trips_for(user)) | Q(driver__user=user), vehicle__company=user.membership.company)


@api_view(['POST'])
@permission_classes([InCompany])
def api_add_receipt(request, fill_up_id):
    """Also after the trip is closed, because papers turn up later. A photo can be added, never replaced or removed."""
    fill_up = get_object_or_404(seen_fill_ups(request.user), id=fill_up_id)
    if not request.user.membership.is_office and (not fill_up.driver or fill_up.driver.user_id != request.user.id):
        return refuse('Only the driver who added this fuel, or the office, can add its receipt.')
    text = request.data.get('receipt')
    try:
        photo = read_photo(text if isinstance(text, str) else '')
    except serializers.ValidationError as error:
        raise serializers.ValidationError({'receipt': error.detail})
    with transaction.atomic():
        FillUp.objects.select_for_update().get(id=fill_up.id)
        if fill_up.receipts.count() >= MOST_PHOTOS:
            return refuse(f'A fill-up can have {MOST_PHOTOS} photos at most.')
        keep_photo(fill_up, photo, request.user)
    return Response({}, status=201)


@api_view(['GET'])
@permission_classes([InCompany])
def api_receipt(request, receipt_id):
    receipt = get_object_or_404(FuelReceipt, id=receipt_id, fill_up__in=seen_fill_ups(request.user))
    return HttpResponse(bytes(receipt.photo), content_type='image/jpeg', headers={
        'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'private, no-store', 'Content-Disposition': 'inline; filename="receipt.jpg"',
    })


# --- For the office ---

@api_view(['GET'])
@permission_classes([IsOffice])
def api_fuel_checks(request):
    company = company_of(request)
    found = lately(company, timezone.now())
    looker = Looker(company, found)
    lines = [(one, about(one, looker)) for one in found]
    groups = {
        'check': [line for line in lines if needs_look(line[1]['checks']) and not line[0].checked_at],
        'missing': [line for line in lines if has_no_receipt(line[1]['checks'])],
        'all': lines,
    }
    show = request.query_params.get('show')
    show = show if show in groups else 'check'
    try:
        page = min(max(int(request.query_params.get('page', 1)), 1), 100_000)
    except ValueError:
        page = 1
    shown = groups[show][(page - 1) * PER_PAGE:page * PER_PAGE]
    result = []
    for one, more in shown:
        units = units_for(one.vehicle)
        result.append({
            'id': one.id, 'truck': one.vehicle.registration_number, 'driver': person_name(one.driver) if one.driver else None, 'trip': one.trip_id,
            'filled_at': one.filled_at, 'sent_at': one.sent_at, 'place': one.place, 'volume': round(float(one.litres / units.litres), 2),
            'unit': units.volume, 'odometer': round(one.odometer_km / units.km), 'distance_unit': units.distance, 'cost': one.cost, 'currency': one.currency,
            'location': one.location and {'lat': one.location.y, 'lng': one.location.x}, **more,
        })
    return Response({
        'fill_ups': result, 'more': len(groups[show]) > page * PER_PAGE, 'days': LISTED.days,
        'counts': {name: len(group) for name, group in groups.items()},
    })


def mark_checked(fill_up, user, note=''):
    fill_up.checked_by, fill_up.checked_at, fill_up.check_note = user, timezone.now(), note
    fill_up.save(update_fields=['checked_by', 'checked_at', 'check_note'])


class CheckedSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=300, allow_blank=True)


@api_view(['POST'])
@permission_classes([IsOffice])
def api_fuel_checked(request, fill_up_id):
    """Someone looked at it. Their name and words stay with the fill-up, and the driver sees them too."""
    serializer = CheckedSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    with transaction.atomic():
        fill_up = get_object_or_404(FillUp.objects.select_for_update(of=('self',)), id=fill_up_id, vehicle__company=company_of(request))
        if fill_up.checked_at:
            return refuse('Someone has already checked this one.')
        mark_checked(fill_up, request.user, serializer.validated_data['note'])
    return Response({})
