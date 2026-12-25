"""
Live traffic for the map, from TomTom. It needs TOMTOM_KEY in .env: without one, the map has no traffic button.
The pictures come through here, so the key never reaches a browser and a day can never cost more than expected.
"""
import urllib.error
import urllib.request

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .permissions import InCompany

KEEP = 2 * 60  # seconds: traffic does not change faster, and people looking at the same road share one picture
DEEPEST = 18


def fetch(url):
    with urllib.request.urlopen(url, timeout=8) as answer:
        return answer.read()


@api_view(['GET'])
@permission_classes([InCompany])
def api_traffic(request, z, x, y):
    if not settings.TOMTOM_KEY or z > DEEPEST or max(x, y) >= 2 ** z:
        return Response({'detail': 'There is no traffic here.'}, status=404)
    name = f'traffic:{z}:{x}:{y}'
    picture = cache.get(name)
    if picture is None:
        today = f'traffic-used:{timezone.now():%Y-%m-%d}'
        cache.add(today, 0, 25 * 60 * 60)
        if cache.incr(today) > settings.TRAFFIC_DAILY_LIMIT:
            return Response({'detail': 'Traffic is used up for today.'}, status=503)
        try:
            picture = fetch(f'https://api.tomtom.com/traffic/map/4/tile/flow/relative0/{z}/{x}/{y}.png?key={settings.TOMTOM_KEY}')
        except (urllib.error.URLError, OSError):
            return Response({'detail': 'Traffic is not available right now.'}, status=503)
        cache.set(name, picture, KEEP)
    response = HttpResponse(picture, content_type='image/png')
    response['Cache-Control'] = f'private, max-age={KEEP}'
    return response
