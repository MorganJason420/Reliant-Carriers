from django.conf import settings
from django.urls import path
from django.views.generic import RedirectView

from . import contact, dashboard, agent, emails, money, notifications, office, passwords, steps, team, trials, views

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
    path('api/trips/<int:trip_id>/fuel/', views.api_trip_fuel, name='api_trip_fuel'),
    path('api/trips/<int:trip_id>/steps/', steps.api_trip_steps, name='api_trip_steps'),
    path('api/trips/<int:trip_id>/expenses/', money.api_expenses, name='api_expenses'),
    path('api/trips/<int:trip_id>/expenses/<int:expense_id>/', money.api_expense, name='api_expense'),
    path('api/trips/<int:trip_id>/money/', money.api_trip_money, name='api_trip_money'),
    path('api/trips/<int:trip_id>/invoice/', money.api_new_invoice, name='api_new_invoice'),
    path('api/agent/', agent.api_agent, name='api_agent'),
    path('api/agent/<int:suggestion_id>/', agent.api_agent_decision, name='api_agent_decision'),
    path('api/money/', money.api_money, name='api_money'),
    path('api/invoices/', money.api_invoices, name='api_invoices'),
    path('api/invoices/<int:invoice_id>/', money.api_invoice, name='api_invoice'),
    path('api/team/', team.api_team, name='api_team'),
    path('api/team/<int:member_id>/', team.api_team_member, name='api_team_member'),
    path('api/team/invites/', team.api_team_invites, name='api_team_invites'),
    path('api/team/invites/<int:invite_id>/', team.api_team_invite, name='api_team_invite'),
    path('api/office/overview/', dashboard.api_overview, name='api_overview'),
    path('api/cab/', dashboard.api_cab, name='api_cab'),
    path('api/notifications/', notifications.api_notifications, name='api_notifications'),
    path('api/office/units/', office.api_units, name='api_units'),
    path('api/office/vehicles/', office.api_vehicles, name='api_vehicles'),
    path('api/office/vehicles/<int:record_id>/', office.api_vehicle, name='api_vehicle'),
    path('api/office/vehicles/<int:record_id>/check/', office.api_vehicle_check, name='api_vehicle_check'),
    path('api/office/clients/', office.api_clients, name='api_clients'),
    path('api/office/clients/<int:record_id>/', office.api_client, name='api_client'),
    path('api/office/drivers/', office.api_drivers, name='api_drivers'),
    path('api/office/drivers/<int:record_id>/', office.api_driver, name='api_driver'),
    path('api/office/trips/', office.api_office_trips, name='api_office_trips'),
    path('api/office/trips/<int:trip_id>/', office.api_office_trip, name='api_office_trip'),
    path('api/office/towns/', office.api_towns, name='api_towns'),
    path('api/invite/', team.api_check_invite, name='api_check_invite'),
    path('api/countries/', team.api_countries, name='api_countries'),
    path('api/plan/', trials.api_plan, name='api_plan'),
    path('api/demo/', trials.api_demo, name='api_demo'),
    path('api/demo/role/', trials.api_demo_role, name='api_demo_role'),
    path('api/contact/', contact.api_contact, name='api_contact'),
    path('api/email/', emails.api_email, name='api_email'),
    path('api/email/send/', emails.api_send_confirmation, name='api_send_confirmation'),
    path('api/email/confirm/', emails.api_confirm_email, name='api_confirm_email'),
    path('api/password/change/', passwords.api_change_password, name='api_change_password'),
    path('api/password/forgot/', passwords.api_forgot_password, name='api_forgot_password'),
    path('api/password/reset/', passwords.api_reset_password, name='api_reset_password'),
    path('api/SignupForm/', views.api_signup, name='api_signup'),
    path('api/Login/', views.api_login, name='api_login'),
]
