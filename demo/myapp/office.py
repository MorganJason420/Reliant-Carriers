"""Pages for owners and dispatchers: trucks, clients, drivers and trips, for their own company only."""
import math
from dataclasses import asdict
from decimal import Decimal

from cities.models import City, Country
from django.db import IntegrityError, transaction
from django.db.models import F, Prefetch, Q
from django.db.models.functions import Least
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import APIException
from rest_framework.response import Response

from .asking import bring_up_to_date
from .compliance import RegisterUnavailable, can_check, look_up
from .fuel import distance_unit, show_distance, to_miles
from .models import Cargo, Client, Driver, Membership, Trips, Vehicle, VehicleCheck, Warehouse
from .payments import pay_records
from .permissions import IsOffice, NotInDemo
from .pump_prices import Official, describe
from .serializers import ExpiryField, MapPointField, TripSerializer
from .surcharge import change_since, diesel_for
from .truck_care import warnings_for

TRIPS_PER_PAGE = 50
CLOSED = (Trips.Status.COMPLETED, Trips.Status.CANCELLED)


def person_name(driver):
    return f'{driver.firstname} {driver.lastname}'


# --- What React sends and gets back ---

class CountryCodeField(serializers.SlugRelatedField):
    default_error_messages = {'does_not_exist': 'Choose a country from the list.'}

    def __init__(self, **kwargs):
        super().__init__(slug_field='code', queryset=Country.objects.all(), **kwargs)


class OwnCompanyField(serializers.PrimaryKeyRelatedField):
    """Another company's record gets the same answer as one that doesn't exist."""
    default_error_messages = {'does_not_exist': 'Choose one from the list.'}

    def get_queryset(self):
        return super().get_queryset().filter(company=self.context['company'])


class WithExpiries(serializers.ModelSerializer):
    """Adds 'expiries': the same dates, plus whether each is valid, expires soon or has expired."""

    def to_representation(self, record):
        dates = {name: getattr(record, name) for name in self.Meta.expiry_fields}
        return {
            **super().to_representation(record),
            'expiries': {name: date and ExpiryField().to_representation(date) for name, date in dates.items()},
        }


class VehicleCheckSerializer(WithExpiries):
    class Meta:
        model = VehicleCheck
        expiry_fields = ['inspection_expiry', 'tachograph_expiry']
        fields = ['register', 'checked_at', 'found', 'truck', 'insured', 'exported', *expiry_fields]


class FleetSerializer(WithExpiries):
    registration_country = CountryCodeField()
    country_name = serializers.CharField(source='registration_country.name', read_only=True)
    can_check = serializers.SerializerMethodField()
    last_check = serializers.SerializerMethodField()

    class Meta:
        model = Vehicle
        expiry_fields = ['registration_expiry', 'insurance_expiry', 'inspection_expiry']
        fields = [
            'id', 'registration_number', 'registration_country', 'country_name', 'make', 'model', 'year',
            'vehicle_type', 'capacity_kg', 'can_check', 'last_check', *expiry_fields,
        ]

    def get_can_check(self, truck):
        return can_check(truck.registration_country.code)

    def get_last_check(self, truck):
        # The list page loads these for every truck at once
        checks = truck.latest_checks if hasattr(truck, 'latest_checks') else truck.checks.order_by('-checked_at', '-id')[:1]
        for check in checks:
            if (check.registration_number, check.registration_country_id) == (truck.registration_number, truck.registration_country_id):
                return VehicleCheckSerializer(check).data
        return None

    def validate_year(self, year):
        if year and not 1950 <= year <= timezone.localdate().year + 1:
            raise serializers.ValidationError('Please check the year.')
        return year


class OfficeClientSerializer(serializers.ModelSerializer):
    class Meta:
        model = Client
        fields = [
            'id', 'company_name', 'contact_person', 'phone', 'email', 'free_waiting_minutes', 'waiting_rate', 'waiting_currency',
            'fuel_base', 'fuel_currency', 'fuel_share', 'fuel_limit',
        ]

    def get_fields(self):
        fields = super().get_fields()
        if not self.context.get('is_owner'):  # what clients pay is for owners only
            for name in ('waiting_rate', 'waiting_currency', 'fuel_base', 'fuel_currency', 'fuel_share', 'fuel_limit'):
                del fields[name]
        return fields

    def to_representation(self, client):
        shown = super().to_representation(client)
        company = client.company
        if self.context.get('is_owner'):
            if 'payments' not in self.context:
                self.context['payments'] = pay_records(company)  # one for the whole list
            shown['payments'] = self.context['payments'].get(client.id)
        if self.context.get('is_owner') and company.country:
            today = timezone.localdate()
            official = self.context.setdefault('official', Official(today))  # one for the whole list
            diesel = diesel_for(official, company, None, today, client.fuel_currency or company.country.currency)
            change, counts = change_since(client, diesel) if diesel and client.fuel_base else (None, False)
            shown['diesel_now'] = diesel and {
                'price': round(diesel.price, 2), 'currency': diesel.currency, 'about': describe(diesel), 'change': change and round(change * 100, 1),
                'adds': round(change * client.fuel_share, 1) if counts else 0}
        return shown

    def validate_fuel_currency(self, currency):
        return self.validate_waiting_currency(currency)

    def validate_waiting_currency(self, currency):
        if currency and not Country.objects.filter(currency=currency).exists():
            raise serializers.ValidationError('Choose a currency from the list.')
        return currency

    def validate(self, data):
        def value(name):
            return data[name] if name in data else getattr(self.instance, name, None)

        if (value('waiting_rate') is None) != (not value('waiting_currency')):
            raise serializers.ValidationError({'waiting_currency': 'A waiting fee needs both an amount and a currency.'})
        missing = [name for name in ('fuel_base', 'fuel_currency', 'fuel_share') if value(name) in (None, '')]
        if 0 < len(missing) < 3:
            raise serializers.ValidationError({name: 'A fuel agreement needs a diesel price, a currency and a share.' for name in missing})
        return data


class OfficeDriverSerializer(WithExpiries):
    """Names and emails stay the driver's own to change, because the email protects their login."""
    name = serializers.SerializerMethodField()
    licence_country = CountryCodeField(required=False, allow_null=True)
    can_drive = serializers.SerializerMethodField()

    class Meta:
        model = Driver
        expiry_fields = ['licence_expiry']
        fields = [
            'id', 'name', 'email', 'can_drive', 'phone', 'city', 'state',
            'licence_number', 'licence_country', *expiry_fields,
        ]
        read_only_fields = ['email']

    def get_name(self, driver):
        return person_name(driver)

    def get_can_drive(self, driver):
        """False once their access was removed, so they can't be given new trips."""
        return driver.user is None or driver.user.is_active


class OfficeCargoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Cargo
        fields = ['description', 'quantity', 'weight_kg', 'notes']

    def validate_weight_kg(self, weight):
        # "nan" counts as a number in Python, and passes the minimum check
        if weight is not None and not math.isfinite(weight):
            raise serializers.ValidationError('A valid number is required.')
        return weight


class OfficeTripLineSerializer(TripSerializer):
    """One line in the company's trip list."""
    driver = serializers.SerializerMethodField()
    client = serializers.CharField(source='client.company_name', default=None)

    class Meta(TripSerializer.Meta):
        fields = TripSerializer.Meta.fields + ['driver', 'client']
        read_only_fields = fields

    def get_driver(self, trip):
        return person_name(trip.driver)


class OfficeTripSerializer(serializers.ModelSerializer):
    """The trip form. Towns are chosen by search, and saved as points on the map."""
    pickup_town = serializers.PrimaryKeyRelatedField(queryset=City.objects.all(), required=False, write_only=True)
    drop_off_town = serializers.PrimaryKeyRelatedField(queryset=City.objects.all(), required=False, write_only=True)
    # The exact places, which count more than the towns (see warehouses.py)
    pickup_site = OwnCompanyField(queryset=Warehouse.objects.all(), required=False, allow_null=True)
    drop_off_site = OwnCompanyField(queryset=Warehouse.objects.all(), required=False, allow_null=True)
    pickup_location = MapPointField(read_only=True)
    drop_off_location = MapPointField(read_only=True)
    driver = OwnCompanyField(queryset=Driver.objects.select_related('user'))
    co_driver = OwnCompanyField(queryset=Driver.objects.select_related('user'), required=False, allow_null=True)
    vehicle = OwnCompanyField(queryset=Vehicle.objects.all(), required=False, allow_null=True)
    client = OwnCompanyField(queryset=Client.objects.all(), required=False, allow_null=True)
    cargo = OfficeCargoSerializer(many=True, required=False, max_length=50)
    ask_driver = serializers.BooleanField(required=False, write_only=True)  # see asking.py
    # In km or miles, depending on the company's country (see fuel.py)
    distance = serializers.DecimalField(
        max_digits=6, decimal_places=1, min_value=Decimal('0.1'), required=False, allow_null=True, write_only=True,
    )

    class Meta:
        model = Trips
        fields = [
            'id', 'status', 'pickup_town', 'drop_off_town', 'pickup_site', 'drop_off_site', 'pickup_location', 'drop_off_location',
            'pickup_time', 'drop_off_time', 'driver', 'co_driver', 'vehicle', 'client', 'cargo',
            'distance', 'ask_driver',
        ]

    def to_representation(self, trip):
        return {
            **super().to_representation(trip), 'distance': show_distance(trip),
            'ask_driver': trip.offers.filter(is_current=True).exists(),
        }

    def validate(self, data):
        def value(name):
            return data[name] if name in data else getattr(self.instance, name, None)

        for stop in ('pickup', 'drop_off'):
            site = data.get(f'{stop}_site')
            if not self.instance and not site and not data.get(f'{stop}_town'):
                raise serializers.ValidationError({f'{stop}_town': 'Choose a town from the list.'})
            if site and site.is_closed and site.id != getattr(self.instance, f'{stop}_site_id', None):
                raise serializers.ValidationError({f'{stop}_site': f'{site.name} is marked as not used any more.'})
        if value('drop_off_time') <= value('pickup_time'):
            raise serializers.ValidationError({'drop_off_time': 'The drop-off must be after the pickup.'})
        if value('co_driver') == value('driver'):
            raise serializers.ValidationError({'co_driver': 'The co-driver must be someone other than the driver.'})
        for name in ('driver', 'co_driver'):
            person = data.get(name)
            is_new = person and person != getattr(self.instance, name, None)
            if is_new and person.user and not person.user.is_active:
                raise serializers.ValidationError({name: f'{person_name(person)} no longer has access.'})
        return data

    @transaction.atomic
    def save(self, **kwargs):
        data = {**self.validated_data, **kwargs}
        cargo, ask = data.pop('cargo', None), data.pop('ask_driver', False)
        trip = self.instance or Trips(
            # Not known here. Hours left are worked out from the duty log instead (see hours.py).
            current_cycle_used_hrs=0,
        )
        pickup, drop_off = data.pop('pickup_town', None), data.pop('drop_off_town', None)
        # A new town without an exact place means the old exact place is not right any more
        for stop, town in (('pickup', pickup), ('drop_off', drop_off)):
            if town and f'{stop}_site' not in data:
                data[f'{stop}_site'] = None
        pickup, drop_off = data.get('pickup_site') or pickup, data.get('drop_off_site') or drop_off
        if pickup:
            # Until a trip starts, the load is still where it will be picked up
            if data.get('status', trip.status) == Trips.Status.PLANNED:
                trip.current_location = pickup.location
            trip.pickup_location = pickup.location
            trip.current_location = trip.current_location or pickup.location
        if drop_off:
            trip.drop_off_location = drop_off.location
        has_distance, distance = 'distance' in data, data.pop('distance', None)
        for name, value in data.items():
            setattr(trip, name, value)
        if has_distance and distance is None:
            trip.estimated_distance_miles = None
        # The form sends back the rounded number it was shown. Saving that would slightly change the exact one.
        elif has_distance and float(distance) != show_distance(trip):
            trip.estimated_distance_miles = to_miles(distance, trip.company)
        trip.save()
        if cargo is not None:  # the form always sends the whole list
            trip.cargo.all().delete()
            Cargo.objects.bulk_create(Cargo(trip=trip, **item) for item in cargo)
        end_slots_elsewhere(trip)
        bring_up_to_date(trip, self.context.get('user'), ask)
        self.instance = trip
        return trip


def end_slots_elsewhere(trip):
    """The trip goes to another place now, so a dock slot booked at the old one does not count (see slots.py)."""
    for stop, site_id in (('pickup', trip.pickup_site_id), ('drop_off', trip.drop_off_site_id)):
        trip.slots.filter(stop=stop, ended_at=None).exclude(site=site_id).update(ended_at=timezone.now())


# --- Things the office should know before a trip ends. They warn, and never block: people decide. ---

DOCUMENTS = {
    'registration_expiry': 'registration', 'insurance_expiry': 'insurance', 'inspection_expiry': 'inspection',
}


def trip_warnings(trip):
    if not trip.is_open:
        return []
    warnings = []
    last_day = timezone.localdate(trip.drop_off_time)
    people = [person for person in (trip.driver, trip.co_driver) if person]

    documents = [(f"{person_name(person)}'s licence", person.licence_expiry) for person in people]
    if trip.vehicle:
        documents += [
            (f"{trip.vehicle.registration_number}'s {label}", getattr(trip.vehicle, name))
            for name, label in DOCUMENTS.items()
        ]
    for name, expiry in documents:
        if expiry and expiry < last_day:
            warnings.append(f'{name} expires on {expiry:%d %b %Y}, before this trip ends.')
    if trip.vehicle:
        warnings += warnings_for(trip.vehicle, last_day)

    same_time = Trips.objects.filter(
        company=trip.company_id, pickup_time__lt=trip.drop_off_time, drop_off_time__gt=trip.pickup_time,
    ).exclude(id=trip.id).exclude(status__in=CLOSED).order_by('id')
    used = [(person_name(person), Q(driver=person) | Q(co_driver=person)) for person in people]
    if trip.vehicle:
        used.append((trip.vehicle.registration_number, Q(vehicle=trip.vehicle)))
    for name, is_used in used:
        for other in same_time.filter(is_used).values_list('id', flat=True)[:3]:
            warnings.append(f'{name} is also on trip {other} at the same time.')
    return warnings


# --- Pages ---

def company_of(request):
    return request.user.membership.company


def save(serializer, **kwargs):
    serializer.is_valid(raise_exception=True)
    try:
        with transaction.atomic():
            return serializer.save(**kwargs)
    except IntegrityError as error:
        if 'unique_registration_per_company' not in str(error):
            raise
        raise serializers.ValidationError({'registration_number': 'You already have a truck with this number.'})


def list_or_add(request, records, serializer_class):
    context = {'is_owner': request.user.membership.is_owner}
    if request.method == 'POST':
        serializer = serializer_class(data=request.data, context=context)
        save(serializer, company=company_of(request))
        return Response(serializer.data, status=201)
    return Response(serializer_class(records, many=True, context=context).data)


def change(request, records, serializer_class, record_id):
    serializer = serializer_class(
        get_object_or_404(records, id=record_id), data=request.data, partial=True,
        context={'is_owner': request.user.membership.is_owner},
    )
    save(serializer)
    return Response(serializer.data)


@api_view(['GET', 'POST'])
@permission_classes([IsOffice])
def api_vehicles(request):
    # The truck whose paperwork runs out first is at the top. Least() skips empty dates.
    first_expiry = Least('registration_expiry', 'insurance_expiry', 'inspection_expiry')
    latest = VehicleCheck.objects.order_by('vehicle', '-checked_at', '-id').distinct('vehicle')
    trucks = company_of(request).vehicles.select_related('registration_country').prefetch_related(
        Prefetch('checks', queryset=latest, to_attr='latest_checks'),
    ).order_by(first_expiry.asc(nulls_last=True), 'registration_number')
    return list_or_add(request, trucks, FleetSerializer)


@api_view(['PATCH'])
@permission_classes([IsOffice])
def api_vehicle(request, record_id):
    return change(request, company_of(request).vehicles.all(), FleetSerializer, record_id)


class RegisterProblem(APIException):
    status_code = 503


@api_view(['POST'])
@permission_classes([IsOffice, NotInDemo])
def api_vehicle_check(request, record_id):
    """Asks the official register about a truck and saves the answer. The truck itself is not changed."""
    truck = get_object_or_404(company_of(request).vehicles.select_related('registration_country'), id=record_id)
    country = truck.registration_country
    if not can_check(country.code):
        raise serializers.ValidationError({'detail': f'Trucks registered in {country.name} cannot be checked yet.'})
    try:
        register, record = look_up(country.code, truck.registration_number)
    except RegisterUnavailable as problem:
        raise RegisterProblem(str(problem))
    truck.checks.create(
        register=register, checked_by=request.user, found=record is not None, **(asdict(record) if record else {}),
        registration_number=truck.registration_number, registration_country=country,
    )
    return Response(FleetSerializer(truck).data, status=201)


@api_view(['GET', 'POST'])
@permission_classes([IsOffice])
def api_clients(request):
    return list_or_add(request, company_of(request).clients.select_related('company__country').order_by('company_name'), OfficeClientSerializer)


@api_view(['PATCH'])
@permission_classes([IsOffice])
def api_client(request, record_id):
    return change(request, company_of(request).clients.all(), OfficeClientSerializer, record_id)


@api_view(['GET'])
@permission_classes([IsOffice])
def api_drivers(request):
    """Drivers join through an invite, so there is no adding here."""
    company = company_of(request)
    drivers = company.drivers.select_related('user', 'licence_country').order_by(
        F('licence_expiry').asc(nulls_last=True), 'firstname', 'lastname',
    )
    # Accounts made before signup created a profile get one the first time they save theirs
    without_profile = company.members.filter(role=Membership.Role.DRIVER, user__is_active=True, user__driver=None)
    return Response({
        'drivers': OfficeDriverSerializer(drivers, many=True).data,
        'without_profile': list(without_profile.order_by('user__username').values_list('user__username', flat=True)),
    })


@api_view(['PATCH'])
@permission_classes([IsOffice])
def api_driver(request, record_id):
    drivers = company_of(request).drivers.select_related('user', 'licence_country')
    return change(request, drivers, OfficeDriverSerializer, record_id)


@api_view(['GET'])
@permission_classes([IsOffice])
def api_units(request):
    """What the trip form should ask for, before there is a trip."""
    return Response({'distance': distance_unit(company_of(request))})


@api_view(['GET', 'POST'])
@permission_classes([IsOffice])
def api_office_trips(request):
    company = company_of(request)
    if request.method == 'POST':
        serializer = OfficeTripSerializer(data=request.data, context={'company': company, 'user': request.user})
        save(serializer, company=company)
        return Response(serializer.data, status=201)

    trips = company.trips.select_related('vehicle', 'driver', 'client')
    if request.query_params.get('show') == 'closed':
        trips = trips.filter(status__in=CLOSED).order_by('-pickup_time', '-id')
    else:
        trips = trips.exclude(status__in=CLOSED).order_by('pickup_time', 'id')
    try:
        page = min(max(int(request.query_params.get('page', 1)), 1), 100_000)
    except ValueError:
        page = 1
    start = (page - 1) * TRIPS_PER_PAGE
    found = list(trips[start:start + TRIPS_PER_PAGE + 1])  # one extra says if there is another page
    return Response({
        'trips': OfficeTripLineSerializer(found[:TRIPS_PER_PAGE], many=True).data,
        'more': len(found) > TRIPS_PER_PAGE,
    })


@api_view(['GET', 'PATCH'])
@permission_classes([IsOffice])
def api_office_trip(request, trip_id):
    company = company_of(request)
    trip = get_object_or_404(company.trips, id=trip_id)
    if request.method == 'GET':
        return Response(OfficeTripSerializer(trip).data)
    serializer = OfficeTripSerializer(trip, data=request.data, partial=True, context={'company': company, 'user': request.user})
    save(serializer)
    return Response(serializer.data)


def find_towns(typed, company):
    """Towns starting with what was typed: the company's own country first, then the biggest."""
    typed = typed.strip()
    if len(typed) < 2:
        return []
    towns = City.objects.filter(Q(name__istartswith=typed) | Q(name_std__istartswith=typed)).select_related(
        'region', 'country',
    ).annotate(is_home=Q(country=company.country_id)).order_by('-is_home', '-population', 'name')[:8]
    return [
        {'id': town.id, 'name': ', '.join(filter(None, [
            town.name, town.region and town.region.name, town.country.name,
        ]))} for town in towns
    ]


@api_view(['GET'])
@permission_classes([IsOffice])
def api_towns(request):
    return Response(find_towns(request.query_params.get('q', ''), company_of(request)))
