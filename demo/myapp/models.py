import hashlib
import secrets
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import models
from django.contrib.gis.geos import Point
from django.contrib.gis.db import models
from cities.models import City, Country
from django.utils.timezone import localdate, now
from django.contrib.gis.db.models import Manager
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from .places import nearest_place

# Create your models here.
class Company(models.Model):
    """One customer of Reliant Carriers. No company may ever see another's data."""
    name = models.CharField(max_length=100)
    country = models.ForeignKey(Country, on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    trial_ends_at = models.DateTimeField(
        "free use ends", null=True, blank=True,
        help_text="After this, the company can see its records but not change them. Empty means no end.",
    )
    # Made for a visitor trying the app, and deleted with everything in it once it has ended (see trials.py)
    is_demo = models.BooleanField("demo", default=False, editable=False)
    emergency_phone = models.CharField(max_length=20, blank=True, help_text="The number drivers see on their SOS page")
    # What the owner types for price estimates. Anything missing comes from the records (see prices.py).
    usual_costs = models.JSONField(default=dict, blank=True, editable=False)

    class Meta:
        verbose_name_plural = "companies"

    @property
    def can_change(self):
        return self.trial_ends_at is None or now() < self.trial_ends_at

    def __str__(self):
        return self.name


class Membership(models.Model):
    """Which company someone works for, and what they do there. One company per account."""
    class Role(models.TextChoices):
        OWNER = 'owner', 'Owner'
        DISPATCHER = 'dispatcher', 'Dispatcher'
        DRIVER = 'driver', 'Driver'

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='membership')
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name='members')
    role = models.CharField(max_length=20, choices=Role.choices)

    @property
    def is_owner(self):
        return self.role == self.Role.OWNER

    @property
    def is_office(self):
        """Owners and dispatchers run the whole company's trips. Drivers only see their own."""
        return self.role in (self.Role.OWNER, self.Role.DISPATCHER)

    def __str__(self):
        return f"{self.user}: {self.get_role_display()} at {self.company}"


class ConfirmedEmail(models.Model):
    """The address someone proved they can read. It only counts while it is still their address."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='confirmed_email')
    email = models.EmailField(max_length=254)
    confirmed_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.email


class Invite(models.Model):
    """A link that lets one person join a company. It works once, for a week."""
    BAD = 'This invite has expired or was already used. Please ask for a new one.'

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='invites')
    role = models.CharField(max_length=20, choices=Membership.Role.choices)
    name = models.CharField(max_length=100, help_text="Who it is for")
    # Only a fingerprint is kept, so a leaked database can't be used to join companies
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['expires_at']

    @staticmethod
    def fingerprint(token):
        return hashlib.sha256(str(token).encode()).hexdigest()

    @classmethod
    def make(cls, **details):
        token = secrets.token_urlsafe(32)
        invite = cls.objects.create(
            token_hash=cls.fingerprint(token), expires_at=now() + timedelta(days=7), **details,
        )
        return invite, token

    @classmethod
    def open(cls):
        return cls.objects.filter(used_at=None, expires_at__gt=now())

    @classmethod
    def find(cls, token):
        return cls.open().filter(token_hash=cls.fingerprint(token)).select_related('company').first()

    def __str__(self):
        return f"{self.name}, {self.get_role_display()} at {self.company}"


class Driver(models.Model):
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name='drivers')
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

    def clean(self):
        membership = getattr(self.user, 'membership', None)
        if membership and self.company_id and membership.company_id != self.company_id:
            raise ValidationError({'company': 'This person works for a different company.'})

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

    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name='vehicles')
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
            # Two countries can use the same number. Two companies can also have the same truck,
            # because trucks get sold, and telling one about the other's would leak data.
            models.UniqueConstraint(
                fields=['company', 'registration_country', 'registration_number'],
                name='unique_registration_per_company',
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


class VehicleCheck(models.Model):
    """What an official register said about a truck at one moment (see compliance.py). Never edited later."""
    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name='checks')
    # Copied from the truck, so a check stops counting if its number or country is corrected
    registration_number = models.CharField(max_length=20)
    registration_country = models.ForeignKey(Country, on_delete=models.PROTECT, related_name='+')
    register = models.CharField(max_length=100)
    checked_at = models.DateTimeField(default=now)
    checked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    found = models.BooleanField()
    truck = models.CharField(max_length=100, blank=True, help_text="Make and model in the register")
    # Empty when the register doesn't say
    inspection_expiry = models.DateField(null=True, blank=True)
    tachograph_expiry = models.DateField(null=True, blank=True)
    insured = models.BooleanField(null=True, blank=True)
    exported = models.BooleanField(null=True, blank=True)

    class Meta:
        ordering = ['checked_at', 'id']

    def __str__(self):
        return f"{self.registration_number} checked with {self.register} on {self.checked_at:%d %b %Y}"


FREE_WAITING_MINUTES = 120  # the usual two hours, until something else is agreed


class Client(models.Model):
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name='clients')
    company_name = models.CharField(max_length=100, help_text="The client's own name")
    contact_person = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    free_waiting_minutes = models.PositiveIntegerField(
        "free waiting time (minutes)", default=FREE_WAITING_MINUTES, validators=[MaxValueValidator(7 * 24 * 60)],
        help_text="How long a truck may be held at each stop before waiting counts",
    )
    waiting_rate = models.DecimalField(
        "waiting fee per hour", max_digits=10, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)],
    )
    waiting_currency = models.CharField(max_length=3, blank=True, help_text="Like USD, EUR or KES")
    # The fuel agreement (see surcharge.py). Without a base there is none.
    fuel_base = models.DecimalField(
        "agreed diesel price", max_digits=10, decimal_places=4, null=True, blank=True, validators=[MinValueValidator(Decimal('0.01'))],
        help_text="For one litre, with VAT, like the official prices")
    fuel_currency = models.CharField(max_length=3, blank=True)
    fuel_share = models.DecimalField(
        "fuel as a part of the price (%)", max_digits=5, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(100)])
    fuel_limit = models.DecimalField(
        "adjust after diesel changes by (%)", max_digits=5, decimal_places=2, default=5, validators=[MinValueValidator(0), MaxValueValidator(50)])

    def clean(self):
        if len({self.fuel_base is None, not self.fuel_currency, self.fuel_share is None}) > 1:
            raise ValidationError('A fuel agreement needs a diesel price, a currency and the part of the price that is fuel.')
        if (self.waiting_rate is None) != (not self.waiting_currency):
            raise ValidationError('A waiting fee needs both an amount and a currency.')

    def __str__(self):
        return self.company_name


class Warehouse(models.Model):
    """
    A place this company loads or delivers at, with its exact gate. Added by the office, and never shared with other
    companies. The open map of the world's warehouses is in a file instead (see warehouses.py).
    """
    class Kind(models.TextChoices):
        WAREHOUSE = 'warehouse', 'Warehouse'
        PORT = 'port', 'Port, container yard or depot'
        FACTORY = 'factory', 'Factory or farm'
        SHOP = 'shop', 'Shop or building site'
        OTHER = 'other', 'Another place'

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='warehouses')
    client = models.ForeignKey(Client, on_delete=models.SET_NULL, null=True, blank=True, related_name='warehouses', help_text="Whose place it is, if it is a client's")
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.WAREHOUSE)
    location = models.PointField(srid=4326, help_text="The gate for trucks")
    address = models.CharField(max_length=200, blank=True)
    phone = models.CharField("dock phone", max_length=20, blank=True)
    hours = models.CharField("opening hours", max_length=200, blank=True)
    directions = models.TextField("what drivers should know", max_length=1000, blank=True)
    has_parking = models.BooleanField(null=True, blank=True, help_text="Room to wait with a truck. Empty means not known.")
    has_toilet = models.BooleanField(null=True, blank=True)
    needs_booking = models.BooleanField(default=False, help_text="Trucks need a time slot here (see slots.py)")
    how_to_book = models.CharField(max_length=200, blank=True, help_text="Like a phone number, a website or how early to ask")
    is_closed = models.BooleanField(default=False, help_text="Not used any more, so it can't be chosen for new trips")
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name', 'id']

    def __str__(self):
        return self.name


class WarehousePhoto(models.Model):
    """The gate or the way in, so a driver knows what to look for. Kept in the database until there is file storage."""
    warehouse = models.ForeignKey(Warehouse, on_delete=models.CASCADE, related_name='photos')
    photo = models.BinaryField()
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']


class Trips(models.Model):
    class Status(models.TextChoices):
        PLANNED = 'planned', 'Planned'
        IN_PROGRESS = 'in_progress', 'In progress'
        COMPLETED = 'completed', 'Completed'
        CANCELLED = 'cancelled', 'Cancelled'

    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name='trips')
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
    # The exact places, when the office chose them. pickup_location and drop_off_location are then their gates.
    pickup_site = models.ForeignKey(Warehouse, on_delete=models.PROTECT, null=True, blank=True, related_name='pickups')
    drop_off_site = models.ForeignKey(Warehouse, on_delete=models.PROTECT, null=True, blank=True, related_name='drop_offs')
    # What the client pays, without tax. Only owners see it (see money.py).
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    price_currency = models.CharField(max_length=3, blank=True, help_text="Like USD, EUR or KES")
    # Empty only on trips made before statuses existed
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PLANNED)
    country = models.ForeignKey(Countries, on_delete=models.CASCADE, related_name='trips', null=True, blank=True)

    @property
    def is_open(self):
        """Drivers can only add to a trip's records until it is completed or cancelled."""
        return self.status not in (self.Status.COMPLETED, self.Status.CANCELLED)

    def clean(self):
        if self.co_driver_id and self.co_driver_id == self.driver_id:
            raise ValidationError({'co_driver': 'The co-driver must be someone other than the driver.'})
        if (self.price is None) != (not self.price_currency):
            raise ValidationError('A price needs both an amount and a currency.')
        for name in ('driver', 'co_driver', 'vehicle', 'client', 'pickup_site', 'drop_off_site'):
            if getattr(self, f'{name}_id') and getattr(self, name).company_id != self.company_id:
                raise ValidationError({name: 'This belongs to a different company.'})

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


class PlacedRecord(models.Model):
    """Shared by records that happen somewhere. Gets no table of its own."""
    location = models.PointField(srid=4326, null=True, blank=True)
    place = models.CharField(max_length=200, blank=True, help_text="Nearest town. Filled in from the location if left empty.")

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.location and not self.place:
            self.place = nearest_place(self.location) or ''
        super().save(*args, **kwargs)


class DutyChange(PlacedRecord):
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
    sent_at = models.DateTimeField(null=True, blank=True, help_text="Only if the phone had no signal, and sent it later")

    class Meta:
        ordering = ['started_at']
        constraints = [
            models.UniqueConstraint(fields=['driver', 'started_at'], name='one_duty_change_at_a_time'),
        ]

    def clean(self):
        if self.started_at and self.started_at > now():
            raise ValidationError({'started_at': 'This is in the future.'})

    def __str__(self):
        return f"{self.get_status_display()} from {self.started_at:%d %b %Y %H:%M} UTC"


class TripStep(PlacedRecord):
    """One step of a trip, saved when a driver presses the button. See steps.py for the waiting time."""
    class Kind(models.TextChoices):  # in the order they happen
        ARRIVED_PICKUP = 'arrived_pickup', 'Arrived at pickup'
        LOADED = 'loaded', 'Loaded'
        LEFT_PICKUP = 'left_pickup', 'Left pickup'
        ARRIVED_DROP_OFF = 'arrived_drop_off', 'Arrived at drop-off'
        DELIVERED = 'delivered', 'Delivered'

    trip = models.ForeignKey(Trips, on_delete=models.CASCADE, related_name='steps')
    driver = models.ForeignKey(Driver, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    kind = models.CharField(max_length=20, choices=Kind.choices)
    happened_at = models.DateTimeField(default=now)
    sent_at = models.DateTimeField(null=True, blank=True, help_text="Only if the phone had no signal, and sent it later")
    # Only on arrivals: copied from the trip and the client, so later changes can't alter a report
    planned_at = models.DateTimeField(null=True, blank=True)
    free_minutes = models.PositiveIntegerField(null=True, blank=True)
    # Only when a dock slot was booked. planned_at is then its start, and this its end.
    booked_until = models.DateTimeField(null=True, blank=True)
    # Only on the delivery
    receiver_name = models.CharField(max_length=100, blank=True)
    signature = models.JSONField(default=list, blank=True, help_text="Lines drawn on a box of 600 by 200")

    class Meta:
        ordering = ['happened_at', 'id']
        constraints = [
            models.UniqueConstraint(fields=['trip', 'kind'], name='each_step_once'),
        ]

    def clean(self):
        if 'arrived' in self.kind and (self.planned_at is None or self.free_minutes is None):
            raise ValidationError('An arrival needs the planned time and the free minutes.')

    def __str__(self):
        return f"Trip {self.trip_id}: {self.get_kind_display()}"


class DockSlot(models.Model):
    """The time a warehouse gave one trip for one of its stops. A slot that was moved or given back stays, with ended_at."""
    class Stop(models.TextChoices):
        PICKUP = 'pickup', 'Pickup'
        DROP_OFF = 'drop_off', 'Drop-off'

    trip = models.ForeignKey(Trips, on_delete=models.CASCADE, related_name='slots')
    site = models.ForeignKey(Warehouse, on_delete=models.CASCADE, related_name='slots')
    stop = models.CharField(max_length=10, choices=Stop.choices)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    reference = models.CharField("booking number", max_length=60, blank=True)
    dock = models.CharField("dock or door", max_length=40, blank=True)
    booked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    booked_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True, help_text="When it was moved or given back. Empty means it counts.")

    class Meta:
        ordering = ['id']
        constraints = [
            models.UniqueConstraint(fields=['trip', 'stop'], condition=models.Q(ended_at=None), name='one_slot_at_each_stop'),
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F('starts_at')), name='slot_ends_after_it_starts'),
        ]
        indexes = [models.Index(fields=['site', 'starts_at'], name='slot_place_time')]

    def __str__(self):
        return f"Trip {self.trip_id}: {self.get_stop_display()} at {self.site}"


class CargoCheck(PlacedRecord):
    """
    The goods as a driver counted them at one stop, or a new seal on the way. Never changed afterwards: counting again adds
    a new check, and the latest one counts. What does not match is worked out in goods.py, not saved.
    """
    class Stop(models.TextChoices):
        PICKUP = 'pickup', 'Pickup'
        ON_WAY = 'on_way', 'On the way'
        DROP_OFF = 'drop_off', 'Delivery'

    trip = models.ForeignKey(Trips, on_delete=models.CASCADE, related_name='cargo_checks')
    driver = models.ForeignKey(Driver, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    stop = models.CharField(max_length=20, choices=Stop.choices)
    # [{name, planned, counted, damaged}]. planned is copied from the trip, so changing the trip later can't change a check.
    lines = models.JSONField(default=list, blank=True)
    seal = models.CharField(max_length=60, blank=True, help_text="Empty when there was none")
    note = models.CharField(max_length=300, blank=True)
    checked_at = models.DateTimeField(default=now)
    sent_at = models.DateTimeField(null=True, blank=True, help_text="Only if the phone had no signal, and sent it later")
    phone_key = models.CharField(max_length=40, blank=True, editable=False)
    # Only when something did not match, and the office wrote how it ended
    settled_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    settled_at = models.DateTimeField(null=True, blank=True)
    outcome = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ['checked_at', 'id']

    def __str__(self):
        return f"Trip {self.trip_id}: cargo check, {self.get_stop_display().lower()}"


class CargoPhoto(models.Model):
    """Kept in the database like a FuelReceipt: private, in every backup, and never replaced. Read it with defer('photo')."""
    check_made = models.ForeignKey(CargoCheck, on_delete=models.CASCADE, related_name='photos')
    photo = models.BinaryField()

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f"Cargo photo {self.id}"


class Document(models.Model):
    """A paper kept with one trip, truck or driver: a photo or a PDF. See documents.py for who can open it."""
    class Kind(models.TextChoices):
        DELIVERY_NOTE = 'delivery_note', 'Delivery note'
        WAYBILL = 'waybill', 'Waybill, CMR or bill of lading'
        CUSTOMS = 'customs', 'Customs paper'
        PERMIT = 'permit', 'Permit'
        INSURANCE = 'insurance', 'Insurance'
        REGISTRATION = 'registration', 'Registration'
        INSPECTION = 'inspection', 'Inspection'
        LICENCE = 'licence', 'Driving licence'
        PASSPORT = 'passport', 'Passport, visa or ID'
        CONTRACT = 'contract', 'Contract'
        OTHER = 'other', 'Something else'

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='documents')
    # Exactly one of these three
    trip = models.ForeignKey(Trips, on_delete=models.CASCADE, null=True, blank=True, related_name='documents')
    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, null=True, blank=True, related_name='documents')
    driver = models.ForeignKey(Driver, on_delete=models.CASCADE, null=True, blank=True, related_name='documents')
    kind = models.CharField(max_length=20, choices=Kind.choices)
    name = models.CharField(max_length=100, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    office_only = models.BooleanField(default=False, help_text="Drivers can't see it")
    file = models.BinaryField()  # read with defer('file') where only the rest is needed
    is_pdf = models.BooleanField(default=False)
    size = models.PositiveIntegerField(help_text="In bytes")
    fingerprint = models.CharField(max_length=64, help_text="The same for the same file")
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-added_at', '-id']
        constraints = [
            models.CheckConstraint(name='document_has_one_owner', condition=(
                models.Q(trip__isnull=False, vehicle=None, driver=None) | models.Q(trip=None, vehicle__isnull=False, driver=None)
                | models.Q(trip=None, vehicle=None, driver__isnull=False))),
        ]

    @property
    def label(self):
        return self.name or self.get_kind_display()

    def __str__(self):
        return f"{self.label} {self.id}"


class StopRating(models.Model):
    """What a driver found at one stop of a trip. Yes, no, or empty for a question they skipped. See sites.py."""
    trip = models.ForeignKey(Trips, on_delete=models.CASCADE, related_name='stop_ratings')
    driver = models.ForeignKey(Driver, on_delete=models.CASCADE, related_name='stop_ratings')
    stop = models.CharField(max_length=10, choices=[('pickup', 'Pickup'), ('drop_off', 'Drop-off')])
    is_safe = models.BooleanField(null=True, blank=True, help_text="Did they feel safe?")
    has_parking = models.BooleanField(null=True, blank=True, help_text="Was there room to park a truck?")
    has_toilet = models.BooleanField(null=True, blank=True, help_text="Was there a toilet they could use?")
    is_respectful = models.BooleanField(null=True, blank=True, help_text="Were they treated with respect?")
    note = models.CharField(max_length=300, blank=True)
    rated_at = models.DateTimeField(default=now)
    sent_at = models.DateTimeField(null=True, blank=True, help_text="Only if the phone had no signal, and sent it later")

    class Meta:
        ordering = ['rated_at', 'id']
        constraints = [
            models.UniqueConstraint(fields=['trip', 'driver', 'stop'], name='rate_each_stop_once'),
        ]

    def __str__(self):
        return f"Trip {self.trip_id}: {self.get_stop_display()}"


class SosAlert(PlacedRecord):
    """
    A driver asked for help. The location is where they were when they pressed, and last_location is the newest one.
    It stays open until the office closes it, even if the driver says they are safe, because someone may be forcing them.
    """
    class Kind(models.TextChoices):
        DANGER = 'danger', 'In danger, or being robbed'
        ACCIDENT = 'accident', 'Accident'
        MEDICAL = 'medical', 'Someone is hurt or ill'
        BREAKDOWN = 'breakdown', 'Breakdown'
        OTHER = 'other', 'Something else'

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='sos_alerts')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='sos_alerts')
    trip = models.ForeignKey(Trips, on_delete=models.SET_NULL, null=True, blank=True, related_name='sos_alerts')
    kind = models.CharField(max_length=20, choices=Kind.choices, blank=True, help_text="Empty until they say")
    note = models.CharField(max_length=300, blank=True)
    raised_at = models.DateTimeField(default=now)
    sent_at = models.DateTimeField(null=True, blank=True, help_text="Only if the phone had no signal, and sent it later")
    phone_key = models.CharField(max_length=40, blank=True, editable=False)
    last_location = models.PointField(srid=4326, null=True, blank=True)
    last_place = models.CharField(max_length=200, blank=True)
    located_at = models.DateTimeField(null=True, blank=True)
    safe_at = models.DateTimeField(null=True, blank=True, help_text="When the driver said they are safe")
    taken_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    taken_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    closed_at = models.DateTimeField(null=True, blank=True)
    outcome = models.CharField(max_length=500, blank=True, help_text="How it ended, written by the office")

    class Meta:
        ordering = ['-raised_at', '-id']
        constraints = [
            models.UniqueConstraint(fields=['user'], condition=models.Q(closed_at=None), name='one_open_sos_each'),
        ]

    def __str__(self):
        return f"SOS {self.id}, {self.user}"


class BorderCrossing(PlacedRecord):
    """
    One border on a trip. All of a trip's rows in order are its route. The app suggests one (see borders.py), and the
    rows are only made once the office changes it or a driver reaches the first border.
    """
    trip = models.ForeignKey(Trips, on_delete=models.CASCADE, related_name='crossings')
    position = models.PositiveSmallIntegerField()
    leaves = models.ForeignKey(Country, on_delete=models.PROTECT, related_name='+')
    enters = models.ForeignKey(Country, on_delete=models.PROTECT, related_name='+')
    driver = models.ForeignKey(Driver, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    arrived_at = models.DateTimeField(null=True, blank=True)
    left_at = models.DateTimeField(null=True, blank=True)
    # Only if the phone had no signal, and sent it later
    arrived_sent_at = models.DateTimeField(null=True, blank=True)
    left_sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['position']
        constraints = [
            models.UniqueConstraint(fields=['trip', 'position'], name='one_crossing_per_position'),
        ]

    def clean(self):
        if self.left_at and (not self.arrived_at or self.left_at < self.arrived_at):
            raise ValidationError({'left_at': 'A truck must arrive before it leaves.'})

    def __str__(self):
        return f"Trip {self.trip_id}: {self.leaves.name} to {self.enters.name}"


class TripOffer(models.Model):
    """
    One driver being asked to take one trip, and their answer. Old ones are kept, with is_current off, as the record of
    who was asked and what they said. See asking.py and offers.py.
    """
    class Status(models.TextChoices):
        OPEN = 'open', 'No answer yet'
        ACCEPTED = 'accepted', 'Accepted'
        DECLINED = 'declined', 'Declined'
        WITHDRAWN = 'withdrawn', 'Ended without an answer'

    class Reason(models.TextChoices):
        REST = 'rest', 'I need rest, or my hours do not fit'
        TIME = 'time', 'The times cannot be met safely'
        TRUCK = 'truck', 'The truck is not safe or not ready'
        ROUTE = 'route', 'The route or a stop is not safe'
        PERSONAL = 'personal', 'A personal reason'
        PAY = 'pay', 'The pay or the terms'
        OTHER = 'other', 'Another reason'

    SAFETY = (Reason.REST, Reason.TIME, Reason.TRUCK, Reason.ROUTE)

    trip = models.ForeignKey(Trips, on_delete=models.CASCADE, related_name='offers')
    driver = models.ForeignKey(Driver, on_delete=models.CASCADE, related_name='offers')
    vehicle = models.ForeignKey(Vehicle, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', help_text="The truck when they answered")
    is_current = models.BooleanField(default=True)
    is_changed = models.BooleanField(default=False, help_text="Asked again because the times or places changed")
    terms = models.CharField(max_length=100, editable=False, help_text="The times and places the answer is about")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    reason = models.CharField(max_length=20, choices=Reason.choices, blank=True)
    note = models.CharField(max_length=300, blank=True)
    asked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    asked_at = models.DateTimeField(default=now)
    answer_by = models.DateTimeField(help_text="After this the office is told that there is no answer")
    answered_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True, help_text="Only if the phone had no signal, and sent it later")
    late_minutes = models.PositiveIntegerField(
        null=True, blank=True, help_text="How late they would arrive with every rest, as worked out when they answered")

    class Meta:
        ordering = ['asked_at', 'id']
        constraints = [
            models.UniqueConstraint(fields=['trip', 'driver'], condition=models.Q(is_current=True), name='one_offer_at_a_time'),
        ]

    @property
    def is_safety(self):
        return self.reason in self.SAFETY

    def __str__(self):
        return f"{self.driver}: {self.get_status_display()}"


class RestChoice(PlacedRecord):
    """
    What a driver decided about resting. The app advises and the driver decides, so this never stops anyone.
    driving_left_minutes is what the rules gave at that moment, so nobody has to argue about it later. See rest.py.
    """
    class Choice(models.TextChoices):
        REST = 'rest', 'Will rest'
        TIRED = 'tired', 'Is tired and will stop'
        KEEP = 'keep', 'Keeps driving'

    class Reason(models.TextChoices):
        FRESH = 'fresh', 'Still feels fresh'
        CO_DRIVER = 'co_driver', 'The co-driver takes over'
        NO_PLACE = 'no_place', 'No safe place to stop'
        DELAY = 'delay', 'Held up by traffic, weather or a border'
        EMERGENCY = 'emergency', 'Emergency'
        OTHER = 'other', 'Another reason'

    trip = models.ForeignKey(Trips, on_delete=models.CASCADE, related_name='rest_choices')
    driver = models.ForeignKey(Driver, on_delete=models.CASCADE, related_name='rest_choices')
    choice = models.CharField(max_length=10, choices=Choice.choices)
    reason = models.CharField(max_length=20, choices=Reason.choices, blank=True, help_text="Only for someone who keeps driving")
    stop_name = models.CharField(max_length=80, blank=True, help_text="Where they plan to rest")
    driving_left_minutes = models.PositiveIntegerField(null=True, blank=True, help_text="Empty if we don't have the country's rules")
    made_at = models.DateTimeField(default=now)
    sent_at = models.DateTimeField(null=True, blank=True, help_text="Only if the phone had no signal, and sent it later")
    phone_key = models.CharField(max_length=40, blank=True, editable=False)

    class Meta:
        ordering = ['made_at', 'id']

    def __str__(self):
        return f"{self.driver}: {self.get_choice_display()}"


class TripPaper(models.Model):
    """
    What the office said about one paper for one trip. The papers themselves come from border_rules.py, so there is
    only a row once someone answers, or adds a paper of their own.
    """
    class Status(models.TextChoices):
        READY = 'ready', 'Ready'
        MISSING = 'missing', 'Missing'
        NOT_NEEDED = 'not_needed', 'Not needed'

    trip = models.ForeignKey(Trips, on_delete=models.CASCADE, related_name='papers')
    # The paper, and whose it is, like licence@driver12. Another driver or truck needs its own papers.
    key = models.CharField(max_length=80)
    name = models.CharField(max_length=100, blank=True, help_text="Only for a paper the office added itself")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.MISSING)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['id']
        constraints = [
            models.UniqueConstraint(fields=['trip', 'key'], name='each_paper_once'),
        ]

    def __str__(self):
        return f"Trip {self.trip_id}: {self.name or self.key} {self.get_status_display().lower()}"


class FillUp(PlacedRecord):
    """Fuel put into a truck. Always stored in litres and km (see fuel.py)."""
    # Kept separately from the trip's truck, which could be swapped later
    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT, related_name='fill_ups')
    trip = models.ForeignKey(Trips, on_delete=models.SET_NULL, null=True, blank=True, related_name='fill_ups')
    driver = models.ForeignKey(Driver, on_delete=models.SET_NULL, null=True, blank=True, related_name='fill_ups')
    filled_at = models.DateTimeField(default=now)
    sent_at = models.DateTimeField(null=True, blank=True, help_text="Only if the phone had no signal, and sent it later")
    phone_key = models.CharField(max_length=40, blank=True, editable=False)  # so nothing is saved twice when the phone sends it again
    litres = models.DecimalField(max_digits=8, decimal_places=3, validators=[MinValueValidator(Decimal('0.001'))])
    odometer_km = models.DecimalField(max_digits=9, decimal_places=1, validators=[MinValueValidator(0)])
    cost = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    currency = models.CharField(max_length=3, help_text="Like USD, EUR or KES")
    full_tank = models.BooleanField(default=True, help_text="Consumption is measured between full tanks")
    # For the checks in pumps.py
    arrived_at = models.DateTimeField(null=True, blank=True, help_text="When the driver said they had stopped for fuel")
    arrived_location = models.PointField(srid=4326, null=True, blank=True)
    receipt_number = models.CharField(max_length=40, blank=True)
    checked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    checked_at = models.DateTimeField(null=True, blank=True)
    check_note = models.CharField(max_length=300, blank=True, help_text="What the office found out")

    class Meta:
        ordering = ['odometer_km', 'id']
        verbose_name = 'fuel fill-up'

    def __str__(self):
        return f"{self.litres} litres at {self.odometer_km} km"


class FuelReceipt(models.Model):
    """
    A photo of the paper for one fill-up. It can't be replaced or removed, so it can be trusted.
    It is kept in the database, so it is private and in every backup. Read it with defer('photo') where only the rest is needed.
    """
    fill_up = models.ForeignKey(FillUp, on_delete=models.CASCADE, related_name='receipts')
    photo = models.BinaryField()
    fingerprint = models.CharField(max_length=64, db_index=True, help_text="The same for the same photo")
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f"Receipt {self.id}"


class Expense(PlacedRecord):
    """Money spent on a trip, other than fuel."""
    class Kind(models.TextChoices):
        TOLL = 'toll', 'Toll'
        BORDER = 'border', 'Border or customs fee'
        PARKING = 'parking', 'Parking'
        REPAIR = 'repair', 'Repair'
        ALLOWANCE = 'allowance', 'Driver allowance'
        OTHER = 'other', 'Other'

    trip = models.ForeignKey(Trips, on_delete=models.CASCADE, related_name='expenses')
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    kind = models.CharField(max_length=20, choices=Kind.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    currency = models.CharField(max_length=3, help_text="Like USD, EUR or KES")
    spent_at = models.DateTimeField(default=now)
    sent_at = models.DateTimeField(null=True, blank=True, help_text="Only if the phone had no signal, and sent it later")
    phone_key = models.CharField(max_length=40, blank=True, editable=False)  # so nothing is saved twice when the phone sends it again
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ['spent_at', 'id']

    def __str__(self):
        return f"{self.get_kind_display()}: {self.amount} {self.currency}"


class Repair(models.Model):
    """One visit to the workshop: a service, a repair, or both."""
    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name='repairs')
    done_on = models.DateField()
    odometer_km = models.DecimalField(max_digits=9, decimal_places=1, null=True, blank=True, validators=[MinValueValidator(0)])
    work = models.CharField(max_length=300, help_text="What was done")
    workshop = models.CharField(max_length=100, blank=True)
    cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    currency = models.CharField(max_length=3, blank=True, help_text="Like USD, EUR or KES")
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-done_on', '-id']

    def __str__(self):
        return f"{self.vehicle}: {self.work}"


class ServicePlan(models.Model):
    """
    Something a truck needs again and again, after a distance, a time, or whichever comes first. When it was last done is
    the newest repair linked to it, or the start typed here, so removing a wrong repair also corrects the plan.
    """
    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name='service_plans')
    name = models.CharField(max_length=60)
    every_km = models.DecimalField(max_digits=8, decimal_places=1, null=True, blank=True, validators=[MinValueValidator(100)])
    every_months = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(120)])
    starts_on = models.DateField(help_text="When it was last done before this plan was made")
    start_km = models.DecimalField(max_digits=9, decimal_places=1, null=True, blank=True, validators=[MinValueValidator(0)])
    repairs = models.ManyToManyField(Repair, related_name='plans', blank=True)

    class Meta:
        ordering = ['name', 'id']
        constraints = [
            models.UniqueConstraint(fields=['vehicle', 'name'], name='one_plan_per_name'),
        ]

    def __str__(self):
        return f"{self.vehicle}: {self.name}"


class TruckProblem(PlacedRecord):
    """
    Something wrong with a truck. One that is not safe keeps the truck off new trips until the office closes it, with
    a repair or with what was found instead. What the driver said is never changed (see truck_care.py).
    """
    class Part(models.TextChoices):
        BRAKES = 'brakes', 'Brakes'
        TYRES = 'tyres', 'Tyres or wheels'
        LIGHTS = 'lights', 'Lights'
        STEERING = 'steering', 'Steering'
        ENGINE = 'engine', 'Engine or a leak'
        GEARS = 'gears', 'Clutch or gears'
        ELECTRICS = 'electrics', 'Battery or electrics'
        TRAILER = 'trailer', 'Trailer or coupling'
        BODY = 'body', 'Mirrors, doors or body'
        OTHER = 'other', 'Something else'

    class Safety(models.TextChoices):
        SAFE = 'safe', 'Safe to drive, but needs a repair'
        UNSURE = 'unsure', 'Not sure, someone should check it'
        UNSAFE = 'unsafe', 'Not safe, or it does not move'

    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name='problems')
    trip = models.ForeignKey(Trips, on_delete=models.SET_NULL, null=True, blank=True, related_name='truck_problems')
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='truck_problems')
    part = models.CharField(max_length=20, choices=Part.choices)
    safety = models.CharField(max_length=20, choices=Safety.choices, help_text="What the person who reported it said")
    note = models.CharField(max_length=300, blank=True)
    reported_at = models.DateTimeField(default=now)
    sent_at = models.DateTimeField(null=True, blank=True, help_text="Only if the phone had no signal, and sent it later")
    phone_key = models.CharField(max_length=40, blank=True, editable=False)
    # The office can always be more careful than the driver, never less without closing it
    held_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    held_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    closed_at = models.DateTimeField(null=True, blank=True)
    repair = models.ForeignKey(Repair, on_delete=models.SET_NULL, null=True, blank=True, related_name='problems')
    outcome = models.CharField(max_length=300, blank=True, help_text="What was found, when it needed no repair")

    class Meta:
        ordering = ['-reported_at', '-id']

    @property
    def is_unsafe(self):
        return self.safety == self.Safety.UNSAFE or self.held_at is not None

    def __str__(self):
        return f"{self.vehicle}: {self.get_part_display()}"


def today():
    return localdate()


class Invoice(models.Model):
    """
    A bill for one trip. Everything on it is a copy, so later changes to the trip or client never alter it.
    A wrong one is cancelled and replaced, never edited or deleted, so the numbers have no gaps.
    """
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name='invoices')
    trip = models.ForeignKey(Trips, on_delete=models.PROTECT, related_name='invoices')
    client = models.ForeignKey(
        Client, on_delete=models.SET_NULL, null=True, blank=True, related_name='invoices', help_text="To see how they pay. The words on the invoice are copies.")
    number = models.PositiveIntegerField(help_text="Counts up from 1 in each company")
    issued_on = models.DateField(default=today)
    due_on = models.DateField()
    paid_on = models.DateField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    client_name = models.CharField(max_length=100)
    client_contact = models.CharField(max_length=100, blank=True)
    client_email = models.EmailField(blank=True)
    description = models.CharField(max_length=500)
    currency = models.CharField(max_length=3)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    waiting_minutes = models.PositiveIntegerField(default=0)
    waiting_rate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    waiting_fee = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    fuel_surcharge = models.DecimalField(max_digits=14, decimal_places=2, default=0, help_text="Below zero when diesel got cheaper")
    fuel_note = models.CharField(max_length=400, blank=True, help_text="How it was worked out, so the client can check it")
    tax_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    notes = models.TextField(max_length=1000, blank=True, help_text="How to pay, tax number and so on")

    class Meta:
        ordering = ['-number']
        constraints = [
            models.UniqueConstraint(fields=['company', 'number'], name='invoice_number_once'),
            models.UniqueConstraint(fields=['trip'], condition=models.Q(cancelled_at=None), name='one_active_invoice_per_trip'),
        ]

    @property
    def name(self):
        return f'INV-{self.number:04d}'

    @property
    def subtotal(self):
        return self.price + self.waiting_fee + self.fuel_surcharge

    @property
    def tax(self):
        return (self.subtotal * self.tax_percent / 100).quantize(Decimal('0.01'), ROUND_HALF_UP)

    @property
    def total(self):
        return self.subtotal + self.tax

    @property
    def said(self):
        """What the client last said about it through its link: right, question, answered, or nothing yet"""
        last = next(reversed(self.answers.all()), None)
        if not last:
            return ''
        return 'right' if last.kind == InvoiceAnswer.Kind.RIGHT else 'answered' if last.closed_at else 'question'

    def __str__(self):
        return f"{self.name}, {self.company}"


def new_code():
    return secrets.token_urlsafe(24)


class InvoiceLink(models.Model):
    """A private link that shows a client one invoice and its proof, without an account (see bills.py)."""
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='links')
    code = models.CharField(max_length=64, unique=True, default=new_code, editable=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    opened_at = models.DateTimeField(null=True, blank=True, help_text="The first time someone opened it")
    ended_at = models.DateTimeField(null=True, blank=True, help_text="When it was switched off")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['invoice'], condition=models.Q(ended_at=None), name='one_active_link_per_invoice'),
        ]

    def __str__(self):
        return f"{self.invoice}"


class InvoiceAnswer(models.Model):
    """What someone with the link said about an invoice, and the owner's reply. Kept as it is, as the record of who said what."""
    class Kind(models.TextChoices):
        RIGHT = 'right', 'This looks right'
        WRONG = 'wrong', 'Something is wrong'

    class About(models.TextChoices):
        PRICE = 'price', 'The price'
        WAITING = 'waiting', 'The waiting time'
        FUEL = 'fuel', 'The fuel surcharge'
        DELIVERY = 'delivery', 'The delivery'
        DETAILS = 'details', 'Our details, or an order number'
        PAID = 'paid', 'We have already paid'
        OTHER = 'other', 'Something else'

    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='answers')
    kind = models.CharField(max_length=10, choices=Kind.choices)
    about = models.CharField(max_length=10, choices=About.choices, blank=True, help_text="Only when something is wrong")
    name = models.CharField(max_length=100, help_text="As typed by the sender, not checked")
    note = models.TextField(max_length=1000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    reply = models.TextField(max_length=2000, blank=True)
    replied_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    closed_at = models.DateTimeField(null=True, blank=True, help_text="When the owner replied, or the client agreed after all")

    class Meta:
        ordering = ['created_at', 'id']
        constraints = [
            models.UniqueConstraint(
                fields=['invoice'], condition=models.Q(kind='wrong', closed_at=None), name='one_open_question_per_invoice'),
        ]

    def __str__(self):
        return f"{self.invoice}: {self.get_kind_display()}"


class StatementLink(models.Model):
    """A private link that shows a client their statement for one month, without an account (see statements.py)."""
    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name='statement_links')
    month = models.DateField(help_text="The first day of the month")
    code = models.CharField(max_length=64, unique=True, default=new_code, editable=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    opened_at = models.DateTimeField(null=True, blank=True, help_text="The first time someone opened it")
    ended_at = models.DateTimeField(null=True, blank=True, help_text="When it was switched off")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['client', 'month'], condition=models.Q(ended_at=None), name='one_active_link_per_statement'),
        ]

    def __str__(self):
        return f"{self.client}, {self.month:%B %Y}"


class Suggestion(models.Model):
    """
    One thing the Operations Agent found and the fix it prepared (see agent.py), with what a person decided.
    Once decided it is kept as it was, as the record of who approved what.
    """
    class Action(models.TextChoices):
        MESSAGE = 'message', 'Message to send'
        REPLY = 'reply', 'Answer a question about an invoice'
        CLOSE_TRIP = 'close_trip', 'Complete the trip'
        SWAP_TRUCK = 'swap_truck', 'Change the truck'
        INVOICE = 'invoice', 'Make the invoice'
        OFFER = 'offer', 'Offer the trip to another driver'
        FOLLOW = 'follow', 'Follow the records for a usual figure'
        REGULAR = 'regular', 'Create the regular trip'
        CHECK = 'check', 'Look at it'

    class Status(models.TextChoices):
        OPEN = 'open', 'To decide'
        APPROVED = 'approved', 'Approved'
        DISMISSED = 'dismissed', 'Dismissed'
        SETTLED = 'settled', 'Went away by itself'

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='suggestions')
    key = models.CharField(max_length=150, help_text="What it is about, like delivered:12")
    # Deleting a trip must not delete the record of what was approved on it
    trip = models.ForeignKey(Trips, on_delete=models.SET_NULL, null=True, blank=True, related_name='suggestions')
    owner_only = models.BooleanField(default=False, help_text="About money, so dispatchers can't see it")
    title = models.CharField(max_length=500)
    reason = models.TextField()
    action = models.CharField(max_length=20, choices=Action.choices)
    link = models.CharField(max_length=100, blank=True)
    message = models.TextField(blank=True, help_text="As approved, which may differ from what the agent wrote")
    offer = models.JSONField(default=dict, blank=True, help_text="Who the message is for, or exactly what Approve does")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    created_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    decided_at = models.DateTimeField(null=True, blank=True)
    result = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ['-created_at', '-id']
        constraints = [
            models.UniqueConstraint(fields=['company', 'key'], name='suggest_once'),
        ]

    def __str__(self):
        return self.title


class ClientLink(models.Model):
    """
    A private link for someone without an account (see portal.py).
    With a trip, it lets them follow that trip. Without one, it is the company's form for asking for a truck.
    """
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='client_links')
    trip = models.ForeignKey(Trips, on_delete=models.CASCADE, null=True, blank=True, related_name='client_links')
    # Kept as it is, unlike an invite, so the office can copy the link again. It only opens what is in this database anyway.
    code = models.CharField(max_length=64, unique=True, default=new_code, editable=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True, help_text="When it was switched off")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['trip'], condition=models.Q(ended_at=None, trip__isnull=False), name='one_active_link_per_trip'),
            models.UniqueConstraint(
                fields=['company'], condition=models.Q(ended_at=None, trip=None), name='one_active_request_link'),
        ]

    def __str__(self):
        return f"{self.company}: {f'trip {self.trip_id}' if self.trip_id else 'load requests'}"


class LoadRequest(models.Model):
    """Someone asking a company for a truck, through its link. Accepting it makes a trip."""
    class Status(models.TextChoices):
        OPEN = 'open', 'To answer'
        ACCEPTED = 'accepted', 'Accepted'
        DECLINED = 'declined', 'Declined'

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='load_requests')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    company_name = models.CharField(max_length=100, help_text="As typed by the sender, not checked")
    contact_person = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    # The names stay if the list of towns is ever imported again
    pickup_town = models.ForeignKey(City, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    pickup_name = models.CharField(max_length=200)
    drop_off_town = models.ForeignKey(City, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    drop_off_name = models.CharField(max_length=200)
    pickup_date = models.DateField()
    drop_off_date = models.DateField(null=True, blank=True)
    cargo = models.CharField(max_length=200)
    quantity = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    weight_kg = models.FloatField(null=True, blank=True, validators=[MinValueValidator(0)])
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # Chosen by the owner, without tax, and copied onto the trip. Only owners see it (see prices.py).
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    price_currency = models.CharField(max_length=3, blank=True)
    estimate = models.JSONField(default=dict, blank=True, help_text="The figures behind the price")
    trip = models.ForeignKey(Trips, on_delete=models.SET_NULL, null=True, blank=True, related_name='load_requests')
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f"{self.company_name}: {self.pickup_name} to {self.drop_off_name}"


class FuelPrice(models.Model):
    """An official price for a litre of diesel, with VAT. The same for every company (see pump_prices.py)."""
    country = models.CharField(max_length=2)
    town = models.CharField(max_length=100, blank=True, help_text="Only where each town has its own price")
    location = models.PointField(srid=4326, null=True, blank=True)
    starts_on = models.DateField()
    price = models.DecimalField(max_digits=12, decimal_places=4)
    currency = models.CharField(max_length=3)
    fetched_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['country', 'town', 'starts_on'], name='one_price_a_day'),
        ]

    def __str__(self):
        return f"{self.town or self.country} from {self.starts_on}: {self.currency} {self.price}"


class RegularTrip(models.Model):
    """The same trip on the same weekdays. The agent prepares each one and a person decides (see regular.py)."""
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='regular_trips')
    client = models.ForeignKey(Client, on_delete=models.SET_NULL, null=True, blank=True, related_name='regular_trips')
    # The names, places and time zones stay if the list of towns is ever imported again
    pickup_town = models.ForeignKey(City, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    pickup_name = models.CharField(max_length=200)
    pickup_location = models.PointField(srid=4326)
    pickup_zone = models.CharField(max_length=50, default='UTC')
    drop_off_town = models.ForeignKey(City, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    drop_off_name = models.CharField(max_length=200)
    drop_off_location = models.PointField(srid=4326)
    drop_off_zone = models.CharField(max_length=50, default='UTC')
    weekdays = models.JSONField(default=list, help_text="0 is Monday and 6 is Sunday")
    every_weeks = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(4)])
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)
    pickup_clock = models.TimeField(help_text="On the clock in the pickup town")
    drop_off_days = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(14)], help_text="Days after the pickup")
    drop_off_clock = models.TimeField(help_text="On the clock in the drop-off town")
    # Asked first. Someone else is suggested when they are not free.
    driver = models.ForeignKey(Driver, on_delete=models.SET_NULL, null=True, blank=True, related_name='regular_trips')
    vehicle = models.ForeignKey(Vehicle, on_delete=models.SET_NULL, null=True, blank=True, related_name='regular_trips')
    cargo = models.CharField(max_length=200, blank=True)
    quantity = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    weight_kg = models.FloatField(null=True, blank=True, validators=[MinValueValidator(0)])
    notes = models.TextField(blank=True)
    # For each trip, without tax, and copied onto it. Only owners see it.
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    price_currency = models.CharField(max_length=3, blank=True)
    priced_on = models.DateField(null=True, blank=True, editable=False, help_text="To tell when fuel has gone up since")
    prepare_days = models.PositiveSmallIntegerField(default=5, validators=[MinValueValidator(1), MaxValueValidator(14)])
    ask_driver = models.BooleanField(default=True)
    is_paused = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.pickup_name} to {self.drop_off_name}"


class RegularTripDay(models.Model):
    """One day of a regular trip that was dealt with. Without a trip it was skipped."""
    regular = models.ForeignKey(RegularTrip, on_delete=models.CASCADE, related_name='days')
    day = models.DateField()
    trip = models.ForeignKey(Trips, on_delete=models.SET_NULL, null=True, blank=True, related_name='regular_days')
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    decided_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['day']
        constraints = [
            models.UniqueConstraint(fields=['regular', 'day'], name='plan_each_day_once'),
        ]

    def __str__(self):
        return f"{self.regular} on {self.day}"


class Notification(models.Model):
    """
    Remembers that one person was told about one thing, and whether they have read it.
    What it says is worked out fresh each time (see notifications.py), so it can never be out of date.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications')
    key = models.CharField(max_length=150, help_text="What it is about, like late:12:2026-02-05T08:00")
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['user', 'key'], name='notify_once'),
        ]

    def __str__(self):
        return f"{self.key} for {self.user}"
