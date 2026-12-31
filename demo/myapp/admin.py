from django.contrib import admin
from .models import (
    BorderCrossing, Cargo, CargoCheck, Client, ClientLink, Company, Countries, DockSlot, Driver, DutyChange, Expense, FillUp, Invoice, InvoiceAnswer, LoadRequest, Membership,
    Repair, RestChoice, ServicePlan, SosAlert, StatementLink, StopRating, TripOffer, TruckProblem, Warehouse,
    Suggestion, TripPaper, Trips, TripStep, Vehicle,
)
from .trials import extend
from leaflet.admin import LeafletGeoAdmin
from cities.models import Country, Region, City, Subregion, District
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User


# Lets you add the cargo on the same page as its trip
class CargoInline(admin.TabularInline):
    model = Cargo
    extra = 1

class TripsAdmin(LeafletGeoAdmin):
    list_display = ('id', 'company', 'status', 'driver', 'co_driver', 'vehicle', 'client', 'pickup_time')
    list_filter = ('status', 'company')
    list_select_related = ('company', 'driver', 'co_driver', 'vehicle', 'client')
    inlines = (CargoInline,)
admin.site.register(Trips, TripsAdmin)

# For correcting mistakes: drivers can add to their log but not rewrite it
class DutyChangeAdmin(LeafletGeoAdmin):
    list_display = ('started_at', 'driver', 'status', 'place', 'trip')
    list_filter = ('status',)
    list_select_related = ('driver', 'trip')
    date_hierarchy = 'started_at'
admin.site.register(DutyChange, DutyChangeAdmin)

# For correcting a button pressed too early or too late
class TripStepAdmin(LeafletGeoAdmin):
    list_display = ('happened_at', 'trip', 'kind', 'driver', 'place', 'receiver_name')
    list_filter = ('kind', 'trip__company')
    list_select_related = ('trip', 'driver')
    readonly_fields = ('signature',)
admin.site.register(TripStep, TripStepAdmin)

class FillUpAdmin(LeafletGeoAdmin):
    readonly_fields = ('arrived_at', 'receipt_number', 'checked_by', 'checked_at', 'check_note')
    list_display = ('filled_at', 'vehicle', 'litres', 'odometer_km', 'cost', 'currency', 'full_tank', 'place', 'trip')
    list_filter = ('full_tank', 'currency')
    search_fields = ('vehicle__registration_number',)
    list_select_related = ('vehicle', 'trip')
admin.site.register(FillUp, FillUpAdmin)

class ExpenseAdmin(LeafletGeoAdmin):
    list_display = ('spent_at', 'trip', 'kind', 'amount', 'currency', 'added_by', 'note')
    list_filter = ('kind', 'currency', 'trip__company')
    list_select_related = ('trip', 'added_by')
admin.site.register(Expense, ExpenseAdmin)

# Only to look at: a sent invoice and an approved suggestion must not change
class LookOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

class InvoiceAdmin(LookOnlyAdmin):
    list_display = ('name', 'company', 'client_name', 'total', 'currency', 'due_on', 'paid_on', 'cancelled_at')
    list_filter = ('company',)
    list_select_related = ('company',)
admin.site.register(Invoice, InvoiceAdmin)

class LoadRequestAdmin(LookOnlyAdmin):
    list_display = ('company_name', 'company', 'pickup_name', 'drop_off_name', 'pickup_date', 'status', 'decided_by')
    list_filter = ('status', 'company')
    list_select_related = ('company', 'decided_by')
admin.site.register(LoadRequest, LoadRequestAdmin)

class ClientLinkAdmin(LookOnlyAdmin):
    list_display = ('__str__', 'created_by', 'created_at', 'ended_at')
    list_filter = ('company',)
    list_select_related = ('company', 'created_by')
admin.site.register(ClientLink, ClientLinkAdmin)

class WarehouseAdmin(LookOnlyAdmin):
    list_display = ('name', 'company', 'kind', 'client', 'phone', 'is_closed')
    list_filter = ('kind', 'company')
    list_select_related = ('company', 'client')
admin.site.register(Warehouse, WarehouseAdmin)

class DockSlotAdmin(LookOnlyAdmin):
    list_display = ('__str__', 'starts_at', 'ends_at', 'reference', 'booked_by', 'ended_at')
    list_filter = ('stop', 'trip__company')
    list_select_related = ('trip', 'site', 'booked_by')
admin.site.register(DockSlot, DockSlotAdmin)

class StatementLinkAdmin(LookOnlyAdmin):
    list_display = ('__str__', 'created_by', 'created_at', 'opened_at', 'ended_at')
    list_filter = ('client__company',)
    list_select_related = ('client', 'created_by')
admin.site.register(StatementLink, StatementLinkAdmin)

class InvoiceAnswerAdmin(LookOnlyAdmin):
    list_display = ('invoice', 'kind', 'about', 'name', 'created_at', 'closed_at', 'replied_by')
    list_filter = ('kind', 'about')
    list_select_related = ('invoice__company', 'replied_by')
admin.site.register(InvoiceAnswer, InvoiceAnswerAdmin)

class BorderCrossingAdmin(LookOnlyAdmin):
    list_display = ('trip', 'leaves', 'enters', 'place', 'arrived_at', 'left_at')
    list_filter = ('trip__company',)
admin.site.register(BorderCrossing, BorderCrossingAdmin)

class CargoCheckAdmin(LookOnlyAdmin):
    list_display = ('trip', 'stop', 'driver', 'seal', 'checked_at', 'settled_at', 'settled_by')
    list_filter = ('trip__company', 'stop')
admin.site.register(CargoCheck, CargoCheckAdmin)

class TripOfferAdmin(LookOnlyAdmin):
    list_display = ('driver', 'trip', 'status', 'reason', 'asked_at', 'answered_at', 'is_current')
    list_filter = ('trip__company', 'status', 'reason')
admin.site.register(TripOffer, TripOfferAdmin)

class SosAlertAdmin(LookOnlyAdmin):
    list_display = ('user', 'company', 'kind', 'raised_at', 'taken_by', 'closed_at')
    list_filter = ('company', 'kind')
admin.site.register(SosAlert, SosAlertAdmin)

class StopRatingAdmin(LookOnlyAdmin):
    list_display = ('trip', 'stop', 'is_safe', 'has_parking', 'has_toilet', 'is_respectful', 'rated_at')
    list_filter = ('trip__company', 'stop')
admin.site.register(StopRating, StopRatingAdmin)

class RestChoiceAdmin(LookOnlyAdmin):
    list_display = ('driver', 'trip', 'choice', 'reason', 'driving_left_minutes', 'made_at')
    list_filter = ('trip__company', 'choice')
admin.site.register(RestChoice, RestChoiceAdmin)

class TripPaperAdmin(LookOnlyAdmin):
    list_display = ('trip', 'key', 'name', 'status', 'updated_by', 'updated_at')
    list_filter = ('trip__company', 'status')
admin.site.register(TripPaper, TripPaperAdmin)

class SuggestionAdmin(LookOnlyAdmin):
    list_display = ('title', 'company', 'action', 'status', 'decided_by', 'decided_at', 'result')
    list_filter = ('status', 'action', 'company')
    list_select_related = ('company', 'decided_by')
admin.site.register(Suggestion, SuggestionAdmin)

class TruckProblemAdmin(LookOnlyAdmin):
    list_display = ('reported_at', 'vehicle', 'part', 'safety', 'closed_at')
    list_select_related = ('vehicle',)
admin.site.register(TruckProblem, TruckProblemAdmin)

class RepairAdmin(LookOnlyAdmin):
    list_display = ('done_on', 'vehicle', 'work', 'cost', 'currency')
    list_select_related = ('vehicle',)
admin.site.register(Repair, RepairAdmin)

class ServicePlanAdmin(LookOnlyAdmin):
    list_display = ('vehicle', 'name', 'every_km', 'every_months')
    list_select_related = ('vehicle',)
admin.site.register(ServicePlan, ServicePlanAdmin)

class VehicleAdmin(admin.ModelAdmin):
    list_display = (
        'registration_number', 'company', 'registration_country', 'make', 'model',
        'registration_expiry', 'insurance_expiry', 'inspection_expiry',
    )
    list_filter = ('company',)
    search_fields = ('registration_number', 'make', 'model')
admin.site.register(Vehicle, VehicleAdmin)

class ClientAdmin(admin.ModelAdmin):
    list_display = ('company_name', 'company', 'contact_person', 'phone', 'email')
    list_filter = ('company',)
    search_fields = ('company_name', 'contact_person')
admin.site.register(Client, ClientAdmin)


class CityAdmin(admin.ModelAdmin):
    list_display = ('name', 'region')
    search_fields = ('name',)

class CountriesAdmin(LeafletGeoAdmin):
    list_display = ('country', 'cities', 'postal_code')
admin.site.register(Countries, CountriesAdmin )        

# This puts the Driver fields inside the User page
class DriverInline(admin.StackedInline):
    model = Driver
    can_delete = False
    verbose_name_plural = 'Driver Profile'

class MembershipInline(admin.StackedInline):
    model = Membership
    verbose_name_plural = 'Company and role'

# Define a new User admin
class UserAdmin(BaseUserAdmin):
    inlines = (MembershipInline, DriverInline)

class CompanyAdmin(admin.ModelAdmin):
    list_display = ('name', 'country', 'created_at', 'free_use', 'is_demo')
    list_filter = ('is_demo',)
    search_fields = ('name',)
    actions = ('extend_trial', 'mark_as_paid')

    @admin.display(description='Free use', ordering='trial_ends_at')
    def free_use(self, company):
        if company.trial_ends_at is None:
            return 'No end'
        return f"{'Ends' if company.can_change else 'Ended'} {company.trial_ends_at:%d %b %Y}"

    # Demos are left out: they are for one visitor, and are deleted once they end
    @admin.action(description='Give 14 more free days')
    def extend_trial(self, request, companies):
        on_trial = companies.filter(is_demo=False).exclude(trial_ends_at=None)
        for company in on_trial:
            extend(company)
        self.message_user(request, f'{len(on_trial)} companies got 14 more days.')

    @admin.action(description='Mark as paid (no end date)')
    def mark_as_paid(self, request, companies):
        changed = companies.filter(is_demo=False).update(trial_ends_at=None)
        self.message_user(request, f'{changed} companies now have no end date.')
admin.site.register(Company, CompanyAdmin)



# Unregister first to avoid AlreadyRegistered errors
admin.site.unregister(Country)
admin.site.unregister(Region)
admin.site.unregister(City)
admin.site.unregister(Subregion)
admin.site.unregister(District)
admin.site.unregister(User)

# Register your models here.
admin.site.register(Country)
admin.site.register(Region)
admin.site.register(City, CityAdmin)
admin.site.register(Subregion)
admin.site.register(District)
admin.site.register(User, UserAdmin)
admin.site.register(Driver)