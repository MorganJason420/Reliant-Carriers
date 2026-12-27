from datetime import timedelta

from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required 
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views import View 
from django.contrib.auth.models import User
from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.db.models import Exists, Max, OuterRef, Q, Subquery, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone

# DRF Imports
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework import status

from .authentication import TOO_MANY, is_blocked, token_for
from .emails import send_confirmation
from .fuel import consumption, units_for
from .hours import hours_left
from .models import Driver, DutyChange, FillUp, Membership, TripOffer, Trips, Vehicle
from .office import trip_warnings
from .permissions import InCompany
from cities.models import Country
from .forms import SignUpForm
from .serializers import (
    DriverSerializer, DutyChangeSerializer, FillUpSerializer, LoginSerializer,
    NewDutyChangeSerializer, NewFillUpSerializer, SignUpSerializer, TripDetailsSerializer, TripSerializer,
)
# --- Basic Website Views ---

def home(request):
    return render(request, "base.html")

def contact_view(request):
    return render(request, "accounts/contact.html")

def about_view(request):
    return render(request, "about.html")

# --- Authentication Views ---

def signup_view(request):
    if request.method == 'POST':
        form = SignUpForm(request.POST)
        if form.is_valid():
            username = form.cleaned_data.get("username")
            password = form.cleaned_data.get("password")
            email = form.cleaned_data.get("email")
            first_name = form.cleaned_data.get("firstname")
            last_name = form.cleaned_data.get("lastname")

            user = User.objects.create_user(username=username, password=password, email=email)
            Driver.objects.create(
                user=user, 
                firstname=first_name, 
                lastname=last_name, 
                email=email
            )
            login(request, user)
            return redirect('dashboard') # Redirect to dashboard
    else:
        form = SignUpForm()
    return render(request, "accounts/signup.html", {'form': form})

def login_view(request):
    if request.method == 'POST':
        u = request.POST.get("username")
        p = request.POST.get("password")
        user = authenticate(request, username=u, password=p)
        if user is not None:
            login(request, user)
            return redirect('dashboard') 
        else:
            return render(request, 'accounts/login.html', {'error': "Invalid credentials"})
    return render(request, 'accounts/login.html')

def logout_view(request):
    logout(request)
    return redirect('home')

# --- Profile & Protected Views ---

@login_required
def profile_view(request):
    try:
        driver_profile = request.user.driver 
    except ObjectDoesNotExist:
        driver_profile = None
    return render(request, 'profile.html', {'driver': driver_profile})


@login_required
def dashboard_view(request):
    return render(request, 'profile.html') 


class ProtectedView(LoginRequiredMixin, View):
    def get(self, request):
        return render(request, 'api/profile/')

# --- API for React Admin ---

@api_view(['GET', 'PUT'])
@permission_classes([InCompany])
def api_driver_profile(request):
    user = request.user
    driver = Driver.objects.filter(user=user).first()

    if request.method == 'PUT':
        if user.membership.role != Membership.Role.DRIVER:
            return Response({'detail': 'Only drivers have a driver profile.'}, status=status.HTTP_403_FORBIDDEN)
        # Someone without a driver profile gets one the first time they save.
        # partial=True lets people change one field without resending the rest.
        serializer = DriverSerializer(driver, data=request.data, partial=driver is not None)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            driver = serializer.save(user=user, company=user.membership.company, email=user.email)
            # The account keeps its own copy of these
            user.first_name = driver.firstname
            user.last_name = driver.lastname
            user.save(update_fields=['first_name', 'last_name'])

    if driver is None:
        return Response({
            'username': user.username,
            'firstname': user.first_name,
            'lastname': user.last_name,
            'email': user.email,
            'role': user.membership.role,
        })
    return Response(DriverSerializer(driver).data)


def trips_for(user):
    """
    The trips this person may see, only ever in their own company: all of them for owners and
    dispatchers, and for drivers the ones they drive or co-drive. Every trip page must start from here.
    """
    trips = Trips.objects.filter(company=user.membership.company_id)
    if user.membership.is_office:
        return trips
    # A trip someone said no to leaves their list, until they are asked again (see asking.py)
    said_no = TripOffer.objects.filter(trip=OuterRef('pk'), driver__user=user, is_current=True, status=TripOffer.Status.DECLINED)
    return trips.filter(Q(driver__user=user) | Q(co_driver__user=user)).exclude(Q(status=Trips.Status.PLANNED) & Exists(said_no))


@api_view(['GET'])
@permission_classes([InCompany])
def api_trips(request):
    trips = trips_for(request.user).select_related('vehicle').order_by('-pickup_time')
    return Response(TripSerializer(trips, many=True).data)


@api_view(['GET'])
@permission_classes([InCompany])
def api_trip_details(request, trip_id):
    # Someone else's trip gives the same "not found" as one that doesn't exist
    trips = trips_for(request.user).select_related(
        'vehicle__registration_country', 'driver__licence_country', 'co_driver__licence_country', 'client',
    )
    trip = get_object_or_404(trips, id=trip_id)
    return Response({
        **TripDetailsSerializer(trip).data,
        'warnings': trip_warnings(trip) if request.user.membership.is_office else [],
    })


def my_trip(request, trip_id):
    """The trip, and which of its two drivers is asking. None for the office, who can look but not add."""
    trips = trips_for(request.user).select_related('driver', 'co_driver', 'vehicle__registration_country')
    trip = get_object_or_404(trips, id=trip_id)
    me = next((person for person in (trip.driver, trip.co_driver) if person and person.user_id == request.user.id), None)
    if request.method == 'POST' and not me:
        raise PermissionDenied("Only this trip's drivers can add to its records.")
    return trip, me


def refuse(reason):
    return Response({'detail': reason}, status=status.HTTP_400_BAD_REQUEST)


CLOSED = 'This trip is closed, so its records can no longer change.'


@api_view(['GET', 'POST'])
@permission_classes([InCompany])
def api_trip_duty(request, trip_id):
    """The trip's duty log. POST adds a change of duty for the person logged in, and nobody else."""
    trip, me = my_trip(request, trip_id)

    if request.method == 'POST':
        serializer = NewDutyChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        seconds_ago = data.pop('seconds_ago')
        data['started_at'], data['sent_at'] = serializer.moment(seconds_ago)
        with transaction.atomic():
            # Locking the driver makes a double press wait, so it can't be saved twice
            Driver.objects.select_for_update().get(id=me.id)
            latest = me.duty_changes.last()
            is_same = latest and (latest.status, latest.trip_id) == (data['status'], trip.id)
            # The phone sends a kept change again when it never got the answer to the first try
            if not (is_same and seconds_ago):
                if not trip.is_open:
                    return refuse(CLOSED)
                if is_same:
                    return refuse('You are already recorded with that status.')
                if latest and data['started_at'] <= latest.started_at:  # the log is never rewritten
                    return refuse('A later change of duty has already been recorded.')
                DutyChange.objects.create(driver=me, trip=trip, **data)

    now = timezone.now()
    # A change ends at the same driver's next one, even if that was on another trip
    next_change = DutyChange.objects.filter(
        driver=OuterRef('driver'), started_at__gt=OuterRef('started_at'),
    ).order_by('started_at').values('started_at')[:1]
    changes = trip.duty_changes.annotate(ended_at=Subquery(next_change))
    latest = me and me.duty_changes.last()
    # Someone taken off the trip stays in its log, because they still worked those hours
    people = [person for person in (trip.driver, trip.co_driver) if person]
    people += Driver.objects.filter(duty_changes__trip=trip).exclude(id__in=[person.id for person in people]).distinct()
    country = trip.vehicle.registration_country if trip.vehicle else None

    return Response({
        'now': now,
        'can_change': trip.is_open and me is not None,
        'my_status': latest.status if latest and latest.trip_id == trip.id else None,
        'country': country.name if country else None,
        # Hours left are about right now, so they mean nothing on a closed trip
        'hours': hours_left(me, country.code, now) if trip.is_open and country and me else None,
        'people': [
            {
                'id': person.id,
                'name': f'{person.firstname} {person.lastname}',
                'is_me': person == me,
                'changes': DutyChangeSerializer(changes.filter(driver=person), many=True).data,
            }
            for person in people
        ],
    }, status=201 if request.method == 'POST' else 200)


@api_view(['GET', 'POST'])
@permission_classes([InCompany])
def api_trip_fuel(request, trip_id):
    """The trip's fuel, in the units used where its truck is registered. POST adds a fill-up."""
    from .pumps import MOST_PHOTOS, Looker, about, keep_photo  # pumps.py needs this file first
    trip, me = my_trip(request, trip_id)
    units = units_for(trip.vehicle)
    currencies = sorted(set(Country.objects.exclude(currency='').exclude(currency=None).values_list('currency', flat=True)))

    if request.method == 'POST':
        key = request.data.get('phone_key')
        was_sent = bool(key) and trip.fill_ups.filter(driver=me, phone_key=key).exists()  # the first answer got lost
        if not trip.is_open and not was_sent:
            return refuse(CLOSED)
        if not trip.vehicle:
            return refuse('This trip needs a truck before fuel can be added.')
        if not was_sent:
            with transaction.atomic():
                # Locking the truck stops two people adding fuel from passing the checks together
                Vehicle.objects.select_for_update().get(id=trip.vehicle_id)
                serializer = NewFillUpSerializer(
                    data=request.data, context={'vehicle': trip.vehicle, 'units': units, 'currencies': currencies},
                )
                serializer.is_valid(raise_exception=True)
                data = serializer.validated_data
                data['filled_at'], data['sent_at'] = serializer.moment(data.pop('seconds_ago'))
                stopped, photo = data.pop('stopped_seconds', None), data.pop('receipt', None)
                if stopped is not None:
                    data['arrived_at'] = data['filled_at'] - timedelta(seconds=stopped)
                saved = FillUp.objects.create(vehicle=trip.vehicle, trip=trip, driver=me, **data)
                if photo:
                    keep_photo(saved, photo, request.user)

    fill_ups = trip.fill_ups.select_related('driver', 'checked_by')
    looker = Looker(trip.company, list(fill_ups))

    def more(fill_up):
        return {
            **about(fill_up, looker),
            'can_add_receipt': len(looker.receipts.get(fill_up.id, [])) < MOST_PHOTOS and (
                request.user.membership.is_office or (me is not None and fill_up.driver_id == me.id)),
        }

    last = fill_ups.last()
    furthest = trip.vehicle and trip.vehicle.fill_ups.aggregate(km=Max('odometer_km'))['km']
    return Response({
        'can_add': trip.is_open and trip.vehicle is not None and me is not None,
        'has_truck': trip.vehicle is not None,
        'units': {'volume': units.volume, 'distance': units.distance},
        'currencies': currencies,
        # Usually the same as last time, or the money used where the truck is from
        'currency': last.currency if last else trip.vehicle and trip.vehicle.registration_country.currency,
        'last_odometer': None if furthest is None else round(furthest / units.km),
        'fill_ups': FillUpSerializer(fill_ups, many=True, context={'units': units, 'more': more}).data,
        'total_volume': round(float(sum(fill_up.litres for fill_up in fill_ups) / units.litres), 2),
        # Never added together across currencies
        'total_costs': list(fill_ups.order_by('currency').values('currency').annotate(cost=Sum('cost'))),
        'consumption': consumption(trip, units),
    }, status=201 if request.method == 'POST' else 200)


@api_view(['POST'])
@permission_classes([AllowAny])
def api_signup(request):
    serializer = SignUpSerializer(data=request.data)
    if serializer.is_valid():
        send_confirmation(serializer.save())
        return Response({"message": "User created successfully"}, status=status.HTTP_201_CREATED)
    
    # Return the specific errors (e.g., {'username': ['A user with that username already exists.']})
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

@api_view(['POST'])
@permission_classes([AllowAny])
def api_login(request):
    # We use the serializer to validate incoming data
    username = str(request.data.get('username') or '')
    password = str(request.data.get('password') or '')

    user = authenticate(request, username=username, password=password)
    if not user and is_blocked(request, username):
        return Response({"non_field_errors": [TOO_MANY]}, status=status.HTTP_429_TOO_MANY_REQUESTS)
    
    if user and not hasattr(user, 'membership'):
        return Response({
            "non_field_errors": ["This account isn't part of a company yet. Please ask your company for an invite."]
        }, status=status.HTTP_400_BAD_REQUEST)

    if user:
        token = token_for(user)
        return Response({
            'token': token.key,
            'username': user.username,
            'role': user.membership.role,
            'company': user.membership.company.name,
            'message': "Login successful"
        }, status=status.HTTP_200_OK)
    else:
        return Response({
            "non_field_errors": ["Invalid username or password."]
        }, status=status.HTTP_400_BAD_REQUEST)

