import math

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
from .models import Cargo, Client, Driver, DutyChange, Trips, Vehicle
from .places import nearest_place

EXPIRES_SOON_DAYS = 30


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

    class Meta(TripSerializer.Meta):
        fields = TripSerializer.Meta.fields + [
            'current_location', 'estimated_distance_miles', 'estimated_duration_hours',
            'fuel_stops_required', 'driver', 'co_driver', 'client', 'cargo',
        ]
        read_only_fields = fields

class NewDutyChangeSerializer(serializers.Serializer):
    """What React sends when a driver presses a duty button. The time is always the server's."""
    status = serializers.ChoiceField(choices=DutyChange.Status.choices)
    lat = serializers.FloatField(min_value=-90, max_value=90, required=False)
    lng = serializers.FloatField(min_value=-180, max_value=180, required=False)

    def validate(self, data):
        if ('lat' in data) != ('lng' in data):
            raise serializers.ValidationError('A location needs both lat and lng.')
        # "nan" counts as a number in Python, and passes the min and max checks
        if not all(math.isfinite(data[key]) for key in ('lat', 'lng') if key in data):
            raise serializers.ValidationError('That is not a real location.')
        location = Point(data['lng'], data['lat'], srid=4326) if 'lat' in data else None
        return {'status': data['status'], 'location': location}


class DutyChangeSerializer(serializers.ModelSerializer):
    ended_at = serializers.DateTimeField()  # added by the view; null while it is still going on

    class Meta:
        model = DutyChange
        fields = ['id', 'status', 'started_at', 'ended_at', 'place']


class DriverSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True)
    role = serializers.SerializerMethodField()

    class Meta:
        model = Driver
        fields = [
            'id', 'username', 'firstname', 'lastname', 'email', 
            'phone', 'city', 'state', 'role'
        ]
    def get_role(self, obj):
       if obj.user.is_staff:
          return "admin"
       return "user"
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

    class Meta:
        model = Driver
        fields = ['firstname', 'lastname', 'email', 'username', 'password', 'confirm_password']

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
        return data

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
        
        # 2. Create the Driver Profile
        driver = Driver.objects.create(
            user=user,
            firstname=validated_data['firstname'],
            lastname=validated_data['lastname'],
            email=validated_data['email'],

        )
        return driver
    


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True)

    def validate(self, data):
        user = authenticate(username=data['username'], password=data['password'])
        if user and user.is_active:
            return user
        raise serializers.ValidationError("Incorrect Username or Password")
