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


def periods_of(driver, now):
    """What this driver did lately, as far back as any rule looks."""
    changes = driver.duty_changes.filter(started_at__lte=now).order_by('started_at')
    oldest = now - HISTORY
    # The status the driver was already in when the history begins matters too
    before = changes.filter(started_at__lt=oldest).last()
    return make_periods(([before] if before else []) + list(changes.filter(started_at__gte=oldest)), now)


def hours_left(driver, country_code, now):
    """None when we don't have the rules for this country. A wrong answer would be worse than none."""
    name, rules = rules_for(country_code)
    if not rules:
        return None
    limits = rules(periods_of(driver, now), now)
    return {
        'rules': name,
        'driving_left_minutes': min(item['left_minutes'] for item in limits),
        'limits': limits,
    }


# --- Looking ahead: the same rules, asked about a time that has not come yet ---

STEP = timedelta(minutes=15)
LONGEST_REST = timedelta(hours=72)


def least_left(rules, periods, now):
    return min(item['left_minutes'] for item in rules(periods, now))


def shortest_rest(rules, periods, now, wanted):
    """The shortest rest from now that gives this many minutes of driving. None if even 3 days do not."""
    rest = timedelta()
    while rest <= LONGEST_REST:
        after = now + rest
        if least_left(rules, [*periods, (Status.OFF_DUTY, now, after)], after) >= wanted:
            return rest
        rest += STEP
    return None


def rest_options(rules, periods, now):
    """
    What a rest from now would give: the shortest one that helps, and the one that gives the most, as
    [{'rest_minutes', 'driving_minutes'}]. Empty for someone who is rested.
    """
    current, most = least_left(rules, periods, now), least_left(rules, [], now)
    options = []
    for wanted in (min(max(current + 30, 60), most), most):
        rest = shortest_rest(rules, periods, now, wanted)
        if not rest:
            continue
        after = now + rest
        option = {
            'rest_minutes': int(rest.total_seconds() // 60),
            'driving_minutes': least_left(rules, [*periods, (Status.OFF_DUTY, now, after)], after),
        }
        # Nobody rests all night for half an hour more
        if not options or option['driving_minutes'] >= options[-1]['driving_minutes'] + 60:
            options.append(option)
    return options


def drive(rules, periods, now, driving_minutes):
    """
    Drives on paper, taking every rest the rules ask for. Gives (when it is done, the periods with this added),
    or None if it takes too long to say.
    """
    periods, needed = list(periods), driving_minutes
    for _ in range(60):
        left = least_left(rules, periods, now)
        if left >= needed:
            end = now + timedelta(minutes=needed)
            return end, [*periods, (Status.DRIVING, now, end)]
        if left >= 30:
            status, length = Status.DRIVING, timedelta(minutes=left)
            needed -= left
        else:
            status, length = Status.OFF_DUTY, shortest_rest(rules, periods, now, min(needed, 60))
            if length is None:
                return None
        periods.append((status, now, now + length))
        now += length
    return None


def arrival(rules, periods, now, driving_minutes):
    """When someone can have driven this long, with their rests. None if it takes too long to say."""
    done = drive(rules, periods, now, driving_minutes)
    return done and done[0]
