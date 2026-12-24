"""Changing a password, and getting back in after forgetting one."""
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import F, Q
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework import serializers
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .authentication import address_of, check_it_is_you, count, new_token_for
from .emails import link_email, send_in_background
from .permissions import InCompanyAnytime, NotInDemo

HOUR = 60 * 60
EMAILS_PER_ACCOUNT, REQUESTS_PER_ADDRESS = 3, 10  # each hour
BAD_LINK = 'This link has expired or was already used. Please ask for a new one.'
# The same answer whether or not the account exists, so nobody can use it to find out
CHECK_EMAIL = (
    'If we know that username or email, and its email address was confirmed, we have sent a link there. '
    'It works for one hour.'
)


class NewPasswordSerializer(serializers.Serializer):
    new_password = serializers.CharField(trim_whitespace=False, max_length=128)
    confirm_password = serializers.CharField(trim_whitespace=False)

    def validate(self, data):
        if data['new_password'] != data['confirm_password']:
            raise serializers.ValidationError({'confirm_password': 'The passwords do not match.'})
        try:
            validate_password(data['new_password'], user=self.context['user'])
        except DjangoValidationError as error:
            raise serializers.ValidationError({'new_password': error.messages})
        return data


class ChangePasswordSerializer(NewPasswordSerializer):
    current_password = serializers.CharField(trim_whitespace=False)


class ForgotSerializer(serializers.Serializer):
    account = serializers.CharField(max_length=254)


class ResetSerializer(serializers.Serializer):
    uid = serializers.CharField(max_length=100)
    token = serializers.CharField(max_length=200)


@api_view(['POST'])
@permission_classes([InCompanyAnytime, NotInDemo])
def api_change_password(request):
    user = request.user
    serializer = ChangePasswordSerializer(data=request.data, context={'user': user})
    serializer.is_valid(raise_exception=True)
    check_it_is_you(request, serializer.validated_data['current_password'])
    with transaction.atomic():
        user.set_password(serializer.validated_data['new_password'])
        user.save(update_fields=['password'])
        token = new_token_for(user)
    return Response({'token': token.key})


def reset_email(user):
    return link_email(
        user.email, 'Reset your Reliant Carriers password', 'reset-password',
        {'uid': urlsafe_base64_encode(force_bytes(user.pk)), 'token': default_token_generator.make_token(user)},
        f'Hello {user.username},\n\nOpen this link to choose a new password. It works once, for one hour:',
        'If you did not ask for this, ignore this email. Your password has not changed.',
    )


@api_view(['POST'])
@permission_classes([AllowAny])
def api_forgot_password(request):
    serializer = ForgotSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    if count(f'forgot:{address_of(request)}', HOUR) > REQUESTS_PER_ADDRESS:
        return Response({'detail': 'Too many requests. Please try again in an hour.'}, status=429)
    account = serializer.validated_data['account']
    # Only confirmed addresses: a mistyped one would give a stranger the account
    users = User.objects.filter(
        Q(username=account) | Q(email__iexact=account), is_active=True, confirmed_email__email__iexact=F('email'),
    )
    emails = [
        reset_email(user) for user in users[:5]
        if user.has_usable_password() and count(f'forgot-account:{user.pk}', HOUR) <= EMAILS_PER_ACCOUNT
    ]
    send_in_background(emails)
    return Response({'message': CHECK_EMAIL})


@api_view(['POST'])
@permission_classes([AllowAny])
def api_reset_password(request):
    link = ResetSerializer(data=request.data)
    if not link.is_valid():
        return Response({'detail': BAD_LINK}, status=400)
    try:
        user_id = int(urlsafe_base64_decode(link.validated_data['uid']))
    except ValueError:
        user_id = 0
    with transaction.atomic():
        # Locked, so the same link can't be used twice at once
        user = User.objects.select_for_update().filter(pk=min(user_id, 2**31 - 1), is_active=True).first()
        if not user or not default_token_generator.check_token(user, link.validated_data['token']):
            return Response({'detail': BAD_LINK}, status=400)
        serializer = NewPasswordSerializer(data=request.data, context={'user': user})
        serializer.is_valid(raise_exception=True)
        user.set_password(serializer.validated_data['new_password'])
        user.save(update_fields=['password'])
        Token.objects.filter(user=user).delete()  # logs out anyone who knew the old password
    return Response({'message': 'Your password has been changed. You can log in now.'})
