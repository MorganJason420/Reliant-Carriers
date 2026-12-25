"""
The pages for trip offers: what a driver is asked, what they answer, and asking someone else.

A driver sees the trip and whether it fits their own hours before they answer. Saying no is never scored, and nothing in
this app ranks a driver lower for it. What the hours showed at the moment of the answer is kept with it, so nobody can
say later that a driver was not told, or did not warn the office.
"""
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .asking import bring_up_to_date, offer_to
from .maps import in_unit
from .matcher import foresee
from .models import Driver, TripOffer, Trips, Vehicle
from .office import OwnCompanyField, company_of, person_name
from .permissions import InCompany, IsOffice
from .places import nearest_place
from .serializers import MaybeLateSerializer
from .sites import point_of, site_for, without_point
from .views import refuse, trips_for

Status, Reason = TripOffer.Status, TripOffer.Reason
GONE = 'This offer has ended. Your office may have changed the trip or given it to someone else.'


def show(offer):
    return {
        **{name: getattr(offer, name) for name in (
            'id', 'status', 'reason', 'note', 'is_current', 'is_changed', 'asked_at', 'answer_by', 'answered_at', 'sent_at', 'late_minutes',
        )},
        'truck_then': offer.vehicle and offer.vehicle.registration_number,
        'reason_name': offer.get_reason_display() if offer.reason else '', 'is_safety': offer.is_safety,
        'driver': {'id': offer.driver_id, 'name': person_name(offer.driver)},
    }


def show_trip(offer):
    """The trip as a driver should see it before answering."""
    trip = offer.trip
    outlook = foresee(trip, offer.driver)
    partner = trip.co_driver if trip.driver_id == offer.driver_id else trip.driver
    now = timezone.now()
    return {
        **show(offer), 'trip': trip.id, 'pickup_time': trip.pickup_time, 'drop_off_time': trip.drop_off_time,
        'pickup': nearest_place(trip.pickup_location), 'drop_off': nearest_place(trip.drop_off_location),
        'truck': trip.vehicle and trip.vehicle.registration_number, 'partner': partner and person_name(partner),
        'cargo': [{'description': item.description, 'quantity': item.quantity, 'weight_kg': item.weight_kg} for item in trip.cargo.all()],
        'distance': in_unit(outlook.pop('metres'), trip.company), **outlook,
        'sites': [
            {'stop': stop, 'site': without_point(site_for(trip.company, trip.client_id, stop, point_of(trip, stop), now, trip.id))}
            for stop in ('pickup', 'drop_off')
        ],
    }


def current():
    return TripOffer.objects.filter(is_current=True, trip__status=Trips.Status.PLANNED).select_related(
        'driver', 'vehicle', 'trip__driver', 'trip__co_driver', 'trip__company__country', 'trip__vehicle__registration_country',
    ).prefetch_related('trip__cargo')


@api_view(['GET'])
@permission_classes([InCompany])
def api_offers(request):
    """The offers of the driver who asks. One they said no to stays until the office moves on, in case it was a mistake."""
    mine = current().filter(driver__user=request.user, status__in=[Status.OPEN, Status.DECLINED]).order_by('trip__pickup_time', 'id')
    return Response({'now': timezone.now(), 'offers': [show_trip(offer) for offer in mine[:10]], 'reasons': Reason.choices})


class AnswerSerializer(MaybeLateSerializer):
    offer = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    answer = serializers.ChoiceField(choices=['accept', 'decline'])
    reason = serializers.ChoiceField(choices=Reason.choices, required=False)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)

    def validate(self, data):
        data = super().validate(data)
        if (data['answer'] == 'decline') != ('reason' in data):
            raise serializers.ValidationError({'reason': 'Choose a reason.' if data['answer'] == 'decline' else 'Only for saying no.'})
        return data


@api_view(['GET', 'POST'])
@permission_classes([InCompany])
def api_trip_offer(request, trip_id):
    """GET gives the office every answer, and a driver their own. POST is the driver's answer."""
    if request.method == 'GET':
        trip = get_object_or_404(trips_for(request.user), id=trip_id)
        offers = trip.offers.select_related('driver', 'vehicle').order_by('-asked_at', '-id')
        if not request.user.membership.is_office:
            offers = offers.filter(driver__user=request.user, is_current=True)
        return Response({
            'offers': [show(offer) for offer in offers[:30]], 'reasons': Reason.choices, 'is_planned': trip.status == Trips.Status.PLANNED,
            'match': {
                'trip': trip.id, 'start': trip.pickup_time, 'end': trip.drop_off_time, 'weight': sum(item.weight_kg or 0 for item in trip.cargo.all()),
            },
        })
    # Not through trips_for(), because a trip someone said no to has left their list
    me = get_object_or_404(Driver, user=request.user, company=request.user.membership.company_id)
    serializer = AnswerSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    with transaction.atomic():
        trip = get_object_or_404(Trips.objects.select_for_update(), id=trip_id, offers__driver=me, offers__id=data['offer'])
        offer = current().filter(id=data['offer'], driver=me).first()
        if not offer:
            return refuse('This trip has already started.' if trip.status == Trips.Status.IN_PROGRESS else GONE)
        wanted = Status.ACCEPTED if data['answer'] == 'accept' else Status.DECLINED
        if offer.status != wanted:  # otherwise it was sent twice, which happens when the signal is poor
            offer.status, offer.reason, offer.note = wanted, data.get('reason', ''), data.get('note', '')
            offer.vehicle = offer.trip.vehicle
            offer.answered_at, offer.sent_at = serializer.moment(data['seconds_ago'], offer.asked_at)
            offer.late_minutes = foresee(offer.trip, me)['late_minutes']
            offer.save()
    return Response(show(offer))


class AskSerializer(serializers.Serializer):
    """Empty asks the drivers already on the trip. With a driver, the trip goes to them."""
    driver = OwnCompanyField(queryset=Driver.objects.select_related('user'), required=False)
    vehicle = OwnCompanyField(queryset=Vehicle.objects.all(), required=False)


@api_view(['POST'])
@permission_classes([IsOffice])
def api_ask_driver(request, trip_id):
    company = company_of(request)
    get_object_or_404(company.trips, id=trip_id)
    serializer = AskSerializer(data=request.data, context={'company': company})
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    with transaction.atomic():
        trip = Trips.objects.select_for_update().get(id=trip_id)
        if 'driver' in data:
            problem = offer_to(trip, data['driver'], data.get('vehicle'), request.user)
            if problem:
                return refuse(problem)
        elif trip.status != Trips.Status.PLANNED:
            return refuse('Only a trip that has not started can be offered.')
        else:
            bring_up_to_date(trip, request.user, ask=True, again=True)
    return Response({'offers': [show(offer) for offer in trip.offers.select_related('driver', 'vehicle').order_by('-asked_at', '-id')[:30]]})
