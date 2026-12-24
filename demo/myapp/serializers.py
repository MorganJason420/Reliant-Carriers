from rest_framework import serializers
from django.core.exceptions import ObjectDoesNotExist
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework.validators import UniqueValidator
from .models import Driver, Trips, Countries


class MapPointField(serializers.Field):
    """Turns a stored point into the {lat, lng} shape the React map uses."""

    def to_representation(self, point):
        # PostGIS keeps longitude in x and latitude in y
        return {'lat': point.y, 'lng': point.x}


class TripSerializer(serializers.ModelSerializer):
    current_location = MapPointField(read_only=True)
    pickup_location = MapPointField(read_only=True)
    drop_off_location = MapPointField(read_only=True)

    class Meta:
        model = Trips
        fields = [
            'id', 'current_location', 'pickup_location', 'drop_off_location',
            'pickup_time', 'drop_off_time', 'estimated_distance_miles',
            'estimated_duration_hours', 'fuel_stops_required',
        ]

class DriverSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True)
    role = serializers.SerializerMethodField()
    trips = TripSerializer(many=True, read_only=True)

    class Meta:
        model = Driver
        fields = [
            'id', 'username', 'firstname', 'lastname', 'email', 
            'phone', 'city', 'state', 'trips',
            'role'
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
