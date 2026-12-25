"""
When a truck should arrive, for the client who follows it, the office and the agent.

It counts the road that is left, the rests the driver's rules ask for, loading that is not finished, and the usual time
at each border still ahead. It starts from what the driver last recorded, because there is no live tracking yet. When
that is too old, or does not add up, it says so. A wrong time is worse for a client than no time.

Clients see the answer through their link, so nothing here may say anything about the driver or their hours.
"""
from datetime import datetime, timedelta, timezone as clock_zone
from itertools import pairwise

from .border_rules import EUROPE as OPEN_BORDERS
from .borders import route_of, usual_waits
from .dashboard import last_seen
from .hours import DRIVING, periods_of, rules_for, time_in
from .maps import progress
from .matcher import LOADING, NEVER, is_delivered, minutes_for, on_paper
from .models import DutyChange, Trips, TripStep
from .rest import at_the_wheel, country_of, speed_in, way_of
from .sites import usual_loading

Kind = TripStep.Kind
TOO_OLD = timedelta(hours=14)  # longer than a night's rest without any record
LONG_DRIVE = timedelta(hours=10)  # nobody drives this long in one go, so they forgot to record a stop
PAST_THE_END = timedelta(hours=1)  # of driving more than the road is long, before the numbers stop making sense
ALMOST = timedelta(minutes=15)  # what is left of loading, or of a border, that already took its usual time
PACES = (1, 1.1, 0.9)  # the usual speed, a little faster and a little slower
LEAST_MARGIN = timedelta(minutes=15)
WIDE = timedelta(hours=6)  # between the fast and the slow time. A night's rest may or may not be needed.
LATE = 30  # minutes after the planned time before anyone is told
KNOWN_BORDER = 3  # crossings before the usual time there means anything
STEP = 5 * 60  # seconds. A time to the minute would promise too much.


def rounded(time):
    return datetime.fromtimestamp(round(time.timestamp() / STEP) * STEP, clock_zone.utc)


def loading_left(trip, latest, now):
    """How long a truck still at its pickup needs, or None once it has left."""
    steps = {step.kind: step.happened_at for step in trip.steps.all()}
    if Kind.ARRIVED_PICKUP not in steps or any(kind not in (Kind.ARRIVED_PICKUP, Kind.LOADED) for kind in steps):
        return None
    if latest and latest.status in DRIVING and latest.started_at > max(steps.values()):
        return None  # already driving, and forgot to press "left"
    if Kind.LOADED in steps:
        return ALMOST
    usual = usual_loading(trip.company, trip.client_id, trip.pickup_location, now, trip.id) or LOADING
    return max(usual - (now - max(steps[Kind.ARRIVED_PICKUP], trip.pickup_time)), ALMOST)


def borders_left(trip, now):
    """(time at the borders still ahead, how many of those have no usual time yet)"""
    codes, crossings, _ = route_of(trip)
    pairs = [
        (pair, crossings[number] if number < len(crossings) else None) for number, pair in enumerate(pairwise(codes))
        if not set(pair) <= OPEN_BORDERS
    ]
    ahead = [(pair, crossing) for pair, crossing in pairs if not crossing or not crossing.left_at]
    if not ahead:
        return timedelta(0), 0
    usual, total, unknown = usual_waits(trip.company, now), timedelta(0), 0
    for pair, crossing in ahead:
        average, count = usual.get(pair, (None, 0))
        if count < KNOWN_BORDER:
            unknown += 1
            continue
        waited = now - crossing.arrived_at if crossing and crossing.arrived_at else timedelta(0)
        total += max(average - waited, ALMOST)
    return total, unknown


def work_out(trip, now):
    """([when it arrives at each of PACES], whether rests are counted, borders without a usual time), or None if nobody can say."""
    driver, latest = next(at_the_wheel(trip), (trip.driver, None))
    latest = latest or driver.duty_changes.last()
    if latest and (latest.trip_id != trip.id or latest.started_at > now):
        latest = None  # that was about other work
    seen_at = last_seen(trip)['at']
    if not seen_at:
        return None
    is_driving = latest is not None and latest.status in DRIVING
    if now - max(filter(None, [seen_at, latest and latest.started_at])) > (LONG_DRIVE if is_driving else TOO_OLD):
        return None
    road, _ = way_of(trip)
    left = progress(trip, road)[1] if road else None
    if left is None:
        return None

    code = country_of(trip)
    _, rules = rules_for(code)
    if trip.co_driver_id:
        rules = None  # two drivers take turns
    speed, loading, start = speed_in(code).usual, loading_left(trip, latest, now), now
    if loading is not None:
        left, periods = road['metres'], periods_of(driver, now)
        periods, start = [*periods, (DutyChange.Status.ON_DUTY, now, now + loading)], now + loading
    elif latest and (is_driving or latest.started_at >= seen_at):
        # The log is kept, so the driving since the last known place counts
        periods = periods_of(driver, now)
        left -= time_in(DRIVING, periods, seen_at).total_seconds() / 3600 * speed * 1000
        if left < -speed * 1000 * (PAST_THE_END / timedelta(hours=1)):
            return None
    else:
        # Only steps are pressed. Counting from now would move the arrival on every minute, so count from the step.
        start, periods = seen_at, []
    waits, unknown = borders_left(trip, now)
    arrivals = [on_paper(rules, periods, start, max(left, 0), speed * pace)[0] + waits for pace in PACES]
    if arrivals[0] < now - LEAST_MARGIN or max(arrivals) > now + NEVER / 2:
        return None  # it should have been there already, or it would take a month
    return [max(one, now) for one in arrivals], rules is not None or trip.co_driver_id is not None, unknown


def expect(trip, now):
    """
    What to tell people about the arrival. None when there is nothing to say: not started, delivered or cancelled.
    state is arrived, loading, on_way, or unknown when the last record is too old to say.
    """
    if trip.status != Trips.Status.IN_PROGRESS or is_delivered(trip):
        return None
    arrived = next((step for step in trip.steps.all() if step.kind == Kind.ARRIVED_DROP_OFF), None)
    if arrived:
        return {'state': 'arrived', 'at': arrived.happened_at}
    if trip.sos_alerts.filter(closed_at=None).exists():
        return {'state': 'unknown'}  # the driver needs help. The office decides what the client hears.
    found = work_out(trip, now)
    if not found:
        return {'state': 'unknown'}
    (arrival, fast, slow), counts_rests, unknown = found
    first, last = min(fast, arrival - LEAST_MARGIN), max(slow, arrival + LEAST_MARGIN)
    is_wide = last - first > WIDE
    # Nobody is told it is late while it may still be on time
    surely = first if is_wide else arrival
    kinds = {step.kind for step in trip.steps.all()}
    return {
        'state': 'loading' if kinds and kinds <= {Kind.ARRIVED_PICKUP, Kind.LOADED} else 'on_way',
        'at': rounded(arrival), 'from': max(rounded(first), now), 'to': rounded(last), 'is_wide': is_wide,
        'late_minutes': max(int((rounded(surely) - trip.drop_off_time).total_seconds() // 60), 0),
        'counts_rests': counts_rests, 'unknown_borders': unknown,
    }


def late_by(expected):
    """Minutes, or 0 when it is close enough to the plan or nobody knows."""
    late = (expected or {}).get('late_minutes', 0)
    return late if late >= LATE else 0
