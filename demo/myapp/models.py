from django.db import models
from django.contrib.gis.geos import Point
from django.contrib.gis.db import models
from cities.models import Country
from django.utils.timezone import now
from django.contrib.gis.db.models import Manager
from django.conf import settings

# Create your models here.
class Driver(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True)
    firstname = models.CharField(max_length=15)
    lastname = models.CharField(max_length=15)
    email = models.EmailField(max_length = 254)
    phone = models.CharField(max_length=15, null=True, blank=True)
    city = models.CharField(max_length=50, null=True, blank=True)
    state = models.CharField(max_length=50, null=True, blank=True)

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



class Trips(models.Model):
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
    country = models.ForeignKey(Countries, on_delete=models.CASCADE, related_name='trips', null=True, blank=True)

    def __str__(self):
        return f"Trip from ({self.pickup_location}) to ({self.drop_off_location})"
   

    class Meta:
        verbose_name_plural = "Trips"
        