"""
The monthly statement for one client: what they owed, what was added, what they paid, and what is left, with the proof.

Nothing here is typed or stored. It is worked out from the invoices each time, so it always agrees with them:
    owed before + new invoices - payments - cancelled = owed at the end
Each currency has its own statement, and they are never added together. A month is as it was then: an invoice paid or
cancelled later was still owed at the end of it, and the page says what happened since.

Only owners see statements. A client opens one with a private link, like the links in bills.py. It takes no payments.
"""
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Prefetch, Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .bills import delivery_of, has_ended
from .models import InvoiceLink, StatementLink
from .money import is_finished, with_money
from .office import company_of
from .permissions import IsOwner
from .places import nearest_place
from .portal import bad_link
from .steps import stops

WORKS_FOR = timedelta(days=90)  # a link
MONTHS_SHOWN = 24


# --- Months: always the first day of one ---

def month_after(start):
    return (start + timedelta(days=32)).replace(day=1)


def month_before(start):
    return (start - timedelta(days=1)).replace(day=1)


def month_name(start):
    return f'{start:%Y-%m}'


def read_month(text):
    """The first day of a month like 2026-11, or a 404 if it isn't one or is still to come."""
    if not re.fullmatch(r'20\d\d-(0[1-9]|1[0-2])', text, re.ASCII):
        raise Http404
    start = date(int(text[:4]), int(text[5:]), 1)
    if start > timezone.localdate():
        raise Http404
    return start


# --- The sums ---

def ended_on(invoice):
    """The day an invoice stopped being owed, or None. A paid one can't be cancelled, so it is one or the other."""
    return invoice.paid_on or (timezone.localdate(invoice.cancelled_at) if invoice.cancelled_at else None)


def invoices_of(company, start):
    """Everything that was owed at some moment in this month, oldest first."""
    return company.invoices.filter(client__isnull=False, issued_on__lt=month_after(start)).filter(
        Q(paid_on=None) | Q(paid_on__gte=start),
        Q(cancelled_at=None) | Q(cancelled_at__date__gte=start),
    ).order_by('issued_on', 'number')


def sums(invoices, start):
    """One entry for each currency."""
    end, today, groups = month_after(start), timezone.localdate(), defaultdict(list)
    last_day = min(end - timedelta(days=1), today)
    for invoice in invoices:
        groups[invoice.currency].append(invoice)
    found = []
    for currency, mine in sorted(groups.items()):
        opening, moves, still_open = Decimal(0), [], []
        for invoice in mine:
            total, ended = invoice.total, ended_on(invoice)
            if invoice.issued_on < start:
                opening += total
            else:
                moves.append((invoice.issued_on, 0, invoice.number, 'invoice', invoice, total))
            if ended and ended < end:
                moves.append((ended, 1, invoice.number, 'payment' if invoice.paid_on else 'cancelled', invoice, -total))
            else:
                still_open.append(invoice)
        balance, lines, totals = opening, [], defaultdict(Decimal)
        for day, _, _, kind, invoice, amount in sorted(moves, key=lambda move: move[:3]):
            balance += amount
            totals[kind] += abs(amount)
            lines.append({'date': day, 'kind': kind, 'id': invoice.id, 'invoice': invoice.name, 'amount': amount, 'balance': balance})
        found.append({
            'currency': currency, 'opening': opening, 'invoiced': totals['invoice'], 'paid': totals['payment'], 'cancelled': totals['cancelled'],
            'closing': balance, 'overdue': sum((one.total for one in still_open if one.due_on < last_day), Decimal(0)),
            'lines': lines,
            'open': [{
                'id': one.id, 'invoice': one.name, 'issued_on': one.issued_on, 'due_on': one.due_on, 'amount': one.total,
                'days_late': max((last_day - one.due_on).days, 0),
                # What happened after this month, so an old statement does not ask for money that has come
                'paid_since': one.paid_on, 'cancelled_since': ended_on(one) if one.cancelled_at else None,
            } for one in still_open],
            'owed_today': sum((one.total for one in still_open if not ended_on(one)), Decimal(0)),
        })
    return found


# --- The proof ---

def prove(invoice, now, town):
    """What the driver recorded on the trip of an invoice. No driver names and no exact places."""
    trip, delivered = invoice.trip, delivery_of(invoice.trip)
    clocks = [stop for stop in stops(trip, now) if not stop['is_running']]
    waited = [stop['waited_minutes'] for stop in clocks]
    code = invoice.active_links[0].code if invoice.active_links and not has_ended(invoice) else None
    return {
        'id': invoice.id, 'invoice': invoice.name, 'total': invoice.total, 'currency': invoice.currency, 'due_on': invoice.due_on,
        'is_cancelled': bool(invoice.cancelled_at),
        'pickup': town(trip.pickup_location), 'drop_off': town(trip.drop_off_location),
        'truck': trip.vehicle and trip.vehicle.registration_number,
        'cargo': [{'description': item.description, 'quantity': item.quantity} for item in trip.cargo.all()],
        'delivered_at': delivered and delivered.happened_at, 'receiver_name': delivered.receiver_name if delivered else '',
        'is_signed': bool(delivered and delivered.signature),
        # None where a step was missed: never a guess
        'waited_minutes': sum(max(one, 0) for one in waited) if waited and None not in waited else None,
        'charged_minutes': invoice.waiting_minutes, 'waiting_fee': invoice.waiting_fee,
        'code': code,  # the private link of the invoice itself, if the owner made one
    }


def make_statement(client, start):
    now, today, end = timezone.now(), timezone.localdate(), month_after(start)
    names = {}  # most trips of a client go between the same towns, so each is looked up once

    def town(point):
        key = point.x, point.y
        if key not in names:
            names[key] = nearest_place(point)
        return names[key]
    invoices = list(invoices_of(client.company, start).filter(client=client).select_related('trip__vehicle').prefetch_related(
        'trip__steps', 'trip__cargo', Prefetch('links', queryset=InvoiceLink.objects.filter(ended_at=None), to_attr='active_links')))
    return {
        'company': client.company.name, 'client': client.company_name, 'contact_person': client.contact_person,
        'month': month_name(start), 'starts': start, 'ends': end - timedelta(days=1), 'made_on': today, 'is_so_far': end > today,
        'currencies': sums(invoices, start),
        'proofs': [prove(invoice, now, town) for invoice in invoices if invoice.issued_on >= start],
    }


def not_billed(client, start):
    """Trips that were planned to finish in this month and were delivered, but have no invoice. Only for the owner."""
    trips = with_money(client.company.trips.filter(
        client=client, drop_off_time__date__gte=start, drop_off_time__date__lt=month_after(start))).order_by('drop_off_time', 'id')
    return [
        {'id': trip.id, 'pickup': nearest_place(trip.pickup_location), 'drop_off': nearest_place(trip.drop_off_location), 'drop_off_time': trip.drop_off_time}
        for trip in trips if is_finished(trip) and not trip.active_invoices
    ]


# --- Links ---

def working_links():
    return StatementLink.objects.filter(ended_at=None, created_at__gt=timezone.now() - WORKS_FOR)


def link_for(client, start, user):
    """The working link for a statement, made if there is none. Also used by agent.py."""
    link = working_links().filter(client=client, month=start).first()
    if link:
        return link
    client.statement_links.filter(month=start, ended_at=None).update(ended_at=timezone.now())  # too old
    try:
        with transaction.atomic():
            return StatementLink.objects.create(client=client, month=start, created_by=user)
    except IntegrityError:
        return working_links().get(client=client, month=start)  # pressed twice: the first one made it


# --- For the owner ---

def first_month(company):
    first = company.invoices.filter(client__isnull=False).order_by('issued_on').values_list('issued_on', flat=True).first()
    return first and first.replace(day=1)


def is_worth_sending(currencies):
    return any(one['closing'] or one['lines'] for one in currencies)


@api_view(['GET'])
@permission_classes([IsOwner])
def api_statements(request):
    """Every client with something to show in a month, those who owe the most overdue first."""
    company, this_month = company_of(request), timezone.localdate().replace(day=1)
    start = read_month(request.query_params['month']) if request.query_params.get('month') else this_month
    first, months, one = first_month(company), [], this_month
    while first and one >= first and len(months) < MONTHS_SHOWN:
        months.append(month_name(one))
        one = month_before(one)
    groups = defaultdict(list)
    for invoice in invoices_of(company, start).select_related('client'):
        groups[invoice.client].append(invoice)
    links = {link.client_id: link for link in working_links().filter(client__company=company, month=start)}
    found = []
    for client, invoices in groups.items():
        link = links.get(client.id)
        found.append({
            'id': client.id, 'client': client.company_name,
            'currencies': [{name: one[name] for name in ('currency', 'invoiced', 'paid', 'closing', 'overdue', 'owed_today')} for one in sums(invoices, start)],
            'link': link and {'created_at': link.created_at, 'opened_at': link.opened_at},
        })
    found.sort(key=lambda line: (not any(one['overdue'] for one in line['currencies']), not any(one['closing'] for one in line['currencies']), line['client'].lower()))
    return Response({
        'month': month_name(start), 'months': months or [month_name(this_month)], 'is_so_far': start == this_month, 'clients': found,
        'without_client': company.invoices.filter(client=None, issued_on__gte=start, issued_on__lt=month_after(start)).count(),
    })


@api_view(['GET', 'POST', 'DELETE'])
@permission_classes([IsOwner])
def api_statement(request, client_id, month):
    """GET gives the statement, POST makes its private link, DELETE switches the link off for good."""
    client, start = get_object_or_404(company_of(request).clients.select_related('company'), id=client_id), read_month(month)
    if request.method == 'POST':
        link_for(client, start, request.user)
    elif request.method == 'DELETE':
        client.statement_links.filter(month=start, ended_at=None).update(ended_at=timezone.now())
    link = working_links().filter(client=client, month=start).first()
    return Response({
        **make_statement(client, start), 'not_billed': not_billed(client, start),
        'link': link and {'code': link.code, 'opened_at': link.opened_at, 'works_until': link.created_at + WORKS_FOR},
        'contact': {'email': client.email, 'phone': client.phone},
    })


# --- For the client ---

@api_view(['POST'])
@permission_classes([AllowAny])
def api_open_statement(request):
    code = request.data.get('code')
    link = working_links().filter(code=code).select_related('client__company').first() if isinstance(code, str) and code else None
    if not link:
        return bad_link()
    if not link.opened_at:
        StatementLink.objects.filter(id=link.id, opened_at=None).update(opened_at=timezone.now())
    return Response(make_statement(link.client, link.month))
