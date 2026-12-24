from django.db import models
from django.contrib.gis.geos import Point
from django.contrib.gis.db import models
from cities.models import Country
from django.utils.timezone import now
from django.contrib.gis.db.models import Manager
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from .places import nearest_place

# Create your models here.
class Driver(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True)
    firstname = models.CharField(max_length=15)
    lastname = models.CharField(max_length=15)
    email = models.EmailField(max_length = 254)
    phone = models.CharField(max_length=15, null=True, blank=True)
    city = models.CharField(max_length=50, null=True, blank=True)
    state = models.CharField(max_length=50, null=True, blank=True)
    licence_number = models.CharField(max_length=30, blank=True, default='')
    licence_country = models.ForeignKey(Country, on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    licence_expiry = models.DateField(null=True, blank=True)

    #this is a string representation of the Drivers
    def __str__(self):
        return (f"ID:{self.id}: I'm {self.firstname} {self.lastname} from {self.city} specifically {self.state}")
    


class Countries(models.Model):
    country = models.CharField(max_length=20, default='Unknown')
    cities = models.CharField(max_length=25) 
    name = models.CharField(max_length=30, default='Unknown')
    postal_code = models.IntegerField()
    geom = models.MultiPolygonField(srid=4326)
    driver = models.ManyToManyField(Driver)



    def __str__(self):
        return f"This is {self.cities} city. Welcome!"



class Vehicle(models.Model):
    class Type(models.TextChoices):
        TRACTOR = 'tractor', 'Tractor unit'
        RIGID = 'rigid', 'Rigid truck'
        TANKER = 'tanker', 'Tanker'
        VAN = 'van', 'Van'
        OTHER = 'other', 'Other'

    registration_number = models.CharField(max_length=20)
    # Decides which authority's rules apply, e.g. NTSA for Kenya
    registration_country = models.ForeignKey(Country, on_delete=models.PROTECT, related_name='+')
    make = models.CharField(max_length=50)
    model = models.CharField(max_length=50)
    year = models.PositiveSmallIntegerField(null=True, blank=True)
    vehicle_type = models.CharField(max_length=20, choices=Type.choices)
    capacity_kg = models.PositiveIntegerField(null=True, blank=True)
    registration_expiry = models.DateField(null=True, blank=True)
    insurance_expiry = models.DateField(null=True, blank=True)
    inspection_expiry = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [
            # Two countries can use the same number, one country can't
            models.UniqueConstraint(
                fields=['registration_country', 'registration_number'], name='unique_registration_per_country',
            ),
        ]

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)

    def clean(self):
        # "kda  123a" and "KDA 123A" are the same truck
        self.registration_number = ' '.join(self.registration_number.upper().split())

    def __str__(self):
        return f"{self.registration_number} ({self.make} {self.model})"


class Client(models.Model):
    company_name = models.CharField(max_length=100)
    contact_person = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)

    def __str__(self):
        return self.company_name


class Trips(models.Model):
    class Status(models.TextChoices):
        PLANNED = 'planned', 'Planned'
        IN_PROGRESS = 'in_progress', 'In progress'
        COMPLETED = 'completed', 'Completed'
        CANCELLED = 'cancelled', 'Cancelled'

    current_location = models.PointField(srid=4326)
    pickup_location = models.PointField(srid=4326)
    drop_off_location = models.PointField(srid=4326)
    objects = models.Manager()
    current_cycle_used_hrs = models.FloatField(help_text="Hours used in the current 70hrs/8days cycle")
    estimated_distance_miles = models.FloatField(null=True, blank=True)
    estimated_duration_hours = models.FloatField(null=True, blank=True)
    fuel_stops_required = models.IntegerField(null=True, blank=True)
    pickup_time = models.DateTimeField()
    drop_off_time = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    driver = models.ForeignKey(Driver, on_delete=models.CASCADE, related_name='trips')
    co_driver = models.ForeignKey(Driver, on_delete=models.SET_NULL, null=True, blank=True, related_name='co_driver_trips')
    # PROTECT: a truck or client can't be deleted while trips still refer to it
    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT, null=True, blank=True, related_name='trips')
    client = models.ForeignKey(Client, on_delete=models.PROTECT, null=True, blank=True, related_name='trips')
    # Empty only on trips made before statuses existed
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PLANNED)
    country = models.ForeignKey(Countries, on_delete=models.CASCADE, related_name='trips', null=True, blank=True)

    def clean(self):
        if self.co_driver_id and self.co_driver_id == self.driver_id:
            raise ValidationError({'co_driver': 'The co-driver must be someone other than the driver.'})

    def __str__(self):
        return f"Trip from ({self.pickup_location}) to ({self.drop_off_location})"
   

    class Meta:
        verbose_name_plural = "Trips"


class Cargo(models.Model):
    trip = models.ForeignKey(Trips, on_delete=models.CASCADE, related_name='cargo')
    description = models.CharField(max_length=200)
    quantity = models.PositiveIntegerField(default=1)
    weight_kg = models.FloatField(null=True, blank=True, validators=[MinValueValidator(0)])
    notes = models.TextField(blank=True)

    class Meta:
        verbose_name_plural = "Cargo"

    def __str__(self):
        return f"{self.quantity} x {self.description}"


class DutyChange(models.Model):
    """One moment a driver changed duty. It lasts until that driver's next change."""
    class Status(models.TextChoices):
        OFF_DUTY = 'off_duty', 'Off duty'
        SLEEPER = 'sleeper', 'Sleeper berth'
        DRIVING = 'driving', 'Driving'
        ON_DUTY = 'on_duty', 'On duty, not driving'

    driver = models.ForeignKey(Driver, on_delete=models.CASCADE, related_name='duty_changes')
    # Deleting a trip must not delete the hours someone worked
    trip = models.ForeignKey(Trips, on_delete=models.SET_NULL, null=True, blank=True, related_name='duty_changes')
    status = models.CharField(max_length=20, choices=Status.choices)
    started_at = models.DateTimeField(default=now)
    location = models.PointField(srid=4326, null=True, blank=True)
    place = models.CharField(max_length=200, blank=True, help_text="Nearest town. Filled in from the location if left empty.")

    class Meta:
        ordering = ['started_at']
        constraints = [
            models.UniqueConstraint(fields=['driver', 'started_at'], name='one_duty_change_at_a_time'),
        ]

    def clean(self):
        if self.started_at and self.started_at > now():
            raise ValidationError({'started_at': 'This is in the future.'})

    def save(self, *args, **kwargs):
        if self.location and not self.place:
            self.place = nearest_place(self.location) or ''
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.get_status_display()} from {self.started_at:%d %b %Y %H:%M} UTC"
