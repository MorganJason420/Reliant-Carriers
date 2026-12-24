from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required 
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views import View 
from django.contrib.auth.models import User
from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404

# DRF Imports
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.authtoken.models import Token 
from rest_framework.response import Response
from rest_framework import status

from .models import Driver, Trips
from .forms import SignUpForm
from .serializers import (
    DriverSerializer, LoginSerializer, SignUpSerializer, TripDetailsSerializer, TripSerializer,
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
@permission_classes([IsAuthenticated])
def api_driver_profile(request):
    user = request.user
    driver = Driver.objects.filter(user=user).first()

    if request.method == 'PUT':
        # Someone without a driver profile gets one the first time they save.
        # partial=True lets people change one field without resending the rest.
        serializer = DriverSerializer(driver, data=request.data, partial=driver is not None)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            driver = serializer.save(user=user)
            # The account keeps its own copy of these (password resets use its email)
            user.first_name = driver.firstname
            user.last_name = driver.lastname
            user.email = driver.email
            user.save(update_fields=['first_name', 'last_name', 'email'])

    if driver is None:
        return Response({
            'username': user.username,
            'firstname': user.first_name,
            'lastname': user.last_name,
            'email': user.email,
            'role': 'admin' if user.is_staff else 'user',
        })
    return Response(DriverSerializer(driver).data)


def trips_for(user):
    """Only the trips this person drives or co-drives. Every trip page must start from here."""
    return Trips.objects.filter(Q(driver__user=user) | Q(co_driver__user=user))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_trips(request):
    trips = trips_for(request.user).select_related('vehicle').order_by('-pickup_time')
    return Response(TripSerializer(trips, many=True).data)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_trip_details(request, trip_id):
    # Someone else's trip gives the same "not found" as one that doesn't exist
    trips = trips_for(request.user).select_related(
        'vehicle__registration_country', 'driver__licence_country', 'co_driver__licence_country', 'client',
    )
    return Response(TripDetailsSerializer(get_object_or_404(trips, id=trip_id)).data)


@api_view(['POST'])
@permission_classes([AllowAny])
def api_signup(request):
    serializer = SignUpSerializer(data=request.data)
    if serializer.is_valid():
        serializer.save()
        return Response({"message": "User created successfully"}, status=status.HTTP_201_CREATED)
    
    # Return the specific errors (e.g., {'username': ['A user with that username already exists.']})
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

@api_view(['POST'])
@permission_classes([AllowAny])
def api_login(request):
    # We use the serializer to validate incoming data
    username = request.data.get('username')
    password = request.data.get('password')
    
    user = authenticate(username=username, password=password)
    
    if user:
        token, _ = Token.objects.get_or_create(user=user)
        return Response({
            'token': token.key,
            'username': user.username,
            'is_staff': user.is_staff,
            'message': "Login successful"
        }, status=status.HTTP_200_OK)
    else:
        return Response({
            "non_field_errors": ["Invalid username or password."]
        }, status=status.HTTP_400_BAD_REQUEST)

