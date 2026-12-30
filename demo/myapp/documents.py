"""
Papers kept with a trip, a truck or a driver, as a photo or a PDF.

Files are in the database, so they are private and in every backup, and are only sent to someone who may see them:
  the office    everything in its company
  a driver      their own papers, the papers of their trips, and those of the truck they drive now or drove in the last days.
                Never what the office marked as "only for the office".
Drivers can add papers to their trips and themselves. Only the office can remove one.
"""
import base64
import binascii
import hashlib
from datetime import timedelta

from django.db.models import Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .models import Document, Driver, Trips
from .office import company_of, person_name
from .permissions import InCompany, IsOffice
from .pumps import read_photo
from .serializers import ExpiryField
from .views import CLOSED, refuse, trips_for

Kind = Document.Kind
BIGGEST_PDF = 5_000_000  # bytes
SPACE, DEMO_SPACE = 1_000_000_000, 20_000_000  # for one company
MOST_EACH = 50  # on one trip, truck or driver
PER_PAGE = 30
CHOICES = 100
TRUCK_FOR = timedelta(days=2)  # after the trip, a driver can still show the papers of the truck
OPEN = [Trips.Status.PLANNED, Trips.Status.IN_PROGRESS]
# These dates are already on the truck or the driver, where the warnings come from. Two dates for one paper would disagree.
DATED_ELSEWHERE = {'truck': [Kind.REGISTRATION, Kind.INSURANCE, Kind.INSPECTION], 'driver': [Kind.LICENCE], 'trip': []}
FIELDS = {'trip': 'trip', 'truck': 'vehicle', 'driver': 'driver'}


def seen_documents(user):
    documents = Document.objects.filter(company=user.membership.company_id)
    if user.membership.is_office:
        return documents
    trips = trips_for(user).exclude(status=Trips.Status.CANCELLED)
    trucks = trips.filter(Q(status__in=OPEN) | Q(drop_off_time__gt=timezone.now() - TRUCK_FOR)).exclude(vehicle=None)
    return documents.filter(office_only=False).filter(
        Q(trip__in=trips.values('id')) | Q(vehicle__in=trucks.values('vehicle')) | Q(driver__user=user))


def owner_of(document):
    """(what it belongs to, its id, how people know it)"""
    if document.trip_id:
        return 'trip', document.trip_id, f'Trip {document.trip_id}'
    if document.vehicle_id:
        return 'truck', document.vehicle_id, document.vehicle.registration_number
    return 'driver', document.driver_id, person_name(document.driver)


def newest_with_date(documents):
    """The one that counts for each paper: a renewed permit replaces the old one, which may stay."""
    found = {}
    for document in documents.exclude(expires_on=None).select_related('vehicle', 'driver').defer('file').order_by('expires_on', 'id'):
        found[(owner_of(document)[:2], document.kind, document.name.lower())] = document
    return list(found.values())


def running_out(company, last_day):
    """Papers with a date that has passed or soon will. Those of a closed trip don't matter any more."""
    documents = company.documents.filter(Q(trip=None) | Q(trip__status__in=OPEN)).exclude(driver__user__is_active=False)
    return [document for document in newest_with_date(documents) if document.expires_on <= last_day]


def read_file(text):
    """(the file, whether it is a PDF). The name and type a phone or browser gives are never trusted."""
    start = 'data:application/pdf;base64,'
    if not text.startswith(start):
        return read_photo(text), False
    if len(text) > BIGGEST_PDF * 4 / 3 + len(start) + 4:
        raise serializers.ValidationError(f'This PDF is too big. It can be {BIGGEST_PDF // 1_000_000} MB at most.')
    try:
        file = base64.b64decode(text[len(start):], validate=True)
    except (binascii.Error, ValueError):
        file = b''
    if not file.startswith(b'%PDF-') or b'%%EOF' not in file[-2048:]:
        raise serializers.ValidationError('This PDF could not be read. Please save it again, or take a photo.')
    return file, True


def show_document(document, user):
    kind, owner_id, name = owner_of(document)
    return {
        'id': document.id, 'label': document.label, 'kind': document.kind, 'kind_name': document.get_kind_display(),
        'owner': {'type': kind, 'id': owner_id, 'name': name}, 'is_pdf': document.is_pdf, 'size_kb': max(round(document.size / 1000), 1),
        'expiry': document.expires_on and ExpiryField().to_representation(document.expires_on), 'office_only': document.office_only,
        'added_at': document.added_at, 'added_by': document.added_by and (document.added_by.get_full_name() or document.added_by.username),
        'can_remove': user.membership.is_office,
    }


def owners_for(user):
    """What a new paper can belong to: {type: [(id, name)]}"""
    company, is_office = user.membership.company, user.membership.is_office
    trips = trips_for(user).exclude(status=Trips.Status.CANCELLED).order_by('-pickup_time', '-id')[:CHOICES]
    drivers = company.drivers.all() if is_office else Driver.objects.filter(user=user, company=company)
    return {
        'trip': [(trip.id, f'Trip {trip.id}, {trip.pickup_time.day} {trip.pickup_time:%b %Y}') for trip in trips],
        'truck': [(truck.id, truck.registration_number) for truck in company.vehicles.order_by('registration_number')] if is_office else [],
        'driver': [(driver.id, person_name(driver) if is_office else 'Me') for driver in drivers.order_by('firstname', 'lastname', 'id')],
    }


def number(text, most):
    try:
        return min(max(int(text), 1), most)
    except (TypeError, ValueError):
        return None


def answer(user, params, status=200):
    """One trip's, truck's or driver's papers with ?trip=3, or all of them in pages."""
    documents = seen_documents(user).select_related('vehicle', 'driver', 'added_by').defer('file')
    wanted = next((name for name in FIELDS if params.get(name)), None)
    result = {'kinds': Kind.choices, 'dated_elsewhere': DATED_ELSEWHERE, 'can_hide': user.membership.is_office, 'biggest_pdf': BIGGEST_PDF}
    if wanted:
        owner = number(params[wanted], 2**63 - 1)
        shown = documents.filter(**{FIELDS[wanted]: owner}) if owner else documents.none()
        return Response({**result, 'documents': [show_document(one, user) for one in shown[:MOST_EACH]]}, status=status)

    soon = [one.id for one in newest_with_date(seen_documents(user).filter(Q(trip=None) | Q(trip__status__in=OPEN)))
            if ExpiryField().to_representation(one.expires_on)['status'] != 'valid']
    groups = {
        'all': documents, 'soon': documents.filter(id__in=soon), 'trip': documents.exclude(trip=None),
        'truck': documents.exclude(vehicle=None), 'driver': documents.exclude(driver=None),
    }
    chosen = groups.get(params.get('show'), documents)
    typed = (params.get('q') or '').strip()[:100]
    if typed:
        kinds = [value for value, label in Kind.choices if typed.lower() in label.lower()]
        match = (Q(name__icontains=typed) | Q(kind__in=kinds) | Q(vehicle__registration_number__icontains=typed)
                 | Q(driver__firstname__icontains=typed) | Q(driver__lastname__icontains=typed))
        trip = typed.lower().removeprefix('trip').strip()
        if trip.isascii() and trip.isdigit() and len(trip) < 18:
            match |= Q(trip=int(trip))
        chosen = chosen.filter(match)
    page = number(params.get('page'), 100_000) or 1
    found = list(chosen[(page - 1) * PER_PAGE:page * PER_PAGE + 1])
    return Response({
        **result, 'documents': [show_document(one, user) for one in found[:PER_PAGE]], 'more': len(found) > PER_PAGE,
        'counts': {name: group.count() for name, group in groups.items()}, 'owners': owners_for(user),
    }, status=status)


class NewDocumentSerializer(serializers.Serializer):
    owner = serializers.ChoiceField(choices=list(FIELDS))
    owner_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    kind = serializers.ChoiceField(choices=Kind.choices)
    name = serializers.CharField(max_length=100, required=False, allow_blank=True)
    expires_on = serializers.DateField(required=False, allow_null=True)
    office_only = serializers.BooleanField(default=False)
    file = serializers.CharField()
    seconds_ago = serializers.IntegerField(min_value=0, required=False)  # sent by phones that kept it

    def validate_file(self, text):
        return read_file(text)

    def validate(self, data):
        data.pop('seconds_ago', None)
        if data['kind'] == Kind.OTHER and not data.get('name'):
            raise serializers.ValidationError({'name': 'Write what kind of paper this is.'})
        if data.get('expires_on') and data['kind'] in DATED_ELSEWHERE[data['owner']]:
            raise serializers.ValidationError({'expires_on': f"Save this date with the {data['owner']}, where the warnings come from."})
        return data


@api_view(['GET', 'POST'])
@permission_classes([InCompany])
def api_documents(request):
    user, company = request.user, request.user.membership.company
    if request.method == 'GET':
        return answer(user, request.query_params)
    is_office = user.membership.is_office
    serializer = NewDocumentSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    owner, owner_id, (file, is_pdf) = data.pop('owner'), data.pop('owner_id'), data.pop('file')
    allowed = {
        'trip': trips_for(user), 'truck': company.vehicles.all() if is_office else company.vehicles.none(),
        'driver': company.drivers.all() if is_office else Driver.objects.filter(user=user, company=company),
    }[owner]
    record = allowed.filter(id=owner_id).first()
    if not record:
        raise serializers.ValidationError({'owner_id': 'Choose one from the list.'})
    mine, fingerprint = company.documents.filter(**{FIELDS[owner]: record}), hashlib.sha256(file).hexdigest()
    # The phone sends a kept paper again when it never got the answer to the first try
    if not mine.filter(fingerprint=fingerprint, kind=data['kind'], added_by=user).exists():
        if owner == 'trip' and record.status == Trips.Status.CANCELLED:
            return refuse(CLOSED)
        if mine.count() >= MOST_EACH:
            return refuse(f'There are already {MOST_EACH} papers here. Remove one you no longer need first.')
        used = company.documents.aggregate(size=Sum('size'))['size'] or 0
        if used + len(file) > (DEMO_SPACE if company.is_demo else SPACE):
            return refuse('There is no space left for more papers. Remove some you no longer need, or contact us.')
        data['office_only'] = is_office and data['office_only']
        Document.objects.create(
            company=company, file=file, is_pdf=is_pdf, size=len(file), fingerprint=fingerprint, added_by=user, **{FIELDS[owner]: record}, **data)
    return answer(user, {owner: owner_id}, status=201)


@api_view(['GET'])
@permission_classes([InCompany])
def api_document_file(request, document_id):
    document = get_object_or_404(seen_documents(request.user), id=document_id)
    kind, ending = ('application/pdf', 'pdf') if document.is_pdf else ('image/jpeg', 'jpg')
    return HttpResponse(bytes(document.file), content_type=kind, headers={
        'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'private, no-store', 'Content-Security-Policy': "sandbox; default-src 'none'",
        'Content-Disposition': f'attachment; filename="document-{document.id}.{ending}"',
    })


@api_view(['DELETE'])
@permission_classes([IsOffice])
def api_document(request, document_id):
    """Really gone, because a person can ask a company to delete their papers."""
    get_object_or_404(company_of(request).documents.defer('file'), id=document_id).delete()
    return Response(status=204)
