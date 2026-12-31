"""
The Operations Agent: it finds problems and prepares the fix. A person approves it, or dismisses it.

It follows the fixed rules below, not AI. Nothing runs in the background: the rules run each time someone opens the
agent. Each suggestion is saved in the Suggestion table, with who decided what and when.

What happens on Approve depends on the action:
  message     the words are saved, and the person sends them from their own WhatsApp or email. The app sends nothing.
              For a monthly statement, its private link is made too, and put in the words.
  reply       the answer shows on the client's private page of that invoice (see bills.py)
  close_trip  the trip is marked as completed
  swap_truck  the trip gets another truck
  offer       the trip goes to another driver, who is asked to accept it
  invoice     the invoice is made
  regular     the trip of that day is created, and the driver is asked (see regular.py). Dismissing it skips the day.
  follow      a usual figure the owner typed for prices is forgotten, so the records are used instead
  check       nothing. It only says that someone dealt with it.
"""
import hashlib
import json
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Callable
from zoneinfo import ZoneInfo

from cities.models import City
from django.conf import settings
from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.geos import Point
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .bills import delivery_of, open_questions, save_reply
from .borders import not_ready
from .compare import LEARNED, follow_records, old_figures
from .dashboard import last_seen, papers_running_out
from .asking import offer_to
from .eta import expect, late_by
from .fuel import METRIC, units_for
from .goods import delivered_step, is_signed, open_differences
from .maps import in_unit
from .roads import find_road
from .matcher import find_matches, load_of, straight
from .models import Company, FillUp, InvoiceAnswer, LoadRequest, RegularTrip, RestChoice, Suggestion, TripOffer, Trips, TripStep, TruckProblem
from .money import PAY_WITHIN, active_invoice, create_invoice, overdue, trip_money, waiting_fee, with_money
from .office import DOCUMENTS, company_of, person_name
from .payments import client_of, pay_records
from .permissions import IsOffice
from .places import nearest_place
from .prices import litres_for, units_of, usual_figures
from .pump_prices import Official, SOURCE_OF, day_of, update_soon
from .rest import choice_now, due_at, needs_rest, rest_options, too_tight
from .pumps import Looker, has_no_receipt, lately, mark_checked, needs_look
from .regular import DEALT_WITH, SOON, WEEKDAYS, make_trip, match, repeated, skip, to_prepare
from .returns import ask_text, clients_near, find_returns
from .sites import scorecards
from .slots import in_trouble, not_booked, planned_for, site_of
from .statements import invoices_of, is_worth_sending, link_for, month_before, month_name, sums, working_links
from .steps import minutes, stage, stops
from .surcharge import fuel_surcharge, is_added
from .truck_care import due_words, free_day, look_after, off_road, open_problems
from .views import CLOSED, refuse

SHOWN = 30
LOOK_BACK = timedelta(days=30)  # for finished trips
BORDER_SOON = timedelta(days=7)  # some papers take days to get
PLAN_AHEAD = timedelta(days=14)
RETURN_SOON = timedelta(days=5)
FUEL_BACK, RECEIPT_WEEK, RECEIPT_WAITS = timedelta(days=14), timedelta(days=7), timedelta(hours=12)
LONG_EMPTY = 100_000  # metres. Shorter ones are only on the return loads page.
DEARER = 0.05  # fuel, since a job was priced
FORGOTTEN = timedelta(days=2)  # this late, the trip was probably never updated, so don't write to the client
STATEMENT_DAYS = 15  # of a new month, to send the statements of the last one
LINK_GOES_HERE = '[the private link goes here when you approve]'
Action, Status = Suggestion.Action, Suggestion.Status


@dataclass
class Problem:
    """key stays the same while it is the same problem. write() makes the words, only when they are needed."""
    key: str
    write: Callable
    trip: Trips | None = None
    owner_only: bool = False


# --- Words ---

def long(time):
    total = minutes(time)
    return f'{total // 1440} days' if total >= 2 * 1440 else f'{total // 60}h {total % 60}m'


def day(date):
    return f'{date.day} {date:%b %Y}'


def cash(amount, currency):
    return f'{currency} {amount:,.2f}'


def local(time, point):
    """The time on the clock where it happens, because the message goes to someone there."""
    town = City.objects.filter(location__dwithin=(point, 0.5)).order_by(Distance('location', point)).first()
    try:
        zone = ZoneInfo(town.timezone)
    except (AttributeError, KeyError, TypeError, ValueError):  # no town nearby, or no known time zone
        town, zone = None, ZoneInfo('UTC')
    there = time.astimezone(zone)
    return f"{day(there)}, {there:%H:%M} ({f'{town.name} time' if town else 'UTC'})"


def route(trip):
    return f"{nearest_place(trip.pickup_location) or 'pickup'} to {nearest_place(trip.drop_off_location) or 'drop-off'}"


def letter(company, name, text):
    return f'Hello {name},\n\n{text}\n\nThank you,\n{company.name}'


def to_client(client):
    return {'name': client.contact_person or client.company_name, 'phone': client.phone, 'email': client.email}


def to_driver(driver):
    return {'name': driver.firstname, 'phone': driver.phone or '', 'email': driver.email}


def suggest(title, reason, action=Action.CHECK, link='', message='', **offer):
    return {'title': title, 'reason': reason, 'action': action, 'link': link, 'message': message, 'offer': offer}


# --- Finding problems, the most urgent first ---

def held_trucks(company, trips, now):
    for trip in trips:
        waiting = stage(trip, now)['waiting']
        if not waiting or not waiting['over_minutes']:
            continue

        def write(trip=trip, waiting=waiting):
            over, free = (long(timedelta(minutes=waiting[name])) for name in ('over_minutes', 'free_minutes'))
            is_pickup = waiting['stop'] == 'pickup'
            stop = 'pickup' if is_pickup else 'drop-off'
            title = f'Truck held too long at the {stop}: {route(trip)}'
            reason = f'The free waiting time of {free} ended {over} ago, and the truck has not been released.'
            if not trip.client:
                return suggest(title, reason + ' This trip has no client to write to.', link=f'/trips/{trip.id}')
            since = local(waiting['counts_from'], trip.pickup_location if is_pickup else trip.drop_off_location)
            text = letter(company, to_client(trip.client)['name'], (
                f"Our truck{f' {trip.vehicle.registration_number}' if trip.vehicle else ''} on trip {trip.id}, {route(trip)}, "
                f'has been waiting at the {stop} since {since}. The agreed free time of {free} is over. '
                'Could you please help us get it released? Waiting time is being recorded.'
            ))
            return suggest(title, reason, Action.MESSAGE, f'/trips/{trip.id}', text, contact=to_client(trip.client))
        yield Problem(f"waiting:{trip.id}:{waiting['stop']}", write, trip)


def late_trips(company, trips, now):
    for trip in trips:
        is_start = trip.status == Trips.Status.PLANNED
        due = trip.pickup_time if is_start else trip.drop_off_time

        def write(trip=trip, is_start=is_start, due=due):
            stop, point = ('pickup', trip.pickup_location) if is_start else ('drop-off', trip.drop_off_location)
            title = f"{'Not started yet' if is_start else 'Past its drop-off time'}: {route(trip)}"
            reason = f'The {stop} was planned {long(now - due)} ago.'
            if now - due > FORGOTTEN:
                return suggest(title, reason + ' Complete it, cancel it or give it a new time.', link=f'/trips/{trip.id}/edit')
            text = f'Trip {trip.id}, {route(trip)}, is running late. The {stop} was planned for {local(due, point)}.'
            seen = last_seen(trip)
            if seen['at'] and seen['place']:
                reason += f" {person_name(trip.driver)} was last seen near {seen['place']}, {long(now - seen['at'])} ago."
                text += f" The driver was last near {seen['place']}."
            if trip.client:
                expected = None if is_start else expect(trip, now)
                contact, text = to_client(trip.client), text + (
                    f" We now expect it {around(expected, trip.drop_off_location)}." if expected and expected['state'] == 'on_way'
                    else ' We are checking with the driver, and will send you a new time.')
            else:
                contact, text = to_driver(trip.driver), text + ' Please tell us where you are and when you expect to arrive.'
            return suggest(title, reason, Action.MESSAGE, f'/trips/{trip.id}', letter(company, contact['name'], text), contact=contact)
        yield Problem(f"{'late_start' if is_start else 'late_finish'}:{trip.id}:{due.isoformat()}", write, trip)


def around(expected, point):
    """"around 14:00", or both ends when they are far apart."""
    if expected['is_wide']:
        return f"between {local(expected['from'], point)} and {local(expected['to'], point)}"
    return f"around {local(expected['at'], point)}"


def late_ahead(company, trips, now):
    """Trucks that are not late yet, but will be. The client hears it before they have to call."""
    for trip in trips:
        expected = expect(trip, now)
        late = late_by(expected)
        if not late:
            continue

        def write(trip=trip, expected=expected, late=late):
            late = long(timedelta(minutes=late))
            title = f"Will arrive {'at least' if expected['is_wide'] else 'about'} {late} late: {route(trip)}"
            reason = (
                f"Expected {around(expected, trip.drop_off_location)}, counting the road that is left"
                f"{' and the rests' if expected['counts_rests'] else ', but no rests'}. The plan was {local(trip.drop_off_time, trip.drop_off_location)}."
            )
            if expected['unknown_borders']:
                reason += ' Waiting at a border is not counted, so it could be later.'
            if not trip.client:
                return suggest(title, reason + ' This trip has no client to write to.', link=f'/trips/{trip.id}')
            contact = to_client(trip.client)
            link = trip.client_links.filter(ended_at=None).first()
            text = (
                f'Trip {trip.id}, {route(trip)}, will be later than planned. We now expect it '
                f"{around(expected, trip.drop_off_location)}. The plan was {local(trip.drop_off_time, trip.drop_off_location)}. We are sorry for the delay."
            )
            if link:
                text += f'\n\nYou can follow it here:\n{settings.FRONTEND_URL}/follow#{link.code}'
            return suggest(title, reason, Action.MESSAGE, f'/trips/{trip.id}', letter(company, contact['name'], text), contact=contact)
        # Asked again if the plan changes, or for every three hours it gets worse
        yield Problem(f'late_ahead:{trip.id}:{trip.drop_off_time.isoformat()}:{late // 180}', write, trip)


def at_place(site):
    return {'name': site.name, 'phone': site.phone, 'email': ''}


def between(slot):
    return f'from {local(slot.starts_at, slot.site.location)} to {local(slot.ends_at, slot.site.location)}'


def which_truck(trip):
    return f'our truck {trip.vehicle.registration_number}' if trip.vehicle else 'our truck'


def missed_slots(company, now):
    """Dock slots a truck did not make, or will not. A place that hears it early may still find another time."""
    for slot, found in in_trouble(company, now):
        def write(slot=slot, found=found, trip=slot.trip):
            is_over, point = found['state'] == 'missed', slot.site.location
            title = f"{'Missed its slot' if is_over else 'Will miss its slot'} at {slot.site.name}: {route(trip)}"
            reason = f'The slot was {between(slot)}. ' if is_over else f'The slot is {between(slot)}. '
            reason += 'No arrival was recorded.' if is_over else ''
            text = f"{which_truck(trip).replace('our', 'Our', 1)} has a slot at {slot.site.name} {between(slot)}"
            text += f', booking number {slot.reference}. ' if slot.reference else '. '
            if found['at']:
                reason += f" We expect the truck around {local(found['at'], point)}."
                text += f"It will be late, and we now expect it around {local(found['at'], point)}. Could you please give us a new time after that?"
            else:
                text += 'It could not make it. Could you please tell us which new time is possible?'
            reason = f"{reason.replace('  ', ' ')} Write the new time on the trip when you have it."
            if not slot.site.phone:
                return suggest(title, f'{reason} This place has no phone number yet.', link=f'/trips/{trip.id}')
            return suggest(title, reason, Action.MESSAGE, f'/trips/{trip.id}', letter(company, slot.site.name, text), contact=at_place(slot.site))
        yield Problem(f"slot_{found['state']}:{slot.id}", write, slot.trip)


def slots_to_book(company, now):
    for trip, stop in not_booked(company, now):
        def write(trip=trip, stop=stop):
            site, planned = site_of(trip, stop), planned_for(trip, stop)
            when, title = local(planned, site.location), f'No slot booked at {site.name}: {route(trip)}'
            reason = f"Trucks need a slot there, and the {'pickup' if stop == 'pickup' else 'drop-off'} is planned for {when}."
            if site.how_to_book:
                reason += f" How to book: {site.how_to_book.rstrip('.')}."
            reason += ' Write the slot on the trip when you have it.'
            if not site.phone:
                return suggest(title, reason, link=f'/trips/{trip.id}')
            text = f"Could we please book a slot at {site.name} for {which_truck(trip)}, {'to load' if stop == 'pickup' else 'to deliver'}, around {when}? Please send us the time, the dock and the booking number."
            return suggest(title, reason, Action.MESSAGE, f'/trips/{trip.id}', letter(company, site.name, text), contact=at_place(site))
        yield Problem(f'slot_book:{trip.id}:{stop}:{site_of(trip, stop).id}:{planned_for(trip, stop).isoformat()}', write, trip)


def spare_trucks(company, trip, last_day):
    """Other trucks of the same type that are free, big enough, fit for the road, and have all papers recorded and valid."""
    busy = company.trips.exclude(id=trip.id).exclude(status__in=CLOSED).exclude(vehicle=None).filter(
        Q(pickup_time__lt=trip.drop_off_time, drop_off_time__gt=trip.pickup_time)
        | Q(status=Trips.Status.IN_PROGRESS, drop_off_time__lt=timezone.now()),  # late, so nobody knows when it is back
    ).values('vehicle')
    trucks = company.vehicles.filter(
        vehicle_type=trip.vehicle.vehicle_type, **{f'{name}__gte': last_day for name in DOCUMENTS},
    ).exclude(id__in=busy).exclude(id__in=off_road(company)).exclude(id=trip.vehicle_id)
    load = sum(item.weight_kg or 0 for item in trip.cargo.all())
    if load:
        trucks = trucks.filter(capacity_kg__gte=load)
    return trucks.order_by('registration_number')


def breakdowns(company, trips, now):
    """A truck that broke down with cargo on it. The nearest free truck could take over, but someone has to bring it there."""
    broken = off_road(company)
    for trip in trips:
        if trip.vehicle_id not in broken:
            continue

        def write(trip=trip):
            number, seen = trip.vehicle.registration_number, last_seen(trip)
            title = f'{number} cannot go on: {route(trip)}'
            where = f" It was last seen near {seen['place']}." if seen['at'] and seen['place'] else ''
            reason = f'{broken[trip.vehicle_id].capitalize()} reported as not safe.{where} Make sure {person_name(trip.driver)} is somewhere safe.'
            here = Point(seen['lng'], seen['lat'], srid=4326)
            spares = list(spare_trucks(company, trip, timezone.localdate(max(trip.drop_off_time, now)))[:SHOWN])
            ends = {one.vehicle_id: one.drop_off_location for one in company.trips.filter(
                vehicle__in=spares, status=Trips.Status.COMPLETED).order_by('vehicle', '-drop_off_time').distinct('vehicle')}
            spares.sort(key=lambda truck: (truck.id not in ends, truck.id in ends and straight(ends[truck.id], here)))
            if not spares:
                return suggest(title, f'{reason} No other truck of this type is free with valid papers, so get it repaired there, and tell the client.', link=f'/trips/{trip.id}')
            spare, near = spares[0], ''
            if spare.id in ends:
                far = in_unit(straight(ends[spare.id], here), company)
                near = f", about {far['value']:,} {far['unit']} away by its last trip" if far['value'] else ', and its last trip ended there'
            return suggest(
                title, f'{reason} {spare.registration_number} is free with valid papers{near}. Someone has to bring it and move the cargo, so agree on that before you approve.',
                Action.SWAP_TRUCK, f'/trips/{trip.id}', truck={'id': spare.id, 'from': number, 'to': spare.registration_number})
        yield Problem(f'breakdown:{trip.id}:{trip.vehicle_id}', write, trip)


def cargo_differences(company, now):
    """What a driver counted does not match. The client hears it from the company first, with what was counted and nothing more."""
    for trip, found in open_differences(company, now):
        def write(trip=trip, found=found):
            check, is_pickup, step = found.check, found.check.stop == 'pickup', delivered_step(trip)
            title = f"{'Not loaded as planned' if is_pickup else 'Cargo does not match at the delivery'}: {route(trip)}"
            reason = f"Counted {long(now - check.checked_at)} ago. {' '.join(found.texts)}"
            reason += f' The driver wrote: "{check.note}"' if check.note else ''
            if is_pickup and not any(one.kind == TripStep.Kind.LEFT_PICKUP for one in trip.steps.all()):
                reason += ' The truck has not left the pickup yet, so it can still be put right.'
            elif step and not is_pickup:
                reason += (
                    f' {step.receiver_name} signed after this count.' if is_signed(trip, check)
                    else ' It was counted after the delivery was saved, so it proves less.' if check.checked_at > step.happened_at
                    else ' The receiver did not sign.')
            reason += ' Close it on the trip once you know what happened.'
            if not trip.client:
                return suggest(title, reason + ' This trip has no client to write to.', link=f'/trips/{trip.id}')
            contact, lines = to_client(trip.client), '\n'.join(f'- {text}' for text in found.texts)
            text = letter(company, contact['name'], (
                f"Our driver counted the goods at the {'pickup' if is_pickup else 'delivery'} of trip {trip.id}, {route(trip)}, and this does not match:\n\n{lines}\n\n"
                + ('Could you please tell us if this is right, or if something still has to be loaded?' if is_pickup else
                   'We are checking what happened, and will come back to you. Please keep the goods and their packaging, and tell us if your own count is different.')))
            return suggest(title, reason, Action.MESSAGE, f'/trips/{trip.id}', text, contact=contact)
        yield Problem(f'cargo:{found.check.id}', write, trip)


def problems_with_trucks(company, now):
    """What drivers reported and nobody closed yet, with a day when the truck could go to the workshop."""
    for problem in open_problems(company):
        kind = 'truck_off' if problem.is_unsafe else 'truck_check' if problem.safety == TruckProblem.Safety.UNSURE else 'truck_fix'

        def write(problem=problem, kind=kind):
            number, part = problem.vehicle.registration_number, problem.get_part_display().lower()
            by = problem.reported_by and (problem.reported_by.get_full_name() or problem.reported_by.username)
            reason = f"Reported {f'by {by} ' if by else ''}{long(now - problem.reported_at)} ago{f', near {problem.place}' if problem.place else ''}."
            reason += f' "{problem.note}"' if problem.note else ''
            if kind == 'truck_off':
                title, reason = f'{number} is off the road: {part}', f'{reason} It is left out of new trips until you record the repair, or what was found instead.'
            elif kind == 'truck_check':
                title, reason = f'{number} should be checked: {part}', f'{reason} The driver is not sure that it is safe, so have someone look before it drives on.'
            else:
                title, free = f'{number} needs a repair: {part}', free_day(problem.vehicle, now)
                reason = f"{reason} It is safe to drive.{f' It has no trip on {day(free)}, which could be a good day for the workshop.' if free else ''}"
            return suggest(title, reason, link=f'/maintenance/{problem.vehicle_id}')
        yield Problem(f'{kind}:{problem.id}', write)


def services_due(company, now):
    trucks = {truck.id: truck for truck in company.vehicles.select_related('registration_country').order_by('registration_number')}
    for truck_id, care in look_after(list(trucks.values())).items():
        for service in care.services:
            if service.status == 'valid':
                continue

            def write(truck=trucks[truck_id], service=service):
                free, is_over = free_day(truck, now), service.status == 'expired'
                words = due_words(service, units_for(truck))
                reason = f'{words[0].upper()}{words[1:]}. It was last done on {day(service.last_on)}.'
                reason += f' {truck.registration_number} has no trip on {day(free)}, so that day could work.' if free else ' It has no free day in the next two weeks, or is late now, so make room for it.'
                return suggest(f"{truck.registration_number}: {service.plan.name} is {'overdue' if is_over else 'due soon'}", reason, link=f'/maintenance/{truck.id}')
            # Once when it comes near, and once when it is over
            yield Problem(f'service:{service.plan.id}:{service.last_on}:{service.status}', write)


def trucks_to_swap(company, now):
    planned = company.trips.filter(status=Trips.Status.PLANNED, pickup_time__gt=now).exclude(vehicle=None)
    broken = off_road(company)
    for trip in planned.select_related('vehicle').prefetch_related('cargo').order_by('pickup_time', 'id'):
        truck, last_day = trip.vehicle, timezone.localdate(trip.drop_off_time)
        old = [
            f'{label} on {day(getattr(truck, name))}' for name, label in DOCUMENTS.items()
            if getattr(truck, name) and getattr(truck, name) < last_day
        ]
        if not old and truck.id not in broken:
            continue

        def write(trip=trip, truck=truck, last_day=last_day, old=old):
            title = f'{truck.registration_number} should not take this trip: {route(trip)}'
            reason = f'It is off the road until it is repaired: {broken[truck.id]}.' if truck.id in broken else ''
            reason += f"{' ' if reason else ''}Papers run out before the trip ends: {', '.join(old)}." if old else ''
            spare = spare_trucks(company, trip, last_day).first()
            if not spare:
                fix = ' and '.join(filter(None, [truck.id in broken and 'have it repaired', old and 'renew the papers']))
                reason += f' No other truck of this type is free with valid papers, so {fix}, or move the trip.'
                return suggest(title, reason, link=f'/trips/{trip.id}/edit')
            reason += f' {spare.registration_number} is free then, and its papers are valid. Check that it can reach the pickup in time.'
            return suggest(
                title, reason, Action.SWAP_TRUCK, f'/trips/{trip.id}',
                truck={'id': spare.id, 'from': truck.registration_number, 'to': spare.registration_number},
            )
        yield Problem(f"{'truck_held' if truck.id in broken else 'truck_papers'}:{trip.id}:{truck.id}:{last_day}", write, trip)


FIX_FIRST = {
    TripOffer.Reason.TIME: 'Give the trip more time first, because the next driver would have the same problem.',
    TripOffer.Reason.ROUTE: 'Sort out the route or the stop first, because the next driver would have the same problem.',
}


def trips_said_no_to(company, now):
    """Finds the next best driver. A trip that was called unsafe is not simply passed on to someone else."""
    current = TripOffer.objects.filter(trip__company=company, is_current=True, trip__status=Trips.Status.PLANNED).select_related(
        'driver', 'vehicle', 'trip__driver', 'trip__co_driver', 'trip__vehicle', 'trip__company__country').order_by('trip__pickup_time', 'id')
    for offer in current.filter(status=TripOffer.Status.DECLINED):
        def write(offer=offer, trip=offer.trip):
            who, is_driver = person_name(offer.driver), offer.driver_id == trip.driver_id
            title = f"{who} said no{' for safety' if offer.is_safety else ''}: {route(trip)}"
            reason = f'Their reason: {offer.get_reason_display()}.' + (f' "{offer.note}"' if offer.note else '')
            if offer.late_minutes:
                reason += f' By their duty log they would have arrived {long(timedelta(minutes=offer.late_minutes))} late, with every rest.'
            edit = f'/trips/{trip.id}/edit'
            if offer.reason in FIX_FIRST:
                return suggest(title, f'{reason} {FIX_FIRST[offer.reason]}', link=edit)
            if not is_driver:
                return suggest(title, f'{reason} They were the co-driver, so choose another one, or check that one driver has enough time.', link=edit)
            if offer.reason == TripOffer.Reason.TRUCK and offer.vehicle:  # the matcher leaves this truck out
                reason += f' Have {offer.vehicle.registration_number} checked before anyone drives it.'
            best = next((one for one in find_matches(company, load_of(trip, for_another=True), trip.id)['options'] if (
                one['arrival'] and not one['late_minutes'] and not one['late_start_minutes'])), None)
            if not best:
                return suggest(title, f'{reason} Nobody else can do it in time, so give it more time or tell the client.', link=edit)
            reason += f" The next best is {best['driver']['name']} with {best['truck']['name']}, who can be there on time."
            if best['check']:
                reason += f" Check first: {' '.join(best['check'])}"
            return suggest(title, reason, Action.OFFER, f'/trips/{trip.id}', next={'driver': best['driver'], 'truck': best['truck']})
        yield Problem(f'declined:{offer.id}', write, offer.trip)
    for offer in current.filter(status=TripOffer.Status.OPEN, answer_by__lt=now):
        def write(offer=offer, trip=offer.trip):
            contact = to_driver(offer.driver)
            return suggest(
                f'{person_name(offer.driver)} has not answered: {route(trip)}',
                f'They were asked {long(now - offer.asked_at)} ago. The pickup is on {local(trip.pickup_time, trip.pickup_location)}. '
                'Ask them again, or open the trip and offer it to someone else.', Action.MESSAGE, f'/trips/{trip.id}',
                letter(company, contact['name'], (
                    f'Could you please tell us if you can take trip {trip.id}, {route(trip)}? The pickup is on '
                    f'{local(trip.pickup_time, trip.pickup_location)}. You can accept or say no in the app. Saying no is fine, we only need to know.'
                )), contact=contact)
        yield Problem(f'no_answer:{offer.id}', write, offer.trip)


def regular_trips(company, now):
    """The coming days of regular trips, each with a truck and driver who can do it."""
    for regular, date, pickup, drop_off in to_prepare(company, now):
        best, notes = match(regular, pickup, drop_off, now)

        def write(regular=regular, date=date, pickup=pickup, drop_off=drop_off, best=best, notes=notes):
            details = {
                'id': regular.id, 'day': str(date), 'pickup_time': pickup.isoformat(), 'drop_off_time': drop_off.isoformat(), 'is_soon': pickup < now + SOON,
                'client': regular.client.company_name if regular.client else '', 'cargo': regular.cargo,
            }
            where = f'{regular.pickup_name} to {regular.drop_off_name}, {WEEKDAYS[date.weekday()]} {day(date)}'
            form = f'/trips/new?regular={regular.id}&day={date}'
            if not best:
                return suggest(
                    f'Nobody is free for a regular trip: {where}',
                    ' '.join([*notes, 'We found no truck and driver who are free, rested and on time. Plan it yourself, or skip this day.']),
                    link=form, regular=details)
            reason = [*notes, f"{'. '.join(best['good'])}."]
            if best['check']:
                reason.append(f"Check first: {' '.join(best['check'])}")
            return suggest(
                f'Regular trip to plan: {where}', ' '.join(reason), Action.REGULAR, form, regular=details,
                next={'driver': best['driver'], 'truck': {'id': best['truck']['id'], 'name': best['truck']['name']}})
        # Two keys, so a day that was looked at is offered again once somebody is free
        yield Problem(f"{'regular' if best else 'regular_stuck'}:{regular.id}:{date}", write)


def trips_to_repeat(company, now):
    """Someone types the same trip every week, so offer to make it a regular one."""
    for trip, weekdays, count in repeated(company, now):
        def write(trip=trip, weekdays=weekdays, count=count):
            names = ' and '.join(WEEKDAYS[number] for number in weekdays)
            return suggest(
                f'You keep planning this trip: {route(trip)}, for {trip.client.company_name}',
                f'It went out {count} times in the last six weeks, on {names}. Make it a regular trip, and the agent prepares each one for you to '
                f'approve. The form is filled in from trip {trip.id}, and nothing is saved until you check it.',
                link=f"/regular/new?trip={trip.id}&days={','.join(map(str, weekdays))}", repeat=True)
        ends = f'{trip.pickup_location.x:.2f},{trip.pickup_location.y:.2f}:{trip.drop_off_location.x:.2f},{trip.drop_off_location.y:.2f}'
        yield Problem(f"repeat:{trip.client_id}:{ends}:{'-'.join(map(str, weekdays))}", write)


def border_papers(company, now):
    """Trips to another country whose papers are not ready. The driver gets a message about the ones they carry."""
    for trip, codes, missing in not_ready(company.trips, now, BORDER_SOON):
        def write(trip=trip, missing=missing):
            names = list(dict.fromkeys(paper['name'] for paper in missing))
            count = f"{len(missing)} {'paper is' if len(missing) == 1 else 'papers are'} not ready"
            title = f'Border papers not ready: {route(trip)}'
            reason = f"{count}: {', '.join(names[:5])}{f' and {len(names) - 5} more' if len(names) > 5 else ''}."
            personal = list(dict.fromkeys(paper['name'] for paper in missing if paper['key'].endswith(f'@driver{trip.driver_id}')))
            if not personal:
                return suggest(title, reason, link=f'/trips/{trip.id}')
            contact = to_driver(trip.driver)
            text = letter(company, contact['name'], (
                f'Trip {trip.id}, {route(trip)}, crosses a border. The pickup is on {local(trip.pickup_time, trip.pickup_location)}. '
                'Please check that you have these with you, and that they are valid for the whole trip:\n\n'
                + '\n'.join(f'- {name}' for name in personal) + '\n\nTell us today if anything is missing.'
            ))
            return suggest(title, reason, Action.MESSAGE, f'/trips/{trip.id}', text, contact=contact)
        # Other countries, another truck or another driver need other papers, so that is a new problem
        yield Problem(f"border:{trip.id}:{'-'.join(codes)}:{trip.vehicle_id}:{trip.driver_id}", write, trip)


def stop_words(stop):
    return f"{stop['name'] or {'fuel': 'a fuel station', 'parking': 'truck parking'}.get(stop['kind'], 'a rest area')}"


def drivers_to_rest(trips, now):
    """Drivers near the end of their hours, with where they could stop and what they decided themselves."""
    for trip, driver, duty, found in needs_rest(trips, now):
        choice = choice_now(trip, driver, now)
        is_over = found['left'] == 0

        def write(trip=trip, driver=driver, found=found, choice=choice, is_over=is_over):
            who = person_name(driver)
            title = f"{who} {'has no driving time left' if is_over else 'has to rest soon'}: {route(trip)}"
            reason = 'They are still recorded as driving.' if is_over else f"They can drive for {long(timedelta(minutes=found['left']))} more, which is not enough to reach the drop-off."
            stop = found['stop']
            if stop:
                reason += f' The last place we know within their hours is {stop_words(stop)}.'
            if choice and choice.choice == RestChoice.Choice.KEEP:
                reason += f' They chose to keep driving: {choice.get_reason_display().lower()}.'
            elif choice:
                reason += f" They told us they will rest{f' at {choice.stop_name}' if choice.stop_name else ''}."
            options = rest_options(found['rules'], found['periods'], now)
            arrive, note = due_at(found, now, found['speed'].usual), ''
            if arrive and arrive > trip.drop_off_time:
                note = f' With the rest you may arrive around {local(arrive, trip.drop_off_location)}. That is fine, and we will tell the client.'
                reason += f' With the rest they may arrive {long(arrive - trip.drop_off_time)} after the planned time, so tell the client.'
            contact = to_driver(driver)
            text = letter(trip.company, contact['name'], (
                f"By your duty log you have {'no driving time left' if is_over else 'about ' + long(timedelta(minutes=found['left'])) + ' of driving left'}. "
                + (f'You could rest at {stop_words(stop)}.' if stop else 'Please stop at the first safe place.')
                + (f" A rest of {long(timedelta(minutes=options[0]['rest_minutes']))} gives you more time." if options else '')
                + f'{note} If you are resting already, please record it. Read this only when you have stopped.'
            ))
            return suggest(title, reason, Action.MESSAGE, f'/trips/{trip.id}', text, contact=contact)
        # Running out, being over, and a driver who keeps going are each worth deciding on
        kept = f':kept{choice.id}' if choice and choice.choice == RestChoice.Choice.KEEP else ''
        yield Problem(f"{'over_hours' if is_over else 'rest'}:{trip.id}:{duty.id}{kept}", write, trip)


def tired_drivers(trips, now):
    for trip in trips:
        for driver in filter(None, (trip.driver, trip.co_driver)):
            choice = choice_now(trip, driver, now)
            if not choice or choice.choice != RestChoice.Choice.TIRED:
                continue

            def write(trip=trip, driver=driver, choice=choice):
                where = f' near {choice.place}' if choice.place else ''
                return suggest(
                    f'{person_name(driver)} is tired and will stop: {route(trip)}',
                    f'They told us {long(now - choice.made_at)} ago{where}. They did the right thing. '
                    f'The drop-off is planned for {local(trip.drop_off_time, trip.drop_off_location)}, so check whether the client needs a new time.',
                    link=f'/trips/{trip.id}',
                )
            yield Problem(f'tired:{choice.id}', write, trip)


def tight_trips(company, now):
    """Planned trips that one driver cannot finish in time and still rest. Better known now than on the road."""
    trips = company.trips.filter(status=Trips.Status.PLANNED, pickup_time__gt=now, pickup_time__lt=now + PLAN_AHEAD, co_driver=None)
    for trip in trips.exclude(vehicle=None).select_related('vehicle__registration_country', 'company').order_by('pickup_time', 'id')[:SHOWN]:
        best = too_tight(trip, now)
        if not best:
            continue

        def write(trip=trip, best=best):
            return suggest(
                f'Not enough time to rest: {route(trip)}',
                f'Even without a delay, one driver who takes the rests the rules ask for arrives {long(best - trip.drop_off_time)} after the planned '
                'drop-off. Give it more time or add a co-driver, so nobody has to choose between resting and being on time.',
                link=f'/trips/{trip.id}/edit',
            )
        yield Problem(f'tight:{trip.id}:{trip.pickup_time.isoformat()}:{trip.drop_off_time.isoformat()}', write, trip)


def papers(company):
    drivers = {driver.id: driver for driver in company.drivers.filter(licence_expiry__isnull=False)}
    for line in papers_running_out(company):
        def write(line=line):
            is_over, date = line['expiry']['status'] == 'expired', parse_date(line['expiry']['date'])
            title = f"{line['name']}: {line['document']} {'has expired' if is_over else 'expires soon'}"
            reason = f"It {'expired' if is_over else 'expires'} on {day(date)}."
            if line['page'] != 'drivers':
                return suggest(title, reason + (' Renew it, then add the new one.' if line['page'] == 'documents' else ' Renew it, then save the new date.'), link=f"/{line['page']}")
            contact = to_driver(drivers[line['id']])
            text = letter(company, contact['name'], (
                f"Your driving licence {'expired' if is_over else 'expires'} on {day(date)}. "
                'Please renew it, then save the new date on your profile.'
            ))
            return suggest(title, reason, Action.MESSAGE, '/drivers', text, contact=contact)
        yield Problem(
            f"paper:{line['page']}:{line['id']}:{line['document']}:{line['expiry']['date']}:{line['expiry']['status']}", write)


def deliveries_to_close(trips, now):
    for trip in trips:
        steps = list(trip.steps.all())
        if not steps or steps[-1].kind != TripStep.Kind.DELIVERED:
            continue

        def write(trip=trip, last=steps[-1]):
            signed = f' and signed for by {last.receiver_name}' if last.signature else f' to {last.receiver_name}' if last.receiver_name else ''
            return suggest(
                f'Delivered, ready to close: {route(trip)}', f'It was delivered{signed} {long(now - last.happened_at)} ago. '
                'Once it is completed, drivers can no longer add to it.', Action.CLOSE_TRIP, f'/trips/{trip.id}',
            )
        yield Problem(f'delivered:{trip.id}', write, trip)


def bad_stops(company, now):
    """Sites that usually hold trucks past the free time, and sites where drivers did not feel safe."""
    for site in scorecards(company, now):
        stop, client_id = 'pickup' if site['stop'] == 'pickup' else 'drop-off', site['client']['id']
        where = f"{client_id}:{site['stop']}:{site['point'].x:.2f},{site['point'].y:.2f}"
        safe = site['answers']['is_safe']
        unsafe = safe['total'] - safe['yes']
        if unsafe >= 2 and unsafe * 3 >= safe['total']:  # one bad day is not a pattern
            def write_unsafe(site=site, stop=stop, unsafe=unsafe, total=safe['total']):
                note = f" One wrote: \"{site['notes'][0]['note']}\"" if site['notes'] else ''
                return suggest(
                    f"Drivers do not feel safe at the {stop} of {site['client']['name']}: {nearest_place(site['point']) or 'unnamed place'}",
                    f'{unsafe} of {total} said so.{note} Talk to your drivers and the client before the next trip there.', link='/sites')
            # Another driver saying so is news
            yield Problem(f'unsafe_stop:{where}:{unsafe}', write_unsafe)
        if site['level'] != 'slow' or site['last_visit'] < now - LOOK_BACK:
            continue

        def write(site=site, stop=stop, client_id=client_id):
            place, usual, free = nearest_place(site['point']) or 'your site', long(timedelta(minutes=site['usual_minutes'])), long(timedelta(minutes=site['free_minutes']))
            client = company.clients.get(id=client_id)
            contact = to_client(client)
            reason = (
                f"Trucks usually wait {usual} there. The free time was used up on {site['over_visits']} of {site['known']} visits, "
                f"which cost {long(timedelta(minutes=site['lost_minutes']))} in a year."
            )
            if site['late_visits']:
                reason += f" Your own truck was late on {site['late_visits']} of {site['visits']} visits, so check that first."
            return suggest(
                f"{client.company_name} often holds trucks at the {stop}: {place}", reason, Action.MESSAGE, '/sites',
                letter(company, contact['name'], (
                    f'We looked at the times our drivers recorded at your {stop} in {place}. Our trucks usually wait {usual} there, '
                    f"and the agreed free time of {free} was used up on {site['over_visits']} of the last {site['known']} visits. "
                    'Could we agree on a fixed time slot, or another way to release the truck sooner? We are happy to share the times.'
                )), contact=contact)
        # Once a month at most, so a client is not written to every week
        yield Problem(f'slow_stop:{where}:{now:%Y-%m}', write)


def empty_returns(company, now):
    """Trucks that would drive back empty: a load for the way back, or else a client to ask. Nobody is used twice."""
    used, asked = set(), set()
    for leg, options, _ in find_returns(company, now):
        if leg.metres < LONG_EMPTY or leg.free_at > now + RETURN_SOON:
            continue
        truck, place = leg.trip.vehicle.registration_number, nearest_place(leg.place) or 'its drop-off'
        far = in_unit(leg.metres, company)
        reason = f"After trip {leg.trip.id}, {truck} would drive {far['value']:,} {far['unit']} empty."
        best = next((one for one in options if (one['kind'], one['id']) not in used), None)
        if best:
            used.add((best['kind'], best['id']))

            def write(leg=leg, best=best, truck=truck, place=place, reason=reason):
                saved = f"{best['saved']['value']:,} {best['saved']['unit']}"
                check = f" Check first: {' '.join(best['check'])}" if best['check'] else ''
                return suggest(
                    f"A load for the way back from {place}: {best['name']}",
                    f"{reason} Taking {best['pickup'] or 'the pickup'} to {best['drop_off'] or 'the drop-off'} saves {saved} of that, and "
                    f"{person_name(leg.trip.driver)} has the hours for it.{check} Open the record to see it filled in.", link=best['link'])
            yield Problem(f"return_load:{leg.trip.id}:{best['kind']}{best['id']}", write, leg.trip)
            continue
        client = next((one for one, _ in clients_near(company, leg, now) if one.id not in asked), None)
        if client:
            asked.add(client.id)

            def write_client(leg=leg, client=client, truck=truck, place=place, reason=reason):
                return suggest(
                    f'{truck} comes back empty from {place}', f'{reason} {client.company_name} has had cargo collected near there, so ask them for a load.',
                    Action.MESSAGE, '/returns', ask_text(company, client, leg), contact=to_client(client))
            yield Problem(f'empty_return:{leg.trip.id}', write_client, leg.trip)


def proof(question):
    """An answer from what is on record. Where nothing is, it only promises to look."""
    invoice, trip, About = question.invoice, question.invoice.trip, InvoiceAnswer.About
    points = {'pickup': trip.pickup_location, 'drop_off': trip.drop_off_location}
    look = 'We are checking this, and will come back to you.'
    if question.about == About.WAITING:
        lines = [
            f"At the {'pickup' if stop['stop'] == 'pickup' else 'drop-off'}, the truck was planned for {local(stop['planned_at'], points[stop['stop']])} and arrived "
            f"{local(stop['arrived_at'], points[stop['stop']])}. It was released {local(stop['ended_at'], points[stop['stop']])}, so it waited "
            f"{long(timedelta(minutes=stop['waited_minutes']))}. The agreed free time is {long(timedelta(minutes=stop['free_minutes']))}."
            for stop in stops(trip, timezone.now()) if stop['over_minutes'] and stop['ended_at']
        ]
        if lines and invoice.waiting_fee:
            return ' '.join(lines) + (
                f' The invoice charges {long(timedelta(minutes=invoice.waiting_minutes))} at {cash(invoice.waiting_rate, invoice.currency)} an hour. '
                'The clock starts when the truck arrives, or at the planned time if it is early.')
    elif question.about == About.FUEL and invoice.fuel_note:
        return f'This is how the fuel amount was worked out. {invoice.fuel_note} You can check this price with the source it names.'
    elif question.about == About.DELIVERY:
        delivered = delivery_of(trip)
        if delivered:
            by = f' by {delivered.receiver_name}' if delivered.receiver_name else ''
            return (
                f"The goods were received{by} on {local(delivered.happened_at, trip.drop_off_location)}. "
                f"{'The signature is on this page.' if delivered.signature else 'The driver recorded that they could not sign.'} "
                'If something was missing or damaged, please tell us what, and how much.')
    elif question.about == About.PAID:
        look = 'We are looking for your payment, and will confirm it as soon as we find it. If you did not send the date and the reference yet, please do.'
    elif question.about == About.PRICE:
        look = f'The price on this invoice is {cash(invoice.price, invoice.currency)} before tax and extras. We are checking it against what we agreed, and will come back to you.'
    return look


def questions(company):
    """A client says a bill is wrong. Each day without an answer is a day later that it is paid."""
    for one in open_questions(company).select_related('invoice__trip', 'invoice__client'):
        def write(one=one):
            invoice = one.invoice
            reason = f'{one.name} wrote about "{one.get_about_display()}" {long(timezone.now() - one.created_at)} ago: "{one.note}"'
            if one.about == InvoiceAnswer.About.PAID:
                reason += ' Look in your bank account first. If the money is there, mark the invoice as paid instead.'
            else:
                reason += ' If they are right, cancel the invoice and make a new one instead.'
            contact = {'name': invoice.client_contact or invoice.client_name, 'email': invoice.client_email, 'phone': invoice.client.phone if invoice.client else ''}
            return suggest(f'{invoice.client_name} has a question about {invoice.name}', reason, Action.REPLY, f'/invoices/{invoice.id}', proof(one), contact=contact)
        yield Problem(f'question:{one.id}', write, one.invoice.trip, owner_only=True)


def late_payments(company):
    asked = set(open_questions(company).values_list('invoice', flat=True))
    for invoice in overdue(company).prefetch_related('answers'):
        if invoice.id in asked:  # they get an answer first, not a reminder
            continue

        def write(invoice=invoice):
            total, late = cash(invoice.total, invoice.currency), (timezone.localdate() - invoice.due_on).days
            days = f"{late} {'day' if late == 1 else 'days'}"
            link = invoice.links.filter(ended_at=None).first()
            client = invoice.trip.client  # for the phone. The name and email are the ones on the invoice.
            contact = {
                'name': invoice.client_contact or invoice.client_name, 'email': invoice.client_email,
                'phone': client.phone if client and client.company_name == invoice.client_name else '',
            }
            text = letter(company, contact['name'], (
                f'Invoice {invoice.name} for {total} was due on {day(invoice.due_on)}. '
                'If you have already paid it, thank you, and please ignore this message. '
                'If not, could you please tell us when we can expect the payment?'
                + (f'\n\nYou can see it here, with the proof of delivery:\n{settings.FRONTEND_URL}/bill#{link.code}' if link else '')
            ))
            return suggest(
                f'{invoice.name} is overdue: {invoice.client_name}',
                f"{total} was due {days} ago.{' They said it looks right.' if invoice.said == 'right' else ''}",
                Action.MESSAGE, f'/invoices/{invoice.id}', text, contact=contact,
            )
        yield Problem(f'overdue:{invoice.id}', write, invoice.trip, owner_only=True)


def statements(company):
    """In the first days of a month, a message for each client with their statement of the last one."""
    today = timezone.localdate()
    if today.day > STATEMENT_DAYS:
        return
    start, groups = month_before(today.replace(day=1)), {}
    has_link = set(working_links().filter(client__company=company, month=start).values_list('client', flat=True))
    for invoice in invoices_of(company, start).exclude(client__in=has_link).select_related('client'):
        groups.setdefault(invoice.client, []).append(invoice)
    for client, invoices in sorted(groups.items(), key=lambda group: (group[0].company_name.lower(), group[0].id)):
        found = sums(invoices, start)
        if not is_worth_sending(found):
            continue

        def write(client=client, found=found):
            def add_up(name):
                return ' and '.join(cash(one[name], one['currency']) for one in found if one[name])
            month, added, paid = f'{start:%B %Y}', add_up('invoiced'), add_up('paid')
            owed, now, late = add_up('closing'), add_up('owed_today'), add_up('overdue')
            facts = [f'New invoices: {added}.' if added else '', f'Payments: {paid}. Thank you.' if paid else '']
            facts.append(f'Owed at the end of the month: {owed}.' if owed else 'Nothing was owed at the end of the month.')
            if owed and now != owed:
                facts.append(f'Still owed today: {now}.' if now else 'It has all been settled since then.')
            contact = to_client(client)
            text = letter(company, contact['name'], (
                f'Here is your statement for {month}.\n' + '\n'.join(filter(None, facts))
                + f'\n\nYou can see every invoice, with the proof of delivery, here:\n{LINK_GOES_HERE}\n\nIf something does not match your records, please tell us.'))
            return suggest(
                f'Send {client.company_name} their statement for {month}',
                f"{f'They owed {owed} at the end of the month' if owed else 'They owed nothing at the end of the month'}{f', of which {late} was overdue' if late else ''}. "
                'Approving makes a private link to the statement. You then send the message yourself.',
                Action.MESSAGE, f'/statements/{client.id}/{month_name(start)}', text, contact=contact, statement={'client': client.id, 'month': month_name(start)})
        yield Problem(f'statement:{client.id}:{month_name(start)}', write, owner_only=True)


def asking_while_owing(company):
    """A client who asks for another truck while older invoices are not paid. Nothing is refused: the owner decides."""
    records = pay_records(company)
    if not any(record['level'] == 'owes' for record in records.values()):
        return
    for one in company.load_requests.filter(status=LoadRequest.Status.OPEN).select_related('company').order_by('pickup_date', 'id'):
        client, is_sure = client_of(one)
        record = client and records.get(client.id)
        if not record or record['level'] != 'owes':
            continue

        def write(one=one, client=client, is_sure=is_sure, record=record):
            names, count, late = ', '.join(record['overdue']), len(record['overdue']), record['oldest_days']
            owed = ' and '.join(cash(line['overdue'], line['currency']) for line in record['owed'] if line['overdue'])
            reason = f"{owed} is overdue ({names}), the oldest by {late} {'day' if late == 1 else 'days'}."
            if record['usual_days'] and record['usual_days'] > 0:
                reason += f" They usually pay {record['usual_days']} {'day' if record['usual_days'] == 1 else 'days'} late."
            asked = open_questions(company).filter(invoice__client=client).values_list('invoice__number', flat=True)
            if asked:
                reason += f" They have a question about {', '.join(f'INV-{number:04d}' for number in asked)}, so answer that first."
            reason += ' You can ask for the payment first, or ask to be paid before this trip.'
            if not is_sure:
                reason += ' Only the name matches your client, not the email, so check that the request is really from them.'
            contact = to_client(client)  # never the details typed in the request, which could be anyone's
            text = letter(company, contact['name'], (
                f"{f'Thank you for asking us for a truck from {one.pickup_name} to {one.drop_off_name}. ' if is_sure else ''}"
                f"Our records show that {'these invoices are' if count > 1 else 'this invoice is'} overdue: {names}, {owed} in total. "
                f"Could you please tell us when we can expect the payment{', so we can plan your next trip' if is_sure else ''}? "
                'If you have already paid, thank you, and please tell us the date.'))
            return suggest(f'{client.company_name} asks for a truck, and still owes you', reason, Action.MESSAGE, '/requests', text, contact=contact)
        yield Problem(f"owes:{one.id}:{len(record['overdue'])}", write, owner_only=True)


def finished_trips(company, now):
    """Deliveries nobody billed for, and trips that cost more than they earned."""
    trips = with_money(company.trips.filter(
        status=Trips.Status.COMPLETED, drop_off_time__gt=now - LOOK_BACK, drop_off_time__lte=now,
    )).order_by('drop_off_time', 'id')
    last = company.invoices.order_by('-number').first()
    for trip in trips:
        money = trip_money(trip)
        if not active_invoice(trip) and trip.price != 0:  # a price of 0 is a trip nobody pays for
            yield Problem(f'no_invoice:{trip.id}', lambda trip=trip: bill(trip, last, now), trip, owner_only=True)
        if money['profit'] is not None and money['profit'] < 0:
            def write(trip=trip, money=money):
                currency = money['currency']
                most = max(money['cost_lines'], key=lambda line: line['amount'])
                return suggest(
                    f'This trip lost money: {route(trip)}',
                    f"It earned {cash(money['income'], currency)} and lost {cash(-money['profit'], currency)}. "
                    f"The biggest cost was {most['name'].lower()}, {cash(most['amount'], currency)}. "
                    'Check that the costs are right, and whether the price still works.', link=f'/trips/{trip.id}',
                )
            yield Problem(f'losing:{trip.id}', write, trip, owner_only=True)


def bill(trip, last, now):
    title, link = f'No invoice yet: {route(trip)}', f'/trips/{trip.id}'
    missing = 'a client' if not trip.client else 'a price' if trip.price is None else None
    if missing:
        return suggest(title, f'The trip is completed, but it needs {missing} before you can send an invoice.', link=link)
    if not last:
        return suggest(title, (
            'Make your first invoice yourself, with your tax and how to pay. After that, the agent can prepare them the same way.'
        ), link=link)
    waiting = waiting_fee(trip, now)
    reason = f'The trip for {trip.client.company_name} is completed, but was not invoiced. Tax and payment details are the same as on {last.name}.'
    if waiting['fee']:
        reason += f" The truck was held {long(timedelta(minutes=waiting['over_minutes']))} past the free time, so the waiting fee is included."
    elif waiting['over_minutes']:
        reason += ' There was waiting to charge, but this client has no waiting fee in the same currency.'
    fuel = fuel_surcharge(trip)
    if is_added(fuel):
        reason += f" {fuel['note']} It is included, as you agreed with this client."
    elif fuel and fuel['was_priced'] and fuel['amount']:
        reason += ' Your fuel agreement is not used, because this price was worked out with a newer fuel price. Open the record if you want to add it.'
    elif fuel and fuel['problem'] == 'no_price':
        reason += ' You have a fuel agreement with this client, but there is no official diesel price for that day, so nothing is added.'
    charged = fuel['amount'] if is_added(fuel) else 0
    subtotal = trip.price + waiting['fee'] + charged
    return suggest(title, reason, Action.INVOICE, link, invoice={
        'client': trip.client.company_name, 'currency': trip.price_currency, 'price': str(trip.price),
        'waiting_fee': str(waiting['fee']), 'fuel_surcharge': str(charged), 'subtotal': str(subtotal), 'tax_percent': str(last.tax_percent),
        'due_on': str(timezone.localdate() + PAY_WITHIN), 'notes': last.notes,
    })


def dearer_fuel(company, now):
    """Jobs that were priced before the official fuel price went up. The page can't undo a price, but the owner can still talk to the client."""
    today, jobs = timezone.localdate(), []
    asked = company.load_requests.exclude(price=None).select_related('pickup_town__country', 'trip')
    for one in asked.filter(Q(status=LoadRequest.Status.OPEN) | Q(trip__status=Trips.Status.PLANNED, trip__pickup_time__gt=now)).order_by('pickup_date', 'id'):
        trip, figures = one.trip, one.estimate
        # A price that was changed on the trip was chosen later, on a day nobody saved
        if figures.get('units') != units_of(company).consumption or trip and (trip.price, trip.price_currency) != (one.price, one.price_currency):
            continue
        litres = litres_for(company, figures.get('distance'), figures.get('empty_percent'), figures.get('consumption'))
        link = f'/trips/{trip.id}' if trip else '/requests'
        jobs.append((f"{'trip' if trip else 'request'}:{trip.id if trip else one.id}", one, one.pickup_town and one.pickup_town.location, figures.get('priced_on'), litres, link, trip))
    # With a fuel agreement, the client pays for the change (see surcharge.py)
    for one in company.regular_trips.filter(is_paused=False).exclude(price=None).exclude(priced_on=None).exclude(ends_on__lt=today).exclude(
            client__fuel_base__isnull=False).select_related('pickup_town__country').order_by('id'):
        jobs.append((f'regular:{one.id}', one, one.pickup_location, str(one.priced_on), None, f'/regular/{one.id}/edit', None))
    days = [parse_date(job[3]) for job in jobs if job[3]]
    if not days:
        return
    official = Official(min(days))
    for key, one, point, priced_on, litres, link, trip in jobs:
        old = priced_on and official.for_job(company, one.pickup_town, point, parse_date(priced_on))
        new = old and official.for_job(company, one.pickup_town, point, today)
        if not new or (new.country, new.currency) != (old.country, old.currency) or new.price < old.price * Decimal(1 + DEARER):
            continue
        change = float(new.price / old.price) - 1

        def write(key=key, one=one, litres=litres, link=link, trip=trip, old=old, new=new, change=change):
            kind = key.split(':')[0]
            if kind == 'regular':
                road = find_road(one.pickup_location, one.drop_off_location)
                figures = usual_figures(company, one.price_currency, units_of(company), now)
                litres = litres_for(company, road and in_unit(road['metres'], company)['value'], figures['empty_percent']['value'], figures['consumption']['value'])
            reason = (
                f'A litre was {cash(old.price, old.currency)} when you chose the price, and is {cash(new.price, new.currency)} since {day_of(new.starts_on)} '
                f'({SOURCE_OF[new.country].name}). Your price is {cash(one.price, one.price_currency)}.')
            if litres:
                more = cash(litres * (new.price - old.price), new.currency)
                reason += f" {'Each trip' if kind == 'regular' else 'This job'} now costs about {more} more in fuel."
            reason += {
                'request': ' Work out the price again before you accept it.',
                'trip': ' Talk to the client about it before the truck leaves, or keep the price if the profit still works.',
                'regular': ' Change the price for the next trips, or keep it if the profit still works.',
            }[kind]
            return suggest(f'Fuel is {change:.0%} dearer since you priced this: {one.pickup_name} to {one.drop_off_name}', reason, link=link)
        # Asked again if they choose another price, or for every 5% it gets worse
        yield Problem(f'dearer_fuel:{key}:{priced_on}:{int(change / DEARER)}', write, trip, owner_only=True)


def old_prices(company, now):
    """Figures the owner typed for prices, when trip after trip shows something else."""
    for name, typed, better, off, trips in old_figures(company, now):
        change = (float(better) - float(typed)) / float(typed)
        # Miles per gallon are the other way round: less is worse
        costs_more = (change > 0) != (name == 'consumption' and units_of(company) is not METRIC)

        def write(name=name, typed=typed, better=better, off=off, trips=trips, costs_more=costs_more):
            follows = 'use the official price where there is one, and else your records' if name == 'fuel_price' and company.country and company.country.code in SOURCE_OF else 'follow your records, and keep following them'
            return suggest(
                f"Your usual {LEARNED[name]} {'looks too low' if float(better) > float(typed) else 'looks too high'}",
                f'You typed {typed}, but it was clearly different on {off} of the last {trips} trips. Your records say {better}. '
                f"{'Prices worked out with it leave you less than you think.' if costs_more else 'Prices worked out with it may be higher than they need to be.'} "
                f'If you approve, new estimates {follows}. Saved prices do not change.',
                Action.FOLLOW, '/requests', figure={'name': name, 'from': typed, 'to': better})
        # Asked again if they type another figure, or for every 20% it gets worse
        yield Problem(f'figure:{name}:{typed}:{int(change * 5)}', write, owner_only=True)


def fuel_to_check(company, now):
    """Fill-ups that do not fit, and one message a week for each driver whose receipts are missing."""
    fills = lately(company, now, FUEL_BACK)
    looker, missing = Looker(company, fills), {}
    for one in fills:
        checks = looker.look(one)
        if needs_look(checks) and not one.checked_at:
            def write(one=one, checks=checks):
                units = units_for(one.vehicle)
                who = f'{person_name(one.driver)} added' if one.driver else 'Someone added'
                return suggest(
                    f"Fuel to check: {one.vehicle.registration_number}{f', near {one.place}' if one.place else ''}",
                    f"{who} {float(one.litres / units.litres):,.0f} {units.volume} for {cash(one.cost, one.currency)}, {long(now - one.filled_at)} ago. "
                    + ' '.join(check['text'] for check in checks if check['level'] == 'check') + ' There may be a good reason, so ask first.',
                    link='/fuel')
            yield Problem(f'fuel_check:{one.id}', write, one.trip)
        if has_no_receipt(checks) and one.driver and now - RECEIPT_WEEK < one.filled_at < now - RECEIPT_WAITS:
            missing.setdefault(one.driver, []).append(one)
    for driver, ones in missing.items():
        def write_missing(driver=driver, ones=ones):
            contact, count = to_driver(driver), len(ones)
            lines = '\n'.join(
                f"- {day(one.filled_at)}, {one.vehicle.registration_number}{f', near {one.place}' if one.place else ''}, {cash(one.cost, one.currency)}" for one in ones[:10])
            return suggest(
                f"{person_name(driver)}: {count} fuel receipt{'s are' if count > 1 else ' is'} missing",
                'Receipts protect the driver as well as the company. They can add a photo on the trip, also after it is closed.', Action.MESSAGE, '/fuel',
                letter(company, contact['name'], (
                    f"Could you please add a photo of the receipt{'s' if count > 1 else ''} for this fuel? Open the trip in the app and look under Fuel.\n\n{lines}"
                    '\n\nIf you no longer have one, please tell us.')), contact=contact)
        yield Problem(f"receipts:{driver.id}:{now:%G-%V}", write_missing)


def find(company, is_owner):
    now = timezone.now()
    trips = company.trips.select_related('client', 'vehicle__registration_country', 'driver', 'co_driver', 'company').prefetch_related('steps')
    on_road = list(trips.filter(status=Trips.Status.IN_PROGRESS).order_by('drop_off_time', 'id'))
    held = list(held_trucks(company, on_road, now))
    yield from held
    delivered = {trip.id for trip in on_road if any(step.kind == TripStep.Kind.DELIVERED for step in trip.steps.all())}
    moving = [trip for trip in on_road if trip.id not in delivered]
    yield from breakdowns(company, moving, now)
    yield from cargo_differences(company, now)
    yield from tired_drivers(moving, now)
    yield from drivers_to_rest(moving, now)
    # A truck held at a stop gets one message, not a second one for being late
    known = delivered | {problem.trip.id for problem in held}
    yield from late_trips(company, [trip for trip in on_road if trip.drop_off_time < now and trip.id not in known], now)
    yield from late_ahead(company, [trip for trip in moving if trip.drop_off_time >= now and trip.id not in known], now)
    yield from late_trips(company, trips.filter(status=Trips.Status.PLANNED, pickup_time__lt=now).order_by('pickup_time', 'id'), now)
    yield from missed_slots(company, now)
    yield from trips_said_no_to(company, now)
    yield from slots_to_book(company, now)
    yield from regular_trips(company, now)
    yield from trucks_to_swap(company, now)
    yield from problems_with_trucks(company, now)
    yield from services_due(company, now)
    yield from border_papers(company, now)
    yield from tight_trips(company, now)
    yield from deliveries_to_close(on_road, now)
    yield from empty_returns(company, now)
    yield from trips_to_repeat(company, now)
    yield from bad_stops(company, now)
    yield from fuel_to_check(company, now)
    if is_owner:  # money is for owners only
        yield from questions(company)
        yield from asking_while_owing(company)
        yield from late_payments(company)
        yield from statements(company)
        yield from finished_trips(company, now)
        yield from dearer_fuel(company, now)
        yield from old_prices(company, now)
    yield from papers(company)


# --- Saving what was found, and what people decided ---

def seen_by(user):
    suggestions = user.membership.company.suggestions.select_related('decided_by')
    return suggestions if user.membership.is_owner else suggestions.filter(owner_only=False)


def version_of(details):
    """Changes when what Approve would do changes, so nobody approves something they did not see."""
    offer = json.dumps([details['action'], details['offer']], cls=DjangoJSONEncoder, sort_keys=True)
    return hashlib.sha256(offer.encode()).hexdigest()[:16]


def refresh(user):
    """Brings the saved suggestions up to date. Returns the ones to decide, and how many there are in all."""
    company, saved = user.membership.company, seen_by(user)
    problems = list(find(company, user.membership.is_owner))
    keys = [problem.key for problem in problems]
    saved.filter(status=Status.OPEN).exclude(key__in=keys).update(
        status=Status.SETTLED, decided_at=timezone.now(), result='The problem went away before anyone decided.',
    )
    decided = set(saved.filter(key__in=keys, status__in=[Status.APPROVED, Status.DISMISSED]).values_list('key', flat=True))
    waiting = [problem for problem in problems if problem.key not in decided]
    lines = []
    for problem in waiting[:SHOWN]:
        details = {**problem.write(), 'trip': problem.trip, 'owner_only': problem.owner_only}
        line, is_new = company.suggestions.get_or_create(key=problem.key, defaults=details)
        if line.status == Status.SETTLED:  # it came back
            details.update(status=Status.OPEN, decided_at=None, result='')
        elif line.status != Status.OPEN:  # decided a moment ago by someone else
            continue
        changed = [name for name, value in details.items() if getattr(line, name) != value]
        if not is_new and changed:
            for name in changed:
                setattr(line, name, details[name])
            line.save(update_fields=changed)
        lines.append(line)
    return lines, len(waiting)


def show(suggestion):
    by = suggestion.decided_by
    return {
        **{name: getattr(suggestion, name) for name in (
            'id', 'title', 'reason', 'action', 'link', 'message', 'offer', 'status', 'created_at', 'decided_at', 'result',
        )},
        'urgent': suggestion.key.split(':')[0] in ('declined', 'no_answer', 'unsafe_stop', 'tired', 'rest', 'over_hours', 'waiting', 'late_finish', 'late_start', 'late_ahead', 'slot_missed', 'slot_will_miss', 'truck_papers', 'truck_held', 'breakdown', 'cargo', 'truck_off', 'truck_check', 'border', 'overdue', 'owes', 'question')
        or suggestion.offer.get('regular', {}).get('is_soon', False),
        'version': version_of({'action': suggestion.action, 'offer': suggestion.offer}),
        'decided_by': by and (by.get_full_name() or by.username),
    }


@api_view(['GET'])
@permission_classes([IsOffice])
def api_agent(request):
    if request.query_params.get('show') != 'history':
        update_soon()
        lines, total = refresh(request.user)
        return Response({'suggestions': [show(line) for line in lines], 'total': total})
    try:
        page = min(max(int(request.query_params.get('page', 1)), 1), 100_000)
    except ValueError:
        page = 1
    past = seen_by(request.user).exclude(status=Status.OPEN).order_by('-decided_at', '-id')
    found = list(past[(page - 1) * SHOWN:page * SHOWN + 1])
    return Response({'suggestions': [show(line) for line in found[:SHOWN]], 'more': len(found) > SHOWN})


class DecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=['approve', 'dismiss'])
    version = serializers.CharField(max_length=16, required=False)
    message = serializers.CharField(max_length=2000, required=False, allow_blank=True)


def carry_out(suggestion, details, user):
    """Does what was approved. Returns what happened, or a reason it could not be done."""
    trip, offer = suggestion.trip, details['offer']
    if suggestion.action == Action.CLOSE_TRIP:
        trip.status = Trips.Status.COMPLETED
        trip.save(update_fields=['status'])
        return 'The trip was marked as completed.', None
    if suggestion.action == Action.SWAP_TRUCK:
        trip.vehicle_id = offer['truck']['id']
        trip.save(update_fields=['vehicle'])
        return f"The truck was changed from {offer['truck']['from']} to {offer['truck']['to']}.", None
    if suggestion.action == Action.OFFER:
        wanted = offer['next']
        company = suggestion.company
        problem = offer_to(trip, company.drivers.get(id=wanted['driver']['id']), company.vehicles.get(id=wanted['truck']['id']), user)
        if problem:
            return None, problem
        return f"The trip was offered to {wanted['driver']['name']}, with {wanted['truck']['name']}.", None
    if suggestion.action == Action.REGULAR:
        company, wanted, day_wanted = suggestion.company, offer['next'], parse_date(offer['regular']['day'])
        suggestion.trip = make_trip(
            company.regular_trips.select_related('company', 'client').get(id=offer['regular']['id']), day_wanted,
            company.drivers.get(id=wanted['driver']['id']), company.vehicles.get(id=wanted['truck']['id']), user)
        suggestion.link = f'/trips/{suggestion.trip.id}'
        asked = ', who is asked to accept it' if suggestion.trip.offers.exists() else ''
        return f"Trip {suggestion.trip.id} was planned with {wanted['truck']['name']} for {wanted['driver']['name']}{asked}.", None
    if suggestion.action == Action.FOLLOW:
        wanted = offer['figure']
        follow_records(Company.objects.get(id=suggestion.company_id), wanted['name'])  # locked by api_agent_decision
        return f"The usual {LEARNED[wanted['name']]} is not fixed any more. You had typed {wanted['from']}, and your records say {wanted['to']}.", None
    if suggestion.action == Action.INVOICE:
        wanted = offer['invoice']
        invoice, problem = create_invoice(trip, wanted['due_on'], wanted['tax_percent'], wanted['notes'], include_waiting=True, include_fuel=Decimal(wanted['fuel_surcharge']) != 0)
        if problem:
            return None, problem
        suggestion.link = f'/invoices/{invoice.id}'
        return f'Invoice {invoice.name} was made, for {cash(invoice.total, invoice.currency)}.', None
    if suggestion.action == Action.REPLY:
        if not save_reply(int(suggestion.key.split(':')[1]), suggestion.message, user):
            return None, 'This question was already answered.'
        return "Your answer is on the client's private page of this invoice.", None
    if suggestion.action == Action.MESSAGE and 'statement' in offer:
        client = suggestion.company.clients.get(id=offer['statement']['client'])
        link = link_for(client, parse_date(f"{offer['statement']['month']}-01"), user)
        suggestion.message = suggestion.message.replace(LINK_GOES_HERE, f'{settings.FRONTEND_URL}/statement#{link.code}')
        return 'The private link was made and the message was approved, to be sent by a person.', None
    if suggestion.action == Action.MESSAGE:
        return 'The message was approved, to be sent by a person.', None
    if suggestion.key.startswith('fuel_check:'):
        mark_checked(FillUp.objects.get(id=int(suggestion.key.split(':')[1])), user)
    return 'Marked as handled.', None


@api_view(['POST'])
@permission_classes([IsOffice])
def api_agent_decision(request, suggestion_id):
    """Approve or dismiss one. The problem is checked again first, because the page may be a minute old."""
    get_object_or_404(seen_by(request.user), id=suggestion_id)
    serializer = DecisionSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    with transaction.atomic():
        # One decision at a time in a company, so two people can't approve the same fix twice
        company = Company.objects.select_for_update().get(id=company_of(request).id)
        suggestion = seen_by(request.user).select_related(None).get(id=suggestion_id)
        if suggestion.status != Status.OPEN:
            return refuse('This was already decided or solved.')
        if data['decision'] == 'dismiss':
            suggestion.status, suggestion.result = Status.DISMISSED, ''
            kind, *rest = suggestion.key.split(':')
            if kind in ('regular', 'regular_stuck'):
                regular = RegularTrip.objects.filter(company=company, id=int(rest[0])).first()
                if not regular or not skip(regular, parse_date(rest[1]), request.user):
                    return refuse(DEALT_WITH)
                suggestion.result = 'This day is skipped. You can bring it back under Regular trips.'
        else:
            if suggestion.trip_id:
                Trips.objects.select_for_update().get(id=suggestion.trip_id)
            problem = next((one for one in find(company, request.user.membership.is_owner) if one.key == suggestion.key), None)
            if not problem:
                return refuse('This problem is already solved, so nothing was changed.')
            details = problem.write()
            if data.get('version') != version_of(details):
                return refuse('This suggestion has changed since you opened it. Please look at it again.')
            if suggestion.action in (Action.MESSAGE, Action.REPLY):
                if not data.get('message'):
                    raise serializers.ValidationError({'message': 'Please write a message.'})
                suggestion.message = data['message']
            result, reason = carry_out(suggestion, details, request.user)
            if reason:
                return refuse(reason)
            suggestion.status, suggestion.result = Status.APPROVED, result
        suggestion.decided_by, suggestion.decided_at = request.user, timezone.now()
        suggestion.save()
    return Response(show(suggestion))
