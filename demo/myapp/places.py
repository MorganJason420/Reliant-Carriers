from cities.models import City
from django.contrib.gis.db.models.functions import Distance


def nearest_place(point):
    """Name of the closest city or town, or None if there is none nearby."""
    # 0.5 degrees is about 55 km. The limit lets PostGIS use its map index
    # instead of measuring the distance to every city in the world.
    return (
        City.objects.filter(location__dwithin=(point, 0.5))
        .order_by(Distance('location', point))
        .values_list('name', flat=True)
        .first()
    )
