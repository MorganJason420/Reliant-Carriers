from django.urls import path
from django.contrib import admin
from . import views  

urlpatterns = [
    # --- Website Template Pages ---
    path("", views.home, name="home"),
    path('login/', views.login_view, name="login"),
    path('logout/', views.logout_view, name="logout"),
    path('signup/', views.signup_view, name="signup"),
    path('contact/', views.contact_view, name="contact"),
    path('about/', views.about_view, name="about"),
    path('protected/', views.ProtectedView.as_view(), name="protected"),


    # --- React Admin Dashboard ---
    # profile_view should point to the page where React is loaded
    path('dashboard/', views.dashboard_view, name='dashboard'),
 

    # Standard HTML Profile Page
    path('profile', views.profile_view, name="profile"),

   
    # --- API Endpoints (JSON for React) ---
    path('api/profile/', views.api_driver_profile, name='api_profile'),
    path('api/SignupForm/', views.api_signup, name='api_signup'),
    path('api/Login/', views.api_login, name='api_login'),
    
    # Django Admin
    path('admin/', admin.site.urls), 
]