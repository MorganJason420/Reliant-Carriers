from django.conf import settings
from django.urls import path
from django.views.generic import RedirectView

from . import views

# People use the site through React, so the old Django pages just send them there.
# React then picks the right page for them (see homePath.js).
to_react = RedirectView.as_view(url=settings.FRONTEND_URL)

urlpatterns = [
    # --- Old website pages, now handled by React ---
    path('', to_react, name='home'),
    path('login/', to_react, name='login'),
    path('logout/', to_react, name='logout'),
    path('signup/', to_react, name='signup'),
    path('contact/', to_react, name='contact'),
    path('about/', to_react, name='about'),
    path('protected/', to_react, name='protected'),
    path('dashboard/', to_react, name='dashboard'),
    path('profile', to_react, name='profile'),

    # --- API Endpoints (JSON for React) ---
    path('api/profile/', views.api_driver_profile, name='api_profile'),
    path('api/trips/', views.api_trips, name='api_trips'),
    path('api/trips/<int:trip_id>/', views.api_trip_details, name='api_trip_details'),
    path('api/trips/<int:trip_id>/duty/', views.api_trip_duty, name='api_trip_duty'),
    path('api/SignupForm/', views.api_signup, name='api_signup'),
    path('api/Login/', views.api_login, name='api_login'),
]
