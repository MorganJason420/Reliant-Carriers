"""
The pages for keeping trucks fit for the road: problems, service plans and repairs. The rules are in truck_care.py.

Drivers report what is wrong and see how it ended. The office plans services and records repairs, with what they cost.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .fuel import units_for
from .models import Expense, FillUp, Repair, ServicePlan, TripOffer, Trips, TruckProblem, Vehicle
from .money import CurrencyField, as_list, currency_list
from .office import company_of
from .permissions import InCompany, IsOffice
from .serializers import MaybeLateSerializer
from .truck_care import day, due_words, look_after, off_road, open_problems
from .views import refuse, trips_for

RECENT = timedelta(days=30)  # drivers can still report a truck they gave back
YEAR = timedelta(days=365)
SHOWN = 50
MOST_PLANS = 30
FASTEST = 2000  # km in a day, to catch a digit too many
Safety = TruckProblem.Safety


def name_of(user):
    return user and (user.get_full_name() or user.username)


def show_problem(problem):
    return {
        **{field: getattr(problem, field) for field in ('id', 'safety', 'note', 'place', 'reported_at', 'sent_at', 'closed_at', 'outcome')},
        'part': problem.get_part_display(), 'safety_text': problem.get_safety_display(), 'is_unsafe': problem.is_unsafe,
        'reported_by': name_of(problem.reported_by), 'held_by': name_of(problem.held_by), 'closed_by': name_of(problem.closed_by),
        'trip': problem.trip_id, 'repair': problem.repair and problem.repair.work,
    }


# --- Reporting a problem ---

def trucks_of(user):
    """The trucks someone may report: all of them for the office, and for drivers the ones on their own trips."""
    trucks = Vehicle.objects.filter(company=user.membership.company_id)
    if user.membership.is_office:
        return trucks
    mine = trips_for(user).exclude(status=Trips.Status.CANCELLED).filter(
        ~Q(status=Trips.Status.COMPLETED) | Q(drop_off_time__gt=timezone.now() - RECENT))
    # A trip they said no to is not theirs any more, but the truck may be the reason
    refused = TripOffer.objects.filter(driver__user=user, answered_at__gt=timezone.now() - RECENT).exclude(vehicle=None)
    return trucks.filter(Q(id__in=mine.exclude(vehicle=None).values('vehicle')) | Q(id__in=refused.values('vehicle')))


def for_driver(user, status=200):
    current = trips_for(user).filter(status=Trips.Status.IN_PROGRESS).exclude(vehicle=None).order_by('-pickup_time', '-id').first()
    trucks = sorted(trucks_of(user).order_by('registration_number'), key=lambda truck: not current or truck.id != current.vehicle_id)
    problems = defaultdict(list)
    for problem in open_problems(user.membership.company):
        problems[problem.vehicle_id].append(show_problem(problem))
    ended = user.truck_problems.filter(vehicle__company=user.membership.company_id).exclude(closed_at=None)
    return Response({
        'parts': TruckProblem.Part.choices, 'safeties': Safety.choices,
        'trucks': [{
            'id': truck.id, 'name': truck.registration_number, 'model': f'{truck.make} {truck.model}',
            'is_current': bool(current) and truck.id == current.vehicle_id, 'problems': problems[truck.id],
        } for truck in trucks],
        'ended': [
            {**show_problem(problem), 'truck': problem.vehicle.registration_number}
            for problem in ended.select_related('vehicle', 'repair', 'closed_by').order_by('-closed_at', '-id')[:10]
        ],
    }, status=status)


class NewProblemSerializer(MaybeLateSerializer):
    truck = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    part = serializers.ChoiceField(choices=TruckProblem.Part.choices)
    safety = serializers.ChoiceField(choices=Safety.choices)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)
    phone_key = serializers.CharField(max_length=40, required=False)

    def validate(self, data):
        if data['part'] == TruckProblem.Part.OTHER and not data.get('note'):
            raise serializers.ValidationError({'note': 'Write what is wrong.'})
        return super().validate(data)


@api_view(['GET', 'POST'])
@permission_classes([InCompany])
def api_truck_problems(request):
    """GET gives a driver their trucks, with what is open. POST reports a problem, also for the office after a phone call."""
    user = request.user
    if request.method == 'GET':
        return for_driver(user)
    key = request.data.get('phone_key')
    if key and user.truck_problems.filter(phone_key=key).exists():
        return for_driver(user)  # sent twice, which happens when the signal is poor
    serializer = NewProblemSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    truck = trucks_of(user).filter(id=data.pop('truck')).first()
    if not truck:
        raise serializers.ValidationError({'truck': 'Choose a truck from the list.'})
    data['reported_at'], data['sent_at'] = serializer.moment(data.pop('seconds_ago'))
    trip = trips_for(user).filter(vehicle=truck, status=Trips.Status.IN_PROGRESS).order_by('-pickup_time', '-id').first()
    TruckProblem.objects.create(vehicle=truck, trip=trip, reported_by=user, **data)
    return Response({'saved': True}, status=201) if user.membership.is_office else for_driver(user, status=201)


# --- For the office ---

def show_service(service, units):
    plan = service.plan
    return {
        'id': plan.id, 'name': plan.name, 'status': service.status, 'due': due_words(service, units), 'last_on': service.last_on,
        'every': plan.every_km and round(plan.every_km / units.km), 'every_months': plan.every_months,
        # What the form changes, which is not always when it was last done
        'starts_on': plan.starts_on, 'start_odometer': None if plan.start_km is None else round(plan.start_km / units.km),
    }


def show_truck(truck, care, problems, trip_id, off):
    units = units_for(truck)
    services = [show_service(service, units) for service in care.services]
    status = (
        'expired' if off or any(one['status'] == 'expired' for one in services)
        else 'expires_soon' if problems or any(one['status'] == 'expires_soon' for one in services) else 'valid' if services else '')
    return {
        'id': truck.id, 'name': truck.registration_number, 'model': f'{truck.make} {truck.model}', 'trip': trip_id, 'status': status, 'off_road': off or '',
        'unit': units.distance, 'odometer': None if care.km is None else round(care.km / units.km), 'read_on': care.read_on,
        'per_week': care.per_day and round(care.per_day * 7 / units.km),
        'problems': [show_problem(problem) for problem in problems], 'services': services,
    }


def show_trucks(company, trucks):
    trucks = list(trucks.select_related('registration_country'))
    cared, off, problems = look_after(trucks), off_road(company), defaultdict(list)
    for problem in open_problems(company):
        problems[problem.vehicle_id].append(problem)
    on_trips = dict(company.trips.filter(status=Trips.Status.IN_PROGRESS).exclude(vehicle=None).values_list('vehicle', 'id'))
    return [show_truck(truck, cared[truck.id], problems[truck.id], on_trips.get(truck.id), off.get(truck.id)) for truck in trucks]


@api_view(['GET'])
@permission_classes([IsOffice])
def api_maintenance(request):
    """Every truck, the ones that need the workshop first."""
    company = company_of(request)
    trucks = show_trucks(company, company.vehicles.order_by('registration_number'))
    order = ['expired', 'expires_soon', '', 'valid']
    trucks.sort(key=lambda truck: (not truck['off_road'], order.index(truck['status'])))
    return Response({
        'trucks': trucks, 'parts': TruckProblem.Part.choices, 'safeties': Safety.choices,
        'counts': {
            'off_road': sum(bool(truck['off_road']) for truck in trucks), 'problems': sum(len(truck['problems']) for truck in trucks),
            'overdue': sum(one['status'] == 'expired' for truck in trucks for one in truck['services']),
            'soon': sum(one['status'] == 'expires_soon' for truck in trucks for one in truck['services']),
        },
    })


def truck_answer(company, truck, status=200):
    """One truck with its plans and its whole history. Repairs paid on the road are expenses of a trip, so they show too."""
    units, year = units_for(truck), timezone.localdate() - YEAR
    repairs = list(truck.repairs.select_related('added_by').prefetch_related('plans', 'problems'))
    on_trips = list(Expense.objects.filter(trip__vehicle=truck, kind=Expense.Kind.REPAIR).select_related('added_by').order_by('-spent_at', '-id'))
    totals = defaultdict(Decimal)
    for repair in repairs:
        if repair.cost is not None and repair.done_on > year:
            totals[repair.currency] += repair.cost
    for expense in on_trips:
        if timezone.localdate(expense.spent_at) > year:
            totals[expense.currency] += expense.amount
    history = [{
        'id': repair.id, 'done_on': repair.done_on, 'work': repair.work, 'workshop': repair.workshop, 'cost': repair.cost, 'currency': repair.currency,
        'odometer': None if repair.odometer_km is None else round(repair.odometer_km / units.km), 'added_by': name_of(repair.added_by), 'trip': None,
        'finished': [plan.name for plan in repair.plans.all()] + [problem.get_part_display() for problem in repair.problems.all()],
    } for repair in repairs] + [{
        'id': None, 'done_on': timezone.localdate(expense.spent_at), 'work': expense.note or 'Repair on the road', 'workshop': expense.place, 'cost': expense.amount,
        'currency': expense.currency, 'odometer': None, 'added_by': name_of(expense.added_by), 'trip': expense.trip_id, 'finished': [],
    } for expense in on_trips]
    history.sort(key=lambda one: one['done_on'], reverse=True)
    country, last = truck.registration_country, next((repair.currency for repair in repairs if repair.currency), None)
    ended = truck.problems.exclude(closed_at=None).select_related('reported_by', 'closed_by', 'repair').order_by('-closed_at', '-id')
    return Response({
        **show_trucks(company, company.vehicles.filter(id=truck.id))[0],
        'history': history[:SHOWN], 'history_total': len(history), 'totals': as_list(totals), 'ended': [show_problem(problem) for problem in ended[:SHOWN]],
        'currencies': currency_list(), 'currency': last or country.currency, 'today': timezone.localdate(),
    }, status=status)


def truck_for(request, truck_id):
    company = company_of(request)
    return company, get_object_or_404(company.vehicles.select_related('registration_country'), id=truck_id)


@api_view(['GET'])
@permission_classes([IsOffice])
def api_truck(request, truck_id):
    return truck_answer(*truck_for(request, truck_id))


def check_reading(truck, units, on, odometer):
    """km, or an error when it does not fit what drivers and repairs already recorded. A digit too many would spoil every date."""
    km = round(Decimal(odometer) * units.km, 1)
    known = [
        (timezone.localdate(at), reading) for at, reading in FillUp.objects.filter(vehicle=truck).values_list('filled_at', 'odometer_km')
    ] + list(truck.repairs.exclude(odometer_km=None).values_list('done_on', 'odometer_km'))
    before = max((one for one in known if one[0] <= on), key=lambda one: one[1], default=None)
    after = min((one for one in known if one[0] > on), key=lambda one: one[1], default=None)
    said = lambda one: f'{round(one[1] / units.km):,} {units.distance} on {day(one[0])}'
    # On the same day, the fuel can come after the workshop, so only earlier days have to be lower
    earlier = max((one for one in known if one[0] < on), key=lambda one: one[1], default=None)
    if earlier and km < earlier[1] - units.km:
        raise serializers.ValidationError({'odometer': f'This truck was already at {said(earlier)}.'})
    if after and km > after[1] + units.km:
        raise serializers.ValidationError({'odometer': f'This truck was only at {said(after)}.'})
    if before and km > before[1] + FASTEST * ((on - before[0]).days + 1):
        raise serializers.ValidationError({'odometer': f'This truck was at {said(before)}, so this looks too high. Please check it.'})
    return km


class PastDateField(serializers.DateField):
    def to_internal_value(self, value):
        date = super().to_internal_value(value)
        today = timezone.localdate()
        if not today - 30 * YEAR < date <= today + timedelta(days=1):  # it can be tomorrow already where they are
            raise serializers.ValidationError('Choose a day that is not in the future.')
        return date


class PlanSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=60)
    every = serializers.IntegerField(min_value=100, max_value=1_000_000, allow_null=True)
    every_months = serializers.IntegerField(min_value=1, max_value=120, allow_null=True)
    starts_on = PastDateField()
    start_odometer = serializers.IntegerField(min_value=0, max_value=5_000_000, allow_null=True)

    def validate(self, data):
        if data['every'] is None and data['every_months'] is None:
            raise serializers.ValidationError({'every': 'Choose a distance, a number of months, or both.'})
        if data['every'] is not None and data['start_odometer'] is None:
            raise serializers.ValidationError({'start_odometer': 'Needed to count the distance.'})
        return data


def save_plan(truck, plan, data):
    """plan is new or being changed. The truck is locked, so two people can't make the same one."""
    units = units_for(truck)
    serializer = PlanSerializer(data=data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    others = truck.service_plans.exclude(id=plan.id)
    if others.filter(name__iexact=data['name']).exists():
        raise serializers.ValidationError({'name': 'This truck already has a plan with this name.'})
    if not plan.id and others.count() >= MOST_PLANS:
        raise serializers.ValidationError({'name': f'A truck can have {MOST_PLANS} plans.'})
    odometer = data['start_odometer']
    # The page shows whole numbers. Saving one that was not touched would slightly change the exact one.
    if odometer is None:
        plan.start_km = None
    elif plan.start_km is None or odometer != round(plan.start_km / units.km) or data['starts_on'] != plan.starts_on:
        plan.start_km = check_reading(truck, units, data['starts_on'], odometer)
    if data['every'] is None:
        plan.every_km = None
    elif plan.every_km is None or data['every'] != round(plan.every_km / units.km):
        plan.every_km = round(data['every'] * units.km, 1)
    plan.name, plan.every_months, plan.starts_on = data['name'], data['every_months'], data['starts_on']
    plan.save()


@api_view(['POST'])
@permission_classes([IsOffice])
def api_plans(request, truck_id):
    company, truck = truck_for(request, truck_id)
    with transaction.atomic():
        Vehicle.objects.select_for_update().get(id=truck.id)
        save_plan(truck, ServicePlan(vehicle=truck), request.data)
    return truck_answer(company, truck, status=201)


@api_view(['PUT', 'DELETE'])
@permission_classes([IsOffice])
def api_plan(request, truck_id, plan_id):
    company, truck = truck_for(request, truck_id)
    with transaction.atomic():
        Vehicle.objects.select_for_update().get(id=truck.id)
        plan = get_object_or_404(truck.service_plans, id=plan_id)
        if request.method == 'DELETE':
            plan.delete()
        else:
            save_plan(truck, plan, request.data)
    return truck_answer(company, truck)


class RepairSerializer(serializers.Serializer):
    done_on = PastDateField()
    work = serializers.CharField(max_length=300)
    workshop = serializers.CharField(max_length=100, required=False, allow_blank=True)
    odometer = serializers.IntegerField(min_value=0, max_value=5_000_000, required=False, allow_null=True)
    cost = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal(0), required=False, allow_null=True)
    currency = CurrencyField(required=False, allow_blank=True)
    plans = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=2**63 - 1), max_length=MOST_PLANS, default=list)
    problems = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=2**63 - 1), max_length=200, default=list)

    def validate(self, data):
        if data.get('cost') is None:
            data['currency'] = ''
        elif not data.get('currency'):
            raise serializers.ValidationError({'currency': 'Choose a currency from the list.'})
        return data


@api_view(['POST'])
@permission_classes([IsOffice])
def api_repairs(request, truck_id):
    """Work that was done. It restarts the chosen plans and closes the chosen problems."""
    company, truck = truck_for(request, truck_id)
    serializer = RepairSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    with transaction.atomic():
        Vehicle.objects.select_for_update().get(id=truck.id)
        plans = list(truck.service_plans.filter(id__in=data.pop('plans')))
        wanted = set(data.pop('problems'))
        problems = list(truck.problems.select_for_update().filter(id__in=wanted, closed_at=None))
        if len(problems) != len(wanted):
            return refuse('One of these problems was already closed. Open the page again.')
        odometer = data.pop('odometer', None)
        if odometer is None and any(plan.every_km for plan in plans):
            raise serializers.ValidationError({'odometer': 'Needed to count the distance to the next service.'})
        km = None if odometer is None else check_reading(truck, units_for(truck), data['done_on'], odometer)
        repair = Repair.objects.create(vehicle=truck, odometer_km=km, added_by=request.user, **data)
        repair.plans.set(plans)
        now = timezone.now()
        TruckProblem.objects.filter(id__in=[problem.id for problem in problems]).update(closed_at=now, closed_by=request.user, repair=repair)
    return truck_answer(company, truck, status=201)


@api_view(['DELETE'])
@permission_classes([IsOffice])
def api_repair(request, truck_id, repair_id):
    """For a mistake. The problems it closed are open again, and its plans count from the time before."""
    company, truck = truck_for(request, truck_id)
    with transaction.atomic():
        Vehicle.objects.select_for_update().get(id=truck.id)
        repair = get_object_or_404(truck.repairs, id=repair_id)
        repair.problems.update(closed_at=None, closed_by=None, repair=None)
        repair.delete()
    return truck_answer(company, truck)


class ProblemChangeSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=['hold', 'close'])
    outcome = serializers.CharField(max_length=300, required=False)

    def validate(self, data):
        if data['action'] == 'close' and not data.get('outcome'):
            raise serializers.ValidationError({'outcome': 'Write what was found, and who checked it.'})
        return data


@api_view(['POST'])
@permission_classes([IsOffice])
def api_truck_problem(request, truck_id, problem_id):
    """hold keeps the truck off the road. close ends a problem that needed no repair, with what was found."""
    company, truck = truck_for(request, truck_id)
    serializer = ProblemChangeSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data, now = serializer.validated_data, timezone.now()
    with transaction.atomic():
        problem = get_object_or_404(truck.problems.select_for_update(), id=problem_id)
        if problem.closed_at:
            return refuse('This problem was already closed.')
        if data['action'] == 'close':
            problem.closed_by, problem.closed_at, problem.outcome = request.user, now, data['outcome']
        elif not problem.is_unsafe:
            problem.held_by, problem.held_at = request.user, now
        problem.save()
    return truck_answer(company, truck)
