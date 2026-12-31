"""
The bell: new trips for drivers, late trips, and papers running out.

Nothing runs in the background. Each time the bell asks, the things that need attention now are worked out.
The Notification table only remembers which of them each person has read, so a renewed paper or a finished
trip leaves the bell by itself.
"""
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .bills import open_questions
from .borders import not_ready
from .dashboard import papers_running_out
from .goods import open_differences
from .models import Driver, Notification, TripOffer, Trips, TripStep, TruckProblem
from .money import overdue
from .permissions import InCompanyAnytime
from .places import nearest_place
from .rest import needs_rest
from .serializers import ExpiryField
from .sos import name_of
from .slots import current, in_trouble
from .steps import stage
from .truck_care import look_after, open_problems
from .views import trips_for

SHOWN = 30
BORDER_SOON = timedelta(days=3)
ENDED = timedelta(days=3)


def calls_for_help(user):
    for alert in user.membership.company.sos_alerts.filter(closed_at=None).select_related('user'):
        yield f'sos:{alert.id}', {
            'kind': 'sos', 'name': name_of(alert.user), 'place': alert.last_place or alert.place, 'time': alert.raised_at, 'link': '/sos',
        }


def late_trips(user, now):
    planned, on_road = Trips.Status.PLANNED, Trips.Status.IN_PROGRESS
    trips = trips_for(user).filter(
        Q(status=planned, pickup_time__lt=now) | Q(status=on_road, drop_off_time__lt=now),
    ).exclude(steps__kind=TripStep.Kind.DELIVERED)
    for trip in trips.order_by('-pickup_time', '-id'):
        kind, due = ('late_start', trip.pickup_time) if trip.status == planned else ('late_finish', trip.drop_off_time)
        # The time is part of the key, so a trip that is moved and then late again counts as new
        yield f'{kind}:{trip.id}:{due.isoformat()}', {'kind': kind, 'trip': trip, 'time': due}


def held_or_delivered(user, now):
    """For the office: a truck held longer than agreed, while there is still time to call, and trips to close."""
    trips = trips_for(user).filter(status=Trips.Status.IN_PROGRESS).exclude(steps=None).prefetch_related('steps')
    for trip in trips.order_by('drop_off_time', 'id'):
        now_at = stage(trip, now)
        waiting = now_at['waiting']
        if waiting and waiting['over_minutes'] > 0:
            yield f"waiting:{trip.id}:{waiting['stop']}", {
                'kind': 'waiting', 'trip': trip, 'time': waiting['counts_from'], 'stop': waiting['stop'],
            }
        elif now_at['step'] == TripStep.Kind.DELIVERED:
            yield f'delivered:{trip.id}', {'kind': 'delivered', 'trip': trip, 'time': list(trip.steps.all())[-1].happened_at}


def resting(user, now):
    """For the driver: rest soon. For the office: only once someone is past their hours and still driving."""
    trips = trips_for(user).filter(status=Trips.Status.IN_PROGRESS).exclude(steps__kind=TripStep.Kind.DELIVERED)
    trips = trips.select_related('vehicle__registration_country', 'driver', 'co_driver', 'company').prefetch_related('steps')
    for trip, driver, duty, found in needs_rest(trips, now):
        kind = 'over_hours' if found['left'] == 0 else 'rest'
        if (user.membership.is_office and kind == 'over_hours') or driver.user_id == user.id:
            yield f'{kind}:{trip.id}:{duty.id}', {'kind': kind, 'trip': trip, 'time': duty.started_at, 'name': driver.firstname}


def offers(user, now):
    """For the driver: a trip to answer. For the office: who said no or nothing, and for a day who said yes."""
    current = TripOffer.objects.filter(
        trip__company=user.membership.company_id, is_current=True, trip__status=Trips.Status.PLANNED,
    ).select_related('trip', 'driver').order_by('trip__pickup_time', 'id')
    if not user.membership.is_office:
        for offer in current.filter(driver__user=user, status=TripOffer.Status.OPEN):
            yield f'offer:{offer.id}', {'kind': 'offer', 'trip': offer.trip, 'time': offer.trip.pickup_time, 'link': '/'}
        return
    for offer in current:
        details = {'trip': offer.trip, 'name': offer.driver.firstname, 'time': offer.trip.pickup_time}
        if offer.status == TripOffer.Status.DECLINED:
            yield f'declined:{offer.id}', {'kind': 'declined', **details}
        elif offer.status == TripOffer.Status.OPEN and offer.answer_by < now:
            yield f'no_answer:{offer.id}', {'kind': 'no_answer', **details}
        elif offer.status == TripOffer.Status.ACCEPTED and offer.answered_at > now - timedelta(days=1):
            yield f'accepted:{offer.id}', {'kind': 'accepted', **details}


def slots_in_trouble(company, now):
    for slot, found in in_trouble(company, now):
        yield f"slot_{found['state']}:{slot.id}", {'kind': f"slot_{found['state']}", 'trip': slot.trip, 'name': slot.site.name, 'time': slot.starts_at}


def booked_slots(user, now):
    """For the driver: when a dock is booked or moved. A moved slot is a new one, so they hear it again."""
    slots = current(user.membership.company_id).filter(trip__in=trips_for(user), ends_at__gt=now).select_related('site', 'trip')
    for slot in slots.order_by('starts_at', 'id'):
        yield f'slot:{slot.id}', {'kind': 'slot', 'trip': slot.trip, 'name': slot.site.name, 'time': slot.starts_at}


def cargo_to_check(company, now):
    for trip, found in open_differences(company, now):
        yield f'cargo:{found.check.id}', {
            'kind': 'cargo', 'trip': trip, 'time': found.check.checked_at, 'text': found.texts[0], 'more': len(found.texts) - 1}


def trucks_to_repair(company):
    """For the office: problems that need someone now, and services that are over."""
    for problem in open_problems(company):
        if problem.is_unsafe or problem.safety == TruckProblem.Safety.UNSURE:
            yield f"truck_problem:{problem.id}:{'unsafe' if problem.is_unsafe else 'check'}", {
                'kind': 'truck_problem', 'name': problem.vehicle.registration_number, 'part': problem.get_part_display(), 'is_unsafe': problem.is_unsafe,
                'place': problem.place, 'time': problem.reported_at, 'link': f'/maintenance/{problem.vehicle_id}',
            }
    trucks = {truck.id: truck.registration_number for truck in company.vehicles.order_by('registration_number')}
    for truck_id, care in look_after(list(company.vehicles.all())).items():
        for service in care.services:
            if service.status == 'expired':
                yield f'service:{service.plan.id}:{service.last_on}', {
                    'kind': 'service', 'name': trucks[truck_id], 'service': service.plan.name, 'date': service.last_on, 'link': f'/maintenance/{truck_id}'}


def answered_problems(user, now):
    """For the driver: how a problem they reported ended. Silence is why people stop reporting."""
    ended = user.truck_problems.filter(closed_at__gt=now - ENDED, vehicle__company=user.membership.company_id).select_related('vehicle', 'repair')
    for problem in ended.order_by('-closed_at', '-id'):
        yield f'truck_done:{problem.id}', {
            'kind': 'truck_done', 'name': problem.vehicle.registration_number, 'part': problem.get_part_display(),
            'text': problem.repair.work if problem.repair else problem.outcome, 'time': problem.closed_at, 'link': '/maintenance'}


def new_trips(user, now):
    asked = TripOffer.objects.filter(driver__user=user, is_current=True, status=TripOffer.Status.OPEN)
    trips = trips_for(user).filter(status=Trips.Status.PLANNED, pickup_time__gte=now).exclude(offers__in=asked)
    for trip in trips.order_by('pickup_time', 'id'):
        yield f'new_trip:{trip.id}', {'kind': 'new_trip', 'trip': trip, 'time': trip.pickup_time}


def border_papers(user, now):
    """For the office and the drivers: a trip abroad leaves soon, and some of its border papers are not ready."""
    for trip, codes, missing in not_ready(trips_for(user), now, BORDER_SOON):
        yield f"border:{trip.id}:{'-'.join(codes)}", {
            'kind': 'border', 'trip': trip, 'time': trip.pickup_time, 'missing': len(missing),
        }


def paper(page, record_id, name, document, expiry):
    # The status is part of the key, so people hear once before a paper expires and once after
    key = f"paper:{page}:{record_id}:{document}:{expiry['date']}:{expiry['status']}"
    return key, {'kind': 'paper', 'name': name, 'document': document, 'expiry': expiry, 'link': f'/{page}'}


def needs_attention(user):
    """Everything this person should know now, as {key: details}, the most urgent first."""
    now = timezone.now()
    found = {**dict(resting(user, now)), **dict(offers(user, now)), **dict(late_trips(user, now)), **dict(border_papers(user, now))}
    if user.membership.is_office:
        found = {**dict(calls_for_help(user)), **dict(cargo_to_check(user.membership.company, now)), **dict(held_or_delivered(user, now)), **dict(slots_in_trouble(user.membership.company, now)), **found}
        found.update(
            (f'load_request:{one.id}', {
                'kind': 'load_request', 'name': one.company_name, 'pickup': one.pickup_name, 'drop_off': one.drop_off_name,
                'time': one.created_at, 'link': '/requests',
            }) for one in user.membership.company.load_requests.filter(status='open').order_by('pickup_date', 'id')
        )
        found.update(trucks_to_repair(user.membership.company))
        found.update(
            paper(line['page'], line['id'], line['name'], line['document'], line['expiry'])
            for line in papers_running_out(user.membership.company)
        )
        if user.membership.is_owner:
            found.update(
                (f'question:{one.id}', {
                    'kind': 'question', 'name': one.invoice.name, 'client': one.invoice.client_name, 'about': one.get_about_display(),
                    'time': one.created_at, 'link': f'/invoices/{one.invoice_id}',
                }) for one in open_questions(user.membership.company)
            )
            found.update(
                (f'overdue:{invoice.id}', {
                    'kind': 'overdue', 'name': invoice.name, 'client': invoice.client_name, 'date': invoice.due_on,
                    'link': f'/invoices/{invoice.id}',
                }) for invoice in overdue(user.membership.company)
            )
        return found
    me = Driver.objects.filter(user=user).first()
    if me and me.licence_expiry:
        expiry = ExpiryField().to_representation(me.licence_expiry)
        if expiry['status'] != 'valid':
            found.update([paper('profile', me.id, '', 'licence', expiry)])
    found.update(booked_slots(user, now))
    found.update(answered_problems(user, now))
    found.update(new_trips(user, now))
    return found


def show(notification, details):
    details = dict(details)
    trip = details.pop('trip', None)
    if trip:
        details.setdefault('link', f'/trips/{trip.id}')
        details.update(
            pickup=nearest_place(trip.pickup_location), drop_off=nearest_place(trip.drop_off_location),
        )
    return {'id': notification.id, 'is_read': notification.read_at is not None, **details}


class ReadSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=2**63 - 1), max_length=SHOWN)


@api_view(['GET', 'POST'])
@permission_classes([InCompanyAnytime])
def api_notifications(request):
    """GET gives the bell. POST {ids} marks those as read, and gives the bell again."""
    mine = Notification.objects.filter(user=request.user)
    if request.method == 'POST':
        serializer = ReadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        mine.filter(id__in=serializer.validated_data['ids'], read_at=None).update(read_at=timezone.now())

    found = needs_attention(request.user)
    mine.exclude(key__in=found).delete()
    known = set(mine.values_list('key', flat=True))
    # ignore_conflicts: two open tabs may ask at the same moment
    Notification.objects.bulk_create(
        (Notification(user=request.user, key=key) for key in found if key not in known), ignore_conflicts=True,
    )
    saved = {notification.key: notification for notification in mine}
    lines = [(saved[key], details) for key, details in found.items() if key in saved]
    lines.sort(key=lambda line: line[0].read_at is not None)  # unread first, otherwise the most urgent first
    return Response({
        'unread': sum(notification.read_at is None for notification, _ in lines),
        'total': len(lines),
        'items': [show(*line) for line in lines[:SHOWN]],
    })
