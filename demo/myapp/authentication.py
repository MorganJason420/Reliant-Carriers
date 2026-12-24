"""How people prove who they are: a limit on password guesses, and logins that expire."""
import hashlib
from datetime import timedelta

from django.contrib.auth import authenticate
from django.contrib.auth.backends import ModelBackend
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.utils import timezone
from rest_framework.authentication import TokenAuthentication
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import APIException, AuthenticationFailed, ValidationError
from rest_framework.throttling import BaseThrottle

# --- Limit on wrong passwords ---

WINDOW = 15 * 60  # seconds
TOO_MANY = 'Too many wrong tries. Please wait 15 minutes, then try again.'
# The small limit is for one person at one internet address, so a stranger elsewhere can't
# lock a driver out. The others stop one address trying many accounts, and many addresses trying one.
PERSON_LIMIT, ADDRESS_LIMIT, ACCOUNT_LIMIT = 5, 30, 50


def address_of(request):
    return BaseThrottle().get_ident(request)  # uses NUM_PROXIES in settings.py


def count(name, seconds):
    """Adds one to a counter that starts again after this many seconds, and returns the total."""
    cache.add(name, 0, seconds)
    try:
        return cache.incr(name)
    except ValueError:  # it ran out between the two lines
        cache.set(name, 1, seconds)
        return 1


def limits_for(request, username):
    address = address_of(request)
    account = hashlib.sha256(username.lower().encode()).hexdigest()
    return [
        (f'login:{address}:{account}', PERSON_LIMIT), (f'login:{address}', ADDRESS_LIMIT),
        (f'login:{account}', ACCOUNT_LIMIT),
    ]


def is_blocked(request, username):
    return any(cache.get(name, 0) > limit for name, limit in limits_for(request, username))


class LimitedLoginBackend(ModelBackend):
    """Django's own password check with the limit in front. Used by the app and by Django admin."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if request is None or username is None or password is None:
            return super().authenticate(request, username=username, password=password, **kwargs)
        limits = limits_for(request, username)
        # Counted before checking, so many guesses at once can't slip through together
        for name, limit in limits:
            if count(name, WINDOW) > limit:
                raise PermissionDenied  # tells Django to stop here, even if the password is right
        user = super().authenticate(request, username=username, password=password, **kwargs)
        if user:  # only wrong passwords should count
            cache.delete(limits[0][0])
            for name, _ in limits[1:]:
                try:
                    cache.decr(name)
                except ValueError:
                    pass
        return user


class TooManyTries(APIException):
    status_code = 429
    default_detail = TOO_MANY


def check_it_is_you(request, password):
    """Asks for the password again before a big change, in case someone found an unlocked phone."""
    username = request.user.username
    if not authenticate(request, username=username, password=password):
        if is_blocked(request, username):
            raise TooManyTries
        raise ValidationError({'current_password': 'That is not your current password.'})


# --- Logins that expire ---

UNUSED_FOR = timedelta(days=14)
REFRESH_AFTER = timedelta(days=1)  # saves writing to the database on every request


def token_for(user):
    """The person's login token. An expired one is replaced, never brought back."""
    now = timezone.now()
    Token.objects.filter(user=user, created__lt=now - UNUSED_FOR).delete()
    token, is_new = Token.objects.get_or_create(user=user)
    if not is_new:
        Token.objects.filter(key=token.key).update(created=now)
    return token


def new_token_for(user):
    """Logs the person out everywhere, and returns a token for just this device."""
    Token.objects.filter(user=user).delete()
    return Token.objects.create(user=user)


class ExpiringTokenAuthentication(TokenAuthentication):
    """A login ends after 14 days without use. 'created' is when the token was last used, to the day."""

    def authenticate_credentials(self, key):
        user, token = super().authenticate_credentials(key)
        age = timezone.now() - token.created
        if age > UNUSED_FOR:
            Token.objects.filter(key=key, created=token.created).delete()
            raise AuthenticationFailed('Your login has expired. Please log in again.')
        if age > REFRESH_AFTER:
            Token.objects.filter(key=key).update(created=timezone.now())
        return user, token
