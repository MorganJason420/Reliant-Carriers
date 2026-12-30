"""The home pages: the control room for owners and dispatchers, and the cab for drivers."""
from datetime import timedelta, timezone as utc_zone

from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncWeek
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from .documents import owner_of, running_out
from .fuel import METRIC, UNITS, show_miles
from .hours import hours_left
from .models import Driver, FillUp, Membership, Trips, TripStep
from .office import DOCUMENTS, OfficeTripLineSerializer, company_of, person_name
from .permissions import InCompany, IsOffice
from .serializers import EXPIRES_SOON_DAYS, ExpiryField, TripSerializer, show_trip_distance
from .steps import stage
from .truck_care import off_road
from .views import trips_for

STARTING_SOON = timedelta(days=7)
HOME_PAGE_LIMIT = 50  # of each kind, so the home page stays quick for big companies
WEEKS = 8
MONTH = timedelta(days=30)


def last_seen(trip):
    """Where a driver last recorded their duty, a step or a border on this trip. There is no live tracking yet."""
    change = trip.duty_changes.exclude(location=None).last()
    seen = [(change.started_at, change)] if change else []
    seen += [(step.happened_at, step) for step in trip.steps.all() if step.location]
    seen += [(one.left_at or one.arrived_at, one) for one in trip.crossings.exclude(location=None)]
    if seen:
        time, record = max(seen, key=lambda one: one[0])
        point, place = record.location, record.place
    else:
        point, place, time = trip.current_location, '', None
    return {'lat': point.y, 'lng': point.x, 'place': place, 'at': time}


def is_late(trip, now):
    """Past its next planned time. A delivered trip only waits for the office to close it."""
    if trip.status == Trips.Status.PLANNED:
        return trip.pickup_time < now
    return trip.drop_off_time < now and not any(step.kind == TripStep.Kind.DELIVERED for step in trip.steps.all())


def papers_running_out(company):
    """Truck papers, licences and saved documents that have expired or soon will, the most urgent first."""
    last_day = timezone.localdate() + timedelta(days=EXPIRES_SOON_DAYS)
    papers = []
    for name, label in DOCUMENTS.items():
        trucks = company.vehicles.filter(**{f'{name}__lte': last_day})
        papers += [(getattr(truck, name), truck.registration_number, label, 'fleet', truck.id) for truck in trucks]
    drivers = company.drivers.filter(licence_expiry__lte=last_day).exclude(user__is_active=False)
    papers += [(driver.licence_expiry, person_name(driver), 'licence', 'drivers', driver.id) for driver in drivers]
    papers += [(one.expires_on, owner_of(one)[2], one.name or one.get_kind_display().lower(), 'documents', one.id) for one in running_out(company, last_day)]
    return [
        {'id': record_id, 'name': name, 'document': label, 'page': page, 'expiry': ExpiryField().to_representation(expiry)}
        for expiry, name, label, page, record_id in sorted(papers)
    ]


def duty_now(driver, vehicle, now):
    """What a driver last recorded, and how long they may still drive. None before their first record."""
    latest = driver.duty_changes.last()
    if not latest:
        return None
    hours = hours_left(driver, vehicle.registration_country.code, now) if vehicle else None
    return {
        'status': latest.status, 'since': latest.started_at,
        'driving_left_minutes': hours and hours['driving_left_minutes'],
    }


def yard(company):
    """Every truck in its bay: the ones that can't go first, then those on the road, then the rest."""
    today = timezone.localdate()
    on_trips = dict(company.trips.filter(
        status=Trips.Status.IN_PROGRESS,
    ).exclude(vehicle=None).values_list('vehicle_id', 'id'))
    broken = off_road(company)
    bays = [
        {
            'id': truck.id, 'registration_number': truck.registration_number, 'name': f'{truck.make} {truck.model}',
            'trip_id': on_trips.get(truck.id), 'off_road': broken.get(truck.id, ''),
            'expired': [label for name, label in DOCUMENTS.items() if getattr(truck, name) and getattr(truck, name) < today],
        }
        for truck in company.vehicles.order_by('registration_number')
    ]
    return sorted(bays, key=lambda bay: (not bay['off_road'], not bay['expired'], not bay['trip_id']))


def business(company, now):
    """How the company is doing, for its owners."""
    units = UNITS.get(company.country.code, METRIC) if company.country else METRIC
    monday = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    first = monday - timedelta(weeks=WEEKS - 1)
    done = company.trips.filter(status=Trips.Status.COMPLETED)
    # Trips have no "finished at" yet, so they count in the week of their planned drop-off
    by_week = dict(done.filter(drop_off_time__gte=first, drop_off_time__lt=monday + timedelta(weeks=1)).annotate(
        week=TruncWeek('drop_off_time', tzinfo=utc_zone.utc),
    ).order_by().values_list('week').annotate(Count('id')))
    weeks = [first + timedelta(weeks=number) for number in range(WEEKS)]

    fuel = FillUp.objects.filter(vehicle__company=company, filled_at__gt=now - 2 * MONTH, filled_at__lte=now)
    this_month, month_before = Q(filled_at__gt=now - MONTH), Q(filled_at__lte=now - MONTH)
    miles = done.filter(drop_off_time__gt=now - MONTH, drop_off_time__lte=now).aggregate(
        total=Sum('estimated_distance_miles'))['total']
    litres = fuel.filter(this_month).aggregate(total=Sum('litres'))['total'] or 0
    return {
        'weeks': [{'start': week.date(), 'trips': by_week.get(week, 0)} for week in weeks],
        'distance': {'value': round(show_miles(miles or 0, units.distance)), 'unit': units.distance},
        'fuel': {'value': round(float(litres / units.litres)), 'unit': units.volume},
        # Never added together across currencies
        'fuel_costs': list(fuel.order_by('currency').values('currency').annotate(
            this_month=Sum('cost', filter=this_month, default=0), before=Sum('cost', filter=month_before, default=0),
        )),
    }


@api_view(['GET'])
@permission_classes([IsOffice])
def api_overview(request):
    """The control room: what is happening now, and what needs attention."""
    company, now = company_of(request), timezone.now()
    trips = company.trips.select_related('vehicle__registration_country', 'driver', 'client')
    on_road = trips.filter(status=Trips.Status.IN_PROGRESS).prefetch_related('steps').order_by('drop_off_time')
    late = on_road.filter(drop_off_time__lt=now).exclude(steps__kind=TripStep.Kind.DELIVERED)
    # Also finds planned trips whose pickup time has already passed
    starting = trips.filter(status=Trips.Status.PLANNED, pickup_time__lte=now + STARTING_SOON).order_by('pickup_time')
    papers, bays = papers_running_out(company), yard(company)
    return Response({
        'on_road': [
            {
                **OfficeTripLineSerializer(trip).data, 'is_late': is_late(trip, now),
                'stage': stage(trip, now), 'last_seen': last_seen(trip), 'duty': duty_now(trip.driver, trip.vehicle, now),
            }
            for trip in on_road[:HOME_PAGE_LIMIT]
        ],
        'starting_soon': [
            {**OfficeTripLineSerializer(trip).data, 'is_late': trip.pickup_time < now}
            for trip in starting[:HOME_PAGE_LIMIT]
        ],
        'papers': papers[:HOME_PAGE_LIMIT],
        'yard': bays[:HOME_PAGE_LIMIT],
        # The real totals, even when the lists above are cut short
        'counts': {
            'on_road': on_road.count(), 'starting_soon': starting.count(), 'papers': len(papers), 'trucks': len(bays),
            'late': late.count() + starting.filter(pickup_time__lt=now).count(),
            'ready': sum(not bay['trip_id'] and not bay['expired'] and not bay['off_road'] for bay in bays),
        },
        # What a new company still has to add before its first trip
        'setup': {
            'truck': bool(bays), 'driver': company.drivers.exists(), 'client': company.clients.exists(),
            'trip': company.trips.exists(),
        },
        'business': business(company, now) if request.user.membership.is_owner else None,
    })


@api_view(['GET'])
@permission_classes([InCompany])
def api_cab(request):
    """The driver's own dashboard: their hours, their trip, and the papers they drive with."""
    if request.user.membership.role != Membership.Role.DRIVER:
        raise PermissionDenied('Only drivers have a cab.')
    now = timezone.now()
    me = Driver.objects.filter(user=request.user).first()
    if not me:  # accounts from before signup made a driver profile
        return Response({
            'now': now, 'has_profile': False, 'trip': None, 'upcoming': [], 'duty': None, 'hours': None,
            'country': None, 'recent_duty': [], 'lights': [], 'off_road': '',
        })

    trips = trips_for(request.user).select_related('vehicle__registration_country', 'client', 'company__country')
    on_road = trips.filter(status=Trips.Status.IN_PROGRESS).order_by('pickup_time', 'id')
    planned = trips.filter(status=Trips.Status.PLANNED).order_by('pickup_time', 'id')
    latest = me.duty_changes.last()
    # If two trips are in progress, the one the driver is recording duty on is the current one
    started = sorted(on_road[:4], key=lambda trip: latest is None or trip.id != latest.trip_id)
    mine = [*started, *planned[:4]][:4]
    trip = mine[0] if mine else None
    truck = trip and trip.vehicle

    # Enough for the last 7 days in any time zone, and what the driver was already doing when they began
    since = now - timedelta(days=8)
    before = me.duty_changes.filter(started_at__lt=since).last()
    changes = ([before] if before else []) + list(me.duty_changes.filter(started_at__gte=since, started_at__lte=now))
    ends = [change.started_at for change in changes[1:]] + [None]

    lights = [('Your licence', me.licence_expiry)]
    if truck:
        lights += [(f"Truck {label}", getattr(truck, name)) for name, label in DOCUMENTS.items()]
    return Response({
        'now': now,
        'has_profile': True,
        'trip': trip and {
            **TripSerializer(trip).data,
            'distance': show_trip_distance(trip),
            'client': trip.client and trip.client.company_name,
            'is_late': is_late(trip, now),
            'last_seen': last_seen(trip),
        },
        'upcoming': TripSerializer(mine[1:], many=True).data,
        'duty': latest and {
            'status': latest.status, 'since': latest.started_at,
            'is_this_trip': trip is not None and latest.trip_id == trip.id,
        },
        'country': truck and truck.registration_country.name,
        'hours': hours_left(me, truck.registration_country.code, now) if truck else None,
        'recent_duty': [
            {'id': change.id, 'status': change.status, 'started_at': change.started_at, 'ended_at': end}
            for change, end in zip(changes, ends)
        ],
        'off_road': off_road(truck.company).get(truck.id, '') if truck else '',
        'lights': [
            {'label': label, 'expiry': expiry and ExpiryField().to_representation(expiry)} for label, expiry in lights
        ],
    })
