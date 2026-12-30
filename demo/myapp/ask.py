"""
Ask the agent: the questions an office asks every day, answered from the company's own records.

It follows fixed rules, not AI, and never guesses: what nobody recorded is said to be missing. Each question is one
function in QUESTIONS, so an AI can later call the same functions instead of making up an answer.

The page gets every answer at once, together with the suggestions of agent.py, so both always describe the same moment.
Questions about money are only answered for owners.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from functools import cached_property
from statistics import median

from django.db.models import Max, Sum
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .agent import cash, day, long, refresh, route, show
from .dashboard import is_late, papers_running_out, yard
from .eta import expect, late_by
from .fuel import distance_unit, show_miles, units_for
from .goods import LOOK_BACK, Stop, checked_trips, delivered_step, differences, latest
from .matcher import is_delivered
from .models import BorderCrossing, DutyChange, Expense, FillUp, Repair, Trips, TripStep
from .office import DOCUMENTS, company_of, person_name
from .permissions import IsOffice
from .places import nearest_place
from .pump_prices import update_soon
from .truck_care import due_words, look_after, off_road, open_problems

SHOWN = 10  # lines in one answer. The number in front of it always counts all of them.
TOP = 5  # problems. The page has the full list below them.
QUIET = timedelta(hours=12)  # longer than a night's rest usually is
SOON = timedelta(hours=24)
PROOF_BACK, COST_BACK = timedelta(days=30), timedelta(days=90)
ENOUGH_TRIPS, ENOUGH_TRUCKS = 3, 2  # with costs, and other trucks to compare with, before a figure means anything
COSTLY = Decimal('1.2')  # times what similar trucks cost
Status = Trips.Status


@dataclass
class Answer:
    count: int
    text: str
    rows: list = field(default_factory=list)
    note: str = ''


def many(number, name, plural=''):
    return f"{number} {name if number == 1 else plural or name + 's'}"


def row(name, text, link, status='', fix=None):
    """status is a warning light: valid, expires_soon or expired. fix is the suggestion the agent prepared for it."""
    return {'name': name, 'text': text, 'link': link, 'status': status, 'fix': fix and fix.id}


class Desk:
    """What several answers need, looked up once."""

    def __init__(self, company, lines, total, now):
        self.company, self.lines, self.total, self.now = company, lines, total, now

    @cached_property
    def on_road(self):
        return list(self.company.trips.filter(status=Status.IN_PROGRESS).select_related(
            'client', 'vehicle__registration_country', 'driver', 'co_driver', 'company__country',
        ).prefetch_related('steps').order_by('drop_off_time', 'id'))

    @cached_property
    def planned(self):
        return list(self.company.trips.filter(status=Status.PLANNED).select_related('driver', 'vehicle').order_by('pickup_time', 'id'))

    def fix_for(self, trip):
        return next((line for line in self.lines if line.trip_id == trip.id), None)

    def when(self, trip):
        """The next trip of a truck or driver, in words."""
        if trip.pickup_time < self.now:
            return f'Trip {trip.id} should have started {long(self.now - trip.pickup_time)} ago.'
        return f'Next is trip {trip.id}, in {long(trip.pickup_time - self.now)}.'


# --- The answers ---

def biggest_problems(desk):
    lines = [show(line) for line in desk.lines]
    urgent = [line for line in lines if line['urgent']]
    if not lines:
        return Answer(0, 'Nothing needs a decision. Trips, papers and deliveries all look fine.')
    ordered = urgent + [line for line in lines if not line['urgent']]
    text = f"{many(desk.total, 'thing is', 'things are')} waiting for you to decide"
    text += f", and {'at least ' if desk.total > len(lines) else ''}{many(len(urgent), 'is', 'are')} urgent." if urgent else '. Nothing is urgent.'
    return Answer(desk.total, text, [
        {'name': line['title'], 'text': line['reason'], 'link': line['link'], 'status': 'expired' if line['urgent'] else 'expires_soon', 'fix': line['id']}
        for line in ordered[:TOP]
    ])


def late_trips(desk):
    late, later = [], []
    for trip in desk.on_road:
        if is_late(trip, desk.now):
            late.append((trip, f'The drop-off was planned {long(desk.now - trip.drop_off_time)} ago.'))
        elif minutes := late_by(expect(trip, desk.now)):
            later.append((trip, f'Not late yet, but expected about {long(timedelta(minutes=minutes))} after the plan.'))
    late += [
        (trip, f'Not started. The pickup was planned {long(desk.now - trip.pickup_time)} ago.')
        for trip in desk.planned if is_late(trip, desk.now)
    ]
    if not late and not later:
        return Answer(0, 'No trip is late, going by the plan and what drivers recorded.')
    parts = [f"{many(len(late), 'trip is', 'trips are')} late now"] if late else []
    parts += [f"{many(len(later), 'trip', 'trips')} will probably arrive late"] if later else []
    return Answer(len(late) + len(later), ' and '.join(parts) + '.', [
        (lambda trip=trip, text=text, status=status: row(route(trip), text, f'/trips/{trip.id}', status, desk.fix_for(trip)))
        for found, status in ((late, 'expired'), (later, 'expires_soon')) for trip, text in found
    ])


def need_attention(desk):
    """Loads on the road that the agent has something to say about."""
    found = [(trip, [line for line in desk.lines if line.trip_id == trip.id]) for trip in desk.on_road]
    found = [(trip, lines) for trip, lines in found if lines]
    if not found:
        return Answer(0, 'No delivery on the road needs you right now.' if desk.on_road else 'No truck is on the road right now.')
    return Answer(
        len(found), f"{len(found)} of {many(len(desk.on_road), 'delivery', 'deliveries')} on the road {'needs' if len(found) == 1 else 'need'} you.",
        [
            (lambda trip=trip, lines=lines: row(
                route(trip), ' '.join(f"{line.title.split(':')[0]}." for line in lines), f'/trips/{trip.id}',
                'expired' if any(show(line)['urgent'] for line in lines) else 'expires_soon', lines[0]))
            for trip, lines in found
        ])


def free_trucks(desk):
    """The same trucks the control room counts as ready."""
    bays = yard(desk.company)
    if not bays:
        return Answer(0, 'You have not added any trucks yet.')
    ready = [bay for bay in bays if not bay['trip_id'] and not bay['expired'] and not bay['off_road']]
    broken = sum(bool(bay['off_road']) and not bay['trip_id'] for bay in bays)
    parked = sum(bool(bay['expired']) and not bay['trip_id'] and not bay['off_road'] for bay in bays)
    closing = sum(trip.vehicle_id is not None and is_delivered(trip) for trip in desk.on_road)
    text = f"{len(ready)} of {many(len(bays), 'truck')} {'is' if len(ready) == 1 else 'are'} free."
    if closing:
        text += f" {many(closing, 'more has', 'more have')} delivered, and {'is' if closing == 1 else 'are'} free once you close the trip."
    if parked:
        text += f" {many(parked, 'truck')} can't go because of expired papers."
    if broken:
        text += f" {many(broken, 'truck is', 'trucks are')} off the road until repaired."
    trucks = {truck.id: truck for truck in desk.company.vehicles.all()}
    last = {trip.vehicle_id: trip for trip in desk.company.trips.filter(
        status=Status.COMPLETED, drop_off_time__lte=desk.now, vehicle__in=[bay['id'] for bay in ready],
    ).order_by('vehicle', '-drop_off_time', '-id').distinct('vehicle')}
    coming = {}
    for trip in desk.planned:
        coming.setdefault(trip.vehicle_id, trip)

    def line(bay):
        trip, truck = last.get(bay['id']), trucks[bay['id']]
        place = trip and nearest_place(trip.drop_off_location)
        missing = [label for name, label in DOCUMENTS.items() if not getattr(truck, name)]
        parts = [f'{bay["name"]}.', place and f'Its last trip ended near {place}.']
        parts.append(desk.when(coming[truck.id]) if truck.id in coming else 'No trip planned.')
        parts.append(missing and f"No date saved for its {', '.join(missing)}.")
        return row(bay['registration_number'], ' '.join(filter(None, parts)), '/fleet', 'expires_soon' if missing else 'valid')
    ready.sort(key=lambda bay: (bay['id'] in coming, bay['id'] in coming and coming[bay['id']].pickup_time.timestamp()))
    return Answer(len(ready), text, [lambda bay=bay: line(bay) for bay in ready], 'To see which one fits a load best, open a load request or a trip.' if ready else '')


def free_drivers(desk):
    drivers = list(desk.company.drivers.exclude(user__is_active=False).order_by('firstname', 'lastname', 'id'))
    if not drivers:
        return Answer(0, 'You have not added any drivers yet.')
    driving = {person for trip in desk.on_road for person in (trip.driver_id, trip.co_driver_id)}
    coming = {}
    for trip in desk.planned:
        for person in filter(None, (trip.driver_id, trip.co_driver_id)):
            coming.setdefault(person, trip)
    home = [driver for driver in drivers if driver.id not in driving]
    home.sort(key=lambda driver: driver.id in coming)
    idle = sum(driver.id not in coming for driver in home)
    text = f"{idle} of {many(len(drivers), 'driver')} {'has' if idle == 1 else 'have'} no trip at all."
    if not home:
        text = 'Every driver is on a trip right now.'
    elif len(home) > idle:
        text += f" {many(len(home) - idle, 'more is', 'more are')} not driving now, but {'has' if len(home) - idle == 1 else 'have'} a trip planned."

    def line(driver):
        over = driver.licence_expiry and driver.licence_expiry < timezone.localdate()
        words = desk.when(coming[driver.id]) if driver.id in coming else 'No trip planned.'
        if over:
            words += f' The licence expired on {day(driver.licence_expiry)}.'
        elif not driver.licence_expiry:
            words += ' No expiry date saved for the licence.'
        status = 'expired' if over else 'valid' if driver.licence_expiry else 'expires_soon'
        return row(person_name(driver), words, '/drivers', status)
    return Answer(idle, text, [lambda driver=driver: line(driver) for driver in home], 'This does not check their hours. The load matcher does, before you give them a trip.' if home else '')


def quiet_trips(desk):
    """On the road, with nothing recorded for a long time. Most often the driver forgot."""
    trips = {trip.id: trip for trip in desk.on_road if not is_delivered(trip)}
    seen = defaultdict(list)
    for model, moment in (
        (TripStep, 'happened_at'), (DutyChange, 'started_at'), (FillUp, 'filled_at'), (Expense, 'spent_at'),
        (BorderCrossing, 'arrived_at'), (BorderCrossing, 'left_at'),
    ):
        for trip_id, last in model.objects.filter(trip__in=trips).order_by().values_list('trip').annotate(Max(moment)):
            if last:
                seen[trip_id].append(last)
    quiet = []
    for trip in trips.values():
        last = max(seen[trip.id], default=None)
        if desk.now - (last or trip.pickup_time) > QUIET:
            quiet.append((last or trip.pickup_time, trip, last))
    quiet.sort(key=lambda one: (one[0], one[1].id))
    hours = int(QUIET.total_seconds() // 3600)
    if not quiet:
        return Answer(0, f'Every trip on the road was updated in the last {hours} hours.' if trips else 'No truck is on the road right now.')
    return Answer(
        len(quiet), f"{many(len(quiet), 'trip has', 'trips have')} no record from the last {hours} hours.", [
            (lambda trip=trip, last=last: row(
                route(trip), f'{person_name(trip.driver)} last recorded something {long(desk.now - last)} ago.' if last
                else f'Nothing was recorded since the planned pickup, {long(desk.now - trip.pickup_time)} ago.',
                f'/trips/{trip.id}', 'expires_soon', desk.fix_for(trip)))
            for _, trip, last in quiet
        ], 'A driver without a signal may still have records waiting on the phone.')


def papers(desk):
    found = papers_running_out(desk.company)
    over = sum(paper['expiry']['status'] == 'expired' for paper in found)
    if not found:
        return Answer(0, 'No saved paper has expired or expires in the next 30 days.')
    text = f"{many(len(found), 'paper needs', 'papers need')} to be renewed"

    def line(paper):
        key = f"paper:{paper['page']}:{paper['id']}:{paper['document']}:"
        is_over = paper['expiry']['status'] == 'expired'
        return row(
            f"{paper['name']}: {paper['document']}", f"{'Expired' if is_over else 'Expires'} on {day(date.fromisoformat(str(paper['expiry']['date'])))}.", f"/{paper['page']}",
            paper['expiry']['status'], next((line for line in desk.lines if line.key.startswith(key)), None))
    return Answer(len(found), text + (f", and {many(over, 'has', 'have')} already expired." if over else '.'), [lambda paper=paper: line(paper) for paper in found])


def workshop(desk):
    """Open problems first, then the services that are due."""
    trucks = {truck.id: truck for truck in desk.company.vehicles.select_related('registration_country').order_by('registration_number')}
    problems, cared = open_problems(desk.company), look_after(list(trucks.values()))
    due = [(trucks[truck], service) for truck, care in cared.items() for service in care.services if service.status != 'valid']
    due.sort(key=lambda one: (one[1].status != 'expired', one[1].first or date.max))
    count = len({problem.vehicle_id for problem in problems} | {truck.id for truck, _ in due})
    if not count:
        if not trucks:
            return Answer(0, 'You have not added any trucks yet.')
        without = sum(not care.services for care in cared.values())
        return Answer(0, 'No truck has an open problem or a service that is due.', note=f"{many(without, 'truck has', 'trucks have')} no service plan yet, so the agent can't warn you." if without else '')
    off = len(off_road(desk.company))
    text = f"{many(count, 'truck needs', 'trucks need')} the workshop" + (f", and {many(off, 'is', 'are')} off the road until then." if off else '.')

    def problem_row(problem):
        said = f'{problem.get_safety_display()}. Reported {long(desk.now - problem.reported_at)} ago.' + (f' "{problem.note}"' if problem.note else '')
        return row(
            f'{problem.vehicle.registration_number}: {problem.get_part_display().lower()}', said, f'/maintenance/{problem.vehicle_id}', 'expired' if problem.is_unsafe else 'expires_soon',
            next((line for line in desk.lines if line.key.startswith('truck_') and line.key.split(':')[0] in ('truck_off', 'truck_check', 'truck_fix') and line.key.split(':')[1] == str(problem.id)), None))

    def service_row(truck, service):
        words = due_words(service, units_for(truck))
        return row(
            f'{truck.registration_number}: {service.plan.name}', f'{words[0].upper()}{words[1:]}.', f'/maintenance/{truck.id}', service.status,
            next((line for line in desk.lines if line.key.startswith(f'service:{service.plan.id}:')), None))
    return Answer(
        count, text, [lambda problem=problem: problem_row(problem) for problem in problems] + [lambda one=one: service_row(*one) for one in due],
        'Distances come from the odometer readings typed with fuel and repairs.')


def without_proof(desk):
    trips = list(desk.company.trips.filter(
        status=Status.COMPLETED, drop_off_time__gt=desk.now - PROOF_BACK, drop_off_time__lte=desk.now,
    ).prefetch_related('steps').order_by('-drop_off_time', '-id'))
    missing, unsigned = [], []
    for trip in trips:
        step = next((step for step in trip.steps.all() if step.kind == TripStep.Kind.DELIVERED), None)
        if not step:
            missing.append((trip, 'Completed, but the driver never recorded the delivery.'))
        elif not step.signature:
            unsigned.append((trip, 'The driver recorded the delivery, but nobody signed for it.'))
    if not trips:
        return Answer(0, 'No trip was completed in the last 30 days.')
    if not missing and not unsigned:
        return Answer(0, f"{'The only trip' if len(trips) == 1 else f'All {len(trips)} trips'} completed in the last 30 days {'has' if len(trips) == 1 else 'have'} a recorded and signed delivery.")
    parts = [f'{len(missing)} without a recorded delivery'] if missing else []
    parts += [f'{len(unsigned)} without a signature'] if unsigned else []
    return Answer(
        len(missing) + len(unsigned), f"Of {many(len(trips), 'trip')} completed in the last 30 days: {' and '.join(parts)}.",
        [
            (lambda trip=trip, text=text, status=status: row(
                route(trip), f'{text} It was planned for {day(trip.drop_off_time)}.', f'/trips/{trip.id}', status))
            for found, status in ((missing, 'expired'), (unsigned, 'expires_soon')) for trip, text in found
        ], 'Without proof, a client can refuse to pay for the delivery or the waiting time.')


def cargo(desk):
    """Differences nobody closed, and deliveries where the goods were counted at only one end."""
    checked = checked_trips(desk.company, desk.now)
    if not checked:
        return Answer(0, f'No driver has counted any cargo in the last {LOOK_BACK.days} days.', note='Drivers count it on the page of the trip, at the pickup and at the delivery.')
    found = [(trip, one) for trip, checks in checked for one in differences(checks) if not one.check.settled_at]
    half = [trip for trip, checks in checked if delivered_step(trip) and latest(checks, Stop.PICKUP) and not latest(checks, Stop.DROP_OFF)]
    text = (
        f"{many(len(found), 'count does', 'counts do')} not match, and nobody has closed {'it' if len(found) == 1 else 'them'} yet." if found
        else f"Nothing is open for the {many(len(checked), 'trip')} where cargo was counted in the last {LOOK_BACK.days} days.")
    return Answer(len(found), text, [
        *((lambda trip=trip, one=one: row(route(trip), ' '.join(one.texts), f'/trips/{trip.id}', 'expired', next((line for line in desk.lines if line.key == f'cargo:{one.check.id}'), None)))
          for trip, one in found),
        *((lambda trip=trip: row(route(trip), 'Counted at the pickup, but not at the delivery.', f'/trips/{trip.id}', 'expires_soon')) for trip in half),
    ], 'It only compares what people counted. A count can be wrong, so ask before you blame anyone.')


def costly_trucks(desk):
    """
    What each truck cost for each km or mile of its completed trips, beside trucks of the same type.
    A trip without any cost is left out, because it was more likely forgotten than free.
    """
    company, unit = desk.company, distance_unit(desk.company)
    trips = {trip['id']: trip for trip in company.trips.filter(
        status=Status.COMPLETED, drop_off_time__gt=desk.now - COST_BACK, drop_off_time__lte=desk.now, vehicle__isnull=False,
    ).values('id', 'vehicle', 'estimated_distance_miles')}
    costs = defaultdict(lambda: defaultdict(Decimal))  # {trip: {(currency, what for): amount}}
    for trip, currency, amount in FillUp.objects.filter(trip__in=trips).order_by().values_list('trip', 'currency').annotate(Sum('cost')):
        costs[trip][currency, 'fuel'] += amount
    names = dict(Expense.Kind.choices)
    for trip, currency, kind, amount in Expense.objects.filter(trip__in=trips).order_by().values_list('trip', 'currency', 'kind').annotate(Sum('amount')):
        costs[trip][currency, names[kind].lower()] += amount

    trucks, skipped, workshop_costs = {}, 0, defaultdict(Decimal)
    for truck, currency, amount in Repair.objects.filter(
            vehicle__company=company, done_on__gt=timezone.localdate(desk.now - COST_BACK), cost__gt=0).order_by().values_list('vehicle', 'currency').annotate(Sum('cost')):
        workshop_costs[truck, currency] += amount
    for number, trip in trips.items():
        currencies = {currency for currency, _ in costs[number]}
        if len(currencies) != 1 or not trip['estimated_distance_miles']:
            skipped += 1
            continue
        total = trucks.setdefault((trip['vehicle'], *currencies), {'trips': 0, 'miles': 0, 'kinds': defaultdict(Decimal)})
        total['trips'] += 1
        total['miles'] += trip['estimated_distance_miles']
        for (_, kind), amount in costs[number].items():
            total['kinds'][kind] += amount
    for key, total in trucks.items():
        if key in workshop_costs:
            total['kinds']['repair'] += workshop_costs[key]
    note = 'Fuel and expenses of trips completed in the last 90 days, for their planned distance, and workshop costs of the same time.'
    if skipped:
        note += f" {many(skipped, 'trip is', 'trips are')} not counted: no costs, no distance, or costs in more than one currency."
    known = company.vehicles.in_bulk([truck for truck, _ in trucks])
    lines = []
    for (truck_id, currency), total in trucks.items():
        distance = Decimal(str(show_miles(total['miles'], unit)))
        if total['trips'] >= ENOUGH_TRIPS and distance > 0:
            lines.append({'truck': known[truck_id], 'currency': currency, 'distance': distance, 'rate': sum(total['kinds'].values()) / distance, **total})
    if not lines:
        return Answer(0, f'There are not enough records yet. A truck needs {ENOUGH_TRIPS} completed trips with a distance and costs.', note=note)
    for line in lines:
        others = [one for one in lines if one is not line and one['currency'] == line['currency']
                  and one['truck'].vehicle_type == line['truck'].vehicle_type]
        line['usual'] = median(one['rate'] for one in others) if len(others) >= ENOUGH_TRUCKS else None
        # What explains the difference, which is often not the biggest cost
        line['extra'] = max((
            (line['kinds'][kind] / line['distance'] - median(one['kinds'].get(kind, 0) / one['distance'] for one in others), kind)
            for kind in line['kinds']
        ), key=lambda one: one[0]) if line['usual'] else None
        line['is_costly'] = bool(line['usual']) and line['rate'] >= line['usual'] * COSTLY
    lines.sort(key=lambda line: (not line['is_costly'], line['currency'], -line['rate'], line['truck'].id))
    costly = sum(line['is_costly'] for line in lines)
    if costly:
        text = f"{many(costly, 'truck costs', 'trucks cost')} clearly more than your similar trucks."
    elif any(line['usual'] for line in lines):
        text = 'No truck costs clearly more than your similar trucks.'
    else:
        text = f'These are the costs so far. Comparing needs {ENOUGH_TRUCKS + 1} trucks of the same type with enough trips.'

    def words(line):
        found = f"{cash(line['rate'], line['currency'])} per {'mile' if unit == 'miles' else 'km'} over {many(line['trips'], 'trip')}."
        if line['is_costly']:
            more, kind = line['extra']
            return (f"{found} Similar trucks cost about {cash(line['usual'], line['currency'])}. "
                    f"The biggest difference is {kind}, {cash(more, line['currency'])} more.")
        most, amount = max(line['kinds'].items(), key=lambda one: one[1])
        return f"{found} The most went on {most}, {cash(amount, line['currency'])}."
    return Answer(costly, text, [
        row(line['truck'].registration_number, words(line), '/fleet', 'expired' if line['is_costly'] else 'valid' if line['usual'] else '')
        for line in lines
    ], note)


# In the order of the page: (key, question, answer, owners only)
QUESTIONS = (
    ('problems', "What are today's biggest problems?", biggest_problems, False),
    ('late', 'Which trips are late?', late_trips, False),
    ('attention', 'Which deliveries need me?', need_attention, False),
    ('trucks', 'Which trucks are free?', free_trucks, False),
    ('drivers', 'Which drivers have no trip?', free_drivers, False),
    ('quiet', 'Which trips have gone quiet?', quiet_trips, False),
    ('papers', 'Which papers are running out?', papers, False),
    ('workshop', 'Which trucks need the workshop?', workshop, False),
    ('proof', 'Which deliveries have no proof?', without_proof, False),
    ('cargo', 'Is any cargo missing or damaged?', cargo, False),
    ('costs', 'Which trucks cost too much?', costly_trucks, True),
)


def answer_all(desk, is_owner):
    for key, question, work_out, owner_only in QUESTIONS:
        if owner_only and not is_owner:
            continue
        found = work_out(desk)
        yield {
            'key': key, 'question': question, 'count': found.count, 'text': found.text, 'note': found.note,
            # Lines that need a place name are only written when they are shown
            'rows': [line() if callable(line) else line for line in found.rows[:SHOWN]], 'more': max(len(found.rows) - SHOWN, 0),
        }


def briefing(desk, late):
    """The day in one or two sentences."""
    leaving = sum(desk.now <= trip.pickup_time <= desk.now + SOON for trip in desk.planned)
    moving = sum(not is_delivered(trip) for trip in desk.on_road)
    delivered = len(desk.on_road) - moving
    parts = [f"{many(moving, 'truck is', 'trucks are')} on the road" if moving else 'No truck is on the road']
    if delivered:
        parts.append(f"{many(delivered, 'delivery is', 'deliveries are')} waiting to be closed")
    parts.append(f"{many(leaving, 'trip leaves', 'trips leave')} in the next 24 hours" if leaving else 'nothing leaves in the next 24 hours')
    start = f"{', '.join(parts[:-1])} and {parts[-1]}."
    return start + (f" {many(late, 'trip is', 'trips are')} late, or will be." if late else ' Nothing is late.')


@api_view(['GET'])
@permission_classes([IsOffice])
def api_ask(request):
    """The agent's page: what to decide, the day in short, and the answer to each question."""
    update_soon()
    lines, total = refresh(request.user)
    desk = Desk(company_of(request), lines, total, timezone.now())
    answers = list(answer_all(desk, request.user.membership.is_owner))
    late = next(answer['count'] for answer in answers if answer['key'] == 'late')
    return Response({
        'suggestions': [show(line) for line in lines], 'total': total,
        'briefing': briefing(desk, late), 'checked_at': desk.now, 'answers': answers,
    })
