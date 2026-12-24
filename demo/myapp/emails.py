"""Sending emails, and making sure an address really belongs to the account."""
import hashlib
import logging
from threading import Thread
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.models import User
from django.core import signing
from django.core.mail import EmailMessage
from django.db import transaction
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .authentication import check_it_is_you, count
from .models import ConfirmedEmail, Driver
from .permissions import InCompanyAnytime, NotInDemo

logger = logging.getLogger(__name__)

HOUR = 60 * 60
LINK_WORKS_FOR = 3 * 24 * HOUR
EMAILS_PER_ADDRESS = 3  # each hour
SALT = 'confirm-email'  # so a link made for something else can't be used here
BAD_LINK = 'This link has expired or is for an old address. Please log in and ask for a new one.'


def link_email(address, subject, page, details, before, after):
    # Details go after the #, so the browser never sends them to a server that might log them
    link = f"{settings.FRONTEND_URL.rstrip('/')}/{page}#{urlencode(details)}"
    return EmailMessage(subject, f'{before}\n\n{link}\n\n{after}\n\nReliant Carriers\n', to=[address])


def send_all(emails):
    for email in emails:
        try:
            email.send()
        except Exception:  # one bad address must not stop the others
            logger.exception('An email could not be sent.')


def send_in_background(emails):
    """People don't wait for the email service, and can't tell from the time taken whether one was sent."""
    Thread(target=send_all, args=(emails,)).start()


def is_confirmed(user):
    # Compared with the address now, so changing the address needs a new confirmation
    return bool(user.email) and ConfirmedEmail.objects.filter(user=user, email__iexact=user.email).exists()


def send_confirmation(user):
    """Returns False when nothing was sent, because this address has had enough emails for now."""
    address = hashlib.sha256(user.email.lower().encode()).hexdigest()
    if not user.email or count(f'confirm-email:{address}', HOUR) > EMAILS_PER_ADDRESS:
        return False
    token = signing.dumps({'user': user.pk, 'email': user.email}, salt=SALT)
    send_in_background([link_email(
        user.email, 'Confirm your email for Reliant Carriers', 'confirm-email', {'token': token},
        f'Hello {user.username},\n\nOpen this link to confirm that this is your email address. It works for 3 days:',
        'If you do not use Reliant Carriers, ignore this email.',
    )])
    return True


class NewEmailSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    current_password = serializers.CharField(trim_whitespace=False)


def show(user, **extra):
    return Response({'email': user.email, 'is_confirmed': is_confirmed(user), **extra})


@api_view(['GET', 'PUT'])
@permission_classes([InCompanyAnytime, NotInDemo])
def api_email(request):
    """The email of the person logged in. Changing it needs their password, because it can reset the password."""
    user = request.user
    if request.method == 'GET':
        return show(user)
    serializer = NewEmailSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    check_it_is_you(request, serializer.validated_data['current_password'])
    with transaction.atomic():
        user.email = serializer.validated_data['email']
        user.save(update_fields=['email'])
        Driver.objects.filter(user=user).update(email=user.email)  # what the office sees
    if not is_confirmed(user):
        send_confirmation(user)
    return show(user)


@api_view(['POST'])
@permission_classes([InCompanyAnytime, NotInDemo])
def api_send_confirmation(request):
    user = request.user
    if not user.email:
        return Response({'detail': 'Please add your email first.'}, status=400)
    if not is_confirmed(user) and not send_confirmation(user):
        return Response({'detail': 'We have already sent several emails. Please try again in an hour.'}, status=429)
    return show(user)


@api_view(['POST'])
@permission_classes([AllowAny])
def api_confirm_email(request):
    """Opening the link proves the person can read that inbox, so it works without logging in."""
    try:
        details = signing.loads(str(request.data.get('token', '')), salt=SALT, max_age=LINK_WORKS_FOR)
    except signing.BadSignature:  # includes expired ones
        return Response({'detail': BAD_LINK}, status=400)
    user = User.objects.filter(pk=details['user'], email=details['email'], is_active=True).first()
    if not user:
        return Response({'detail': BAD_LINK}, status=400)
    ConfirmedEmail.objects.update_or_create(user=user, defaults={'email': user.email})
    return Response({'message': 'Thank you. Your email is confirmed.'})
