"""
A client looks at one invoice without an account, with its proof beside it, and says whether it is right.

It works like the links in portal.py: a private code the owner can switch off, never sent in an address. The page shows the
invoice, who signed for the goods and how long the truck waited. It takes no payments, and "This looks right" is not a payment.
Anyone with the link can answer, so a name is only what they typed. Only owners see the answers.
"""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .authentication import address_of, count
from .models import Invoice, InvoiceAnswer, InvoiceLink, TripStep
from .money import show_invoice
from .office import company_of
from .permissions import IsOwner
from .places import nearest_place
from .portal import HOUR, bad_link
from .steps import stops
from .views import refuse

ANSWERS_PER_ADDRESS = 10  # each hour
ANSWERS_PER_INVOICE = 20
WORKS_AFTER = timedelta(days=30)  # after it was paid or cancelled
Kind = InvoiceAnswer.Kind


def open_questions(company):
    """Questions that still matter. Once an invoice is paid or cancelled, there is nothing left to answer."""
    return InvoiceAnswer.objects.filter(
        invoice__company=company, kind=Kind.WRONG, closed_at=None, invoice__paid_on=None, invoice__cancelled_at=None,
    ).select_related('invoice__client').order_by('created_at', 'id')


def save_reply(answer_id, reply, user):
    """False if someone already replied, or the client agreed in the meantime."""
    return bool(InvoiceAnswer.objects.filter(id=answer_id, closed_at=None).update(reply=reply, replied_by=user, closed_at=timezone.now()))


def show_answer(one):
    return {
        'id': one.id, 'kind': one.kind, 'about': one.about, 'about_name': one.get_about_display(), 'name': one.name, 'note': one.note,
        'created_at': one.created_at, 'reply': one.reply, 'closed_at': one.closed_at,
    }


def delivery_of(trip):
    return next((step for step in trip.steps.all() if step.kind == TripStep.Kind.DELIVERED), None)


# --- For the owner ---

def show_link(invoice):
    link, delivered = invoice.links.filter(ended_at=None).first(), delivery_of(invoice.trip)
    return Response({
        'code': link and link.code, 'opened_at': link and link.opened_at,
        'answers': [show_answer(one) for one in invoice.answers.all()],
        'has_delivery': bool(delivered), 'has_signature': bool(delivered and delivered.signature),
        'contact': {'email': invoice.client_email, 'phone': invoice.client.phone if invoice.client else ''},
    })


@api_view(['GET', 'POST', 'DELETE'])
@permission_classes([IsOwner])
def api_invoice_link(request, invoice_id):
    """GET gives the link and what the client said, POST switches it on, DELETE switches it off for good."""
    invoice = get_object_or_404(company_of(request).invoices.select_related('client', 'trip'), id=invoice_id)
    links = invoice.links.filter(ended_at=None)
    if request.method == 'DELETE':
        links.update(ended_at=timezone.now())
    elif request.method == 'POST' and not links.exists():
        if invoice.cancelled_at:
            return refuse('This invoice was cancelled.')
        try:
            with transaction.atomic():
                InvoiceLink.objects.create(invoice=invoice, created_by=request.user)
        except IntegrityError:
            pass  # pressed twice: the first one made it
    return show_link(invoice)


class ReplySerializer(serializers.Serializer):
    answer = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    reply = serializers.CharField(max_length=2000)


@api_view(['POST'])
@permission_classes([IsOwner])
def api_invoice_reply(request, invoice_id):
    invoice = get_object_or_404(company_of(request).invoices.select_related('client', 'trip'), id=invoice_id)
    serializer = ReplySerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    question = get_object_or_404(invoice.answers, id=serializer.validated_data['answer'], kind=Kind.WRONG)
    if not save_reply(question.id, serializer.validated_data['reply'], request.user):
        return refuse('This question was already answered.')
    return show_link(invoice)


# --- For the client ---

def has_ended(invoice):
    """Some time after it was paid or cancelled, its link stops working."""
    done = timezone.localdate(invoice.cancelled_at) if invoice.cancelled_at else invoice.paid_on
    return bool(done) and done < timezone.localdate() - WORKS_AFTER


def find_bill(request):
    code = request.data.get('code')
    if not isinstance(code, str) or not code:
        return None
    link = InvoiceLink.objects.filter(code=code, ended_at=None).select_related('invoice__company', 'invoice__trip').first()
    return link if link and not has_ended(link.invoice) else None


def show_bill(invoice):
    """The invoice as it was sent, and what the driver recorded. No other money, no driver names and no exact places."""
    trip, delivered = invoice.trip, delivery_of(invoice.trip)
    said = {name: value for name, value in show_invoice(invoice).items() if name != 'id'}
    return Response({
        'invoice': {**said, 'company': invoice.company.name},
        'pickup': nearest_place(trip.pickup_location), 'drop_off': nearest_place(trip.drop_off_location),
        'truck': trip.vehicle and trip.vehicle.registration_number,
        'cargo': [{'description': item.description, 'quantity': item.quantity} for item in trip.cargo.all()],
        'stops': [stop for stop in stops(trip, timezone.now()) if not stop['is_running']],
        'delivery': delivered and {
            'receiver_name': delivered.receiver_name, 'happened_at': delivered.happened_at, 'signature': delivered.signature,
        },
        'answers': [show_answer(one) for one in invoice.answers.all()],
        'can_answer': not invoice.paid_on and not invoice.cancelled_at,
        'about': InvoiceAnswer.About.choices,
    })


@api_view(['POST'])
@permission_classes([AllowAny])
def api_bill(request):
    link = find_bill(request)
    if not link:
        return bad_link()
    if not link.opened_at:
        InvoiceLink.objects.filter(id=link.id, opened_at=None).update(opened_at=timezone.now())
    return show_bill(link.invoice)


class AnswerSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceAnswer
        fields = ['kind', 'about', 'name', 'note']

    def validate(self, data):
        if data['kind'] == Kind.RIGHT:
            return {**data, 'about': '', 'note': ''}
        if not data.get('about'):
            raise serializers.ValidationError({'about': 'Choose what it is about.'})
        if not data.get('note'):
            raise serializers.ValidationError({'note': 'Please say what is wrong, so the company can check it.'})
        return data


@api_view(['POST'])
@permission_classes([AllowAny])
def api_bill_answer(request):
    link = find_bill(request)
    if not link:
        return bad_link()
    serializer = AnswerSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    if count(f'bill:{address_of(request)}', HOUR) > ANSWERS_PER_ADDRESS:
        return Response({'detail': 'You have sent several answers. Please try again in an hour, or contact the company.'}, status=429)
    data = serializer.validated_data
    with transaction.atomic():
        invoice = Invoice.objects.select_for_update().get(id=link.invoice_id)  # as it is right now
        if invoice.cancelled_at or invoice.paid_on:
            return refuse('This invoice was cancelled.' if invoice.cancelled_at else 'This invoice is already marked as paid.')
        waiting = invoice.answers.filter(kind=Kind.WRONG, closed_at=None)
        if data['kind'] == Kind.RIGHT:
            if invoice.said == 'right':
                return show_bill(invoice)  # pressed twice
            waiting.update(closed_at=timezone.now())
        elif waiting.exists():
            return refuse('Your last question is still waiting for an answer.')
        if invoice.answers.count() >= ANSWERS_PER_INVOICE:
            return refuse('There are already many answers on this invoice. Please contact the company.')
        serializer.save(invoice=invoice)
    return show_bill(Invoice.objects.select_related('company', 'trip__vehicle').get(id=invoice.id))
