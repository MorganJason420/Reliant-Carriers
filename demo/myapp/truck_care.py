"""
The rules for keeping trucks fit for the road: which are off the road, and when each service is due. The pages are in
maintenance.py.

A truck is off the road while it has an open problem that someone called unsafe. The app then leaves it out of new plans
and warns about old ones, but it cannot stop a truck: people decide. Nothing measures the truck, so the distance comes from
the odometer readings typed with fuel and repairs, and "around" dates assume it keeps driving as much as it did lately.
"""
import calendar
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from .fuel import units_for
from .models import FillUp, Repair, ServicePlan, Trips, TruckProblem

SOON = timedelta(days=21)
SOON_PART = Decimal('0.1')  # of the distance between two services
READ_BACK, ENOUGH_DAYS = timedelta(days=120), 14
FAR = 3650  # days. Further ahead is not worth a guess.
LOOK_AHEAD = 14  # days, for a day without a trip
CLOSED = (Trips.Status.COMPLETED, Trips.Status.CANCELLED)


def day(one):
    return f'{one.day} {one:%b %Y}'


# --- Problems ---

def unsafe():
    return Q(closed_at=None) & (Q(safety=TruckProblem.Safety.UNSAFE) | Q(held_at__isnull=False))


def open_problems(company):
    """The unsafe ones first, then the ones to check."""
    found = TruckProblem.objects.filter(vehicle__company=company, closed_at=None).select_related('vehicle', 'reported_by', 'trip').order_by('reported_at', 'id')
    return sorted(found, key=lambda one: (not one.is_unsafe, one.safety != TruckProblem.Safety.UNSURE))


def off_road(company):
    """{truck id: what is wrong with it}, for the trucks nobody should drive."""
    found = defaultdict(list)
    for truck, part in TruckProblem.objects.filter(unsafe(), vehicle__company=company).order_by('reported_at', 'id').values_list('vehicle', 'part'):
        name = TruckProblem.Part(part).label.lower()
        if name not in found[truck]:
            found[truck].append(name)
    return {truck: ', '.join(names) for truck, names in found.items()}


# --- Services ---

@dataclass
class Service:
    """Where one plan stands. status uses the words of the paper dates, so the same lamps work."""
    plan: ServicePlan
    last_on: date
    km_left: Decimal | None  # below zero when it is over
    due_on: date | None  # by time
    around: date | None  # by distance, as a guess
    status: str

    @property
    def first(self):
        """The day it is due, by whichever comes first."""
        return min(filter(None, (self.due_on, self.around)), default=None)


@dataclass
class Care:
    km: Decimal | None = None
    read_on: date | None = None
    per_day: Decimal | None = None
    services: list = field(default_factory=list)


def months_later(start, months):
    years, month = divmod(start.month - 1 + months, 12)
    year = start.year + years
    return date(year, month + 1, min(start.day, calendar.monthrange(year, month + 1)[1]))


def where_it_stands(plan, km, read_on, per_day, today):
    done = max(plan.repairs.all(), key=lambda one: (one.done_on, one.id), default=None)
    if done and done.done_on < plan.starts_on:
        done = None
    last_on, last_km = (done.done_on, done.odometer_km) if done else (plan.starts_on, plan.start_km)
    due_on = months_later(last_on, plan.every_months) if plan.every_months else None
    km_left = around = None
    if plan.every_km and last_km is not None:
        km_left = last_km + plan.every_km - max(km or 0, last_km)
        if km_left > 0 and per_day and km_left / per_day < FAR:
            around = read_on + timedelta(days=int(km_left / per_day))
    service = Service(plan, last_on, km_left, due_on, around, 'valid')
    if (due_on and due_on < today) or (km_left is not None and km_left <= 0):
        service.status = 'expired'
    elif (service.first and service.first <= today + SOON) or (km_left is not None and km_left <= plan.every_km * SOON_PART):
        service.status = 'expires_soon'
    return service


def look_after(trucks, today=None):
    """{truck id: Care} for these trucks, with a few questions to the database however many there are."""
    today, ids = today or timezone.localdate(), [truck.id for truck in trucks]
    readings = defaultdict(list)
    fills = FillUp.objects.filter(vehicle__in=ids)
    # The highest reading, and the first of the last months. Together they say how much a truck drives.
    for found in (
        fills.order_by('vehicle', '-odometer_km').distinct('vehicle'),
        fills.filter(filled_at__date__gte=today - READ_BACK).order_by('vehicle', 'filled_at').distinct('vehicle'),
    ):
        for truck, at, km in found.values_list('vehicle', 'filled_at', 'odometer_km'):
            readings[truck].append((km, timezone.localdate(at)))
    for truck, on, km in Repair.objects.filter(vehicle__in=ids).exclude(odometer_km=None).values_list('vehicle', 'done_on', 'odometer_km'):
        readings[truck].append((km, on))
    plans = defaultdict(list)
    for plan in ServicePlan.objects.filter(vehicle__in=ids).prefetch_related('repairs'):
        plans[plan.vehicle_id].append(plan)
        if plan.start_km is not None:
            readings[plan.vehicle_id].append((plan.start_km, plan.starts_on))
    cared = {}
    for truck in ids:
        care = cared[truck] = Care()
        if readings[truck]:
            care.km, care.read_on = max(readings[truck])
            first_km, first_on = min((one for one in readings[truck] if one[1] >= today - READ_BACK), key=lambda one: (one[1], one[0]), default=(care.km, care.read_on))
            days = (care.read_on - first_on).days
            if days >= ENOUGH_DAYS and care.km > first_km:
                care.per_day = (care.km - first_km) / days
        care.services = [where_it_stands(plan, care.km, care.read_on, care.per_day, today) for plan in plans[truck]]
        care.services.sort(key=lambda one: (['expired', 'expires_soon', 'valid'].index(one.status), one.first or date.max, one.plan.id))
    return cared


def due_words(service, units, today=None):
    """Like "due in 1,200 km, around 14 Jan 2027". Says "over" only for what is certain."""
    today, parts = today or timezone.localdate(), []
    if service.km_left is not None:
        distance = round(abs(service.km_left) / units.km)
        if service.km_left <= 0:
            parts.append(f'{distance:,} {units.distance} over' if distance else 'due now')
        else:
            guess = '' if not service.around else ', probably reached by now' if service.around <= today else f', around {day(service.around)}'
            parts.append(f'due in {distance:,} {units.distance}{guess}')
    if service.due_on and service.due_on < today:
        parts.append(f'was due on {day(service.due_on)}')
    elif service.due_on and not (service.km_left is not None and service.km_left <= 0):  # the distance came first
        parts.append(f"{'at the latest' if parts else 'due'} on {day(service.due_on)}")
    if service.plan.every_km and service.km_left is None:
        parts.append('the odometer at the last service is missing')
    return ', '.join(parts)


def free_day(truck, now):
    """The first coming day without a trip for this truck, or None. A truck that is late could be back at any time."""
    trips = list(truck.trips.exclude(status__in=CLOSED).values_list('pickup_time', 'drop_off_time', 'status'))
    if any(status == Trips.Status.IN_PROGRESS and end < now for _, end, status in trips):
        return None
    for ahead in range(1, LOOK_AHEAD + 1):
        one = timezone.localdate(now) + timedelta(days=ahead)
        if not any(timezone.localdate(start) <= one <= timezone.localdate(end) for start, end, _ in trips):
            return one
    return None


def warnings_for(truck, last_day):
    """For a trip that this truck is planned on."""
    problems = truck.problems.filter(closed_at=None).order_by('reported_at', 'id')
    warnings, name = [], truck.registration_number
    for problem in sorted(problems, key=lambda one: not one.is_unsafe):
        part = problem.get_part_display().lower()
        if problem.is_unsafe:
            warnings.append(f'{name} should not be driven: {part} reported as not safe.')
        elif problem.safety == TruckProblem.Safety.UNSURE:
            warnings.append(f'{name} should be checked first: {part}.')
        else:
            warnings.append(f'{name} has an open problem: {part}.')
    for service in look_after([truck])[truck.id].services:
        if service.status == 'expired' or (service.first and service.first <= last_day):
            warnings.append(f'{name} needs a service: {service.plan.name}, {due_words(service, units_for(truck))}.')
    return warnings
