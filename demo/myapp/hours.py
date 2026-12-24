"""
Works out how much longer a driver may drive, using only the duty changes recorded here.

These are the standard limits. Special allowances (split rests, the EU's 10-hour days and
shorter rests, bad-weather extensions) are left out, so the answer can be too low for a
driver who is using one, but not too high because of one.

USA:    https://www.fmcsa.dot.gov/regulations/hours-service/summary-hours-service-regulations
Europe: https://transport.ec.europa.eu/transport-modes/road/social-provisions/driving-time-and-rest-periods_en
Kenya:  Traffic Act (Cap. 403), section 66A

To add a country: write a function like usa() below, then add it to rules_for().
"""
from datetime import timedelta

from .models import DutyChange

Status = DutyChange.Status
REST = {Status.OFF_DUTY, Status.SLEEPER}
DRIVING = {Status.DRIVING}
WORKING = {Status.DRIVING, Status.ON_DUTY}

# The furthest back any rule looks: the EU's two calendar weeks
HISTORY = timedelta(days=14)

# The EU, countries that follow its rules, and the UK, which kept the same limits
EUROPE = set(
    'AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE '
    'IS LI NO CH GB'.split()
)


def hours(number):
    return timedelta(hours=number)


def make_periods(changes, now):
    """Turns duty changes, oldest first, into (status, start, end). Each lasts until the next."""
    changes = list(changes)
    ends = [change.started_at for change in changes[1:]] + [now]
    return [(change.status, change.started_at, end) for change, end in zip(changes, ends)]


def time_in(statuses, periods, since):
    """Total time in these statuses after a moment."""
    return sum(
        (end - max(start, since) for status, start, end in periods if status in statuses and end > since),
        timedelta(),
    )


def work_began(periods, rest_needed):
    """When work started after the last long enough rest, or None if the driver is rested now."""
    began, rested = None, timedelta()
    for status, start, end in periods:
        if status in REST:
            rested += end - start
        else:
            if began is None or rested >= rest_needed:
                began = start
            rested = timedelta()
    return None if rested >= rest_needed else began


def driving_since_break(periods, break_needed, break_statuses):
    driven, paused = timedelta(), timedelta()
    for status, start, end in periods:
        if status in break_statuses:
            paused += end - start
            if paused >= break_needed:
                driven = timedelta()
        else:
            paused = timedelta()
            if status in DRIVING:
                driven += end - start
    return driven


def limit(label, allowed, used):
    left = max(allowed - used, timedelta())
    return {
        'label': label,
        'limit_minutes': int(allowed.total_seconds() // 60),
        'left_minutes': int(left.total_seconds() // 60),
    }


def usa(periods, now):
    """Trucks carrying goods, on the 70 hours in 8 days schedule."""
    shift = work_began(periods, hours(10)) or now
    # Counting back exactly 8 x 24 hours never misses time that counts in the 8 days
    cycle = max(work_began(periods, hours(34)) or now, now - timedelta(days=8))
    return [
        limit('Driving this shift', hours(11), time_in(DRIVING, periods, shift)),
        limit('14-hour shift', hours(14), now - shift),
        limit('Driving before a 30-minute break', hours(8), driving_since_break(
            periods, timedelta(minutes=30), REST | {Status.ON_DUTY})),
        limit('Work in 8 days', hours(70), time_in(WORKING, periods, cycle)),
    ]


def europe(periods, now):
    """Regulation (EC) 561/2006. Its weeks start on Monday at 00:00 UTC, as tachographs count them."""
    day = work_began(periods, hours(11)) or now
    monday = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=now.weekday())
    return [
        limit('Driving today', hours(9), time_in(DRIVING, periods, day)),
        # An 11-hour rest has to fit inside each 24 hours, which leaves 13
        limit('13-hour day', hours(13), now - day),
        limit('Driving before a 45-minute break', hours(4.5), driving_since_break(
            periods, timedelta(minutes=45), REST)),
        limit('Driving this week', hours(56), time_in(DRIVING, periods, monday)),
        limit('Driving in 2 weeks', hours(90), time_in(DRIVING, periods, monday - timedelta(days=7))),
    ]


def kenya(periods, now):
    """
    The 8 hours come from the Traffic Act itself. The hour's rest comes from the 2018 commercial
    vehicle regulations. Newer ones (Legal Notice 14 of 2026) were annulled by the Senate, and it
    isn't clear whether the 2018 ones apply again, so the safer answer is to keep the rest.
    """
    return [
        limit('Driving in 24 hours', hours(8), time_in(DRIVING, periods, now - timedelta(days=1))),
        limit('Driving before a 1-hour rest', hours(4), driving_since_break(periods, hours(1), REST)),
    ]


def rules_for(country_code):
    if country_code == 'KE':
        return 'Kenya', kenya
    if country_code == 'US':
        return 'USA', usa
    if country_code in EUROPE:
        return 'Europe', europe
    return None, None


def hours_left(driver, country_code, now):
    """None when we don't have the rules for this country. A wrong answer would be worse than none."""
    name, rules = rules_for(country_code)
    if not rules:
        return None
    changes = driver.duty_changes.filter(started_at__lte=now).order_by('started_at')
    oldest = now - HISTORY
    # The status the driver was already in when the history begins matters too
    before = changes.filter(started_at__lt=oldest).last()
    periods = make_periods(
        ([before] if before else []) + list(changes.filter(started_at__gte=oldest)), now,
    )
    limits = rules(periods, now)
    return {
        'rules': name,
        'driving_left_minutes': min(item['left_minutes'] for item in limits),
        'limits': limits,
    }
