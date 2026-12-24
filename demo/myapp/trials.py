"""
Free use of the app: 14 days for a new company, and a demo for visitors without an account.

A demo is a real company with made-up records, so every page works in it exactly as it does for customers.
Each visitor gets their own. It can be used for a day, then it is deleted when someone starts another one.
"""
import math
import secrets
from datetime import timedelta

from cities.models import Country
from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .authentication import address_of, count
from .demo_data import SAMPLES, fill
from .models import Client, Company, Driver, FillUp, Invoice, Membership, Trips, Vehicle
from .permissions import InCompany, InCompanyAnytime

TRIAL = timedelta(days=14)  # the website says this too: TRIAL_DAYS in siteContent.js
DEMO = timedelta(days=1)
DEMOS_PER_ADDRESS = 10  # each hour
DEMOS_AT_ONCE = 500
HOUR = 60 * 60


def trial_end():
    return timezone.now() + TRIAL


def extend(company):
    """14 more days: from the end of the trial, or from today if it is already over."""
    company.trial_ends_at = max(company.trial_ends_at, timezone.now()) + TRIAL
    company.save(update_fields=['trial_ends_at'])


@api_view(['GET'])
@permission_classes([InCompany])
def api_plan(request):
    """What the line above every page says about the trial or demo."""
    company, end = request.user.membership.company, request.user.membership.company.trial_ends_at
    return Response({
        'is_demo': company.is_demo,
        'can_change': company.can_change,
        'ends_at': end,
        # "1 day left" on the last day, and 0 only once it is over
        'days_left': None if end is None else max(math.ceil((end - timezone.now()) / timedelta(days=1)), 0),
    })


# --- Demo ---

class DemoSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=Membership.Role.choices)


class NewDemoSerializer(DemoSerializer):
    country = serializers.ChoiceField(choices=list(SAMPLES))


def delete_old_demos():
    """Everything in a demo is deleted by hand, because real companies are protected from being deleted."""
    with transaction.atomic():
        # skip_locked: two visitors starting at once don't delete the same demo
        old = list(Company.objects.select_for_update(skip_locked=True).filter(
            is_demo=True, trial_ends_at__lt=timezone.now(),
        ).values_list('id', flat=True))
        if not old:
            return
        FillUp.objects.filter(vehicle__company__in=old).delete()
        for model in (Invoice, Trips, Vehicle, Client, Driver):
            model.objects.filter(company__in=old).delete()
        User.objects.filter(membership__company__in=old).delete()
        Company.objects.filter(id__in=old, is_demo=True).delete()


def log_in(company, role):
    """The same answer as logging in, so React treats a demo like any other account."""
    user = User.objects.get(membership__company=company, membership__role=role)
    token, _ = Token.objects.get_or_create(user=user)
    return Response({'token': token.key, 'username': user.first_name, 'role': role, 'company': company.name})


@api_view(['POST'])
@permission_classes([AllowAny])
def api_demo(request):
    """Makes a company full of sample records, and logs the visitor in to it."""
    serializer = NewDemoSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    if count(f'demo:{address_of(request)}', HOUR) > DEMOS_PER_ADDRESS:
        return Response({'detail': 'You have started several demos. Please try again in an hour.'}, status=429)
    delete_old_demos()
    country = Country.objects.filter(code=serializer.validated_data['country']).first()
    if not country or Company.objects.filter(is_demo=True).count() >= DEMOS_AT_ONCE:
        return Response({'detail': 'The demo is busy right now. Please try again later.'}, status=503)

    sample = SAMPLES[country.code]
    with transaction.atomic():
        company = Company.objects.create(
            name=sample['company'], country=country, is_demo=True, trial_ends_at=timezone.now() + DEMO,
        )
        people = {}
        for role in Membership.Role.values:
            first, last = sample['people'][role]
            # No password, so nobody can log in to it from the login page
            user = User.objects.create_user(f'demo-{secrets.token_hex(12)}', first_name=first, last_name=last)
            Membership.objects.create(user=user, company=company, role=role)
            people[role] = user
        fill(company, people[Membership.Role.DRIVER], sample)
    return log_in(company, serializer.validated_data['role'])


@api_view(['POST'])
@permission_classes([InCompanyAnytime])
def api_demo_role(request):
    """Lets a demo visitor see the same company as someone else in it."""
    company = request.user.membership.company
    if not company.is_demo:
        return Response({'detail': 'Only a demo can do this.'}, status=403)
    serializer = DemoSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    return log_in(company, serializer.validated_data['role'])
