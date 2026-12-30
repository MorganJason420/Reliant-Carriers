import math
from datetime import timedelta
from decimal import Decimal

from rest_framework import serializers
from django.core.exceptions import ObjectDoesNotExist
from django.contrib.auth import authenticate
from django.contrib.gis.geos import Point
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework.validators import UniqueValidator
from cities.models import Country
from .fuel import distance_unit, show_distance
from .models import (
    Cargo, Client, Company, Driver, DutyChange, FillUp, Invite, Membership, Trips, Vehicle,
)
from .places import nearest_place
from .trials import trial_end

EXPIRES_SOON_DAYS = 30


LATE_AFTER = 120  # seconds: a slow connection is not worth mentioning
LONGEST_WAIT = 14 * 24 * 60 * 60  # seconds a phone may have kept something


def show_trip_distance(trip):
    value = show_distance(trip)
    return None if value is None else {'value': value, 'unit': distance_unit(trip.company)}


class MapPointField(serializers.Field):
    """Turns a stored point into {lat, lng, place}: the shape the React map uses, plus the nearest town."""

    def to_representation(self, point):
        # PostGIS keeps longitude in x and latitude in y
        return {'lat': point.y, 'lng': point.x, 'place': nearest_place(point)}


class ExpiryField(serializers.Field):
    """A document's expiry date, plus whether it is valid, expires soon or has expired."""

    def to_representation(self, expiry):
        days_left = (expiry - timezone.localdate()).days
        if days_left < 0:
            status = 'expired'
        elif days_left <= EXPIRES_SOON_DAYS:
            status = 'expires_soon'
        else:
            status = 'valid'
        return {'date': expiry.isoformat(), 'status': status}


class VehicleSerializer(serializers.ModelSerializer):
    registration_country = serializers.CharField(source='registration_country.name')
    vehicle_type = serializers.CharField(source='get_vehicle_type_display')
    registration_expiry = ExpiryField()
    insurance_expiry = ExpiryField()
    inspection_expiry = ExpiryField()

    class Meta:
        model = Vehicle
        fields = [
            'registration_number', 'registration_country', 'make', 'model', 'year', 'vehicle_type',
            'capacity_kg', 'registration_expiry', 'insurance_expiry', 'inspection_expiry',
        ]


class ClientSerializer(serializers.ModelSerializer):
    class Meta:
        model = Client
        fields = ['company_name', 'contact_person', 'phone', 'email']


class CargoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Cargo
        fields = ['id', 'description', 'quantity', 'weight_kg', 'notes']


class TripDriverSerializer(serializers.ModelSerializer):
    """What the people on a trip can see about each other."""
    name = serializers.SerializerMethodField()
    licence_country = serializers.CharField(source='licence_country.name', default=None)
    licence_expiry = ExpiryField()

    class Meta:
        model = Driver
        fields = ['name', 'phone', 'licence_number', 'licence_country', 'licence_expiry']

    def get_name(self, driver):
        return f'{driver.firstname} {driver.lastname}'


class TripSerializer(serializers.ModelSerializer):
    """One line in the trip list."""
    pickup_location = MapPointField()
    drop_off_location = MapPointField()
    vehicle = serializers.CharField(source='vehicle.registration_number', default=None)

    class Meta:
        model = Trips
        fields = [
            'id', 'status', 'pickup_location', 'drop_off_location',
            'pickup_time', 'drop_off_time', 'vehicle',
        ]
        read_only_fields = fields


class TripDetailsSerializer(TripSerializer):
    """Everything about one trip."""
    current_location = MapPointField()
    vehicle = VehicleSerializer()
    driver = TripDriverSerializer()
    co_driver = TripDriverSerializer()
    client = ClientSerializer()
    cargo = CargoSerializer(many=True)
    distance = serializers.SerializerMethodField()
    # The exact places, with what a driver should know (see warehouses.py)
    pickup_site = serializers.SerializerMethodField()
    drop_off_site = serializers.SerializerMethodField()

    class Meta(TripSerializer.Meta):
        fields = TripSerializer.Meta.fields + [
            'current_location', 'distance', 'estimated_duration_hours',
            'fuel_stops_required', 'driver', 'co_driver', 'client', 'cargo', 'pickup_site', 'drop_off_site',
        ]
        read_only_fields = fields

    def get_distance(self, trip):
        return show_trip_distance(trip)

    def get_pickup_site(self, trip):
        from .warehouses import show_place  # warehouses.py needs this file first
        return trip.pickup_site and show_place(trip.pickup_site)

    def get_drop_off_site(self, trip):
        from .warehouses import show_place
        return trip.drop_off_site and show_place(trip.drop_off_site)

class WithLocationSerializer(serializers.Serializer):
    """Turns an optional lat and lng from the driver's phone into a point for the database."""
    lat = serializers.FloatField(min_value=-90, max_value=90, required=False)
    lng = serializers.FloatField(min_value=-180, max_value=180, required=False)

    def validate(self, data):
        if ('lat' in data) != ('lng' in data):
            raise serializers.ValidationError('A location needs both lat and lng.')
        # "nan" counts as a number in Python, and passes the min and max checks
        if not all(math.isfinite(data[key]) for key in ('lat', 'lng') if key in data):
            raise serializers.ValidationError('That is not a real location.')
        lat, lng = data.pop('lat', None), data.pop('lng', None)
        return {**data, 'location': None if lat is None else Point(lng, lat, srid=4326)}


class MaybeLateSerializer(WithLocationSerializer):
    """
    For what a phone can keep while it has no signal. It says how long ago the button was pressed, not at what time,
    so a phone whose clock is wrong still gives the right moment.
    """
    seconds_ago = serializers.IntegerField(min_value=0, max_value=LONGEST_WAIT, default=0)

    @staticmethod
    def moment(seconds_ago, last=None):
        """(when it happened, when it arrived here if that was late). Never before the last thing that happened."""
        now = timezone.now()
        happened_at = now - timedelta(seconds=seconds_ago)
        if last and happened_at < last:
            happened_at = last
        return happened_at, now if seconds_ago > LATE_AFTER else None


class NewDutyChangeSerializer(MaybeLateSerializer):
    """What React sends when a driver presses a duty button. The time is always the server's."""
    status = serializers.ChoiceField(choices=DutyChange.Status.choices)


class NewFillUpSerializer(MaybeLateSerializer):
    """A fill-up as typed by the driver, in the truck's own units. Saved as litres and km."""
    volume = serializers.DecimalField(max_digits=7, decimal_places=2, min_value=Decimal('0.01'))
    odometer = serializers.IntegerField(min_value=0, max_value=5_000_000)
    cost = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal(0))
    currency = serializers.CharField()
    full_tank = serializers.BooleanField()
    phone_key = serializers.CharField(max_length=40, required=False)
    # Where and how long ago the driver pressed "I have stopped for fuel", counted back from this fill-up
    stopped_seconds = serializers.IntegerField(min_value=0, max_value=12 * 60 * 60, required=False)
    stopped_lat = serializers.FloatField(min_value=-90, max_value=90, required=False)
    stopped_lng = serializers.FloatField(min_value=-180, max_value=180, required=False)
    receipt_number = serializers.CharField(max_length=40, required=False, allow_blank=True)
    receipt = serializers.CharField(required=False)

    def validate_receipt(self, text):
        from .pumps import read_photo  # pumps.py needs this file first
        return read_photo(text)

    def validate_currency(self, currency):
        if currency not in self.context['currencies']:
            raise serializers.ValidationError('Choose a currency from the list.')
        return currency

    def validate(self, data):
        data = super().validate(data)
        vehicle, units = self.context['vehicle'], self.context['units']
        litres = round(data.pop('volume') * units.litres, 3)
        odometer = data.pop('odometer')
        km = round(odometer * units.km, 1)

        if litres > 3000:
            raise serializers.ValidationError({'volume': 'That is more than a truck can hold. Please check it.'})
        last = vehicle.fill_ups.last()
        if last and km < last.odometer_km:
            reading = f'{round(last.odometer_km / units.km):,} {units.distance}'
            raise serializers.ValidationError({
                'odometer': f'This truck was already at {reading}. If that is wrong, ask your office to correct it.',
            })
        # The phone may send the same fill-up twice when the signal is poor
        if vehicle.fill_ups.filter(odometer_km=km, litres=litres).exists():
            raise serializers.ValidationError({'detail': 'This fill-up has already been saved.'})
        lat, lng = data.pop('stopped_lat', None), data.pop('stopped_lng', None)
        if None not in (lat, lng) and math.isfinite(lat) and math.isfinite(lng):
            data['arrived_location'] = Point(lng, lat, srid=4326)
        return {**data, 'litres': litres, 'odometer_km': km}


class FillUpSerializer(serializers.ModelSerializer):
    volume = serializers.SerializerMethodField()
    odometer = serializers.SerializerMethodField()
    added_by = serializers.CharField(source='driver.firstname', default=None)

    class Meta:
        model = FillUp
        fields = ['id', 'filled_at', 'sent_at', 'volume', 'odometer', 'cost', 'currency', 'full_tank', 'place', 'added_by']

    def to_representation(self, fill_up):
        return {**super().to_representation(fill_up), **self.context['more'](fill_up)}

    def get_volume(self, fill_up):
        return round(float(fill_up.litres / self.context['units'].litres), 2)

    def get_odometer(self, fill_up):
        return round(fill_up.odometer_km / self.context['units'].km)


class DutyChangeSerializer(serializers.ModelSerializer):
    ended_at = serializers.DateTimeField()  # added by the view; null while it is still going on

    class Meta:
        model = DutyChange
        fields = ['id', 'status', 'started_at', 'sent_at', 'ended_at', 'place']


class DriverSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True)
    role = serializers.CharField(source='user.membership.role', read_only=True)

    class Meta:
        model = Driver
        fields = [
            'id', 'username', 'firstname', 'lastname', 'email', 
            'phone', 'city', 'state', 'role'
        ]
        read_only_fields = ['email']  # changed on its own page, which asks for the password (see emails.py)
    def get_driver_profile(self, obj):
        try:
            return {
                "firstname": obj.driver.firstname,
                "city": obj.driver.city
            }
        except ObjectDoesNotExist:
            return None


class SignUpSerializer(serializers.ModelSerializer):
    # Fields from your form that aren't in the Driver model directly
    username = serializers.CharField(
        write_only=True,
        max_length=150,
        validators=[
            UnicodeUsernameValidator(),
            UniqueValidator(
                queryset=User.objects.all(),
                message="A user with that username already exists.",
            ),
        ],
    )
    password = serializers.CharField(write_only=True, style={'input_type': 'password'})
    confirm_password = serializers.CharField(write_only=True, style={'input_type': 'password'})
    # Someone new either starts a company or brings an invite to join one
    invite = serializers.CharField(write_only=True, required=False)
    company_name = serializers.CharField(write_only=True, required=False, max_length=100)
    company_country = serializers.SlugRelatedField(
        slug_field='code', queryset=Country.objects.all(), write_only=True, required=False,
        error_messages={'does_not_exist': 'Choose a country from the list.'},
    )

    class Meta:
        model = Driver
        fields = [
            'firstname', 'lastname', 'email', 'username', 'password', 'confirm_password',
            'invite', 'company_name', 'company_country',
        ]

    def validate(self, data):
        if data['password'] != data['confirm_password']:
            raise serializers.ValidationError("Passwords do not match.")
        user = User(
            username=data['username'], email=data['email'],
            first_name=data['firstname'], last_name=data['lastname'],
        )
        try:
            validate_password(data['password'], user=user)
        except DjangoValidationError as e:
            raise serializers.ValidationError({'password': e.messages})
        if 'invite' in data:
            if not Invite.find(data['invite']):
                raise serializers.ValidationError({'invite': Invite.BAD})
        else:
            missing = [name for name in ('company_name', 'company_country') if name not in data]
            if missing:
                raise serializers.ValidationError({name: 'This field is required.' for name in missing})
        return data

    def join_company(self, data):
        """The company and role for this new account. The role never comes from what was typed."""
        if 'invite' not in data:
            company = Company.objects.create(
                name=data['company_name'], country=data['company_country'], trial_ends_at=trial_end(),
            )
            return company, Membership.Role.OWNER
        # Locked, so two people opening the same link at once can't both use it
        invite = Invite.open().select_for_update().filter(token_hash=Invite.fingerprint(data['invite'])).first()
        if not invite:
            raise serializers.ValidationError({'invite': Invite.BAD})
        invite.used_at = timezone.now()
        invite.save(update_fields=['used_at'])
        return invite.company, invite.role

    @transaction.atomic
    def create(self, validated_data):
        # 1. Create the Auth User
        user = User.objects.create_user(
            username=validated_data['username'],
            email=validated_data['email'],
            password=validated_data['password'],
            first_name=validated_data['firstname'],
            last_name=validated_data['lastname']
        )
        
        # 2. Put them in their company
        company, role = self.join_company(validated_data)
        Membership.objects.create(user=user, company=company, role=role)

        # 3. Drivers also get a driver profile
        if role == Membership.Role.DRIVER:
            Driver.objects.create(
                user=user,
                company=company,
                firstname=validated_data['firstname'],
                lastname=validated_data['lastname'],
                email=validated_data['email'],
            )
        return user
    


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True)

    def validate(self, data):
        user = authenticate(username=data['username'], password=data['password'])
        if user and user.is_active:
            return user
        raise serializers.ValidationError("Incorrect Username or Password")
