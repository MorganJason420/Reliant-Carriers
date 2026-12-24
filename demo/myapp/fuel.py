"""
Units and fuel sums. The database always holds litres and kilometres, so trucks from different
countries can be compared. Drivers see and type the units used where the truck is registered.
Trip distances are the exception: they are stored in miles, and shown in the units of the company's country.
"""
from collections import namedtuple
from decimal import Decimal

from django.db.models import Sum

KM_PER_MILE = Decimal('1.609344')
LITRES_PER_US_GALLON = Decimal('3.785411784')
LITRES_PER_UK_GALLON = Decimal('4.54609')

Units = namedtuple('Units', 'volume litres distance km consumption')
METRIC = Units('litres', Decimal(1), 'km', Decimal(1), 'litres per 100 km')
UNITS = {
    'US': Units('US gallons', LITRES_PER_US_GALLON, 'miles', KM_PER_MILE, 'miles per US gallon'),
    # Britain sells fuel in litres but drives in miles, and talks about miles per (bigger) gallon
    'GB': Units('litres', Decimal(1), 'miles', KM_PER_MILE, 'miles per UK gallon'),
}


def units_for(vehicle):
    return UNITS.get(vehicle.registration_country.code, METRIC) if vehicle else METRIC


def distance_unit(company):
    return UNITS.get(company.country.code, METRIC).distance if company.country else METRIC.distance


def show_miles(miles, unit):
    return round(miles if unit == 'miles' else miles * float(KM_PER_MILE), 1)


def show_distance(trip):
    """The trip's distance in its company's unit, or None when nobody has filled it in."""
    miles = trip.estimated_distance_miles
    return None if miles is None else show_miles(miles, distance_unit(trip.company))


def to_miles(distance, company):
    return float(distance if distance_unit(company) == 'miles' else distance / KM_PER_MILE)


def consumption(trip, units):
    """
    Fuel used between two full tanks, or None if there aren't two yet.

    Filling to the top both times means the fuel added in between is the fuel burned.
    It starts from the truck's last full tank before this trip when there is one.
    """
    if not trip.vehicle:
        return None
    truck = trip.vehicle.fill_ups.order_by('odometer_km', 'id')
    mine = truck.filter(trip=trip)
    first, last_full = mine.first(), mine.filter(full_tank=True).last()
    if not last_full:
        return None
    start = (
        truck.filter(full_tank=True, odometer_km__lt=first.odometer_km).last()
        or mine.filter(full_tank=True).first()
    )
    km = last_full.odometer_km - start.odometer_km
    if km <= 0:
        return None
    litres = truck.filter(
        odometer_km__gt=start.odometer_km, odometer_km__lte=last_full.odometer_km,
    ).aggregate(total=Sum('litres'))['total']

    if units is METRIC:
        value = litres / km * 100
    else:
        gallon = LITRES_PER_US_GALLON if units.volume == 'US gallons' else LITRES_PER_UK_GALLON
        value = (km / KM_PER_MILE) / (litres / gallon)
    return {
        'value': round(float(value), 1),
        'unit': units.consumption,
        'distance': round(km / units.km),
    }
