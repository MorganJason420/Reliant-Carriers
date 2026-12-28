"""
How each client pays: how late they usually are, and what they owe now. Only for owners, and only from their own company's invoices.

Days are counted from the day an invoice was due, over the last year. An overdue invoice counts with the days it is late so far,
so a client who never pays doesn't look better than one who pays late. Nothing is said about a habit under three invoices.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from statistics import median

from django.db.models import Q
from django.utils import timezone

LOOK_BACK = timedelta(days=365)
ENOUGH = 3  # invoices, before we say how someone usually pays
SLOW = 7  # days late, usually
TOO_LATE = 14  # days one invoice is late, before the agent speaks up. Two overdue invoices are also enough.


def pay_records(company, **wanted):
    """{client id: record}, for the clients who have invoices."""
    today, found = timezone.localdate(), defaultdict(list)
    invoices = company.invoices.filter(cancelled_at=None, client__isnull=False, **wanted).filter(Q(paid_on=None) | Q(paid_on__gt=today - LOOK_BACK))
    for invoice in invoices.order_by('due_on', 'number'):
        found[invoice.client_id].append(invoice)
    return {client: record(lines, today) for client, lines in found.items()}


def record(invoices, today):
    unpaid = [invoice for invoice in invoices if not invoice.paid_on]
    overdue = [invoice for invoice in unpaid if invoice.due_on < today]
    days = [((invoice.paid_on or today) - invoice.due_on).days for invoice in invoices if invoice.paid_on or invoice in overdue]
    usual = round(median(days)) if len(days) >= ENOUGH else None
    oldest = max(((today - invoice.due_on).days for invoice in overdue), default=0)
    owed = {}
    for invoice in unpaid:
        line = owed.setdefault(invoice.currency, {'currency': invoice.currency, 'amount': Decimal(0), 'overdue': Decimal(0)})
        line['amount'] += invoice.total
        line['overdue'] += invoice.total if invoice in overdue else 0
    return {
        'counted': len(days), 'enough': ENOUGH, 'usual_days': usual, 'late': sum(one > 0 for one in days),
        'owed': [owed[currency] for currency in sorted(owed)], 'overdue': [invoice.name for invoice in overdue], 'oldest_days': oldest,
        'level': (
            'owes' if oldest >= TOO_LATE or len(overdue) > 1 else 'slow' if usual is not None and usual >= SLOW
            else 'good' if usual is not None and usual <= 0 and not overdue else ''),
    }


def client_of(one):
    """
    The client who seems to have sent a load request, and whether we are sure. Anyone with the link can type any name, so only
    the email counts as sure.
    """
    clients = one.company.clients.order_by('id')
    known = clients.filter(email__iexact=one.email).first() if one.email else None
    return (known, True) if known else (clients.filter(company_name__iexact=one.company_name).first(), False)
