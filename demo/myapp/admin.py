from django.contrib import admin
from .models import Cargo, Client, Driver, DutyChange, Trips, Countries, Vehicle
from leaflet.admin import LeafletGeoAdmin
from cities.models import Country, Region, City, Subregion, District
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User


# Lets you add the cargo on the same page as its trip
class CargoInline(admin.TabularInline):
    model = Cargo
    extra = 1

class TripsAdmin(LeafletGeoAdmin):
    list_display = ('id', 'status', 'driver', 'co_driver', 'vehicle', 'client', 'pickup_time')
    list_filter = ('status',)
    list_select_related = ('driver', 'co_driver', 'vehicle', 'client')
    inlines = (CargoInline,)
admin.site.register(Trips, TripsAdmin)

# For correcting mistakes: drivers can add to their log but not rewrite it
class DutyChangeAdmin(LeafletGeoAdmin):
    list_display = ('started_at', 'driver', 'status', 'place', 'trip')
    list_filter = ('status',)
    list_select_related = ('driver', 'trip')
    date_hierarchy = 'started_at'
admin.site.register(DutyChange, DutyChangeAdmin)

class VehicleAdmin(admin.ModelAdmin):
    list_display = (
        'registration_number', 'registration_country', 'make', 'model',
        'registration_expiry', 'insurance_expiry', 'inspection_expiry',
    )
    search_fields = ('registration_number', 'make', 'model')
admin.site.register(Vehicle, VehicleAdmin)

class ClientAdmin(admin.ModelAdmin):
    list_display = ('company_name', 'contact_person', 'phone', 'email')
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

# Define a new User admin
class UserAdmin(BaseUserAdmin):
    inlines = (DriverInline,)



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