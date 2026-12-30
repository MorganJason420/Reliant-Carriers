"""
Does the cargo still match? Compares what was planned, what a driver counted at the pickup, and what arrived.

It only compares what people counted, and never says who is to blame: a count can be wrong, and customs may open a seal.
At each stop the latest check counts, and older ones stay visible. A difference stays open until the office writes how it
ended. The pages are in cargo.py.
"""
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta

from .models import CargoCheck, Trips, TripStep

Stop = CargoCheck.Stop
LOOK_BACK = timedelta(days=60)


@dataclass
class Difference:
    """What did not match at one stop. check is the one that found it, and the one the office closes."""
    check: CargoCheck
    texts: list


def plain(seal):
    """"ab-123 456" and "AB123456" are the same seal."""
    return re.sub(r'[\W_]', '', seal).upper()


def latest(checks, stop):
    return next((check for check in reversed(checks) if check.stop == stop), None)


def seal_before(checks, moment=None):
    """The seal that should be on the truck: the last one written at the pickup or on the way."""
    pickup = latest(checks, Stop.PICKUP)
    later = [
        check for check in checks if check.stop == Stop.ON_WAY
        and (not pickup or check.checked_at >= pickup.checked_at) and (not moment or check.checked_at <= moment)]
    return later[-1].seal if later else pickup.seal if pickup else ''


def at_pickup(check):
    for line in check.lines:
        name, planned, counted, damaged = (line[key] for key in ('name', 'planned', 'counted', 'damaged'))
        if planned is not None and counted != planned:
            yield f'{name}: {planned:,} planned, but {counted:,} loaded.'
        if damaged:
            yield f'{name}: {damaged:,} already damaged at the pickup.'


def at_delivery(check, pickup, seal):
    loaded, seen = {line['name']: line for line in pickup.lines} if pickup else {}, set()
    for line in check.lines:
        name, counted, damaged = line['name'], line['counted'], line['damaged']
        seen.add(name)
        before = loaded.get(name)
        if before:
            if counted < before['counted']:
                yield f"{name}: {before['counted'] - counted:,} missing. {before['counted']:,} were loaded, and {counted:,} arrived."
            elif counted > before['counted']:
                yield f"{name}: {counted:,} arrived, but only {before['counted']:,} were counted at the pickup."
            if damaged > before['damaged']:
                yield f"{name}: {damaged - before['damaged']:,} damaged since the pickup."
            continue
        if pickup:
            yield f'{name}: {counted:,} arrived, but it was not counted at the pickup.'
        elif line['planned'] is not None and counted != line['planned']:
            yield f"{name}: {line['planned']:,} planned, and {counted:,} arrived. Nobody counted at the pickup."
        if damaged:
            yield f'{name}: {damaged:,} damaged at the delivery.'
    for name, before in loaded.items():
        if name not in seen and before['counted']:
            yield f"{name}: {before['counted']:,} were loaded, but it was not counted at the delivery."
    if seal and not check.seal:
        yield f'No seal was written down at the delivery. It was {seal} before.'
    elif seal and plain(seal) != plain(check.seal):
        yield f'The seal is different: {seal} before, and {check.seal} at the delivery.'


def differences(checks):
    """What does not match on one trip. checks are all of its checks, oldest first."""
    pickup, drop = latest(checks, Stop.PICKUP), latest(checks, Stop.DROP_OFF)
    found = []
    if pickup:
        found.append(Difference(pickup, list(at_pickup(pickup))))
    if drop:
        found.append(Difference(drop, list(at_delivery(drop, pickup, seal_before(checks, drop.checked_at)))))
    return [one for one in found if one.texts]


def delivered_step(trip):
    return next((step for step in trip.steps.all() if step.kind == TripStep.Kind.DELIVERED), None)


def is_signed(trip, check):
    """Whether the receiver signed after this count. None before the delivery."""
    step = delivered_step(trip)
    return step and bool(step.signature) and check.checked_at <= step.happened_at


def checked_trips(company, now, look_back=LOOK_BACK):
    """[(trip, its checks)] for every trip with a check in this time, the newest first."""
    recent = CargoCheck.objects.filter(trip__company=company, checked_at__gt=now - look_back).exclude(trip__status=Trips.Status.CANCELLED)
    checks = defaultdict(list)
    for check in CargoCheck.objects.filter(trip__in=recent.values('trip')).order_by('checked_at', 'id'):
        checks[check.trip_id].append(check)
    trips = company.trips.filter(id__in=checks).select_related('client', 'vehicle', 'driver', 'company').prefetch_related('steps')
    return sorted(((trip, checks[trip.id]) for trip in trips), key=lambda one: one[1][-1].checked_at, reverse=True)


def open_differences(company, now):
    """[(trip, Difference)] nobody has closed yet."""
    return [(trip, one) for trip, checks in checked_trips(company, now) for one in differences(checks) if not one.check.settled_at]
