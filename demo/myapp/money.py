"""
Money on trips: what drivers spend, what clients pay, invoices, and profit.

Drivers and dispatchers record expenses. Prices, waiting rates, invoices and profit are for owners only.
Amounts in different currencies are never added together or converted, so profit is only given
when a trip's income and all of its costs are in one currency.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from cities.models import Country
from django.db import transaction
from django.db.models import Max, Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .models import Company, Expense, Invoice, Trips, TripStep
from .office import company_of, person_name
from .permissions import InCompany, IsOwner
from .places import nearest_place
from .serializers import MaybeLateSerializer
from .steps import stops
from .surcharge import fuel_surcharge
from .views import CLOSED, refuse, trips_for

CENT = Decimal('0.01')
PAY_WITHIN = timedelta(days=30)
PERIODS = (30, 90, 365)
PER_PAGE = 50


def currency_list():
    return sorted(set(Country.objects.exclude(currency='').exclude(currency=None).values_list('currency', flat=True)))


class CurrencyField(serializers.CharField):
    def to_internal_value(self, value):
        currency = super().to_internal_value(value)
        if currency and currency not in currency_list():
            raise serializers.ValidationError('Choose a currency from the list.')
        return currency


def usual_currency(trip):
    """Most likely the money used on this trip, so people rarely have to choose."""
    if trip.price_currency:
        return trip.price_currency
    country = trip.vehicle.registration_country if trip.vehicle else trip.company.country
    return country.currency if country else None


def as_list(totals):
    return [{'currency': currency, 'amount': amount} for currency, amount in sorted(totals.items())]


# --- Expenses: added on the road by drivers, or later by the office ---

class NewExpenseSerializer(MaybeLateSerializer):
    kind = serializers.ChoiceField(choices=Expense.Kind.choices)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=CENT)
    currency = CurrencyField()
    note = serializers.CharField(max_length=200, required=False, allow_blank=True)
    phone_key = serializers.CharField(max_length=40, required=False)


def expenses_seen_by(user, trip):
    """Drivers see what they added themselves. The office sees everything."""
    expenses = trip.expenses.select_related('added_by')
    return expenses if user.membership.is_office else expenses.filter(added_by=user)


def show_expenses(user, trip, status=200):
    expenses, totals = list(expenses_seen_by(user, trip)), defaultdict(Decimal)
    for expense in expenses:
        totals[expense.currency] += expense.amount
    can_change = user.membership.is_office or trip.is_open
    return Response({
        'can_change': can_change,
        'kinds': Expense.Kind.choices,
        'currencies': currency_list(),
        'currency': expenses[-1].currency if expenses else usual_currency(trip),
        'totals': as_list(totals),
        'expenses': [
            {
                'id': expense.id, 'kind': expense.get_kind_display(), 'amount': expense.amount, 'currency': expense.currency,
                'spent_at': expense.spent_at, 'sent_at': expense.sent_at, 'place': expense.place, 'note': expense.note,
                'added_by': expense.added_by and (expense.added_by.get_full_name() or expense.added_by.username),
            }
            for expense in expenses
        ],
    }, status=status)


def trip_with_company(request, trip_id):
    return get_object_or_404(trips_for(request.user).select_related(
        'vehicle__registration_country', 'company__country', 'client',
    ), id=trip_id)


@api_view(['GET', 'POST'])
@permission_classes([InCompany])
def api_expenses(request, trip_id):
    trip = trip_with_company(request, trip_id)
    if request.method == 'GET':
        return show_expenses(request.user, trip)
    key = request.data.get('phone_key')
    if key and trip.expenses.filter(added_by=request.user, phone_key=key).exists():
        return show_expenses(request.user, trip)  # sent twice, which happens when the signal is poor
    if not trip.is_open and not request.user.membership.is_office:  # bills can reach the office after a trip
        return refuse(CLOSED)
    serializer = NewExpenseSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    data['spent_at'], data['sent_at'] = serializer.moment(data.pop('seconds_ago'))
    Expense.objects.create(trip=trip, added_by=request.user, **data)
    return show_expenses(request.user, trip, status=201)


@api_view(['DELETE'])
@permission_classes([InCompany])
def api_expense(request, trip_id, expense_id):
    """For a mistake: drivers can take back their own while the trip is open, and the office any of them."""
    trip = trip_with_company(request, trip_id)
    expense = get_object_or_404(expenses_seen_by(request.user, trip), id=expense_id)
    if not trip.is_open and not request.user.membership.is_office:
        return refuse(CLOSED)
    expense.delete()
    return show_expenses(request.user, trip)


# --- What a trip earned and cost ---

def with_money(trips):
    """Loads everything trip_money() needs at once, so a page of trips stays quick."""
    return trips.select_related('client', 'vehicle', 'driver').prefetch_related(
        'fill_ups', 'expenses', 'steps',
        Prefetch('invoices', queryset=Invoice.objects.filter(cancelled_at=None), to_attr='active_invoices'),
    )


def active_invoice(trip):
    found = trip.active_invoices if hasattr(trip, 'active_invoices') else trip.invoices.filter(cancelled_at=None)[:1]
    return found[0] if found else None


def waiting_fee(trip, now):
    """The waiting that can be charged, from the clock in steps.py and the client's hourly rate."""
    clocks = stops(trip, now)
    over = sum(clock['over_minutes'] or 0 for clock in clocks)
    client = trip.client
    rate = client.waiting_rate if client else None
    problem = None
    if over and rate is None:
        problem = 'no_rate'
    elif over and trip.price_currency and client.waiting_currency != trip.price_currency:
        problem = 'other_currency'
    return {
        'over_minutes': over, 'rate': rate, 'currency': client.waiting_currency if client else '',
        'fee': (rate * over / 60).quantize(CENT) if over and not problem else Decimal(0),
        'problem': problem,
        'is_running': any(clock['is_running'] for clock in clocks),
        'is_missing': any(clock['over_minutes'] is None for clock in clocks),
    }


def trip_money(trip):
    invoice, costs = active_invoice(trip), defaultdict(Decimal)
    fuel = defaultdict(Decimal)
    for fill_up in trip.fill_ups.all():
        fuel[fill_up.currency] += fill_up.cost
        costs[fill_up.currency] += fill_up.cost
    kinds = defaultdict(Decimal)
    for expense in trip.expenses.all():
        kinds[expense.get_kind_display(), expense.currency] += expense.amount
        costs[expense.currency] += expense.amount

    # Tax on an invoice is passed on, so it is never income. Waiting and fuel surcharges only count once they are on an invoice.
    income = invoice.subtotal if invoice else trip.price
    currency = invoice.currency if invoice else trip.price_currency
    problem = 'no_price' if income is None else 'other_currency' if set(costs) - {currency} else None
    return {
        'income': income, 'currency': currency, 'costs': as_list(costs),
        'cost_lines': [
            *({'name': 'Fuel', **line} for line in as_list(fuel)),
            *({'name': name, 'currency': money, 'amount': amount} for (name, money), amount in sorted(kinds.items())),
        ],
        'profit': None if problem else income - costs[currency], 'problem': problem,
    }


def is_finished(trip):
    return trip.status == Trips.Status.COMPLETED or (
        trip.is_open and any(step.kind == TripStep.Kind.DELIVERED for step in trip.steps.all()))


class PriceSerializer(serializers.Serializer):
    price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal(0), allow_null=True)
    currency = CurrencyField(allow_blank=True)

    def validate(self, data):
        if data['price'] is None:
            data['currency'] = ''
        elif not data['currency']:
            raise serializers.ValidationError({'currency': 'Choose a currency from the list.'})
        return data


def show_trip_money(trip):
    company = trip.company
    last = company.invoices.order_by('-number').first()
    invoice = active_invoice(trip)
    return Response({
        'price': trip.price, 'price_currency': trip.price_currency, 'usual_currency': usual_currency(trip),
        'currencies': currency_list(), 'waiting': waiting_fee(trip, timezone.now()), 'fuel': fuel_surcharge(trip), **trip_money(trip),
        'invoice': invoice and show_invoice(invoice),
        'can_invoice': not invoice and trip.price is not None and trip.client_id is not None and is_finished(trip),
        'is_finished': is_finished(trip), 'has_client': trip.client_id is not None,
        # Tax and payment details are usually the same as last time
        'new_invoice': {
            'due_on': timezone.localdate() + PAY_WITHIN,
            'tax_percent': last.tax_percent if last else 0, 'notes': last.notes if last else '',
        },
    })


@api_view(['GET', 'PATCH'])
@permission_classes([IsOwner])
def api_trip_money(request, trip_id):
    trip = trip_with_company(request, trip_id)
    if request.method == 'PATCH':
        serializer = PriceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            Trips.objects.select_for_update().get(id=trip.id)
            if active_invoice(trip):
                return refuse('This trip has an invoice. Cancel the invoice before changing the price.')
            trip.price, trip.price_currency = serializer.validated_data['price'], serializer.validated_data['currency']
            trip.save(update_fields=['price', 'price_currency'])
    return show_trip_money(trip)


# --- Invoices ---

class NewInvoiceSerializer(serializers.Serializer):
    due_on = serializers.DateField()
    tax_percent = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal(0), max_value=Decimal(100))
    notes = serializers.CharField(max_length=1000, required=False, allow_blank=True, default='')
    include_waiting = serializers.BooleanField(default=False)
    include_fuel = serializers.BooleanField(default=False)

    def validate_due_on(self, day):
        if not timezone.localdate() <= day <= timezone.localdate() + timedelta(days=366):
            raise serializers.ValidationError('Choose a day from today, within a year.')
        return day


def show_invoice(invoice):
    today = timezone.localdate()
    status = (
        'cancelled' if invoice.cancelled_at else 'paid' if invoice.paid_on
        else 'overdue' if invoice.due_on < today else 'unpaid'
    )
    return {
        'id': invoice.id, 'name': invoice.name, 'status': status, 'trip': invoice.trip_id,
        'issued_on': invoice.issued_on, 'due_on': invoice.due_on, 'paid_on': invoice.paid_on,
        'client_name': invoice.client_name, 'client_contact': invoice.client_contact, 'client_email': invoice.client_email,
        'description': invoice.description, 'currency': invoice.currency, 'price': invoice.price,
        'waiting_minutes': invoice.waiting_minutes, 'waiting_rate': invoice.waiting_rate, 'waiting_fee': invoice.waiting_fee,
        'fuel_surcharge': invoice.fuel_surcharge, 'fuel_note': invoice.fuel_note,
        'subtotal': invoice.subtotal, 'tax_percent': invoice.tax_percent, 'tax': invoice.tax, 'total': invoice.total,
        'notes': invoice.notes,
    }


def create_invoice(trip, due_on, tax_percent, notes, include_waiting, include_fuel=False):
    """
    Returns the new invoice, or the reason there can't be one. Also used by agent.py.
    Everything is copied onto it, so it never changes after it was sent.
    """
    with transaction.atomic():
        # Locked, so two invoices can't take the same number or be made for the same trip
        company = Company.objects.select_for_update().get(id=trip.company_id)
        trip = Trips.objects.select_for_update(of=('self',)).select_related('client', 'vehicle', 'company__country').get(id=trip.id)
        if active_invoice(trip):
            return None, 'This trip already has an invoice.'
        if not trip.client:
            return None, 'Choose a client for this trip first.'
        if trip.price is None:
            return None, 'Set a price for this trip first.'
        if not is_finished(trip):
            return None, 'An invoice can be made once the trip has been delivered.'
        waiting = waiting_fee(trip, timezone.now())
        charge = include_waiting and waiting['fee'] > 0
        fuel = include_fuel and fuel_surcharge(trip) or {'amount': 0, 'note': ''}
        client = trip.client
        invoice = Invoice.objects.create(
            company=company, trip=trip, number=(company.invoices.aggregate(last=Max('number'))['last'] or 0) + 1,
            due_on=due_on, tax_percent=tax_percent, notes=notes, client=client,
            client_name=client.company_name, client_contact=client.contact_person, client_email=client.email,
            description=', '.join(filter(None, [
                f"Transport from {nearest_place(trip.pickup_location) or 'pickup'} to {nearest_place(trip.drop_off_location) or 'drop-off'}",
                f'trip {trip.id}', trip.vehicle and f'truck {trip.vehicle.registration_number}',
            ])),
            currency=trip.price_currency, price=trip.price,
            waiting_minutes=waiting['over_minutes'] if charge else 0,
            waiting_rate=waiting['rate'] if charge else None, waiting_fee=waiting['fee'] if charge else 0,
            fuel_surcharge=fuel['amount'], fuel_note=fuel['note'],
        )
    invoice.refresh_from_db()  # numbers and dates given as text become real ones
    return invoice, None


@api_view(['POST'])
@permission_classes([IsOwner])
def api_new_invoice(request, trip_id):
    trip = trip_with_company(request, trip_id)
    serializer = NewInvoiceSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    invoice, problem = create_invoice(trip, **serializer.validated_data)
    return refuse(problem) if problem else Response(show_invoice(invoice), status=201)


LISTS = {
    'unpaid': Q(paid_on=None, cancelled_at=None), 'paid': Q(cancelled_at=None) & ~Q(paid_on=None),
    'cancelled': ~Q(cancelled_at=None),
}


@api_view(['GET'])
@permission_classes([IsOwner])
def api_invoices(request):
    show = request.query_params.get('show')
    show = show if show in LISTS else 'unpaid'
    # Unpaid ones start with the one that has been due the longest
    invoices = company_of(request).invoices.filter(LISTS[show]).prefetch_related('answers').order_by(*(['due_on'] if show == 'unpaid' else []), '-number')
    try:
        page = min(max(int(request.query_params.get('page', 1)), 1), 100_000)
    except ValueError:
        page = 1
    found = list(invoices[(page - 1) * PER_PAGE:page * PER_PAGE + 1])
    return Response({'invoices': [{**show_invoice(invoice), 'said': invoice.said} for invoice in found[:PER_PAGE]], 'more': len(found) > PER_PAGE})


class ChangeInvoiceSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=['paid', 'unpaid', 'cancel'])
    paid_on = serializers.DateField(required=False)

    def validate_paid_on(self, day):
        if day > timezone.localdate() + timedelta(days=1):  # it can already be tomorrow where the owner is
            raise serializers.ValidationError('This day is still to come.')
        return day


@api_view(['GET', 'PATCH'])
@permission_classes([IsOwner])
def api_invoice(request, invoice_id):
    """What an invoice says can't change. It can be paid, or cancelled and replaced. Its number is never used again."""
    company = company_of(request)
    invoice = get_object_or_404(company.invoices, id=invoice_id)
    if request.method == 'PATCH':
        serializer = ChangeInvoiceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        action = serializer.validated_data['action']
        with transaction.atomic():
            invoice = company.invoices.select_for_update().get(id=invoice_id)  # as it is right now
            if invoice.cancelled_at:
                return refuse('This invoice was cancelled.')
            if action == 'cancel':
                if invoice.paid_on:
                    return refuse('This invoice is paid. Mark it as not paid before cancelling it.')
                invoice.cancelled_at = timezone.now()
            elif action == 'unpaid':
                invoice.paid_on = None
            else:
                day = serializer.validated_data.get('paid_on')
                if day and day < invoice.issued_on:
                    return refuse('The payment day is before the invoice was made.')
                invoice.paid_on = day or invoice.paid_on or timezone.localdate()
            invoice.save(update_fields=['cancelled_at', 'paid_on'])
    return Response({**show_invoice(invoice), 'company': company.name})


def overdue(company):
    return company.invoices.filter(LISTS['unpaid'], due_on__lt=timezone.localdate()).order_by('due_on', 'number')


# --- The owner's money page ---

def group(lines, name):
    """Adds up trips by truck or client, one line for each currency, the worst first."""
    totals = {}
    for line in lines:
        total = totals.setdefault((line[name], line['currency']), {
            'name': line[name], 'currency': line['currency'], 'trips': 0, 'income': Decimal(0), 'costs': Decimal(0), 'profit': Decimal(0),
        })
        total['trips'] += 1
        total['income'] += line['income']
        total['costs'] += line['income'] - line['profit']
        total['profit'] += line['profit']
    return sorted(totals.values(), key=lambda total: (total['currency'], total['profit']))


@api_view(['GET'])
@permission_classes([IsOwner])
def api_money(request):
    """Profit on trips completed in a period, by their planned drop-off, and what clients still owe."""
    company, now = company_of(request), timezone.now()
    try:
        days = int(request.query_params.get('days', PERIODS[0]))
    except ValueError:
        days = PERIODS[0]
    days = days if days in PERIODS else PERIODS[0]
    trips = with_money(company.trips.filter(
        status=Trips.Status.COMPLETED, drop_off_time__gt=now - timedelta(days=days), drop_off_time__lte=now,
    ))
    known, unknown = [], defaultdict(int)
    for trip in trips:
        money = trip_money(trip)
        if money['problem']:
            unknown[money['problem']] += 1
            continue
        known.append({
            'id': trip.id, 'trip': trip, 'truck': trip.vehicle.registration_number if trip.vehicle else 'No truck',
            'client': trip.client.company_name if trip.client else 'No client', 'driver': person_name(trip.driver),
            'currency': money['currency'], 'income': money['income'], 'profit': money['profit'],
            'has_costs': bool(money['costs']),
        })
    known.sort(key=lambda line: (line['profit'] >= 0, line['currency'], line['profit']))
    shown = []
    for line in known[:PER_PAGE]:
        trip = line['trip']
        shown.append({
            **{name: value for name, value in line.items() if name != 'trip'}, 'finished': trip.drop_off_time,
            'pickup': nearest_place(trip.pickup_location), 'drop_off': nearest_place(trip.drop_off_location),
        })

    owed = {}
    today = timezone.localdate()
    for invoice in company.invoices.filter(LISTS['unpaid']):
        line = owed.setdefault(invoice.currency, {'currency': invoice.currency, 'unpaid': Decimal(0), 'overdue': Decimal(0)})
        line['unpaid'] += invoice.total
        if invoice.due_on < today:
            line['overdue'] += invoice.total
    return Response({
        'days': days, 'totals': group([{**line, 'all': ''} for line in known], 'all'),
        'losing': sum(line['profit'] < 0 for line in known), 'counted': len(known),
        'no_price': unknown['no_price'], 'other_currency': unknown['other_currency'],
        'no_costs': sum(not line['has_costs'] for line in known),
        'trips': shown, 'trucks': group(known, 'truck'), 'clients': group(known, 'client'),
        'owed': sorted(owed.values(), key=lambda line: line['currency']),
    })
