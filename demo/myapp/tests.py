import base64
import io
import json
import os
import re
import subprocess
import sys
import time
import zipfile
from datetime import date, datetime, time as clock_time, timedelta, timezone as dt_timezone
from decimal import Decimal
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qsl

from cities.models import City, Country
from django.apps import apps
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.gis.geos import Point
from django.core import mail, signing
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models import ProtectedError
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django.utils.http import urlsafe_base64_encode
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient, APITestCase

from .border_rules import SOURCES, papers_for
from .borders import fewest_borders, suggest_route
from .emergency import NUMBERS
from .eta import expect
from .hours import arrival, europe, kenya, make_periods, rest_options, rules_for, usa
from .models import (
    RestChoice, SosAlert, StatementLink, StopRating, TripOffer,
    BorderCrossing, Cargo, Client, ClientLink, Company, ConfirmedEmail, DockSlot, Driver, DutyChange, Expense, FillUp, FuelPrice, Invite, Invoice, InvoiceAnswer, InvoiceLink, LoadRequest, Membership,
    Notification, RegularTrip, Suggestion, TripPaper,
    CargoCheck, Document, Repair, ServicePlan, Trips, TripStep, TruckProblem, Vehicle, Warehouse, WarehousePhoto,
)
from . import traffic
from .pumps import Looker, mark_checked
from . import pump_prices
from .regular import repeated, times_on
from .roads import FERRY, Network, find_road, network
from .serializers import ExpiryField
from .truck_care import day as day_text, months_later
from .stops import KINDS, all_stops, along, cell_of, find_stops, in_view

PASSWORD = 'Lorry-Route-88'


def make_company(name='Test Haulage'):
    return Company.objects.get_or_create(name=name)[0]


def make_member(username, role='owner', company=None):
    user = User.objects.create_user(username=username, password=PASSWORD)
    Membership.objects.create(user=user, company=company or make_company(), role=role)
    return user


def make_driver(username, company=None):
    user = make_member(username, 'driver', company)
    return Driver.objects.create(
        user=user, company=user.membership.company, firstname='Asha', lastname='Test', email=f'{username}@example.com',
    )


def make_trip(driver, **fields):
    details = dict(
        current_location=Point(36.82, -1.29),
        pickup_location=Point(36.82, -1.29),
        drop_off_location=Point(39.66, -4.04),
        current_cycle_used_hrs=10,
        pickup_time=timezone.now(),
        drop_off_time=timezone.now() + timezone.timedelta(hours=8),
    )
    return Trips.objects.create(driver=driver, company=driver.company, **{**details, **fields})


def make_country(code='KE', name='Kenya', currency='KES'):
    return Country.objects.create(code=code, code3=code + 'X', name=name, population=1, currency=currency)


def make_town(country, name='Embu', lat=-0.54, lng=37.45, population=1000):
    return City.objects.create(
        name=name, name_std=name, slug=f'{name}-{population}', country=country, location=Point(lng, lat),
        population=population, kind='PPL', timezone='UTC',
    )


def make_vehicle(country, **fields):
    details = dict(
        registration_number='KDA 123A', make='Scania', model='R450', vehicle_type='tractor', company=make_company(),
    )
    return Vehicle.objects.create(registration_country=country, **{**details, **fields})


class SignupTests(APITestCase):
    url = '/api/SignupForm/'

    def setUp(self):
        make_country()
        self.company = make_company()

    def invite(self, role='driver'):
        return Invite.make(company=self.company, role=role, name='Asha')

    def signup(self, **changes):
        """Starts a company, unless given an invite."""
        data = {
            'firstname': 'Asha', 'lastname': 'Test', 'email': 'asha@example.com',
            'username': 'asha1', 'password': PASSWORD, 'confirm_password': PASSWORD,
        }
        if 'invite' not in changes:
            data.update(company_name='Asha Haulage', company_country='KE')
        return self.client.post(self.url, {**data, **changes}, format='json')

    def test_someone_new_starts_their_own_company_as_its_owner(self):
        self.assertEqual(self.signup().status_code, 201)
        user = User.objects.get(username='asha1')
        self.assertTrue(user.check_password(PASSWORD))
        self.assertEqual((user.membership.role, user.membership.company.name), ('owner', 'Asha Haulage'))
        self.assertEqual(user.membership.company.country.code, 'KE')
        self.assertFalse(Driver.objects.exists())

    def test_the_same_company_name_never_joins_an_existing_company(self):
        self.signup(company_name=self.company.name)
        self.assertNotEqual(User.objects.get().membership.company, self.company)

    def test_needs_a_company_or_an_invite(self):
        for field in ('company_name', 'company_country'):
            with self.subTest(field=field):
                self.assertIn(field, self.signup(**{field: ''}).data)
        self.assertFalse(User.objects.exists())

    def test_an_invited_driver_joins_that_company_with_a_driver_profile(self):
        _, token = self.invite()
        # Asking for a better role or another company changes nothing
        response = self.signup(invite=token, role='owner', company_name='Mine', company_country='KE')
        self.assertEqual(response.status_code, 201)
        user = User.objects.get(username='asha1')
        self.assertEqual((user.membership.role, user.membership.company), ('driver', self.company))
        self.assertEqual((user.driver.firstname, user.driver.company), ('Asha', self.company))
        self.assertEqual(Company.objects.count(), 1)

    def test_an_invited_dispatcher_has_no_driver_profile(self):
        _, token = self.invite('dispatcher')
        self.signup(invite=token)
        self.assertEqual(User.objects.get().membership.role, 'dispatcher')
        self.assertFalse(Driver.objects.exists())

    def test_an_invite_works_once_and_not_after_a_week(self):
        _, token = self.invite()
        self.signup(invite=token)
        self.assertIn('invite', self.signup(invite=token, username='asha2').data)
        old, old_token = self.invite()
        Invite.objects.filter(id=old.id).update(expires_at=timezone.now())
        self.assertIn('invite', self.signup(invite=old_token, username='asha2').data)
        self.assertIn('invite', self.signup(invite='made-up', username='asha2').data)
        self.assertEqual(User.objects.count(), 1)

    def test_a_failed_signup_does_not_use_up_the_invite(self):
        _, token = self.invite()
        self.signup(invite=token, password='1', confirm_password='1')
        self.assertEqual(self.signup(invite=token).status_code, 201)

    def test_checking_an_invite(self):
        _, token = self.invite('dispatcher')
        response = self.client.post('/api/invite/', {'invite': token}, format='json')
        self.assertEqual(response.data, {'company': 'Test Haulage', 'role': 'dispatcher', 'name': 'Asha'})
        for bad in ({'invite': 'made-up'}, {}):
            self.assertEqual(self.client.post('/api/invite/', bad, format='json').status_code, 404)

    def test_new_users_are_never_admins(self):
        self.signup(is_staff=True, is_superuser=True)
        user = User.objects.get(username='asha1')
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_rejects_a_taken_username(self):
        self.signup()
        response = self.signup(email='other@example.com')
        self.assertEqual(response.status_code, 400)
        self.assertIn('username', response.data)

    def test_rejects_a_weak_password(self):
        response = self.signup(password='1', confirm_password='1')
        self.assertEqual(response.status_code, 400)
        self.assertIn('password', response.data)

    def test_rejects_passwords_that_do_not_match(self):
        self.assertEqual(self.signup(confirm_password='different').status_code, 400)
        self.assertFalse(User.objects.exists())

    def test_leaves_no_user_behind_if_the_driver_cannot_be_saved(self):
        _, token = self.invite()
        with patch.object(Driver.objects, 'create', side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.signup(invite=token)
        self.assertFalse(User.objects.exists())
        self.assertIsNotNone(Invite.find(token))


class LoginTests(APITestCase):
    url = '/api/Login/'

    def log_in(self, username):
        return self.client.post(self.url, {'username': username, 'password': PASSWORD}, format='json')

    def test_says_who_logged_in(self):
        for role in ('owner', 'dispatcher', 'driver'):
            with self.subTest(role=role):
                user = make_member(role, role)
                response = self.log_in(role)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data['token'], Token.objects.get(user=user).key)
                self.assertEqual((response.data['role'], response.data['company']), (role, 'Test Haulage'))

    def test_an_account_without_a_company_cannot_log_in(self):
        user = User.objects.create_superuser('platform', password=PASSWORD)
        response = self.log_in('platform')
        self.assertEqual(response.status_code, 400)
        self.assertNotIn('token', response.data)
        # and can't use an old token either
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=user).key}')
        for page in ('/api/profile/', '/api/trips/', '/api/team/'):
            self.assertEqual(self.client.get(page).status_code, 403)

    def test_rejects_a_wrong_password(self):
        make_driver('driver1')
        response = self.client.post(self.url, {'username': 'driver1', 'password': 'wrong'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertNotIn('token', response.data)


class LoggedInTestCase(APITestCase):
    def log_in(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')


class RunNow:
    """Stands in for Thread, so emails are sent before the test looks for them."""
    def __init__(self, target, args):
        self.start = lambda: target(*args)


# These tests check hundreds of passwords, so they use a fast check instead of the deliberately slow real one
@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
@patch('myapp.emails.Thread', RunNow)
class AccountSafetyTests(LoggedInTestCase):
    new = 'Tanker-Bridge-41'

    def setUp(self):
        cache.clear()
        self.user = make_member('boss')
        self.user.email = 'boss@example.com'
        self.user.save()
        ConfirmedEmail.objects.create(user=self.user, email='boss@example.com')

    def post(self, page, address='127.0.0.1', **data):
        return self.client.post(f'/api/{page}/', data, format='json', REMOTE_ADDR=address)

    def login(self, password=PASSWORD, username='boss', address='127.0.0.1', **extra):
        return self.post('Login', address, username=username, password=password)

    # Limit on guesses

    def test_too_many_wrong_passwords_are_stopped_but_only_there(self):
        for _ in range(5):
            self.assertEqual(self.login('wrong').status_code, 400)
        response = self.login()  # even the right one now
        self.assertEqual(response.status_code, 429)
        self.assertIn('15 minutes', response.data['non_field_errors'][0])
        self.assertEqual(self.login(username='BOSS').status_code, 429)
        self.assertEqual(self.login(address='10.0.0.9').status_code, 200)  # the real person elsewhere

    def test_right_passwords_never_count(self):
        for _ in range(3):
            for _ in range(4):
                self.login('wrong')
            self.assertEqual(self.login().status_code, 200)

    def test_one_address_cannot_try_many_accounts(self):
        for number in range(30):
            self.login('wrong', username=f'person{number}')
        self.assertEqual(self.login().status_code, 429)

    def test_many_addresses_cannot_try_one_account(self):
        for number in range(50):
            self.login('wrong', address=f'10.0.0.{number}')
        self.assertEqual(self.login(address='10.0.1.1').status_code, 429)

    def test_a_faked_address_header_does_not_help(self):
        for number in range(6):
            response = self.client.post(
                '/api/Login/', {'username': 'boss', 'password': 'wrong'}, HTTP_X_FORWARDED_FOR=f'10.0.0.{number}',
            )
        self.assertEqual(response.status_code, 429)

    def test_django_admin_is_limited_too(self):
        User.objects.create_superuser('platform', password=PASSWORD)
        details = {'username': 'platform', 'password': PASSWORD}
        self.assertEqual(self.client.post('/admin/login/?next=/admin/', details).status_code, 302)
        self.client.logout()
        for _ in range(5):
            self.client.post('/admin/login/', {**details, 'password': 'wrong'})
        self.assertEqual(self.client.post('/admin/login/', details).status_code, 200)  # still the login page

    # Logins that expire

    def test_a_login_ends_after_two_weeks_without_use(self):
        for days, code in ((13, 200), (15, 401)):
            with self.subTest(days=days):
                self.log_in(self.user)
                Token.objects.update(created=timezone.now() - timedelta(days=days))
                self.assertEqual(self.client.get('/api/profile/').status_code, code)
        self.assertFalse(Token.objects.exists())

    def test_using_the_app_keeps_the_login_going(self):
        self.log_in(self.user)
        Token.objects.update(created=timezone.now() - timedelta(days=13))
        self.client.get('/api/profile/')
        self.assertLess(timezone.now() - Token.objects.get().created, timedelta(minutes=1))

    def test_logging_in_never_brings_back_an_expired_token(self):
        old = Token.objects.create(user=self.user)
        Token.objects.update(created=timezone.now() - timedelta(days=15))
        self.assertNotEqual(self.login().data['token'], old.key)

    # Changing the password

    def change(self, **changes):
        return self.post('password/change', **{
            'current_password': PASSWORD, 'new_password': self.new, 'confirm_password': self.new, **changes,
        })

    def test_changing_it_logs_out_every_other_device(self):
        self.assertEqual(self.change().status_code, 401)
        self.log_in(self.user)
        response = self.change()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get('/api/profile/').status_code, 401)  # the old token
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {response.data['token']}")
        self.assertEqual(self.client.get('/api/profile/').status_code, 200)
        self.assertEqual(self.login().status_code, 400)
        self.assertEqual(self.login(self.new).status_code, 200)

    def test_refuses_bad_changes(self):
        self.log_in(self.user)
        for field, changes in (
            ('current_password', {'current_password': 'wrong'}), ('confirm_password', {'confirm_password': 'other'}),
            ('new_password', {'new_password': '123', 'confirm_password': '123'}),
        ):
            with self.subTest(field=field):
                response = self.change(**changes)
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.data)
        for _ in range(5):
            response = self.change(current_password='wrong')
        self.assertEqual(response.status_code, 429)
        self.assertEqual(self.client.get('/api/profile/').status_code, 200)

    # Forgetting it

    def forgot(self, account='boss', **extra):
        return self.post('password/forgot', account=account, **extra)

    def link(self):
        return dict(parse_qsl(re.search(r'/reset-password#(\S+)', mail.outbox[-1].body).group(1)))

    def reset(self, link, password=None):
        password = password or self.new
        return self.post('password/reset', **link, new_password=password, confirm_password=password)

    def test_a_link_sets_a_new_password_once(self):
        self.log_in(self.user)
        self.forgot()
        self.assertEqual(mail.outbox[0].to, ['boss@example.com'])
        self.client.credentials()
        link = self.link()
        self.assertIn('new_password', self.reset(link, '123').data)  # a weak one doesn't use up the link
        self.assertEqual(self.reset(link).status_code, 200)
        self.assertFalse(Token.objects.exists())
        self.assertEqual(self.login(self.new).status_code, 200)
        self.assertEqual(self.reset(link).status_code, 400)

    def test_works_with_the_email_address_too(self):
        self.forgot('BOSS@example.com')
        self.assertIn('Hello boss', mail.outbox[0].body)

    def test_never_says_whether_an_account_exists(self):
        make_member('no-email')
        gone = User.objects.create_user('gone', 'gone@example.com', PASSWORD, is_active=False)
        ConfirmedEmail.objects.create(user=gone, email=gone.email)
        User.objects.create_user('typo', 'typo@example.com', PASSWORD)  # never confirmed
        real = self.forgot()
        for account in ('nobody', 'no-email', 'gone', 'gone@example.com', 'typo', 'typo@example.com'):
            response = self.forgot(account)
            self.assertEqual((response.status_code, response.data), (real.status_code, real.data))
        self.assertEqual(len(mail.outbox), 1)

    def test_bad_and_old_links_do_nothing(self):
        self.forgot()
        link = self.link()
        other = urlsafe_base64_encode(str(make_member('other').pk).encode())
        for bad in ({}, {**link, 'token': 'x-y'}, {**link, 'uid': other}, {**link, 'uid': '!'}, {**link, 'uid': 'OTk5OTk5OTk5OTk5OTk5OTk5OTk'}):
            with self.subTest(link=bad):
                self.assertEqual(self.reset(bad).status_code, 400)
        with patch('django.contrib.auth.tokens.PasswordResetTokenGenerator._now', return_value=datetime.now() + timedelta(hours=2)):
            self.assertEqual(self.reset(link).status_code, 400)
        User.objects.filter(id=self.user.id).update(is_active=False)  # removed from the team
        self.assertEqual(self.reset(link).status_code, 400)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))

    # Confirming the email

    def confirm_link(self, email):
        return dict(parse_qsl(re.search(r'/confirm-email#(\S+)', email.body).group(1)))

    def test_signing_up_sends_a_link_that_confirms_the_address(self):
        make_country()
        self.post(
            'SignupForm', firstname='A', lastname='B', email='new@example.com', username='newbie', password=PASSWORD,
            confirm_password=PASSWORD, company_name='New', company_country='KE',
        )
        self.assertEqual(mail.outbox[0].to, ['new@example.com'])
        self.forgot('newbie')
        self.assertEqual(len(mail.outbox), 1)  # not confirmed, so no reset link
        for _ in range(2):  # opening it again does no harm
            self.assertEqual(self.post('email/confirm', **self.confirm_link(mail.outbox[0])).status_code, 200)
        self.log_in(User.objects.get(username='newbie'))
        self.assertEqual(self.client.get('/api/email/').data, {'email': 'new@example.com', 'is_confirmed': True})
        self.forgot('newbie')
        self.assertIn('reset-password', mail.outbox[1].body)

    def change_email(self, **changes):
        details = {'email': 'next@example.com', 'current_password': PASSWORD, **changes}
        return self.client.put('/api/email/', details, format='json')

    def test_changing_the_address_needs_the_password_and_a_new_confirmation(self):
        driver = make_driver('me')
        ConfirmedEmail.objects.create(user=driver.user, email='')
        self.log_in(driver.user)
        self.assertIn('current_password', self.change_email(current_password='wrong').data)
        self.assertIn('email', self.change_email(email='nope').data)
        self.assertEqual(mail.outbox, [])
        self.assertEqual(self.change_email().data, {'email': 'next@example.com', 'is_confirmed': False})
        driver.refresh_from_db()
        self.assertEqual(driver.email, 'next@example.com')
        first = self.confirm_link(mail.outbox[0])
        self.change_email(email='later@example.com')
        self.assertEqual(self.post('email/confirm', **first).status_code, 400)  # for the old address
        self.assertFalse(self.client.get('/api/email/').data['is_confirmed'])

    def test_bad_confirmation_links_do_nothing(self):
        user = make_member('other')
        User.objects.filter(id=user.id).update(email='other@example.com')
        self.log_in(user)
        self.client.post('/api/email/send/')
        link = self.confirm_link(mail.outbox[0])
        forged = signing.dumps({'user': user.id, 'email': 'other@example.com'}, salt='something-else')
        for bad in ({}, {'token': 'x'}, {'token': forged}, {'token': link['token'] + 'x'}):
            self.assertEqual(self.post('email/confirm', **bad).status_code, 400)
        with patch('django.core.signing.time.time', return_value=time.time() + 4 * 24 * 3600):
            self.assertEqual(self.post('email/confirm', **link).status_code, 400)
        self.assertFalse(ConfirmedEmail.objects.filter(user=user).exists())

    def test_asking_for_confirmation_emails_is_limited(self):
        self.log_in(make_member('no-email'))
        self.assertEqual(self.client.post('/api/email/send/').status_code, 400)
        user = make_member('other')
        User.objects.filter(id=user.id).update(email='other@example.com')
        self.log_in(user)
        codes = [self.client.post('/api/email/send/').status_code for _ in range(4)]
        self.assertEqual((codes, len(mail.outbox)), ([200, 200, 200, 429], 3))

    def test_nobody_can_flood_an_inbox(self):
        codes = [self.forgot().status_code for _ in range(11)]
        self.assertEqual(codes, [200] * 10 + [429])
        self.assertEqual(len(mail.outbox), 3)


class ProfileTests(LoggedInTestCase):
    url = '/api/profile/'

    def test_needs_a_valid_token(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION='Token made-up')
        self.assertEqual(self.client.get(self.url).status_code, 401)

    def test_driver_can_update_their_city(self):
        driver = make_driver('me')
        self.log_in(driver.user)
        response = self.client.put(self.url, {'city': 'Mombasa'}, format='json')
        self.assertEqual(response.status_code, 200)
        driver.refresh_from_db()
        self.assertEqual(driver.city, 'Mombasa')

    def test_saving_also_updates_the_login_account(self):
        driver = make_driver('me')
        self.log_in(driver.user)
        self.client.put(self.url, {'firstname': 'Amina', 'email': 'thief@example.com'}, format='json')
        driver.user.refresh_from_db()
        self.assertEqual(driver.user.first_name, 'Amina')
        self.assertEqual(driver.user.email, '')  # the email is only changed on its own page

    def test_rejects_a_bad_phone_without_changing_anything(self):
        driver = make_driver('me')
        self.log_in(driver.user)
        response = self.client.put(self.url, {'city': 'Mombasa', 'phone': '0' * 16}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('phone', response.data)
        driver.refresh_from_db()
        self.assertIsNone(driver.city)

    def test_user_without_a_driver_profile_can_view_then_create_one(self):
        user = make_member('newbie', 'driver')
        user.email = 'newbie@example.com'
        user.save()
        self.log_in(user)
        response = self.client.get(self.url)
        self.assertEqual(response.data['email'], 'newbie@example.com')
        self.assertFalse(Driver.objects.exists())

        # A new profile needs a name
        self.assertEqual(self.client.put(self.url, {'city': 'Nakuru'}, format='json').status_code, 400)

        details = {'firstname': 'New', 'lastname': 'Driver', 'city': 'Nakuru'}
        self.assertEqual(self.client.put(self.url, details, format='json').status_code, 200)
        self.assertEqual(Driver.objects.get(user=user).city, 'Nakuru')
        self.assertEqual(Driver.objects.get(user=user).email, 'newbie@example.com')

    def test_cannot_change_another_driver(self):
        me, other = make_driver('me'), make_driver('other')
        self.log_in(me.user)
        self.client.put(self.url, {'id': other.id, 'username': 'other', 'city': 'Kisumu'}, format='json')
        other.refresh_from_db()
        self.assertIsNone(other.city)

    def test_driver_cannot_make_themselves_admin(self):
        driver = make_driver('me')
        self.log_in(driver.user)
        self.client.put(self.url, {'role': 'admin', 'is_staff': True}, format='json')
        driver.user.refresh_from_db()
        self.assertFalse(driver.user.is_staff)


class TripTests(LoggedInTestCase):
    url = '/api/trips/'

    def details_url(self, trip):
        return f'{self.url}{trip.id}/'

    def test_both_pages_need_a_login(self):
        trip = make_trip(make_driver('me'))
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.assertEqual(self.client.get(self.details_url(trip)).status_code, 401)

    def test_list_has_trips_i_drive_or_co_drive_newest_first(self):
        me, other = make_driver('me'), make_driver('other')
        old = make_trip(me, pickup_time=timezone.now() - timezone.timedelta(days=3))
        shared = make_trip(other, co_driver=me)
        make_trip(other)
        self.log_in(me.user)
        self.assertEqual([trip['id'] for trip in self.client.get(self.url).data], [shared.id, old.id])

    def test_other_peoples_trips_cannot_be_opened(self):
        me, other = make_driver('me'), make_driver('other')
        co_driver, trip = make_driver('codriver'), make_trip(other)
        self.log_in(me.user)
        self.assertEqual(self.client.get(self.details_url(trip)).status_code, 404)
        trip.co_driver = co_driver
        trip.save()
        self.log_in(co_driver.user)
        self.assertEqual(self.client.get(self.details_url(trip)).status_code, 200)

    def test_user_without_a_driver_profile_sees_no_trips(self):
        make_trip(Driver.objects.create(
            company=make_company(), firstname='No', lastname='Account', email='a@example.com'))
        self.log_in(make_member('newbie', 'driver'))
        self.assertEqual(self.client.get(self.url).data, [])

    def test_trips_cannot_be_changed_here(self):
        me = make_driver('me')
        trip = make_trip(me)
        self.log_in(me.user)
        for method in ('put', 'patch', 'post', 'delete'):
            with self.subTest(method=method):
                self.assertEqual(getattr(self.client, method)(self.details_url(trip), {}).status_code, 405)

    def test_details_have_everything(self):
        kenya = make_country()
        me, mate = make_driver('me'), make_driver('mate')
        mate.licence_number, mate.licence_country = 'DL-77', kenya
        mate.licence_expiry = timezone.localdate() - timezone.timedelta(days=1)
        mate.save()
        trip = make_trip(
            me, co_driver=mate, status='in_progress',
            vehicle=make_vehicle(kenya, registration_expiry=timezone.localdate() + timezone.timedelta(days=200)),
            client=Client.objects.create(company=me.company, company_name='Tea Exports', phone='123'),
        )
        Cargo.objects.create(trip=trip, description='Tea', quantity=40, weight_kg=2000)
        self.log_in(me.user)
        data = self.client.get(self.details_url(trip)).json()
        self.assertEqual(data['status'], 'in_progress')
        self.assertEqual(data['vehicle']['registration_number'], 'KDA 123A')
        self.assertEqual(data['vehicle']['registration_country'], 'Kenya')
        self.assertEqual(data['vehicle']['vehicle_type'], 'Tractor unit')
        self.assertEqual(data['vehicle']['registration_expiry']['status'], 'valid')
        self.assertIsNone(data['vehicle']['insurance_expiry'])
        self.assertEqual(data['driver']['name'], 'Asha Test')
        self.assertIsNone(data['driver']['licence_country'])
        self.assertEqual(data['co_driver']['licence_country'], 'Kenya')
        self.assertEqual(data['co_driver']['licence_expiry']['status'], 'expired')
        self.assertEqual(data['client']['company_name'], 'Tea Exports')
        self.assertEqual([(c['description'], c['quantity'], c['weight_kg']) for c in data['cargo']], [('Tea', 40, 2000)])

    def test_details_of_a_trip_with_nothing_filled_in(self):
        me = make_driver('me')
        self.log_in(me.user)
        data = self.client.get(self.details_url(make_trip(me))).json()
        for field in ('vehicle', 'co_driver', 'client', 'distance'):
            self.assertIsNone(data[field])
        self.assertEqual(data['cargo'], [])
        self.assertEqual(data['drop_off_location'], {'lat': -4.04, 'lng': 39.66, 'place': None})

    def test_locations_use_the_nearest_town(self):
        kenya = make_country()
        for name, lng, lat in (('Mombasa', 39.66, -4.05), ('Likoni', 39.70, -4.30), ('Nairobi', 36.82, -1.28)):
            City.objects.create(name=name, country=kenya, location=Point(lng, lat), population=1000)
        me = make_driver('me')
        make_trip(me)
        self.log_in(me.user)
        trip = self.client.get(self.url).data[0]
        self.assertEqual(trip['pickup_location']['place'], 'Nairobi')
        self.assertEqual(trip['drop_off_location']['place'], 'Mombasa')


class CabTests(LoggedInTestCase):
    def cab(self):
        return self.client.get('/api/cab/')

    def test_only_for_drivers(self):
        self.assertEqual(self.cab().status_code, 401)
        self.log_in(make_member('boss'))
        self.assertEqual(self.cab().status_code, 403)

    def test_a_driver_with_no_profile_or_no_trips(self):
        self.log_in(make_member('newbie', 'driver'))
        self.assertFalse(self.cab().data['has_profile'])
        self.log_in(make_driver('me').user)
        data = self.cab().data
        self.assertEqual((data['trip'], data['upcoming'], data['duty'], data['hours']), (None, [], None, None))
        self.assertEqual(data['lights'], [{'label': 'Your licence', 'expiry': None}])

    def test_shows_the_trip_on_the_road_with_hours_and_papers(self):
        now, today = timezone.now(), timezone.localdate()
        me, other = make_driver('me'), make_driver('other')
        truck = make_vehicle(make_country(), insurance_expiry=today - timedelta(days=1))
        next_trip = make_trip(me, pickup_time=now + timedelta(days=1))
        trip = make_trip(other, co_driver=me, status='in_progress', vehicle=truck, estimated_distance_miles=100)
        make_trip(me, status='completed')
        make_trip(other)
        for hours_ago, status in ((30 * 24, 'off_duty'), (3, 'driving'), (1, 'on_duty')):
            DutyChange.objects.create(driver=me, trip=trip, status=status, started_at=now - timedelta(hours=hours_ago))
        DutyChange.objects.create(driver=other, trip=trip, status='driving')
        self.log_in(me.user)
        data = self.cab().data
        self.assertEqual((data['trip']['id'], data['trip']['is_late']), (trip.id, False))
        self.assertEqual(data['trip']['distance'], {'value': 160.9, 'unit': 'km'})
        self.assertEqual([line['id'] for line in data['upcoming']], [next_trip.id])
        self.assertEqual((data['duty']['status'], data['duty']['is_this_trip']), ('on_duty', True))
        self.assertEqual((data['hours']['rules'], data['hours']['driving_left_minutes']), ('Kenya', 120))
        self.assertEqual([change['status'] for change in data['recent_duty']], ['off_duty', 'driving', 'on_duty'])
        self.assertIsNone(data['recent_duty'][-1]['ended_at'])
        self.assertEqual(
            [(light['label'], light['expiry'] and light['expiry']['status']) for light in data['lights']],
            [('Your licence', None), ('Truck registration', None), ('Truck insurance', 'expired'), ('Truck inspection', None)],
        )

    def test_with_two_trips_on_the_road_shows_the_one_with_the_latest_duty(self):
        me = make_driver('me')
        forgotten = make_trip(me, status='in_progress', pickup_time=timezone.now() - timedelta(days=2))
        trip = make_trip(me, status='in_progress')
        self.log_in(me.user)
        self.assertEqual(self.cab().data['trip']['id'], forgotten.id)
        DutyChange.objects.create(driver=me, trip=trip, status='driving')
        data = self.cab().data
        self.assertEqual((data['trip']['id'], data['duty']['is_this_trip']), (trip.id, True))
        self.assertEqual([line['id'] for line in data['upcoming']], [forgotten.id])


class CountryTests(APITestCase):
    def test_says_what_the_app_knows_about_each_country(self):
        for code, name in (('KE', 'Kenya'), ('US', 'United States'), ('NL', 'Netherlands'), ('UG', 'Uganda')):
            make_country(code, name)
        found = {country['name']: country for country in self.client.get('/api/countries/').data}
        self.assertEqual(
            {name: (c['hours_rules'], c['distance'], c['volume'], c['can_check']) for name, c in found.items()},
            {
                'Kenya': ('Kenya', 'km', 'litres', False),
                'United States': ('USA', 'miles', 'US gallons', False),
                'Netherlands': ('Europe', 'km', 'litres', True),
                'Uganda': (None, 'km', 'litres', False),
            },
        )


class NotificationTests(LoggedInTestCase):
    url = '/api/notifications/'

    def bell(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return response.data

    def kinds(self):
        return [item['kind'] for item in self.bell()['items']]

    def read(self, *ids):
        return self.client.post(self.url, {'ids': ids}, format='json')

    def test_visitors_and_people_without_a_company_have_none(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.log_in(User.objects.create_user('nobody'))
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_both_drivers_hear_about_a_new_trip_until_it_starts(self):
        me, partner, other = make_driver('me'), make_driver('partner'), make_driver('other')
        soon = timezone.now() + timedelta(days=1)
        make_town(make_country(), 'Nairobi', -1.29, 36.82)
        trip = make_trip(me, co_driver=partner, pickup_time=soon, drop_off_time=soon + timedelta(hours=5))
        for driver in (me, partner):
            self.log_in(driver.user)
            data = self.bell()
            self.assertEqual((data['unread'], data['total']), (1, 1))
            item = data['items'][0]
            self.assertEqual((item['kind'], item['link'], item['is_read']), ('new_trip', f'/trips/{trip.id}', False))
            self.assertEqual((item['pickup'], item['drop_off'], item['time']), ('Nairobi', None, soon))
        for user in (other.user, make_member('boss')):
            self.log_in(user)
            self.assertEqual(self.bell(), {'unread': 0, 'total': 0, 'items': []})
        Trips.objects.update(status='in_progress')
        self.log_in(me.user)
        self.assertEqual(self.kinds(), [])
        self.assertEqual(Notification.objects.filter(user=me.user).count(), 0)

    def test_a_trip_given_to_someone_else_leaves_the_bell(self):
        me = make_driver('me')
        make_trip(me, pickup_time=timezone.now() + timedelta(hours=1))
        self.log_in(me.user)
        self.assertEqual(self.kinds(), ['new_trip'])
        Trips.objects.update(driver=make_driver('other'))
        self.assertEqual(self.kinds(), [])

    def test_reading_is_remembered_and_only_for_that_person(self):
        me, partner = make_driver('me'), make_driver('partner')
        tomorrow = timezone.now() + timedelta(days=1)
        make_trip(me, co_driver=partner, pickup_time=tomorrow)
        make_trip(me, co_driver=partner, pickup_time=tomorrow + timedelta(hours=1))
        self.log_in(partner.user)
        theirs = [item['id'] for item in self.bell()['items']]
        self.log_in(me.user)
        first, second = [item['id'] for item in self.bell()['items']]
        data = self.read(first, *theirs).data
        self.assertEqual(data['unread'], 1)
        self.assertEqual([(item['id'], item['is_read']) for item in data['items']], [(second, False), (first, True)])
        self.assertEqual(self.bell()['unread'], 1)
        self.log_in(partner.user)
        self.assertEqual(self.bell()['unread'], 2)

    def test_refuses_bad_ids(self):
        self.log_in(make_member('boss'))
        for ids in (None, 'x', ['x'], [0], [2**64], list(range(1, 40))):
            with self.subTest(ids=ids):
                response = self.client.post(self.url, {'ids': ids}, format='json')
                self.assertEqual(response.status_code, 400)

    def test_late_trips_tell_the_office_and_the_driver(self):
        me, now = make_driver('me'), timezone.now()
        make_trip(me, pickup_time=now - timedelta(hours=1))
        on_road = make_trip(
            me, status='in_progress', pickup_time=now - timedelta(hours=9), drop_off_time=now - timedelta(hours=2),
        )
        make_trip(me, status='in_progress')
        for status in ('completed', 'cancelled'):
            make_trip(me, status=status, pickup_time=now - timedelta(days=3), drop_off_time=now - timedelta(days=2))
        for user in (me.user, make_member('boss'), make_member('office', 'dispatcher')):
            self.log_in(user)
            self.assertEqual(self.kinds(), ['late_start', 'late_finish'])
        data = self.bell()
        self.assertEqual(self.read(*[item['id'] for item in data['items']]).data['unread'], 0)
        # Moved to a new time, and then late again
        Trips.objects.filter(id=on_road.id).update(drop_off_time=now + timedelta(hours=1))
        self.assertEqual(self.kinds(), ['late_start'])
        Trips.objects.filter(id=on_road.id).update(drop_off_time=now - timedelta(minutes=1))
        self.assertEqual(self.bell()['unread'], 1)

    def test_papers_are_told_before_and_again_after_they_expire(self):
        today = timezone.localdate()
        truck = make_vehicle(make_country(), insurance_expiry=today + timedelta(days=5))
        make_vehicle(truck.registration_country, registration_number='FINE', insurance_expiry=today + timedelta(days=90))
        self.log_in(make_member('boss'))
        item = self.bell()['items'][0]
        self.assertEqual(
            (item['name'], item['document'], item['link'], item['expiry']['status']),
            ('KDA 123A', 'insurance', '/fleet', 'expires_soon'),
        )
        self.assertEqual(self.read(item['id']).data['unread'], 0)
        Vehicle.objects.filter(id=truck.id).update(insurance_expiry=today - timedelta(days=1))
        data = self.bell()
        self.assertEqual((data['unread'], data['total'], data['items'][0]['expiry']['status']), (1, 1, 'expired'))
        Vehicle.objects.filter(id=truck.id).update(insurance_expiry=today + timedelta(days=365))
        self.assertEqual(self.bell()['total'], 0)

    def test_drivers_hear_about_their_own_licence_only(self):
        today = timezone.localdate()
        me, other = make_driver('me'), make_driver('other')
        make_vehicle(make_country(), insurance_expiry=today)
        Driver.objects.update(licence_expiry=today + timedelta(days=5))
        self.log_in(me.user)
        items = self.bell()['items']
        self.assertEqual([(item['document'], item['link']) for item in items], [('licence', '/profile')])
        Driver.objects.filter(id=me.id).update(licence_expiry=today + timedelta(days=200))
        self.assertEqual(self.bell()['total'], 0)

    def test_a_long_list_is_cut_short_but_counted_in_full(self):
        me = make_driver('me')
        for hours in range(1, 33):
            make_trip(me, pickup_time=timezone.now() + timedelta(hours=hours))
        self.log_in(me.user)
        data = self.bell()
        self.assertEqual((data['unread'], data['total'], len(data['items'])), (32, 32, 30))
        # Reading those brings up the ones that did not fit
        data = self.read(*[item['id'] for item in data['items']]).data
        self.assertEqual((data['unread'], [item['is_read'] for item in data['items'][:3]]), (2, [False, False, True]))


class TripStepTests(LoggedInTestCase):
    SIGNED = {'kind': 'delivered', 'receiver_name': 'Mary Gate', 'signature': [[[1, 2], [30, 40]], [[600, 200]]]}

    def setUp(self):
        self.me = make_driver('me')
        self.boss = make_member('boss')
        self.client_company = Client.objects.create(company=self.me.company, company_name='Tea', free_waiting_minutes=60)
        self.trip = make_trip(self.me, client=self.client_company)
        self.log_in(self.me.user)

    def press(self, kind, **extra):
        return self.client.post(f'/api/trips/{self.trip.id}/steps/', {'kind': kind, **extra}, format='json')

    def add(self, kind, hours_ago, **extra):
        """A step in the past. Arrivals were planned for the moment they happened, unless told otherwise."""
        time = timezone.now() - timedelta(hours=hours_ago)
        if 'arrived' in kind:
            extra = {'planned_at': time, 'free_minutes': 60, **extra}
        return TripStep.objects.create(trip=self.trip, driver=self.me, kind=kind, happened_at=time, **extra)

    def stops(self):
        return {stop['stop']: stop for stop in self.client.get(f'/api/trips/{self.trip.id}/steps/').data['stops']}

    def test_a_whole_trip_from_arrival_to_signature(self):
        make_town(make_country(), 'Thika', -1.03, 37.07)
        data = self.press('arrived_pickup', lat=-1.03, lng=37.07).data
        self.assertEqual((data['steps'][0]['place'], data['steps'][0]['by']), ('Thika', 'Asha Test'))
        self.assertEqual(data['left'][0], 'loaded')
        self.trip.refresh_from_db()
        self.assertEqual(self.trip.status, 'in_progress')
        for kind in ('loaded', 'left_pickup', 'arrived_drop_off'):
            self.assertEqual(self.press(kind).status_code, 200)
        data = self.client.post(f'/api/trips/{self.trip.id}/steps/', self.SIGNED, format='json').data
        self.assertEqual((data['steps'][-1]['receiver_name'], data['left']), ('Mary Gate', []))
        self.assertEqual(data['steps'][-1]['signature'], self.SIGNED['signature'])
        # Still open, so the driver can go off duty, and the office closes it
        self.trip.refresh_from_db()
        self.assertEqual(self.trip.status, 'in_progress')

    def test_pressing_twice_saves_once_and_steps_never_go_back(self):
        self.press('arrived_pickup')
        self.assertEqual(self.press('arrived_pickup').status_code, 200)
        self.assertEqual(TripStep.objects.count(), 1)
        self.press('left_pickup')  # loaded was forgotten
        self.assertEqual(self.press('loaded').status_code, 400)
        self.assertEqual(TripStep.objects.count(), 2)

    def test_the_clock_runs_and_counts_what_is_over_the_free_time(self):
        self.add('arrived_pickup', 3)
        stop = self.stops()['pickup']
        self.assertEqual((stop['is_running'], stop['waited_minutes'], stop['over_minutes']), (True, 180, 120))
        self.add('left_pickup', 2.5)
        stop = self.stops()['pickup']
        self.assertEqual((stop['is_running'], stop['waited_minutes'], stop['over_minutes']), (False, 30, 0))

    def test_arriving_early_does_not_count_and_arriving_late_is_shown(self):
        now = timezone.now()
        self.add('arrived_pickup', 5, planned_at=now - timedelta(hours=2))
        self.add('left_pickup', 1)
        self.add('arrived_drop_off', 0.5, planned_at=now - timedelta(hours=1))
        stops = self.stops()
        self.assertEqual((stops['pickup']['waited_minutes'], stops['pickup']['late_minutes']), (60, 0))
        self.assertEqual((stops['drop_off']['waited_minutes'], stops['drop_off']['late_minutes']), (30, 30))

    def test_a_missed_step_is_never_guessed(self):
        self.add('arrived_pickup', 9)
        self.add('arrived_drop_off', 1)
        stop = self.stops()['pickup']
        self.assertEqual((stop['is_running'], stop['waited_minutes'], stop['over_minutes']), (False, None, None))

    def test_later_changes_do_not_alter_the_waiting_time(self):
        planned = self.trip.pickup_time
        self.press('arrived_pickup')
        Client.objects.update(free_waiting_minutes=0)
        Trips.objects.update(pickup_time=planned - timedelta(days=1), client=None)
        stop = self.stops()['pickup']
        self.assertEqual((stop['free_minutes'], stop['planned_at']), (60, planned))

    def test_a_trip_without_a_client_gets_two_free_hours(self):
        Trips.objects.update(client=None)
        self.press('arrived_pickup')
        self.assertEqual(self.stops()['pickup']['free_minutes'], 120)

    def test_delivery_needs_a_name_and_a_signature_or_a_reason(self):
        for wrong in (
            {}, {'receiver_name': ' ', 'could_not_sign': True}, {'receiver_name': 'Mary'}, {'receiver_name': 'Mary', 'signature': []},
            {'receiver_name': 'Mary', 'signature': [[[1, 601]]]}, {'receiver_name': 'Mary', 'signature': [[[1]]]},
            {'receiver_name': 'Mary', 'signature': '<svg>'}, {'receiver_name': 'Mary', 'signature': [[[1, 1]] * 3000] * 2},
        ):
            with self.subTest(wrong=str(wrong)[:60]):
                self.assertEqual(self.press('delivered', **wrong).status_code, 400)
        self.assertEqual(self.press('delivered', receiver_name='Mary', could_not_sign=True).data['steps'][0]['signature'], [])

    def test_only_the_trips_drivers_can_press_and_only_while_it_is_open(self):
        self.log_in(self.boss)
        self.assertEqual(self.press('arrived_pickup').status_code, 403)
        self.assertEqual(self.client.get(f'/api/trips/{self.trip.id}/steps/').data['left'], [])
        self.log_in(make_driver('other').user)
        self.assertEqual(self.press('arrived_pickup').status_code, 404)
        self.log_in(self.me.user)
        for status in ('completed', 'cancelled'):
            Trips.objects.update(status=status)
            self.assertEqual(self.press('arrived_pickup').status_code, 400)
        self.assertEqual(self.press('flying').status_code, 400)

    def test_the_office_sees_the_wait_is_told_and_closes_the_trip(self):
        now = timezone.now()
        Trips.objects.update(
            status='in_progress', pickup_time=now - timedelta(hours=12), drop_off_time=now - timedelta(hours=4),
        )
        self.add('arrived_drop_off', 2)
        self.log_in(self.boss)

        def bell():
            return [item['kind'] for item in self.client.get('/api/notifications/').data['items']]
        day = self.client.get('/api/office/overview/').data
        self.assertEqual(day['on_road'][0]['stage']['waiting']['over_minutes'], 60)
        self.assertEqual(day['counts']['late'], 1)
        self.assertEqual(bell(), ['waiting', 'late_finish'])

        self.add('delivered', 0.1, receiver_name='Mary')
        day = self.client.get('/api/office/overview/').data
        self.assertEqual(day['on_road'][0]['stage'], {'step': 'delivered', 'waiting': None})
        self.assertEqual((day['counts']['late'], day['on_road'][0]['is_late']), (0, False))
        self.assertEqual(bell(), ['delivered'])
        response = self.client.patch(f'/api/office/trips/{self.trip.id}/', {'status': 'completed'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(bell(), [])

    def test_a_step_with_a_place_moves_the_dot_on_the_map(self):
        Trips.objects.update(status='in_progress')
        self.press('arrived_pickup', lat=-1.5, lng=37.5)
        self.log_in(self.boss)
        seen = self.client.get('/api/office/overview/').data['on_road'][0]['last_seen']
        self.assertEqual((seen['lat'], seen['lng']), (-1.5, 37.5))

    def test_free_time_is_set_for_each_client(self):
        self.log_in(self.boss)
        url = f'/api/office/clients/{self.client_company.id}/'
        self.assertEqual(self.client.patch(url, {'free_waiting_minutes': 90}).data['free_waiting_minutes'], 90)
        for wrong in (-1, 20000, ''):
            self.assertEqual(self.client.patch(url, {'free_waiting_minutes': wrong}, format='json').status_code, 400)


class MoneyTests(LoggedInTestCase):
    def setUp(self):
        self.kenya = make_country()
        make_country('US', 'USA', 'USD')
        self.me, self.boss, self.office = make_driver('me'), make_member('boss'), make_member('office', 'dispatcher')
        self.company = self.me.company
        self.customer = Client.objects.create(
            company=self.company, company_name='Tea', free_waiting_minutes=60, waiting_rate=1000, waiting_currency='KES',
        )
        self.truck = make_vehicle(self.kenya)
        now = timezone.now()
        self.trip = make_trip(
            self.me, client=self.customer, vehicle=self.truck, status='completed', price=50000, price_currency='KES',
            pickup_time=now - timedelta(days=2), drop_off_time=now - timedelta(days=1),
        )
        self.url = f'/api/trips/{self.trip.id}/'
        self.log_in(self.boss)

    def spend(self, amount, currency='KES', trip=None):
        return Expense.objects.create(trip=trip or self.trip, added_by=self.me.user, kind='toll', amount=amount, currency=currency)

    def wait(self, minutes):
        """Held at the drop-off this long, starting at the planned time."""
        planned = self.trip.drop_off_time
        for kind, time, extra in (
            ('arrived_drop_off', planned, {'planned_at': planned, 'free_minutes': 60}),
            ('delivered', planned + timedelta(minutes=minutes), {'receiver_name': 'Mary'}),
        ):
            TripStep.objects.create(trip=self.trip, driver=self.me, kind=kind, happened_at=time, **extra)

    def bill(self, **details):
        due = timezone.localdate() + timedelta(days=30)
        return self.client.post(self.url + 'invoice/', {'due_on': due, 'tax_percent': '16', **details}, format='json')

    def money(self):
        return self.client.get(self.url + 'money/').data

    # --- Who may see and do what ---

    def test_only_owners_see_prices_invoices_and_profit(self):
        invoice = self.bill().data['id']
        for user in (self.office, self.me.user):
            self.log_in(user)
            for method, url in (
                ('get', self.url + 'money/'), ('patch', self.url + 'money/'), ('post', self.url + 'invoice/'),
                ('get', '/api/money/'), ('get', '/api/invoices/'), ('get', f'/api/invoices/{invoice}/'),
                ('patch', f'/api/invoices/{invoice}/'),
            ):
                with self.subTest(role=user.membership.role, url=url):
                    self.assertEqual(getattr(self.client, method)(url, {}, format='json').status_code, 403)
            for url in (self.url, '/api/trips/'):
                self.assertNotIn('price', str(self.client.get(url).data))
        self.log_in(self.office)
        for url in ('/api/office/clients/', f'/api/office/trips/{self.trip.id}/', '/api/office/overview/', '/api/office/trips/?show=closed'):
            self.assertNotRegex(str(self.client.get(url).data), 'waiting_rate|price|50000')
        self.client.patch(f'/api/office/clients/{self.customer.id}/', {'waiting_rate': 1, 'phone': '0711'}, format='json')
        self.customer.refresh_from_db()
        self.assertEqual((self.customer.waiting_rate, self.customer.phone), (1000, '0711'))

    def test_drivers_add_and_take_back_their_own_expenses_while_the_trip_is_open(self):
        Trips.objects.update(status='in_progress')
        from_office = Expense.objects.create(trip=self.trip, added_by=self.boss, kind='repair', amount=900, currency='KES')
        self.log_in(self.me.user)
        url = self.url + 'expenses/'
        self.assertEqual(self.client.get(url).data['currency'], 'KES')
        response = self.client.post(url, {'kind': 'border', 'amount': '20.50', 'currency': 'USD', 'note': 'Malaba'})
        self.assertEqual((response.status_code, len(response.data['expenses'])), (201, 1))  # not the office's
        mine = response.data['expenses'][0]['id']
        self.assertEqual(self.client.delete(f'{url}{from_office.id}/').status_code, 404)
        self.assertEqual(self.client.delete(f'{url}{mine}/').data['expenses'], [])
        self.client.post(url, {'kind': 'toll', 'amount': 5, 'currency': 'KES'})
        Trips.objects.update(status='completed')
        self.assertEqual(self.client.post(url, {'kind': 'toll', 'amount': 5, 'currency': 'KES'}).status_code, 400)
        self.assertEqual(self.client.delete(f'{url}{Expense.objects.last().id}/').status_code, 400)

    def test_the_office_can_add_a_bill_that_comes_later(self):
        self.log_in(self.office)
        response = self.client.post(self.url + 'expenses/', {'kind': 'repair', 'amount': 900, 'currency': 'KES'})
        self.assertEqual((response.status_code, response.data['can_change']), (201, True))

    def test_wrong_expenses_are_refused(self):
        for wrong in ({'amount': 0}, {'amount': -5}, {'amount': 'nan'}, {'currency': 'XXX'}, {'currency': ''}, {'kind': 'bribe'}, {'lat': 5}):
            with self.subTest(wrong=wrong):
                details = {'kind': 'toll', 'amount': 5, 'currency': 'KES', **wrong}
                self.assertEqual(self.client.post(self.url + 'expenses/', details).status_code, 400)

    # --- Profit ---

    def test_profit_is_the_price_minus_fuel_and_expenses(self):
        FillUp.objects.create(vehicle=self.truck, trip=self.trip, litres=100, odometer_km=1000, cost=18000, currency='KES')
        self.spend(2000)
        self.spend(500)
        money = self.money()
        self.assertEqual((money['income'], money['profit'], money['problem']), (50000, 29500, None))
        self.assertEqual([(line['name'], line['amount']) for line in money['cost_lines']], [('Fuel', 18000), ('Toll', 2500)])

    def test_profit_is_not_guessed_across_currencies_or_without_a_price(self):
        self.spend(20, 'USD')
        self.assertEqual((self.money()['profit'], self.money()['problem']), (None, 'other_currency'))
        Trips.objects.update(price=None, price_currency='')
        self.assertEqual((self.money()['profit'], self.money()['problem']), (None, 'no_price'))
        data = self.client.get('/api/money/').data
        self.assertEqual((data['counted'], data['no_price'], data['totals']), (0, 1, []))

    def test_the_money_page_adds_up_trips_trucks_and_clients_with_losses_first(self):
        self.spend(10000)
        day_ago = timezone.now() - timedelta(days=1)
        lost = make_trip(self.me, client=self.customer, status='completed', price=1000, price_currency='KES', drop_off_time=day_ago)
        self.spend(3000, trip=lost)
        make_trip(self.me, status='completed', price=70, price_currency='USD', drop_off_time=day_ago)
        make_trip(self.me, status='completed', price=9, price_currency='KES', drop_off_time=timezone.now() - timedelta(days=60))
        make_trip(self.me, status='cancelled', price=9, price_currency='KES', drop_off_time=day_ago)
        data = self.client.get('/api/money/').data
        self.assertEqual((data['counted'], data['losing'], data['trips'][0]['id']), (3, 1, lost.id))
        self.assertEqual(
            [(line['currency'], line['income'], line['costs'], line['profit']) for line in data['totals']],
            [('KES', 51000, 13000, 38000), ('USD', 70, 0, 70)],
        )
        self.assertEqual([(line['name'], line['profit']) for line in data['trucks']], [('No truck', -2000), ('KDA 123A', 40000), ('No truck', 70)])
        self.assertEqual([(line['name'], line['trips']) for line in data['clients']], [('Tea', 2), ('No client', 1)])
        self.assertEqual(self.client.get('/api/money/?days=90').data['counted'], 4)
        self.assertEqual(self.client.get('/api/money/?days=9999').data['days'], 30)

    def test_the_money_page_asks_the_database_the_same_number_of_times_for_more_trips(self):
        def queries():
            with CaptureQueriesContext(connection) as found:
                self.client.get('/api/money/')
            # Naming the towns is separate, and stops at the 50 trips shown
            return sum('cities_city' not in query['sql'] for query in found)
        before = queries()
        for _ in range(5):
            trip = make_trip(self.me, client=self.customer, vehicle=self.truck, status='completed', price=5,
                             price_currency='KES', drop_off_time=timezone.now() - timedelta(hours=1))
            self.spend(1, trip=trip)
        self.assertEqual(queries(), before)

    # --- Prices and invoices ---

    def test_a_price_needs_a_currency_and_can_be_removed(self):
        url = self.url + 'money/'
        for wrong in ({'price': 5, 'currency': ''}, {'price': 5, 'currency': 'XXX'}, {'price': -1, 'currency': 'KES'}, {'price': 5}):
            self.assertEqual(self.client.patch(url, wrong, format='json').status_code, 400)
        self.assertEqual(self.client.patch(url, {'price': '75.50', 'currency': 'USD'}, format='json').data['price'], Decimal('75.50'))
        self.assertIsNone(self.client.patch(url, {'price': None, 'currency': 'USD'}, format='json').data['price'])
        self.trip.refresh_from_db()
        self.assertEqual(self.trip.price_currency, '')

    def test_an_invoice_adds_waiting_and_tax(self):
        self.wait(150)  # an hour is free, so an hour and a half is charged
        self.assertEqual((self.money()['waiting']['over_minutes'], self.money()['waiting']['fee']), (90, 1500))
        invoice = self.bill(include_waiting=True, notes='Pay by bank').data
        self.assertEqual(
            [invoice[name] for name in ('name', 'price', 'waiting_minutes', 'waiting_fee', 'subtotal', 'tax', 'total', 'status')],
            ['INV-0001', 50000, 90, 1500, 51500, 8240, 59740, 'unpaid'],
        )
        # The tax is passed on, so it is not income
        self.assertEqual((self.money()['income'], self.money()['profit']), (51500, 51500))
        self.assertEqual(self.money()['new_invoice']['notes'], 'Pay by bank')

    def test_waiting_is_left_out_when_the_owner_says_so_or_the_currency_differs(self):
        self.wait(150)
        self.assertEqual(self.bill().data['waiting_fee'], 0)
        Invoice.objects.update(cancelled_at=timezone.now())
        Client.objects.update(waiting_currency='USD')
        self.assertEqual(self.money()['waiting']['problem'], 'other_currency')
        self.assertEqual(self.bill(include_waiting=True).data['waiting_fee'], 0)
        Client.objects.update(waiting_currency='', waiting_rate=None)
        self.assertEqual(self.money()['waiting']['problem'], 'no_rate')

    def test_an_invoice_never_changes_and_a_wrong_one_is_replaced(self):
        invoice = self.bill().data
        self.assertEqual(self.bill().status_code, 400)  # only one at a time
        self.assertEqual(self.client.patch(self.url + 'money/', {'price': 1, 'currency': 'KES'}, format='json').status_code, 400)
        Client.objects.update(company_name='New name')
        url = f"/api/invoices/{invoice['id']}/"
        self.assertEqual(self.client.get(url).data['client_name'], 'Tea')

        def act(action):
            return self.client.patch(url, {'action': action}, format='json')
        self.assertEqual(act('paid').data['status'], 'paid')
        self.assertEqual(act('cancel').status_code, 400)  # it was paid
        self.assertEqual(act('unpaid').data['status'], 'unpaid')
        self.assertEqual(act('cancel').data['status'], 'cancelled')
        self.assertEqual(act('paid').status_code, 400)
        self.assertEqual(self.bill().data['name'], 'INV-0002')  # a number is never used twice

    def test_each_company_counts_its_own_invoices(self):
        self.bill()
        other = make_company('Other')
        driver = make_driver('other', other)
        client = Client.objects.create(company=other, company_name='Coffee')
        trip = make_trip(driver, client=client, status='completed', price=5, price_currency='KES')
        self.log_in(make_member('otherboss', company=other))
        self.url = f'/api/trips/{trip.id}/'
        self.assertEqual(self.bill().data['name'], 'INV-0001')

    def test_an_invoice_needs_a_delivered_trip_a_client_and_a_price(self):
        for fields in ({'status': 'in_progress'}, {'status': 'cancelled'}, {'client': None}, {'price': None, 'price_currency': ''}):
            with self.subTest(fields=fields):
                before = {'status': 'completed', 'client': self.customer, 'price': 50000, 'price_currency': 'KES'}
                Trips.objects.update(**{**before, **fields})
                self.assertFalse(self.money()['can_invoice'])
                self.assertEqual(self.bill().status_code, 400)
        Trips.objects.update(status='in_progress', client=self.customer, price=50000, price_currency='KES')
        self.wait(10)  # delivered, though the office hasn't closed it yet
        for wrong in ({'due_on': '2020-01-01'}, {'tax_percent': 101}, {'tax_percent': -1}):
            self.assertEqual(self.bill(**wrong).status_code, 400)
        self.assertEqual(self.bill().status_code, 201)

    def test_an_overdue_invoice_is_listed_and_rings_the_owners_bell_only(self):
        self.bill()
        self.assertEqual(self.client.get('/api/notifications/').data['total'], 0)
        Invoice.objects.update(due_on=timezone.localdate() - timedelta(days=1))
        item = self.client.get('/api/notifications/').data['items'][0]
        self.assertEqual((item['kind'], item['name'], item['client']), ('overdue', 'INV-0001', 'Tea'))
        self.assertEqual(self.client.get('/api/invoices/').data['invoices'][0]['status'], 'overdue')
        self.assertEqual(self.client.get('/api/money/').data['owed'], [{'currency': 'KES', 'unpaid': 58000, 'overdue': 58000}])
        self.log_in(self.office)
        self.assertEqual(self.client.get('/api/notifications/').data['total'], 0)
        self.log_in(self.boss)
        self.client.patch(f'/api/invoices/{Invoice.objects.get().id}/', {'action': 'paid'}, format='json')
        self.assertEqual(self.client.get('/api/notifications/').data['total'], 0)
        self.assertEqual(self.client.get('/api/invoices/').data['invoices'], [])
        self.assertEqual(len(self.client.get('/api/invoices/?show=paid').data['invoices']), 1)

    def test_a_waiting_fee_needs_an_amount_and_a_currency(self):
        url = f'/api/office/clients/{self.customer.id}/'
        for wrong in ({'waiting_rate': None}, {'waiting_currency': ''}, {'waiting_currency': 'XXX'}, {'waiting_rate': -1}):
            self.assertEqual(self.client.patch(url, wrong, format='json').status_code, 400)
        none = {'waiting_rate': None, 'waiting_currency': ''}
        self.assertEqual(self.client.patch(url, none, format='json').status_code, 200)


class AgentTests(LoggedInTestCase):
    url = '/api/agent/'

    def setUp(self):
        self.kenya, self.now = make_country(), timezone.now()
        self.me, self.boss, self.office = make_driver('me'), make_member('boss'), make_member('office', 'dispatcher')
        self.company = self.me.company
        self.customer = Client.objects.create(
            company=self.company, company_name='Tea', contact_person='Mary', phone='+254 711 000 111', email='mary@example.com',
            free_waiting_minutes=60, waiting_rate=1000, waiting_currency='KES',
        )
        self.log_in(self.boss)

    def hours(self, number):
        return self.now + timedelta(hours=number)

    def trip(self, start, end, **fields):
        return make_trip(self.me, pickup_time=self.hours(start), drop_off_time=self.hours(end), **{'client': self.customer, **fields})

    def step(self, trip, kind, hours, **fields):
        planned = {'planned_at': trip.drop_off_time, 'free_minutes': 60} if kind == 'arrived_drop_off' else {}
        return TripStep.objects.create(trip=trip, driver=self.me, kind=kind, happened_at=self.hours(hours), **planned, **fields)

    def found(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return response.data['suggestions']

    def one(self):
        found = self.found()
        self.assertEqual(len(found), 1, [line['title'] for line in found])
        return found[0]

    def decide(self, line, decision='approve', **details):
        return self.client.post(
            f"{self.url}{line['id']}/", {'decision': decision, 'version': line['version'], 'message': line['message'], **details},
            format='json')

    def history(self):
        return self.client.get(self.url + '?show=history').data['suggestions']

    def full_truck(self, number, days=300, **fields):
        dates = {f'{name}_expiry': timezone.localdate() + timedelta(days=days) for name in ('registration', 'insurance', 'inspection')}
        return make_vehicle(self.kenya, registration_number=number, **{**dates, **fields})

    # --- What it finds ---

    def test_a_quiet_company_has_nothing_to_decide(self):
        self.trip(5, 9)
        self.trip(-2, 5, status='in_progress')
        self.assertEqual(self.client.get(self.url).data, {'suggestions': [], 'total': 0})

    def test_only_the_office_can_use_it(self):
        self.client.credentials()
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.log_in(self.me.user)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url + '1/', {}).status_code, 403)

    def test_a_held_truck_gets_one_message_with_the_time_where_it_happens(self):
        make_town(self.kenya, 'Mombasa', -4.04, 39.66)
        City.objects.update(timezone='Africa/Nairobi')
        trip = self.trip(-12, -4, status='in_progress')
        self.step(trip, 'arrived_drop_off', -5)
        line = self.one()  # not a second one for being late
        self.assertEqual((line['action'], line['urgent']), ('message', True))
        self.assertIn('ended 3h 0m ago', line['reason'])
        there = trip.drop_off_time + timedelta(hours=3)
        self.assertIn(f'{there:%H:%M} (Mombasa time)', line['message'])
        self.assertIn('Hello Mary', line['message'])
        self.assertEqual(line['offer']['contact'], {'name': 'Mary', 'phone': '+254 711 000 111', 'email': 'mary@example.com'})
        self.log_in(self.office)
        self.assertNotRegex(str(self.found()), '1000|1,000|KES')

    def test_a_late_trip_writes_to_the_client_or_else_the_driver(self):
        trip = self.trip(-12, -4, status='in_progress')
        DutyChange.objects.create(driver=self.me, trip=trip, status='driving', started_at=self.hours(-2), location=Point(37, -1), place='Voi')
        line = self.one()
        self.assertIn('was planned 4h 0m ago. Asha Test was last seen near Voi, 2h 0m ago.', line['reason'])
        self.assertIn('We now expect it', line['message'])
        DutyChange.objects.all().delete()  # nobody can say when
        self.assertIn('send you a new time', self.one()['message'])
        Trips.objects.update(client=None)
        self.assertEqual(self.one()['offer']['contact']['email'], 'me@example.com')

    def test_a_forgotten_trip_is_not_a_reason_to_write_to_a_client(self):
        self.trip(-24 * 60, -24 * 59)
        line = self.one()
        self.assertEqual((line['action'], line['message']), ('check', ''))
        self.assertIn('60 days ago', line['reason'])

    def test_money_is_only_for_owners(self):
        self.trip(-30, -20, status='completed', price=500, price_currency='KES')
        lost = self.trip(-40, -30, status='completed', price=100, price_currency='KES')
        Expense.objects.create(trip=lost, kind='repair', amount=900, currency='KES')
        Invoice.objects.create(company=self.company, trip=lost, number=1, due_on=timezone.localdate() - timedelta(days=1),
                               client_name='Tea', description='x', currency='KES', price=100)
        found = self.found()
        self.assertEqual([line['title'].split(':')[0] for line in found], ['INV-0001 is overdue', 'This trip lost money', 'No invoice yet'])
        self.assertIn('lost KES 800.00. The biggest cost was repair, KES 900.00', found[1]['reason'])
        self.log_in(self.office)
        self.assertEqual(self.found(), [])
        self.assertEqual(self.decide(found[0]).status_code, 404)
        self.log_in(self.boss)
        # A dispatcher looking must not settle what only the owner sees
        self.assertEqual({line['status'] for line in self.found()}, {'open'})
        self.assertEqual(self.history(), [])
        self.decide(found[1])
        self.log_in(self.office)
        self.assertEqual(self.history(), [])

    # --- What Approve does ---

    def test_approving_a_message_saves_the_words_and_sends_nothing(self):
        self.trip(-12, -4, status='in_progress')
        line = self.one()
        self.assertEqual(self.decide(line, message='  ').status_code, 400)
        done = self.decide(line, message='My own words').data
        self.assertEqual((done['status'], done['message'], done['decided_by']), ('approved', 'My own words', 'boss'))
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(self.found(), [])  # still late, but decided
        self.assertEqual([one['message'] for one in self.history()], ['My own words'])
        self.assertEqual(self.decide(line).status_code, 400)  # once only

    def test_closing_a_delivered_trip_then_offers_its_invoice(self):
        old = self.trip(-24 * 90, -24 * 89, status='completed', price=1, price_currency='KES')
        Invoice.objects.create(
            company=self.company, trip=old, number=7, due_on=timezone.localdate(), paid_on=timezone.localdate(), client_name='Tea',
            description='x', currency='KES', price=1, tax_percent=16, notes='Pay by bank',
        )
        trip = self.trip(-12, -4, status='in_progress', price=50000, price_currency='KES')
        self.step(trip, 'arrived_drop_off', -4)
        self.step(trip, 'delivered', -1, receiver_name='John', signature=[[[1, 1]]])
        line = self.one()
        self.assertIn('signed for by John 1h 0m ago', line['reason'])
        self.assertEqual(self.decide(line).data['result'], 'The trip was marked as completed.')
        trip.refresh_from_db()
        self.assertEqual(trip.status, 'completed')

        line = self.one()
        offer = line['offer']['invoice']
        self.assertEqual((line['action'], offer['waiting_fee'], offer['subtotal'], offer['tax_percent']), ('invoice', '2000.00', '52000.00', '16.00'))
        done = self.decide(line).data
        invoice = trip.invoices.get()
        self.assertEqual((invoice.name, invoice.total, invoice.notes), ('INV-0008', 60320, 'Pay by bank'))
        self.assertEqual((done['result'], done['link']), ('Invoice INV-0008 was made, for KES 60,320.00.', f'/invoices/{invoice.id}'))

    def test_an_invoice_that_can_not_be_prepared_says_what_is_missing(self):
        trip = self.trip(-12, -4, status='completed', client=None)
        for fields, words in (
            ({}, 'needs a client'), ({'client': self.customer}, 'needs a price'),
            ({'price': 5, 'price_currency': 'KES'}, 'first invoice yourself'),
        ):
            Trips.objects.filter(id=trip.id).update(**fields)
            line = self.one()
            self.assertEqual(line['action'], 'check')
            self.assertIn(words, line['reason'])
        self.decide(line)
        self.assertFalse(Invoice.objects.exists())
        self.assertEqual(self.history()[0]['result'], 'Marked as handled.')

    def test_nobody_approves_something_other_than_what_they_saw(self):
        old = self.trip(-24 * 90, -24 * 89, status='completed')
        Invoice.objects.create(company=self.company, trip=old, number=1, due_on=timezone.localdate(), client_name='Tea',
                               description='x', currency='KES', price=1, paid_on=timezone.localdate())
        trip = self.trip(-12, -4, status='completed', price=500, price_currency='KES')
        line = self.one()
        Trips.objects.filter(id=trip.id).update(price=5)
        self.assertIn('has changed', self.decide(line).data['detail'])
        self.assertIn('has changed', self.client.post(f"{self.url}{line['id']}/", {'decision': 'approve'}).data['detail'])
        # A colleague's page brings the saved suggestion up to date, but this one is still the old one
        self.one()
        self.assertEqual(self.decide(line).status_code, 400)
        self.assertFalse(trip.invoices.exists())
        self.assertEqual(self.decide(self.one()).status_code, 200)
        self.assertEqual(trip.invoices.get().price, 5)

    def test_it_offers_another_truck_only_when_that_one_is_ready(self):
        bad = self.full_truck('BAD', insurance_expiry=timezone.localdate() - timedelta(days=1))
        trip = self.trip(24, 30, vehicle=bad)
        Cargo.objects.create(trip=trip, description='Tea', quantity=1, weight_kg=5000)

        def swap():
            return next(line for line in self.found() if 'should not take' in line['title'])
        self.full_truck('A1', days=-1)
        self.full_truck('A2', capacity_kg=100)
        self.full_truck('A3', vehicle_type='van', capacity_kg=9000)
        self.full_truck('A4', capacity_kg=9000, inspection_expiry=None)
        self.trip(25, 26, vehicle=self.full_truck('A5', capacity_kg=9000))
        self.full_truck('A6', capacity_kg=9000, company=make_company('Other'))
        self.assertEqual(swap()['action'], 'check')
        good = self.full_truck('B1', capacity_kg=9000)
        line = swap()
        self.assertEqual((line['action'], line['offer']['truck']['to']), ('swap_truck', 'B1'))
        Vehicle.objects.filter(id=good.id).update(insurance_expiry=timezone.localdate())
        self.assertEqual(self.decide(line).status_code, 400)
        Vehicle.objects.filter(id=good.id).update(insurance_expiry=timezone.localdate() + timedelta(days=90))
        self.assertEqual(self.decide(swap()).data['result'], 'The truck was changed from BAD to B1.')
        trip.refresh_from_db()
        self.assertEqual(trip.vehicle, good)

    def test_papers_are_for_the_driver_or_the_office(self):
        today = timezone.localdate()
        Driver.objects.filter(id=self.me.id).update(licence_expiry=today + timedelta(days=5))
        self.full_truck('KDA 1', insurance_expiry=today - timedelta(days=1))
        truck, licence = self.found()
        self.assertEqual((truck['title'], truck['action'], truck['link']), ('KDA 1: insurance has expired', 'check', '/fleet'))
        self.assertEqual((licence['action'], licence['offer']['contact']['name']), ('message', 'Asha'))

    # --- The record ---

    def test_dismissed_ones_stay_away_but_a_new_problem_does_not(self):
        trip = self.trip(-12, -4, status='in_progress')
        self.assertEqual(self.decide(self.one(), 'dismiss').data['status'], 'dismissed')
        self.assertEqual(self.found(), [])
        Trips.objects.filter(id=trip.id).update(drop_off_time=self.hours(-1))
        self.assertIn('1h 0m ago', self.one()['reason'])

    def test_problems_that_go_away_are_kept_in_the_record_and_can_come_back(self):
        trip = self.trip(-12, -4, status='in_progress')
        line = self.one()
        Trips.objects.filter(id=trip.id).update(status='completed', price=0, price_currency='KES')
        self.assertIn('already solved', self.decide(line).data['detail'])
        self.assertEqual(self.found(), [])
        self.assertEqual([(one['status'], one['decided_by']) for one in self.history()], [('settled', None)])
        self.assertEqual(self.decide(line, 'dismiss').status_code, 400)
        Trips.objects.filter(id=trip.id).update(status='in_progress')
        self.assertEqual(self.one()['id'], line['id'])
        self.assertEqual(self.history(), [])

    def test_the_record_outlives_the_trip(self):
        trip = self.trip(-12, -4, status='in_progress')
        self.decide(self.one())
        trip.delete()
        self.assertEqual(len(self.history()), 1)

    def test_a_long_list_is_cut_short_but_counted(self):
        for number in range(32):
            self.trip(-12 - number, -4, status='in_progress')
        data = self.client.get(self.url).data
        self.assertEqual((len(data['suggestions']), data['total']), (30, 32))
        self.assertEqual({line['status'] for line in self.found()}, {'open'})

    def test_wrong_decisions_are_refused(self):
        self.trip(-12, -4, status='in_progress')
        line = self.one()
        for wrong in ({'decision': 'maybe'}, {'decision': ''}, {'message': 'x' * 2001}):
            self.assertEqual(self.client.post(f"{self.url}{line['id']}/", {'decision': 'approve', **wrong}).status_code, 400)
        self.assertEqual(self.client.post(f'{self.url}999999/', {'decision': 'approve'}).status_code, 404)


class PortalTests(LoggedInTestCase):
    def setUp(self):
        cache.clear()
        self.kenya = make_country()
        self.embu, self.voi = make_town(self.kenya, 'Embu', -0.54, 37.45), make_town(self.kenya, 'Voi', -3.39, 38.57)
        self.me, self.boss, self.office = make_driver('me'), make_member('boss'), make_member('office', 'dispatcher')
        self.company = self.me.company
        self.log_in(self.office)

    def visitor(self, page, **data):
        """The same as a client: nobody is logged in."""
        visitor = self.client_class()
        return visitor.post(f'/api/{page}/', data, format='json')

    def link(self, page='requests/link'):
        return self.client.post(f'/api/office/{page}/').data['code']

    def ask(self, code, **changes):
        details = {
            'company_name': 'Tea Exports', 'contact_person': 'Mary', 'phone': '', 'email': 'mary@example.com',
            'pickup_town': self.embu.id, 'drop_off_town': self.voi.id, 'pickup_date': str(timezone.localdate() + timedelta(days=2)),
            'cargo': 'Tea chests', 'quantity': 40, 'weight_kg': 9000,
        }
        return self.visitor('ask', code=code, **{**details, **changes})

    def accept(self, one, **changes):
        start = timezone.now() + timedelta(days=2)
        return self.client.post(f'/api/office/requests/{one.id}/accept/', {
            'pickup_town': self.embu.id, 'drop_off_town': self.voi.id, 'pickup_time': start, 'drop_off_time': start + timedelta(hours=9),
            'driver': self.me.id, 'cargo': [{'description': 'Tea', 'quantity': 40, 'weight_kg': 9000, 'notes': ''}], **changes,
        }, format='json')

    # --- Links ---

    def test_a_link_can_be_switched_off_and_a_new_one_is_different(self):
        url = '/api/office/requests/link/'
        self.assertIsNone(self.client.get(url).data['code'])
        first = self.link()
        self.assertEqual((self.link(), self.client.get(url).data['code']), (first, first))
        self.assertEqual(self.visitor('ask', code=first).data, {'company': 'Test Haulage'})
        self.assertIsNone(self.client.delete(url).data['code'])
        self.assertEqual(self.visitor('ask', code=first).status_code, 404)
        self.assertNotEqual(self.link(), first)
        self.assertEqual(self.ask(first).status_code, 404)

    def test_wrong_codes_open_nothing(self):
        trip = make_trip(self.me)
        share, form = self.link(f'trips/{trip.id}/share'), self.link()
        for page, codes in (('follow', [form]), ('ask', [share]), ('ask/towns', [share])):
            for code in (*codes, '', 'x', None, 5, ['x'], {'a': 1}):
                with self.subTest(page=page, code=code):
                    self.assertEqual(self.visitor(page, code=code, q='Em').status_code, 404)

    def test_drivers_and_visitors_cannot_make_links_or_answer(self):
        trip = make_trip(self.me)
        self.ask(self.link())
        one = LoadRequest.objects.get()
        self.log_in(self.me.user)
        for method, page in (
            ('get', 'requests/'), ('post', 'requests/link/'), ('post', f'trips/{trip.id}/share/'), ('get', f'requests/{one.id}/'),
            ('post', f'requests/{one.id}/accept/'), ('post', f'requests/{one.id}/decline/'),
        ):
            self.assertEqual(getattr(self.client, method)(f'/api/office/{page}').status_code, 403)
            self.assertEqual(getattr(self.client_class(), method)(f'/api/office/{page}').status_code, 401)

    # --- Asking for a truck ---

    def test_a_request_reaches_the_office_and_becomes_a_trip_with_a_new_client(self):
        code = self.link()
        self.assertEqual([town['name'] for town in self.visitor('ask/towns', code=code, q='Em').data], ['Embu, Kenya'])
        response = self.ask(code)
        self.assertEqual(response.status_code, 201)
        one = self.client.get('/api/office/requests/').data['requests'][0]
        self.assertEqual((one['id'], one['pickup'], one['client']), (response.data['reference'], {'id': self.embu.id, 'name': 'Embu'}, None))
        item = self.client.get('/api/notifications/').data['items'][0]
        self.assertEqual((item['kind'], item['name'], item['link']), ('load_request', 'Tea Exports', '/requests'))

        saved = LoadRequest.objects.get()
        done = self.accept(saved, new_client=True)
        self.assertEqual(done.status_code, 201)
        trip = Trips.objects.get()
        self.assertEqual((trip.id, trip.status, trip.company, trip.client.email), (done.data['id'], 'planned', self.company, 'mary@example.com'))
        self.assertEqual(self.client.get('/api/notifications/').data['total'], 0)
        past = self.client.get('/api/office/requests/?show=closed').data['requests'][0]
        self.assertEqual((past['status'], past['trip'], past['decided_by']), ('accepted', trip.id, 'office'))
        for again in (self.accept(saved), self.client.post(f'/api/office/requests/{saved.id}/decline/')):
            self.assertEqual(again.status_code, 400)
        self.assertEqual(Trips.objects.count(), 1)

    def test_nothing_is_saved_when_the_trip_is_refused(self):
        self.ask(self.link())
        one = LoadRequest.objects.get()
        self.assertIn('driver', self.accept(one, driver=None, new_client=True).data)
        other = make_driver('other', make_company('Other'))
        self.assertIn('driver', self.accept(one, driver=other.id, new_client=True).data)
        self.assertEqual((Client.objects.count(), LoadRequest.objects.get().status), (0, 'open'))

    def test_a_known_client_is_recognised_by_email_and_never_by_name_alone(self):
        known = Client.objects.create(company=self.company, company_name='Tea Exports', email='Mary@example.com')
        Client.objects.create(company=make_company('Other'), company_name='Theirs', email='new@example.com')
        code = self.link()
        self.ask(code)
        self.ask(code, email='new@example.com')
        first, second = self.client.get('/api/office/requests/').data['requests']
        self.assertEqual((first['client'], first['same_name']), (known.id, False))
        self.assertEqual((second['client'], second['same_name']), (None, True))
        self.assertEqual(self.accept(LoadRequest.objects.get(id=first['id']), client=known.id).data['client'], known.id)
        self.assertEqual(self.client.post(f"/api/office/requests/{second['id']}/decline/").data['status'], 'declined')

    def test_bad_requests_are_refused(self):
        code, today = self.link(), timezone.localdate()
        for wrong in (
            {'company_name': ''}, {'contact_person': ''}, {'email': ''}, {'email': 'x'}, {'pickup_town': None}, {'pickup_town': 999999},
            {'drop_off_town': self.embu.id}, {'pickup_date': str(today - timedelta(days=5))}, {'pickup_date': str(today + timedelta(days=900))},
            {'drop_off_date': str(today)}, {'cargo': ''}, {'quantity': 0}, {'weight_kg': -1}, {'weight_kg': 'nan'}, {'weight_kg': 'inf'},
            {'notes': 'x' * 1001}, {'cargo': 'x' * 201}, {'phone': '1' * 21},
        ):
            with self.subTest(wrong=wrong):
                self.assertEqual(self.ask(code, **wrong).status_code, 400)
        self.assertFalse(LoadRequest.objects.exists())

    def test_a_sender_cannot_set_what_only_the_office_decides(self):
        other = make_company('Other')
        self.ask(self.link(), status='accepted', company=other.id, trip=make_trip(self.me).id)
        one = LoadRequest.objects.get()
        self.assertEqual((one.status, one.company, one.trip), ('open', self.company, None))

    def test_requests_are_limited(self):
        code = self.link()
        self.assertEqual([self.ask(code).status_code for _ in range(6)], [201] * 5 + [429])
        cache.clear()
        with patch('myapp.portal.REQUESTS_PER_COMPANY', 0):
            self.assertEqual(self.ask(code).status_code, 429)
        with patch('myapp.portal.SEARCHES_PER_ADDRESS', 0):
            self.assertEqual(self.visitor('ask/towns', code=code, q='Em').status_code, 429)

    def test_a_company_whose_trial_ended_takes_no_requests_but_trips_can_still_be_followed(self):
        code, share = self.link(), self.link(f'trips/{make_trip(self.me).id}/share')
        Company.objects.update(trial_ends_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.ask(code).status_code, 404)
        self.assertEqual(self.visitor('follow', code=share).status_code, 200)

    # --- Following a trip ---

    def test_following_a_trip_never_shows_money_people_or_exact_places(self):
        Driver.objects.filter(id=self.me.id).update(phone='0711222333', licence_number='SECRET-LICENCE')
        client = Client.objects.create(company=self.company, company_name='Tea', email='mary@example.com', phone='0799888777')
        now = timezone.now()
        trip = make_trip(
            self.me, client=client, status='in_progress', price=45678, price_currency='KES', vehicle=make_vehicle(self.kenya),
            pickup_location=self.embu.location, drop_off_location=self.voi.location,
            pickup_time=now - timedelta(hours=9), drop_off_time=now - timedelta(hours=1),
        )
        Cargo.objects.create(trip=trip, description='Tea chests', quantity=40, notes='Private note')
        DutyChange.objects.create(driver=self.me, trip=trip, status='driving', started_at=now, location=Point(37.4567, -0.5432), place='Embu')
        TripStep.objects.create(trip=trip, driver=self.me, kind='left_pickup', happened_at=now - timedelta(hours=8), location=Point(37.4567, -0.5432))
        code = self.link(f'trips/{trip.id}/share')
        response = self.visitor('follow', code=code)
        self.assertEqual(set(response.data), {
            'company', 'trip', 'status', 'now', 'pickup', 'drop_off', 'pickup_time', 'drop_off_time', 'is_late', 'progress', 'truck',
            'last_seen', 'cargo', 'steps', 'delivery', 'expected',
        })
        self.assertEqual((response.data['pickup'], response.data['drop_off'], response.data['is_late']), ('Embu', 'Voi', True))
        self.assertEqual(response.data['last_seen']['place'], 'Embu')
        self.assertLess(response.data['progress'], 0.1)
        self.assertNotRegex(response.content.decode(), '45678|0711|0799|SECRET|Asha|mary|Private|37[.]45|0[.]54')

        TripStep.objects.create(trip=trip, driver=self.me, kind='delivered', receiver_name='John', signature=[[[1, 1]]])
        data = self.visitor('follow', code=code).data
        self.assertEqual((data['delivery']['receiver_name'], data['progress'], data['is_late'], data['last_seen']), ('John', 1, False, None))

    def test_a_link_stops_by_hand_or_30_days_after_the_trip(self):
        trip = make_trip(self.me)
        url = f'/api/office/trips/{trip.id}/share/'
        code = self.link(f'trips/{trip.id}/share')
        self.client.delete(url)
        self.assertEqual(self.visitor('follow', code=code).status_code, 404)
        code = self.link(f'trips/{trip.id}/share')
        for days, status, answer in ((29, 'completed', 200), (31, 'completed', 404), (31, 'in_progress', 200)):
            Trips.objects.update(status=status, drop_off_time=timezone.now() - timedelta(days=days))
            self.assertEqual(self.visitor('follow', code=code).status_code, answer)


class ArrivalTests(LoggedInTestCase):
    """Nairobi to Voi: about 330 km, so 5.5 hours of driving at 60 km an hour, and an hour of rest after 4."""
    nairobi, voi, mombasa = Point(36.82, -1.29), Point(38.57, -3.39), Point(39.66, -4.04)

    def setUp(self):
        cache.clear()
        self.kenya, self.now = make_country(), timezone.now()
        make_town(self.kenya, 'Nairobi', -1.29, 36.82), make_town(self.kenya, 'Voi', -3.39, 38.57)
        self.me, self.boss = make_driver('me'), make_member('boss')
        self.tea = Client.objects.create(company=self.me.company, company_name='Tea', email='tea@example.com')
        self.trip = make_trip(
            self.me, status='in_progress', vehicle=make_vehicle(self.kenya), client=self.tea, drop_off_location=self.voi,
            pickup_time=self.now - timedelta(hours=3), drop_off_time=self.now + timedelta(hours=12))

    def at(self, hours):
        return self.now + timedelta(hours=hours)

    def step(self, kind, hours, point=None):
        return TripStep.objects.create(trip=self.trip, driver=self.me, kind=kind, happened_at=self.at(hours), location=point or self.nairobi, planned_at=self.at(hours), free_minutes=120)

    def duty(self, status, hours, driver=None, trip='same', point=None):
        return DutyChange.objects.create(
            driver=driver or self.me, trip=self.trip if trip == 'same' else trip, status=status, started_at=self.at(hours), location=point or self.nairobi)

    def expected(self, now=None):
        return expect(Trips.objects.get(id=self.trip.id), now or self.now)

    def hours(self, now=None):
        return (self.expected(now)['at'] - self.now) / timedelta(hours=1)

    def test_road_and_rests_are_counted(self):
        self.step('left_pickup', -2), self.duty('driving', -2)
        found = self.expected()
        self.assertEqual((found['state'], found['late_minutes'], found['counts_rests'], found['unknown_borders']), ('on_way', 0, True, 0))
        self.assertAlmostEqual(self.hours(), 4.5, delta=0.4)  # 3.5 more hours of driving, and the hour of rest
        self.assertFalse(found['is_wide'])
        self.assertLess(found['from'], found['at'])
        self.assertLess(found['at'], found['to'])
        self.assertEqual(found['at'].minute % 5, 0)

    def test_a_night_that_may_not_be_needed_is_a_range(self):
        # 485 km to Mombasa is a few minutes more than the 8 hours a day the rules allow
        Trips.objects.filter(id=self.trip.id).update(drop_off_location=self.mombasa)
        self.step('left_pickup', -2), self.duty('driving', -2)
        found = self.expected()
        self.assertEqual((found['is_wide'], found['late_minutes']), (True, 0))  # it may still be on time
        self.assertLess(found['from'], self.at(8))
        self.assertGreater(found['to'], self.at(18))
        Trips.objects.filter(id=self.trip.id).update(drop_off_time=self.at(5))
        self.assertGreater(self.expected()['late_minutes'], 60)  # late even at the best of the two
        self.log_in(self.boss)
        self.client.get('/api/agent/')
        line = Suggestion.objects.get(key__startswith='late_ahead')
        self.assertIn('at least', line.title)
        self.assertIn('We now expect it between', line.message)

    def test_it_does_not_slide_when_only_steps_are_pressed(self):
        self.step('left_pickup', -2)
        first = self.hours()
        self.assertAlmostEqual(first, 4.5, delta=0.4)
        self.assertEqual(self.hours(self.at(1)), first)  # an hour later it is still the same time
        self.assertEqual(self.expected(self.at(9))['state'], 'unknown')  # it should be there, and nobody said so

    def test_old_or_missing_records_give_no_time(self):
        self.assertEqual(self.expected(), {'state': 'unknown'})
        self.step('left_pickup', -11)
        duty = self.duty('driving', -10.5)
        self.assertEqual(self.expected(), {'state': 'unknown'})  # they forgot to record a stop
        duty.delete()
        self.duty('driving', -8), self.duty('off_duty', -7)  # resting for the night is normal
        self.assertEqual(self.expected()['state'], 'on_way')
        self.assertEqual(self.expected(self.at(8))['state'], 'unknown')

    def test_loading_is_counted_until_it_leaves(self):
        self.step('arrived_pickup', -0.5)
        self.assertEqual(self.expected()['state'], 'loading')
        waiting = self.hours()
        self.assertAlmostEqual(waiting, 7, delta=0.5)
        self.duty('driving', -0.1)  # forgot to press "left"
        self.assertLess(self.hours(), waiting)

    def test_two_drivers_take_turns(self):
        self.step('left_pickup', -2), self.duty('driving', -2)
        alone = self.hours()
        self.trip.co_driver = make_driver('partner')
        self.trip.save()
        self.assertAlmostEqual(alone - self.hours(), 1, delta=0.1)
        self.assertTrue(self.expected()['counts_rests'])

    def test_a_country_without_rules_says_rests_are_not_counted(self):
        self.step('left_pickup', -2), self.duty('driving', -2)
        with patch('myapp.eta.rules_for', return_value=('', None)):
            self.assertFalse(self.expected()['counts_rests'])

    def test_borders_ahead(self):
        self.step('left_pickup', -2), self.duty('driving', -2)
        uganda = make_country('UG', 'Uganda', 'UGX')
        plain = self.hours()
        for _ in range(3):
            BorderCrossing.objects.create(
                trip=make_trip(self.me, status='completed'), position=0, leaves=self.kenya, enters=uganda, arrived_at=self.at(-50), left_at=self.at(-46))
        crossing = SimpleNamespace(arrived_at=None, left_at=None)
        with patch('myapp.eta.route_of', return_value=(['KE', 'UG', 'RW'], [crossing], True)):
            self.assertAlmostEqual(self.hours(), plain + 4, delta=0.1)
            self.assertEqual(self.expected()['unknown_borders'], 1)  # nobody has been at the second one
            crossing.arrived_at = self.at(-3)
            self.assertAlmostEqual(self.hours(), plain + 1, delta=0.1)
            crossing.left_at = self.now
            self.assertAlmostEqual(self.hours(), plain, delta=0.1)
        with patch('myapp.eta.route_of', return_value=(['NL', 'DE'], [], False)):
            self.assertEqual(self.expected()['unknown_borders'], 0)  # no waiting inside the EU

    def test_the_states_at_both_ends(self):
        arrived = self.step('arrived_drop_off', -0.2, self.voi)
        self.assertEqual(self.expected(), {'state': 'arrived', 'at': arrived.happened_at})
        self.step('delivered', 0, self.voi)
        self.assertIsNone(self.expected())
        for status in ('planned', 'completed', 'cancelled'):
            Trips.objects.filter(id=self.trip.id).update(status=status)
            self.assertIsNone(self.expected())

    def share(self):
        self.log_in(self.boss)
        return self.client.post(f'/api/office/trips/{self.trip.id}/share/').data

    def test_the_client_and_the_office_see_the_same_time(self):
        self.step('left_pickup', -2), self.duty('driving', -2)
        Trips.objects.filter(id=self.trip.id).update(drop_off_time=self.at(3))
        shared = self.share()
        answer = self.client_class().post('/api/follow/', {'code': shared['code']}, format='json')
        self.assertEqual(answer.data['expected']['at'], shared['expected']['at'])
        self.assertTrue(answer.data['is_late'])  # will be, although the planned time has not passed
        self.assertNotRegex(answer.content.decode(), 'Asha|driving|left_minutes|"lat"|"lng"')
        self.log_in(self.me.user)
        self.assertEqual(self.client.get(f'/api/office/trips/{self.trip.id}/share/').status_code, 403)

    def test_the_agent_tells_the_client_before_it_is_late(self):
        def found():
            self.log_in(self.boss)
            self.client.get('/api/agent/')
            return Suggestion.objects.filter(key__startswith='late_ahead', status='open')
        self.step('left_pickup', -2), self.duty('driving', -2)
        self.assertFalse(found().exists())  # on time
        Trips.objects.filter(id=self.trip.id).update(drop_off_time=self.at(3))
        code = self.share()['code']
        line = found().get()
        self.assertEqual((line.action, line.offer['contact']['email']), ('message', 'tea@example.com'))
        self.assertIn('We now expect it around', line.message)
        self.assertIn(f'/follow#{code}', line.message)
        self.assertNotRegex(line.message, 'Asha|rest')  # nothing about the driver
        line.status = 'dismissed'
        line.save()
        self.assertFalse(found().exists())
        Trips.objects.filter(id=self.trip.id).update(drop_off_time=self.at(0.5))  # another plan, and much later than it
        self.assertTrue(found().exists())
        Trips.objects.filter(id=self.trip.id).update(drop_off_time=self.at(-0.5))
        self.client.get('/api/agent/')
        self.assertIn('We now expect it around', Suggestion.objects.get(key__startswith='late_finish', status='open').message)


class SosTests(LoggedInTestCase):
    def setUp(self):
        cache.clear()
        self.kenya, self.uganda, self.now = make_country(), make_country('UG', 'Uganda', 'UGX'), timezone.now()
        make_town(self.kenya, 'Nairobi', -1.29, 36.82), make_town(self.kenya, 'Voi', -3.39, 38.57), make_town(self.uganda, 'Kampala', 0.32, 32.58)
        self.me, self.partner = make_driver('me'), make_driver('partner')
        Driver.objects.filter(id=self.me.id).update(phone='+254700111222')
        self.boss, self.office = make_member('boss'), make_member('office', 'dispatcher')
        self.company = self.me.company
        self.trip = make_trip(
            self.me, co_driver=self.partner, status='in_progress', vehicle=make_vehicle(self.kenya), drop_off_location=Point(32.58, 0.32),
            pickup_time=self.now - timedelta(hours=3), drop_off_time=self.now + timedelta(hours=30))
        Cargo.objects.create(trip=self.trip, description='Tea chests', quantity=40)
        self.log_in(self.me.user)

    def press(self, code=200, **data):
        response = self.client.post('/api/sos/', data, format='json')
        self.assertEqual(response.status_code, code, response.data)
        return response.data

    def desk(self, user=None):
        self.log_in(user or self.boss)
        response = self.client.get('/api/office/sos/')
        self.assertEqual(response.status_code, 200)
        return response.data

    def answer(self, alert, code=200, **data):
        response = self.client.post(f'/api/office/sos/{alert}/', data, format='json')
        self.assertEqual(response.status_code, code, response.data)
        return response.data

    def test_the_office_gets_everything_it_needs(self):
        self.press(lat=-3.39, lng=38.57)
        for user in (self.boss, self.office):
            alert, = self.desk(user)['open']
            self.assertEqual((alert['name'], alert['phone'], alert['partner']['name'], alert['cargo']), ('Asha Test', '+254700111222', 'Asha Test', ['Tea chests']))
            self.assertEqual((alert['where']['place'], alert['where']['is_from_alert'], alert['trip']), ('Voi', True, self.trip.id))
            self.assertIn('KDA 123A', alert['words'])
            self.assertIn('near Voi, -3.39000, 38.57000', alert['words'])
            bell = self.client.get('/api/notifications/').data['items'][0]
            self.assertEqual((bell['kind'], bell['name'], bell['link']), ('sos', 'Asha Test', '/sos'))
        self.log_in(self.partner.user)
        self.assertNotIn('sos', [item['kind'] for item in self.client.get('/api/notifications/').data['items']])

    def test_from_pressing_to_closing(self):
        alert = self.press()['alert']
        self.assertIsNone(alert['taken_by'])
        url = f"/api/sos/{alert['id']}/"
        self.client.post(url, {'kind': 'danger', 'note': 'Two men'})
        self.client.post(url, {'is_safe': True})
        shown, = self.desk()['open']  # saying "safe" never closes it
        self.assertEqual((shown['kind'], shown['note'], shown['safe_at'] is not None), ('In danger, or being robbed', 'Two men', True))
        self.answer(alert['id'], action='take')
        self.log_in(self.me.user)
        self.assertEqual(self.client.get('/api/sos/').data['alert']['taken_by'], 'boss')
        self.assertIsNone(self.press()['alert']['safe_at'])  # pressed again: still the same alert, and not safe
        self.assertEqual(SosAlert.objects.count(), 1)
        self.log_in(self.office)
        self.answer(alert['id'], 400, action='close')  # how did it end?
        desk = self.answer(alert['id'], action='close', outcome='Police came')
        self.assertEqual((desk['open'], desk['past'][0]['outcome'], desk['past'][0]['closed_by']), ([], 'Police came', 'office'))
        self.answer(alert['id'], 400, action='take')
        self.log_in(self.me.user)
        self.assertIsNone(self.client.get('/api/sos/').data['alert'])
        self.assertEqual(self.client.post(url, {'note': 'x'}).status_code, 400)
        self.assertNotEqual(self.press()['alert']['id'], alert['id'])

    def test_a_late_alert_is_sent_once_and_says_so(self):
        self.press(phone_key='a', seconds_ago=3600)
        self.press(phone_key='a', seconds_ago=3660)
        alert = SosAlert.objects.get()
        self.assertIsNotNone(alert.sent_at)
        self.assertAlmostEqual((self.now - alert.raised_at).total_seconds(), 3600, delta=120)
        self.desk()
        self.answer(alert.id, action='close', outcome='Fine')
        self.log_in(self.me.user)
        self.assertIsNone(self.press(phone_key='a', seconds_ago=3700)['alert'])  # the phone repeats an old one

    def test_nothing_strange_stops_an_alert(self):
        for data in ({'lat': 900, 'lng': 1}, {'lat': 1}, {'seconds_ago': -5}, {'phone_key': 'x' * 99}, {'seconds_ago': 'nan'}):
            SosAlert.objects.all().delete()
            self.assertIsNotNone(self.press(**data)['alert'])

    def test_it_works_without_a_trip_a_profile_or_a_paid_plan(self):
        self.trip.delete()
        Company.objects.update(trial_ends_at=self.now - timedelta(days=1))
        self.assertIsNotNone(self.press()['alert'])
        self.log_in(make_member('new', 'driver'))
        self.press()
        desk = self.desk()
        self.assertEqual([one['where'] for one in desk['open']], [None, None])
        self.assertIn('new', [one['name'] for one in desk['open']])
        self.answer(desk['open'][0]['id'], action='take')

    def test_the_place_follows_and_never_goes_back(self):
        TripStep.objects.create(trip=self.trip, driver=self.me, kind='left_pickup', happened_at=self.now - timedelta(hours=2), location=Point(36.82, -1.29))
        alert = self.press()['alert']
        where = self.desk()['open'][0]['where']
        self.assertEqual((where['place'], where['is_from_alert']), ('Nairobi', False))  # the last trip record
        self.log_in(self.me.user)
        self.client.post(f"/api/sos/{alert['id']}/", {'lat': -3.39, 'lng': 38.57})
        self.press(lat=-1.29, lng=36.82, seconds_ago=600)  # an old press that arrives now
        self.assertEqual(self.desk()['open'][0]['where']['place'], 'Voi')
        self.assertIsNone(SosAlert.objects.get().location)

    def test_the_numbers_to_call(self):
        def codes():
            return [one['code'] for one in self.client.get('/api/sos/').data['numbers']]
        self.assertEqual(set(codes()), {'KE', 'UG'})
        kenya = next(one for one in self.client.get('/api/sos/').data['numbers'] if one['code'] == 'KE')
        self.assertEqual((kenya['police'], kenya['ambulance']), ('999', '999'))
        self.assertEqual(self.press(lat=0.32, lng=32.58)['numbers'][0]['code'], 'UG')  # where they are comes first
        self.trip.delete()
        SosAlert.objects.all().delete()
        self.assertEqual(self.client.get('/api/sos/').data['numbers'], [])
        Company.objects.update(country=self.kenya)
        self.assertEqual(codes(), ['KE'])
        for code, pair in NUMBERS.items():
            with self.subTest(code=code):
                self.assertEqual((len(code), len(pair)), (2, 2))
                self.assertTrue(any(pair))
                self.assertTrue(all(number is None or re.fullmatch(r'\d{2,5}', number) for number in pair))

    def test_who_may_do_what(self):
        alert = self.press()['alert']['id']
        self.assertEqual(self.client.get('/api/office/sos/').status_code, 403)
        self.answer(alert, 403, action='take')
        self.log_in(self.partner.user)
        self.assertEqual(self.client.post(f'/api/sos/{alert}/', {'note': 'x'}).status_code, 404)
        self.log_in(self.boss)
        self.press(403)
        self.log_in(make_member('rival', company=make_company('Rival')))
        self.assertEqual(self.client.get('/api/office/sos/').data['open'], [])
        self.answer(alert, 404, action='close', outcome='x')
        self.assertEqual(self.client_class().post('/api/sos/', {}).status_code, 401)

    def test_the_office_phone_number(self):
        self.log_in(self.office)
        url = '/api/office/sos/phone/'
        for phone in ('0711000111', '+abc', '+1'):
            self.assertEqual(self.client.post(url, {'phone': phone}).status_code, 400)
        self.assertEqual(self.client.post(url, {'phone': '+254 711 000 111'}).data['phone'], '+254 711 000 111')
        self.log_in(self.me.user)
        self.assertEqual(self.client.get('/api/sos/').data['office_phone'], '+254 711 000 111')
        self.assertEqual(self.client.post(url, {'phone': ''}).status_code, 403)

    def test_clients_get_no_time_and_no_reason(self):
        TripStep.objects.create(trip=self.trip, driver=self.me, kind='left_pickup', happened_at=self.now, location=Point(36.82, -1.29))
        self.assertEqual(expect(self.trip, self.now)['state'], 'on_way')
        self.press()
        self.assertEqual(expect(self.trip, self.now), {'state': 'unknown'})


class BorderRuleTests(SimpleTestCase):
    """The rules themselves, without a database."""

    def codes(self, *countries, home=None, sure=False):
        names = {code: code for code in [*countries, home or countries[0]]}
        papers = papers_for(list(countries), home or countries[0], names)
        self.assertEqual(len({paper.code for paper in papers}), len(papers))  # each paper once
        self.assertTrue(all(paper.source in SOURCES for paper in papers if paper.official or paper.source))
        return {paper.code for paper in papers if not (sure and paper.depends)}

    def test_every_pair_of_countries_gets_the_papers_borders_ask_for_everywhere(self):
        everywhere = 'KE UG US CA MX NL GB TR BR AR CL ZA ZW MZ NG GH CM TD SA AE KZ RU TH LA IN BD GT PA AU SO'.split()
        for start in everywhere:
            for end in everywhere:
                if start != end:
                    with self.subTest(route=(start, end)):
                        found = self.codes(start, end)
                        self.assertLessEqual({'passport', 'licence', 'registration', 'inspection', 'packing_list', 'dangerous'}, found)
                        self.assertTrue(any('insurance' in code or 'card' in code.split(':')[0] for code in found - {'fast'}))
                        self.assertTrue(found & {'cmr', 'crt', 'bill_of_lading', 'lvo', 'consignment_note'})

    def test_east_africa_uses_one_customs_entry(self):
        found = self.codes('KE', 'UG', 'RW', sure=True)
        self.assertLessEqual({'sct_entry', 'sct_t1', 'sct_c2', 'sct_bond', 'yellow_card', 'transit_licence'}, found)
        self.assertFalse(found & {'export', 'import', 'transit:UG', 'insurance:UG', 'permit:UG'})

    def test_inside_the_eu_there_are_no_customs_papers(self):
        found = self.codes('NL', 'DE', 'PL', sure=True)
        self.assertLessEqual({'cmr', 'community_licence', 'cpc', 'tachograph', 'insurance'}, found)
        self.assertFalse(found & {'export', 'import', 'invoice', 'permit:DE', 'transit:DE', 'temporary_import:DE'})
        self.assertLessEqual({'export', 'import', 'gmr'}, self.codes('NL', 'GB'))
        self.assertIn('green_card', self.codes('DE', 'AT', 'HU', 'RS', 'BG', 'TR'))
        self.assertIn('permit:TR', self.codes('BG', 'TR'))

    def test_other_regions(self):
        self.assertLessEqual({'us_manifest', 'us_authority', 'insurance:US'}, self.codes('MX', 'US'))
        self.assertLessEqual({'ca_manifest', 'ca_carrier_code'}, self.codes('US', 'CA'))
        self.assertLessEqual({'crt', 'mic_dta', 'mercosur_permit'}, self.codes('BR', 'AR'))
        self.assertLessEqual({'brown_card', 'export', 'transit:TG', 'import'}, self.codes('GH', 'TG', 'BJ'))
        self.assertLessEqual({'zw_guarantee', 'insurance:ZW', 'permit:ZW', 'temporary_import:ZW'}, self.codes('ZA', 'ZW', 'ZM'))
        self.assertLessEqual({'transit_visa:SA', 'transit:SA'}, self.codes('JO', 'SA', 'AE'))

    def test_a_uk_guide_is_only_a_source_for_uk_trips(self):
        def sources(*route):
            return {paper.source for paper in papers_for(list(route), route[0], {code: code for code in route})}
        self.assertFalse(any(source.startswith('uk_') for source in sources('KE', 'UG')))
        self.assertLessEqual({'uk_driver', 'uk_truck'}, sources('GB', 'FR'))

    def test_the_country_of_the_truck_decides(self):
        """A Kenyan truck bringing a load home needs its papers for Uganda, not for Kenya."""
        found = self.codes('UG', 'KE', home='KE')
        self.assertIn('yellow_card', found)
        self.assertFalse(self.codes('ZA', 'ZW', home='ZW') & {'insurance:ZW', 'zw_guarantee', 'permit:ZW'})
        self.assertIn('insurance:ZA', self.codes('ZA', 'ZW', home='ZW'))


class BorderTests(LoggedInTestCase):
    def setUp(self):
        self.kenya, self.uganda = make_country(), make_country('UG', 'Uganda', 'UGX')
        self.rwanda, self.tanzania = make_country('RW', 'Rwanda', 'RWF'), make_country('TZ', 'Tanzania', 'TZS')
        for one, other in ((self.kenya, self.uganda), (self.kenya, self.tanzania), (self.uganda, self.rwanda), (self.tanzania, self.rwanda)):
            one.neighbours.add(other)
        make_town(self.kenya, 'Nairobi', -1.29, 36.82), make_town(self.uganda, 'Kampala', 0.32, 32.58)
        make_town(self.rwanda, 'Kigali', -1.95, 30.06), make_town(self.uganda, 'Malaba', 0.65, 34.26)
        self.me, self.boss, self.office = make_driver('me'), make_member('boss'), make_member('office', 'dispatcher')
        self.truck = make_vehicle(self.kenya)
        self.trip = self.make(Point(32.58, 0.32))
        self.url, self.papers_url = f'/api/trips/{self.trip.id}/border/', f'/api/office/trips/{self.trip.id}/border/papers/'
        self.log_in(self.office)

    def make(self, to, **fields):
        start = timezone.now() + timedelta(days=2)
        return make_trip(self.me, **{
            'vehicle': self.truck, 'pickup_location': Point(36.82, -1.29), 'drop_off_location': to, 'pickup_time': start,
            'drop_off_time': start + timedelta(days=1), **fields,
        })

    def look(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return response.data

    def paper(self, code):
        return next(paper for paper in self.look()['papers'] if paper['key'].split('@')[0] == code)

    def mark(self, status, **data):
        return self.client.post(self.papers_url, {**data, 'status': status}, format='json')

    def route(self, *codes):
        return self.client.put(f'/api/office/trips/{self.trip.id}/border/route/', {'countries': codes}, format='json')

    def record(self, moment, position=0, **data):
        return self.client.post(self.url, {'moment': moment, 'position': position, **data}, format='json')

    def test_a_trip_inside_one_country_has_no_border_papers(self):
        self.url = f"/api/trips/{self.make(Point(36.82, -1.29)).id}/border/"
        self.assertEqual(self.look()['countries'], [])
        self.url = f"/api/trips/{self.make(Point(0, 0)).id}/border/"  # nobody knows which country that is
        self.assertEqual(self.look()['countries'], [])

    def test_the_route_and_papers_are_suggested(self):
        page = self.look()
        self.assertEqual([country['code'] for country in page['countries']], ['KE', 'UG'])
        self.assertEqual((page['is_saved'], page['is_well_known'], page['ready']), (False, True, 0))
        self.assertGreater(page['counted'], 8)
        self.assertEqual(self.paper('yellow_card')['owner'], self.truck.registration_number)
        self.assertEqual(self.paper('passport')['owner'], 'Asha Test')
        self.assertFalse(BorderCrossing.objects.exists())  # looking saves nothing

    def test_the_route_follows_the_roads(self):
        self.assertEqual(suggest_route(self.kenya, self.rwanda, Point(36.82, -1.29), Point(30.06, -1.95)), ['KE', 'UG', 'RW'])
        # Without places it goes between the capitals
        for code, capital in (('KE', 'Nairobi'), ('UG', 'Kampala')):
            Country.objects.filter(code=code).update(capital=capital)
        self.assertEqual(suggest_route(self.kenya, self.uganda), ['KE', 'UG'])

    def test_without_a_road_it_takes_the_fewest_borders(self):
        self.assertEqual(suggest_route(self.kenya, self.rwanda), ['KE', 'TZ', 'RW'])  # no capitals known
        self.assertEqual(suggest_route(self.kenya, make_country('MG', 'Madagascar')), ['KE', 'MG'])  # an island
        self.assertEqual(fewest_borders('NL', 'GB'), ['NL', 'GB'])  # a ferry

    def test_the_office_marks_papers(self):
        before, key = self.look(), self.paper('passport')['key']
        after = self.mark('ready', key=key).data
        self.assertEqual((after['ready'], after['counted']), (1, before['counted']))
        self.assertEqual(TripPaper.objects.get().updated_by, self.office)
        self.assertEqual(self.mark('not_needed', key=key).data['counted'], before['counted'] - 1)
        self.assertEqual(self.mark('', key=key).data['counted'], before['counted'])
        # Papers that depend on the load count once they are missing
        self.assertEqual(self.mark('missing', key='dangerous').data['counted'], before['counted'] + 1)
        self.assertEqual(self.mark('ready', key='nonsense').status_code, 400)
        self.assertEqual(self.mark('lost', key=key).status_code, 400)
        self.assertEqual(self.client.post(self.papers_url, {}, format='json').status_code, 400)

    def test_the_office_can_add_a_paper_and_take_it_off(self):
        page = self.client.post(self.papers_url, {'name': 'Tea board letter'}, format='json').data
        own = page['papers'][-1]
        self.assertEqual((own['name'], own['is_own'], own['is_open']), ('Tea board letter', True, True))
        self.assertFalse(self.mark('ready', key=own['key']).data['papers'][-1]['is_open'])
        self.assertFalse(any(paper['is_own'] for paper in self.mark('', key=own['key']).data['papers']))

    def test_a_paper_that_runs_out_during_the_trip_is_never_ready(self):
        Driver.objects.update(licence_expiry=timezone.localdate() + timedelta(days=1))
        page = self.mark('ready', key=self.paper('licence')['key']).data
        self.assertEqual(page['ready'], 0)
        self.assertIsNotNone(self.paper('licence')['runs_out'])

    def test_another_truck_or_driver_needs_its_own_papers(self):
        self.mark('ready', key=self.paper('yellow_card')['key'])
        self.assertEqual(self.paper('yellow_card')['status'], 'ready')
        Trips.objects.filter(id=self.trip.id).update(vehicle=make_vehicle(self.kenya, registration_number='KDB 2'), co_driver=make_driver('two'))
        self.assertIsNone(self.paper('yellow_card')['status'])
        self.assertEqual(sum(paper['key'].startswith('passport@') for paper in self.look()['papers']), 2)

    def test_the_office_can_change_the_route_until_a_border_is_reached(self):
        self.assertEqual([one['enters'] for one in self.route('KE', 'TZ', 'RW', 'UG').data['crossings']], ['Tanzania', 'Rwanda', 'Uganda'])
        self.assertTrue(self.look()['is_saved'])
        for wrong in (['KE', 'KE', 'UG'], ['TZ', 'UG'], ['KE', 'XX', 'UG'], ['KE'], 'KE'):
            self.assertEqual(self.route(*wrong).status_code, 400, wrong)
        self.route('KE', 'UG')
        self.log_in(self.me.user)
        self.record('arrived')
        self.log_in(self.office)
        self.assertEqual(self.route('KE', 'TZ', 'UG').status_code, 400)
        self.assertFalse(self.look()['can_change_route'])

    def test_new_towns_make_an_old_route_disappear(self):
        self.route('KE', 'TZ', 'UG')
        Trips.objects.filter(id=self.trip.id).update(drop_off_location=Point(30.06, -1.95))
        page = self.look()
        self.assertEqual((page['countries'][-1]['code'], page['is_saved']), ('RW', False))

    def test_a_driver_records_the_border_times(self):
        self.log_in(self.me.user)
        self.assertEqual(self.look()['next'], {'position': 0, 'moment': 'arrived'})
        self.assertEqual(self.record('left').status_code, 400)
        page = self.record('arrived', lat=0.65, lng=34.26).data
        self.assertEqual((page['crossings'][0]['place'], page['next']['moment']), ('Malaba', 'left'))
        self.trip.refresh_from_db()
        self.assertEqual(self.trip.status, 'in_progress')
        self.assertEqual(self.client.get(f'/api/trips/{self.trip.id}/').status_code, 200)
        first = BorderCrossing.objects.get().arrived_at
        self.record('arrived')  # a double press changes nothing
        self.assertEqual(BorderCrossing.objects.get().arrived_at, first)
        BorderCrossing.objects.update(arrived_at=timezone.now() - timedelta(hours=5))
        page = self.record('left').data
        self.assertEqual((page['crossings'][0]['minutes'], page['next']), (300, None))
        self.assertEqual(self.record('arrived', 7).status_code, 400)
        self.log_in(self.office)
        line = self.client.get('/api/office/borders/?from=KE&to=UG').data['crossings'][0]
        self.assertEqual((line['times'], line['minutes']), (1, 300))

    def test_who_may_do_what(self):
        self.assertEqual(self.record('arrived').status_code, 403)  # the office was not there
        self.assertIsNone(self.look()['next'])
        self.log_in(self.me.user)
        self.assertFalse(self.look()['can_change'])
        self.assertEqual(self.mark('ready', key='invoice').status_code, 403)
        self.assertEqual(self.route('KE', 'UG').status_code, 403)
        self.assertEqual(self.client.get('/api/office/borders/?from=KE&to=UG').status_code, 403)
        Trips.objects.update(status='completed')
        self.assertEqual(self.record('arrived').status_code, 400)
        self.log_in(self.office)
        self.assertEqual((self.mark('ready', key='invoice').status_code, self.route('KE', 'UG').status_code), (400, 400))

    def test_looking_up_any_border(self):
        def ask(query):
            return self.client.get(f'/api/office/borders/?{query}')
        page = ask('from=KE&to=RW').data
        self.assertEqual(len(page['countries']), 3)
        self.assertTrue(all(one['is_neighbour'] for one in page['crossings']))
        self.assertFalse(ask('route=KE,RW').data['crossings'][0]['is_neighbour'])
        names = [paper['why'] for paper in ask('from=KE&to=UG&truck=UG').data['papers'] if paper['key'] == 'yellow_card']
        self.assertIn('Kenya', names[0])  # abroad for a truck from Uganda
        for wrong in ('', 'from=KE&to=KE', 'from=KE&to=XX', 'route=KE', 'route=KE,XX', 'from=KE&to=UG&truck=XX'):
            self.assertEqual(ask(wrong).status_code, 400, wrong)

    def test_the_agent_and_the_bell_speak_up_before_the_truck_leaves(self):
        def agent():
            return [line for line in self.client.get('/api/agent/').data['suggestions'] if line['title'].startswith('Border')]

        def bell():
            return [item for item in self.client.get('/api/notifications/').data['items'] if item['kind'] == 'border']
        line = agent()[0]
        self.assertEqual((line['action'], line['urgent']), ('message', True))
        self.assertIn('- Passport', line['message'])
        self.assertNotIn('Yellow Card', line['message'])  # the driver only hears about their own papers
        self.assertEqual(bell()[0]['missing'], self.look()['counted'])
        for paper in self.look()['papers']:
            if paper['is_open'] and paper['who'] == 'driver':
                self.mark('ready', key=paper['key'])
        self.assertEqual(agent()[0]['action'], 'check')
        self.log_in(self.me.user)
        self.assertEqual(len(bell()), 1)
        self.log_in(self.office)
        for paper in self.look()['papers']:
            if paper['is_open']:
                self.mark('ready', key=paper['key'])
        self.assertEqual((agent(), bell()), ([], []))
        # A trip next month is not urgent yet
        self.make(Point(32.58, 0.32), pickup_time=timezone.now() + timedelta(days=30), drop_off_time=timezone.now() + timedelta(days=31))
        self.assertEqual((agent(), bell()), ([], []))


class RoadTests(SimpleTestCase):
    """Dijkstra's algorithm, first on a small made-up network and then on the real roads."""

    def small(self, *roads):
        """roads are (from, to, metres, kind), with points numbered from 0."""
        net = Network.__new__(Network)
        size = max(max(road[:2]) for road in roads) + 1
        net.starts, net.ends, net.lengths, net.kinds = [0], [], [], []
        for point in range(size):
            for one, other, length, kind in [*roads, *((other, one, *rest) for one, other, *rest in roads)]:
                if one == point:
                    net.ends.append(other), net.lengths.append(length), net.kinds.append(kind)
            net.starts.append(len(net.ends))
        net.countries = [number % 2 for number in range(size)]
        return net

    def test_the_shortest_way_wins_even_with_more_stops(self):
        net = self.small((0, 1, 10, 0), (1, 2, 10, 0), (2, 3, 10, 0), (0, 3, 40, 0), (4, 5, 1, 0))
        self.assertEqual(net.dijkstra(0, 3), [0, 1, 2, 3])
        self.assertEqual(net.dijkstra(3, 0), [3, 2, 1, 0])
        self.assertEqual(net.dijkstra(2, 2), [2])
        self.assertIsNone(net.dijkstra(0, 5))  # no road between them

    def test_a_first_guess_is_corrected(self):
        """0 to 2 is found first as 10, and later the way through 1 turns out to be 3."""
        self.assertEqual(self.small((0, 2, 10, 0), (0, 1, 1, 0), (1, 2, 2, 0), (2, 3, 1, 0)).dijkstra(0, 3), [0, 1, 2, 3])

    def test_highways_are_worth_a_small_detour(self):
        self.assertEqual(self.small((0, 1, 55, 0), (1, 2, 55, 0), (0, 2, 100, 2)).dijkstra(0, 2), [0, 1, 2])
        self.assertEqual(self.small((0, 1, 90, 0), (1, 2, 90, 0), (0, 2, 100, 2)).dijkstra(0, 2), [0, 2])

    def test_chosen_countries_come_first_but_others_are_not_closed(self):
        net = self.small((0, 1, 10, 0), (1, 2, 10, 0), (0, 4, 50, 0), (4, 2, 50, 0))
        self.assertEqual((net.dijkstra(0, 2), net.dijkstra(0, 2, {0})), ([0, 1, 2], [0, 4, 2]))
        self.assertEqual(self.small((0, 1, 10, 0), (1, 2, 10, 0)).dijkstra(0, 2, {0}), [0, 1, 2])

    def test_real_roads_have_real_lengths(self):
        towns = {
            'Nairobi': (36.82, -1.29), 'Mombasa': (39.66, -4.04), 'Kampala': (32.58, 0.32), 'Rotterdam': (4.48, 51.92),
            'Berlin': (13.4, 52.52), 'London': (-0.13, 51.5), 'Dallas': (-96.8, 32.78), 'Atlanta': (-84.39, 33.75),
        }
        for start, end, km, countries, has_ferry in (
            ('Nairobi', 'Mombasa', 485, ['KE'], False), ('Mombasa', 'Kampala', 1150, ['KE', 'UG'], False),
            ('Rotterdam', 'Berlin', 700, ['NL', 'DE'], False), ('Dallas', 'Atlanta', 1260, ['US'], False),
            ('Rotterdam', 'London', 400, ['NL', 'GB'], True),
        ):
            with self.subTest(start=start, end=end):
                road = find_road(Point(*towns[start]), Point(*towns[end]))
                self.assertAlmostEqual(road['metres'] / 1000, km, delta=km * 0.08)
                self.assertEqual((road['countries'], road['has_ferry']), (countries, has_ferry))
        self.assertIsNone(find_road(Point(*towns['London']), Point(0, 0)))  # the sea
        self.assertIsNone(find_road(Point(-157.86, 21.3), Point(-118.24, 34.05)))  # an island

    def test_the_file_is_sound(self):
        net = network()
        self.assertEqual(len(net.starts), len(net.lngs) + 1)
        self.assertLess(max(net.ends), len(net.lngs))
        self.assertGreater(min(net.lengths), 0)
        self.assertLessEqual(max(net.kinds), FERRY)


class MapTests(LoggedInTestCase):
    def setUp(self):
        self.kenya = make_country()
        self.me, self.office = make_driver('me'), make_member('office', 'dispatcher')
        self.trip = make_trip(self.me, status='in_progress')  # Nairobi to Mombasa
        self.url = f'/api/trips/{self.trip.id}/route/'
        self.log_in(self.me.user)

    def test_a_trip_shows_the_road_and_how_far_is_left(self):
        road = self.client.get(self.url).data
        self.assertGreater(len(road['points']), 30)
        self.assertEqual((road['points'][0], road['points'][-1]), ([-1.29, 36.82], [-4.04, 39.66]))
        self.assertAlmostEqual(road['distance']['value'], 485, delta=30)
        self.assertIsNone(road['done'])  # nothing was recorded yet
        DutyChange.objects.create(driver=self.me, trip=self.trip, status='driving', location=Point(38.57, -3.39))  # Voi
        road = self.client.get(self.url).data
        self.assertAlmostEqual(road['left']['value'], 155, delta=20)
        self.assertTrue(0 < road['done'] < len(road['points']) - 1)
        DutyChange.objects.update(location=Point(3, 6))  # nowhere near the route
        self.assertIsNone(self.client.get(self.url).data['left'])

    def test_planned_and_finished_trips(self):
        for status, left in (('planned', True), ('completed', False)):
            Trips.objects.update(status=status)
            road = self.client.get(self.url).data
            self.assertEqual((road['done'] == 0, road['left']['value'] > 0), (left, left))

    def test_no_road(self):
        Trips.objects.update(drop_off_location=Point(0, 0))
        self.assertEqual(self.client.get(self.url).data, {'points': []})

    def test_the_office_sees_every_route_and_the_distance_between_towns(self):
        self.assertEqual(self.client.get('/api/office/routes/').status_code, 403)
        self.assertEqual(self.client.get('/api/office/road/').status_code, 403)
        self.log_in(self.office)
        make_trip(self.me)
        self.assertEqual([one['id'] for one in self.client.get('/api/office/routes/').data], [self.trip.id])
        start, end = make_town(self.kenya, 'Nairobi', -1.29, 36.82), make_town(self.kenya, 'Mombasa', -4.04, 39.66)
        road = self.client.get(f'/api/office/road/?start={start.id}&end={end.id}').data
        self.assertEqual((road['distance']['unit'], road['has_ferry']), ('km', False))
        self.assertAlmostEqual(road['distance']['value'], 485, delta=30)
        sea = make_town(self.kenya, 'Sea', 0, 0)
        self.assertIsNone(self.client.get(f'/api/office/road/?start={start.id}&end={sea.id}').data['distance'])
        self.assertEqual(self.client.get('/api/office/road/?start=x').status_code, 400)


class StopTests(SimpleTestCase):
    """The real file of stops, beside real roads."""
    nairobi, mombasa = Point(36.82, -1.29), Point(39.66, -4.04)

    def test_the_file_is_sound(self):
        stops = all_stops()
        self.assertGreater(len(stops.lngs), 500_000)
        self.assertEqual(len(stops.name_starts), len(stops.lngs) + 1)
        self.assertEqual(stops.name_starts[-1], len(stops.names))
        self.assertTrue(all(one <= other for one, other in zip(stops.cells, stops.cells[1:])))  # or the search misses some
        self.assertEqual(set(stops.kinds), set(range(len(KINDS))))

    def test_stops_come_in_the_order_a_truck_passes_them(self):
        stops, road = find_stops(self.nairobi, self.mombasa), find_road(self.nairobi, self.mombasa)
        places = [stop['at'] for stop in stops]
        self.assertEqual(places, sorted(places))
        self.assertTrue(0 <= places[0] and places[-1] <= road['metres'])
        self.assertGreater(sum(stop['kind'] == 'fuel' for stop in stops), 20)
        self.assertLessEqual(max(stop['off'] for stop in stops), 2500)
        back = find_stops(self.mombasa, self.nairobi)
        self.assertAlmostEqual(back[0]['at'] + max(places), road['metres'], delta=10_000)

    def test_a_long_road_does_not_send_thousands(self):
        self.assertLess(len(find_stops(Point(-118.24, 34.05), Point(-74, 40.7))), 1200)
        self.assertEqual(find_stops(Point(-0.13, 51.5), Point(0, 0)), [])  # no road
        self.assertEqual(along({'points': [[0, -30], [0, -30.1]], 'metres': 11_000}), [])  # the sea

    def test_a_view_is_thinned_out(self):
        city = in_view(-0.6, 51.2, 0.4, 51.8)
        self.assertTrue(50 < len(city) <= 19 * 19)
        self.assertTrue(all(-0.6 <= stop['lng'] <= 0.4 and 51.2 <= stop['lat'] <= 51.8 for stop in city))

    def test_the_edges_of_the_world(self):
        self.assertEqual(cell_of(180, 0), cell_of(179.95, 0))
        for view in ((179, -20, 180, -15), (-180, 65, -175, 70), (0, 85, 5, 90), (-1, 0, -1, 0)):
            in_view(*view)


class MapServiceTests(LoggedInTestCase):
    def setUp(self):
        cache.clear()
        self.kenya = make_country()
        self.me = make_driver('me')
        self.trip = make_trip(self.me)
        self.log_in(self.me.user)

    def test_the_stops_of_a_trip(self):
        data = self.client.get(f'/api/trips/{self.trip.id}/stops/').data
        self.assertEqual(data['unit'], 'km')
        self.assertGreater(len(data['stops']), 20)
        self.assertTrue(all(0 <= stop['at'] < 520 for stop in data['stops']))
        self.log_in(make_driver('stranger').user)
        self.assertEqual(self.client.get(f'/api/trips/{self.trip.id}/stops/').status_code, 404)

    def test_a_view_of_the_map(self):
        good = {'west': 36.6, 'east': 37.1, 'south': -1.5, 'north': -1.1}
        self.assertGreater(len(self.client.get('/api/map/stops/', good).data), 20)
        for wrong in ({'east': 60}, {'west': 38}, {'north': 'nan'}, {'south': 'x'}, {'west': -181}):
            self.assertEqual(self.client.get('/api/map/stops/', {**good, **wrong}).status_code, 400, wrong)
        self.client.credentials()
        self.assertEqual(self.client.get('/api/map/stops/', good).status_code, 401)

    def test_towns_say_where_they_are(self):
        make_town(self.kenya, 'Voi', -3.39, 38.57)
        self.assertEqual([(town['lat'], town['lng']) for town in self.client.get('/api/map/towns/?q=Voi').data], [(-3.39, 38.57)])

    @override_settings(TOMTOM_KEY='')
    def test_no_traffic_without_a_key(self):
        self.assertFalse(self.client.get('/api/map/').data['has_traffic'])
        self.assertEqual(self.client.get('/api/map/traffic/5/18/16.png').status_code, 404)

    @override_settings(TOMTOM_KEY='secret-key', TRAFFIC_DAILY_LIMIT=2)
    def test_traffic_is_shared_limited_and_never_shows_the_key(self):
        self.assertTrue(self.client.get('/api/map/').data['has_traffic'])
        with patch.object(traffic, 'fetch', return_value=b'png') as fetch:
            answers = [self.client.get('/api/map/traffic/5/18/16.png') for _ in range(3)]
            self.assertEqual((fetch.call_count, answers[2].content, answers[2]['Content-Type']), (1, b'png', 'image/png'))
            self.assertIn('/5/18/16.png?key=secret-key', fetch.call_args.args[0])
            self.assertEqual(self.client.get('/api/map/traffic/2/4/0.png').status_code, 404)  # outside the world
            fetch.side_effect = OSError('secret-key')
            broken = self.client.get('/api/map/traffic/5/18/17.png')
            self.assertEqual(broken.status_code, 503)
            self.assertNotIn('secret-key', str(broken.data))
            fetch.side_effect = None
            self.assertEqual(self.client.get('/api/map/traffic/5/18/18.png').status_code, 503)  # used up for today
            self.assertEqual(fetch.call_count, 2)
        self.client.credentials()
        self.assertEqual(self.client.get('/api/map/traffic/5/18/16.png').status_code, 401)


class NoSignalTests(LoggedInTestCase):
    """What a phone kept while it had no signal, and sent later."""
    def setUp(self):
        self.me = make_driver('me')
        self.trip = make_trip(self.me)
        self.log_in(self.me.user)

    def send(self, kind, seconds_ago, **data):
        return self.client.post(f'/api/trips/{self.trip.id}/steps/', {'kind': kind, 'seconds_ago': seconds_ago, **data}, format='json')

    def test_a_late_step_keeps_the_time_it_happened(self):
        step = self.send('arrived_pickup', 7200).data['steps'][0]
        self.assertAlmostEqual((timezone.now() - step['happened_at']).total_seconds(), 7200, delta=120)
        self.assertIsNotNone(step['sent_at'])
        self.assertIsNone(self.send('loaded', 5).data['steps'][1]['sent_at'])  # only a slow connection

    def test_steps_stay_in_order_and_are_never_doubled(self):
        self.send('arrived_pickup', 600)
        first = TripStep.objects.get().happened_at
        self.assertEqual(self.send('loaded', 9000).data['steps'][1]['happened_at'], first)
        self.assertEqual(self.send('arrived_pickup', 60).status_code, 200)  # the first answer was lost on the way
        self.assertEqual(TripStep.objects.count(), 2)
        self.assertEqual(TripStep.objects.first().happened_at, first)

    def test_impossible_times_are_refused(self):
        for wrong in (-5, 15 * 24 * 3600, 'x'):
            self.assertEqual(self.send('arrived_pickup', wrong).status_code, 400)

    def test_late_duty_counts_from_when_it_happened(self):
        Trips.objects.update(vehicle=make_vehicle(make_country('US', 'United States')))
        url = f'/api/trips/{self.trip.id}/duty/'
        press = lambda status, ago: self.client.post(url, {'status': status, 'seconds_ago': ago}, format='json')
        press('driving', 7200)
        log = press('on_duty', 3600).data
        self.assertAlmostEqual(log['hours']['limits'][0]['limit_minutes'] - log['hours']['limits'][0]['left_minutes'], 60, delta=1)
        self.assertIsNotNone(log['people'][0]['changes'][0]['sent_at'])
        self.assertEqual(press('on_duty', 3600).status_code, 201)  # sent again, because the answer got lost
        self.assertEqual(DutyChange.objects.count(), 2)
        self.assertEqual(press('off_duty', 5000).status_code, 400)  # before the last one, so it would rewrite the log
        self.assertEqual(press('on_duty', 0).status_code, 400)
        self.assertEqual(DutyChange.objects.count(), 2)

    def test_late_fuel_and_expenses_are_saved_once(self):
        kenya = make_country()
        Country.objects.filter(id=kenya.id).update(currency='KES')
        Trips.objects.update(vehicle=make_vehicle(kenya))
        fuel = {'volume': '100', 'odometer': 5000, 'cost': '900', 'currency': 'KES', 'full_tank': True}
        toll = {'kind': 'toll', 'amount': '50', 'currency': 'KES'}
        for path, data, model, time in (('fuel', fuel, FillUp, 'filled_at'), ('expenses', toll, Expense, 'spent_at')):
            with self.subTest(path=path):
                url = f'/api/trips/{self.trip.id}/{path}/'
                first = self.client.post(url, {**data, 'phone_key': 'a', 'seconds_ago': 7200}, format='json')
                self.assertEqual(first.status_code, 201, first.data)
                self.assertLess(self.client.post(url, {**data, 'phone_key': 'a', 'seconds_ago': 7300}, format='json').status_code, 300)
                saved = model.objects.get()
                self.assertAlmostEqual((timezone.now() - getattr(saved, time)).total_seconds(), 7200, delta=120)
                self.assertIsNotNone(saved.sent_at)
        # Two tolls can really be the same, so another key is another toll
        self.client.post(f'/api/trips/{self.trip.id}/expenses/', {**toll, 'phone_key': 'b'}, format='json')
        self.assertEqual(Expense.objects.count(), 2)
        self.assertIsNone(Expense.objects.last().sent_at)

    def test_a_late_border(self):
        kenya, uganda = make_country(), make_country('UG', 'Uganda', 'UGX')
        make_town(kenya, 'Nairobi', -1.29, 36.82), make_town(uganda, 'Kampala', 0.32, 32.58)
        Trips.objects.update(drop_off_location=Point(32.58, 0.32))
        url = f'/api/trips/{self.trip.id}/border/'
        self.client.post(url, {'position': 0, 'moment': 'arrived', 'seconds_ago': 18000}, format='json')
        crossing = self.client.post(url, {'position': 0, 'moment': 'left', 'seconds_ago': 3600}, format='json').data['crossings'][0]
        self.assertEqual((crossing['minutes'], crossing['was_late']), (240, True))


class DutyLogTests(LoggedInTestCase):
    def setUp(self):
        self.me, self.mate = make_driver('me'), make_driver('mate')
        self.trip = make_trip(
            self.me, co_driver=self.mate, vehicle=make_vehicle(make_country('US', 'United States')),
        )
        self.url = f'/api/trips/{self.trip.id}/duty/'
        self.log_in(self.me.user)

    def press(self, status, **extra):
        return self.client.post(self.url, {'status': status, **extra}, format='json')

    def test_needs_to_be_on_the_trip(self):
        self.client.credentials()
        self.assertEqual(self.press('driving').status_code, 401)
        self.log_in(make_driver('stranger').user)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.press('driving').status_code, 404)
        self.assertFalse(DutyChange.objects.exists())

    def test_records_who_what_when_and_where(self):
        City.objects.create(
            name='Austin', country=self.trip.vehicle.registration_country, location=Point(-97.74, 30.27), population=1,
        )
        # Extra fields must not let a driver change the time or write for someone else
        response = self.press('driving', lat=30.3, lng=-97.7, driver=self.mate.id, started_at='2020-01-01T00:00:00Z')
        self.assertEqual(response.status_code, 201)
        change = DutyChange.objects.get()
        self.assertEqual((change.driver, change.trip, change.place), (self.me, self.trip, 'Austin'))
        self.assertLess(timezone.now() - change.started_at, timedelta(minutes=1))
        self.assertEqual(response.data['my_status'], 'driving')
        self.assertEqual(response.data['hours']['rules'], 'USA')

    def test_each_change_ends_when_that_drivers_next_one_starts(self):
        self.press('driving')
        self.log_in(self.mate.user)
        self.press('sleeper')
        self.log_in(self.me.user)
        people = self.press('off_duty').json()['people']
        self.assertEqual([(p['is_me'], [c['status'] for c in p['changes']]) for p in people],
                         [(True, ['driving', 'off_duty']), (False, ['sleeper'])])
        driving, off_duty = people[0]['changes']
        self.assertEqual(driving['ended_at'], off_duty['started_at'])
        self.assertIsNone(off_duty['ended_at'])
        self.assertIsNone(people[1]['changes'][0]['ended_at'])

    def test_a_change_on_another_trip_ends_this_one(self):
        self.press('driving')
        other = make_trip(self.me)
        self.client.post(f'/api/trips/{other.id}/duty/', {'status': 'driving'}, format='json')
        data = self.client.get(self.url).json()
        self.assertIsNotNone(data['people'][0]['changes'][0]['ended_at'])
        self.assertIsNone(data['my_status'])

    def test_rejects_bad_or_repeated_changes(self):
        self.press('driving')
        for status, extra in (
            ('driving', {}), ('flying', {}), ('off_duty', {'lat': 95, 'lng': 0}), ('off_duty', {'lat': 1}),
            ('off_duty', {'lat': 'nan', 'lng': 0}),
        ):
            with self.subTest(status=status, extra=extra):
                self.assertEqual(self.press(status, **extra).status_code, 400)
        self.assertEqual(DutyChange.objects.count(), 1)

    def test_a_closed_trip_can_be_read_but_not_changed(self):
        self.press('driving')
        self.trip.status = 'completed'
        self.trip.save()
        self.assertEqual(self.press('off_duty').status_code, 400)
        data = self.client.get(self.url).json()
        self.assertFalse(data['can_change'])
        self.assertIsNone(data['hours'])
        self.assertEqual(len(data['people'][0]['changes']), 1)

    def test_no_hours_for_a_country_without_rules_or_a_trip_without_a_truck(self):
        self.trip.vehicle = make_vehicle(make_country('UG', 'Uganda'))
        self.trip.save()
        data = self.client.get(self.url).json()
        self.assertEqual((data['country'], data['hours']), ('Uganda', None))
        self.trip.vehicle = None
        self.trip.save()
        self.assertIsNone(self.client.get(self.url).json()['country'])

    def test_driving_that_began_before_the_history_still_counts(self):
        DutyChange.objects.create(
            driver=self.me, status='driving', started_at=timezone.now() - timedelta(days=20))
        self.assertEqual(self.client.get(self.url).data['hours']['driving_left_minutes'], 0)

    def test_deleting_a_trip_keeps_the_hours_worked(self):
        self.press('driving')
        self.trip.delete()
        self.assertEqual(self.me.duty_changes.count(), 1)


class HoursRulesTests(TestCase):
    now = datetime(2026, 12, 24, 12, tzinfo=dt_timezone.utc)  # a Thursday

    def left(self, rules, *log):
        """log is (status, hours), oldest first and ending now. Gives the hours left for each limit."""
        start, changes = self.now - timedelta(hours=sum(length for _, length in log)), []
        for status, length in log:
            changes.append(DutyChange(status=status, started_at=start))
            start += timedelta(hours=length)
        return [item['left_minutes'] / 60 for item in rules(make_periods(changes, self.now), self.now)]

    def test_everyone_starts_with_full_hours(self):
        self.assertEqual(self.left(usa), [11, 14, 8, 70])
        self.assertEqual(self.left(europe), [9, 13, 4.5, 56, 90])

    def test_usa_shift(self):
        self.assertEqual(self.left(usa, ('on_duty', 1), ('driving', 5)), [6, 8, 3, 64])
        # A 9-hour rest doesn't start a new shift, and the 14 hours keep running through it
        self.assertEqual(self.left(usa, ('driving', 4), ('off_duty', 9)), [7, 1, 8, 66])
        # 10 hours does, even when split between sleeper and off duty
        self.assertEqual(self.left(usa, ('driving', 4), ('sleeper', 7), ('off_duty', 3)), [11, 14, 8, 66])
        self.assertEqual(self.left(usa, ('driving', 4), ('off_duty', 10), ('driving', 1)), [10, 13, 7, 65])

    def test_usa_break_can_be_on_duty_but_must_be_30_minutes_in_a_row(self):
        self.assertEqual(self.left(usa, ('driving', 5), ('on_duty', 0.5), ('driving', 1))[2], 7)
        self.assertEqual(
            self.left(usa, ('driving', 5), ('off_duty', 0.25), ('driving', 1), ('off_duty', 0.25))[2], 2)

    def test_usa_eight_days_and_34_hour_restart(self):
        week = [('on_duty', 10), ('off_duty', 14)] * 6
        self.assertEqual(self.left(usa, *week)[3], 10)
        self.assertEqual(self.left(usa, *week, ('off_duty', 20))[3], 70)  # 14 + 20 hours of rest
        self.assertEqual(self.left(usa, ('on_duty', 40), ('off_duty', 14), *week)[3], 0)  # never below zero

    def test_europe_day_and_break(self):
        self.assertEqual(self.left(europe, ('on_duty', 1), ('driving', 4)), [5, 8, 0.5, 52, 86])
        # Other work isn't a break in Europe, but 45 minutes of rest is
        self.assertEqual(self.left(europe, ('driving', 4), ('on_duty', 1))[2], 0.5)
        self.assertEqual(self.left(europe, ('driving', 4), ('off_duty', 0.75))[2], 4.5)
        self.assertEqual(self.left(europe, ('driving', 4), ('off_duty', 10))[:2], [5, 0])
        self.assertEqual(self.left(europe, ('driving', 4), ('off_duty', 11))[:2], [9, 13])

    def test_europe_weeks_start_on_monday(self):
        # 84 hours ago is the start of Monday, so the first 8 hours belong to last week
        self.assertEqual(self.left(europe, ('driving', 8), ('off_duty', 20), ('driving', 6), ('off_duty', 58))[3:], [50, 76])

    def test_kenya(self):
        self.assertEqual(self.left(kenya), [8, 4])
        # Driving more than 24 hours ago no longer counts
        self.assertEqual(self.left(kenya, ('driving', 6), ('off_duty', 21), ('driving', 1)), [5, 3])
        self.assertEqual(self.left(kenya, ('driving', 3), ('off_duty', 0.5), ('driving', 1)), [4, 0])
        self.assertEqual(self.left(kenya, ('driving', 3), ('on_duty', 1)), [5, 1])
        self.assertEqual(self.left(kenya, ('driving', 3), ('off_duty', 1)), [5, 4])

    def test_which_rules_a_country_uses(self):
        self.assertEqual(
            [rules_for(code)[0] for code in ('US', 'DE', 'GB', 'KE', 'UG')],
            ['USA', 'Europe', 'Europe', 'Kenya', None],
        )


class FuelTests(LoggedInTestCase):
    def setUp(self):
        self.me, self.kenya = make_driver('me'), make_country()
        self.truck = make_vehicle(self.kenya)
        self.trip = make_trip(self.me, vehicle=self.truck)
        self.log_in(self.me.user)

    def add(self, volume=100, odometer=1000, trip=None, **extra):
        data = {'volume': volume, 'odometer': odometer, 'cost': '18000.50', 'currency': 'KES', 'full_tank': True}
        return self.client.post(self.url(trip), {**data, **extra}, format='json')

    def url(self, trip=None):
        return f'/api/trips/{(trip or self.trip).id}/fuel/'

    def test_needs_to_be_on_the_trip(self):
        self.log_in(make_driver('stranger').user)
        self.assertEqual(self.client.get(self.url()).status_code, 404)
        self.assertEqual(self.add().status_code, 404)
        self.client.credentials()
        self.assertEqual(self.add().status_code, 401)
        self.assertFalse(FillUp.objects.exists())

    def test_adds_a_fill_up(self):
        response = self.add(volume='150.25', lat=-1, lng=36, litres=1, vehicle=99)
        self.assertEqual(response.status_code, 201)
        saved = FillUp.objects.get()
        self.assertEqual((saved.vehicle, saved.driver, float(saved.litres)), (self.truck, self.me, 150.25))
        data = response.json()
        self.assertEqual(data['units'], {'volume': 'litres', 'distance': 'km'})
        self.assertEqual((data['total_volume'], data['last_odometer']), (150.25, 1000))
        self.assertEqual((data['fill_ups'][0]['cost'], data['fill_ups'][0]['added_by']), ('18000.50', 'Asha'))
        self.assertIsNone(data['consumption'])

    def test_consumption_is_measured_between_full_tanks(self):
        self.add(200, 1000)
        self.add(50, 1300, full_tank=False)
        self.assertIsNone(self.client.get(self.url()).data['consumption'])
        data = self.add(100, 1500).data  # 150 litres in 500 km. The first 200 were used before.
        self.assertEqual(data['consumption'], {'value': 30.0, 'unit': 'litres per 100 km', 'distance': 500})
        # Fuel after the last full tank hasn't been measured yet
        self.assertEqual(self.add(80, 1600, full_tank=False).data['consumption']['value'], 30.0)

    def test_consumption_starts_from_the_last_full_tank_of_an_earlier_trip(self):
        self.add(200, 1000)
        new_trip = make_trip(self.me, vehicle=self.truck)
        data = self.add(120, 1400, trip=new_trip).data
        self.assertEqual((data['consumption']['value'], data['total_volume']), (30.0, 120))

    def test_american_trucks_use_gallons_and_miles(self):
        usa = make_country('US', 'United States', 'USD')
        trip = make_trip(self.me, vehicle=make_vehicle(usa))
        self.add(100, 1000, trip=trip, currency='USD')
        data = self.add('100.5', 1653, trip=trip, currency='USD').json()
        self.assertEqual(data['units'], {'volume': 'US gallons', 'distance': 'miles'})
        self.assertEqual([(f['volume'], f['odometer']) for f in data['fill_ups']], [(100, 1000), (100.5, 1653)])
        self.assertEqual(data['consumption'], {'value': 6.5, 'unit': 'miles per US gallon', 'distance': 653})
        self.assertAlmostEqual(float(FillUp.objects.first().litres), 378.541, places=3)

    def test_british_trucks_use_litres_and_miles(self):
        trip = make_trip(self.me, vehicle=make_vehicle(make_country('GB', 'United Kingdom', 'GBP')))
        self.add(100, 1000, trip=trip, currency='GBP')
        data = self.add('454.61', 1800, trip=trip, currency='GBP').json()
        self.assertEqual(data['units'], {'volume': 'litres', 'distance': 'miles'})
        self.assertEqual(data['consumption']['value'], 8.0)

    def test_currencies_are_never_added_together(self):
        make_country('UG', 'Uganda', 'UGX')
        self.add(100, 1000, cost=100)
        self.add(100, 1200, cost=50)
        data = self.add(100, 1500, cost=9000, currency='UGX').json()
        self.assertEqual([(t['currency'], float(t['cost'])) for t in data['total_costs']], [('KES', 150), ('UGX', 9000)])
        self.assertEqual(data['currency'], 'UGX')

    def test_rejects_mistakes(self):
        self.add(100, 1000)
        for field, changes in (
            ('odometer', {'odometer': 999}), ('odometer', {'odometer': -1}), ('volume', {'volume': 0}),
            ('volume', {'volume': 5000}), ('volume', {'volume': 'nan'}), ('cost', {'cost': -5}),
            ('currency', {'currency': 'XXX'}), ('detail', {}),  # {} is the same fill-up again
        ):
            with self.subTest(changes=changes):
                response = self.add(**{'odometer': 1000, **changes})
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.data)
        self.assertEqual(FillUp.objects.count(), 1)

    def test_closed_trips_and_trips_without_a_truck_cannot_get_fuel(self):
        self.add()
        self.trip.status = 'completed'
        self.trip.save()
        self.assertEqual(self.add(100, 2000).status_code, 400)
        self.assertFalse(self.client.get(self.url()).data['can_add'])
        no_truck = make_trip(self.me)
        self.assertEqual(self.add(trip=no_truck).status_code, 400)
        self.assertEqual(self.client.get(self.url(no_truck)).status_code, 200)
        self.assertEqual(FillUp.objects.count(), 1)


class TeamTests(LoggedInTestCase):
    url = '/api/team/'

    def setUp(self):
        self.owner, self.driver = make_member('boss'), make_driver('me')
        self.rival = make_member('rival', company=make_company('Rival'))
        self.log_in(self.owner)

    def member_url(self, user):
        return f'{self.url}{user.membership.id}/'

    def test_only_owners_can_use_it(self):
        _, token = Invite.make(company=make_company(), role='driver', name='X')
        invite = Invite.find(token)
        for user in (self.driver.user, make_member('office', 'dispatcher')):
            self.log_in(user)
            for method, url in (
                ('get', self.url), ('post', f'{self.url}invites/'),
                ('delete', f'{self.url}invites/{invite.id}/'), ('patch', self.member_url(self.owner)),
            ):
                with self.subTest(role=user.membership.role, method=method):
                    self.assertEqual(getattr(self.client, method)(url, {}, format='json').status_code, 403)

    def test_shows_only_my_company(self):
        Invite.make(company=self.rival.membership.company, role='driver', name='Rival driver')
        data = self.client.get(self.url).data
        self.assertEqual(data['company'], 'Test Haulage')
        self.assertEqual({member['username'] for member in data['members']}, {'boss', 'me'})
        self.assertEqual(data['invites'], [])

    def test_invites_someone_into_my_own_company(self):
        response = self.client.post(f'{self.url}invites/', {
            'name': 'Brian', 'role': 'driver', 'company': self.rival.membership.company_id,
        }, format='json')
        self.assertEqual(response.status_code, 201)
        invite = Invite.find(response.data['token'])
        self.assertEqual((invite.company, invite.role), (make_company(), 'driver'))
        self.assertNotIn(response.data['token'], str(self.client.get(self.url).data))
        self.assertEqual(self.client.delete(f'{self.url}invites/{invite.id}/').status_code, 204)
        self.assertIsNone(Invite.find(response.data['token']))

    def test_rejects_an_unknown_role(self):
        response = self.client.post(f'{self.url}invites/', {'name': 'B', 'role': 'admin'}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_removing_someone_logs_them_out_and_keeps_their_records(self):
        make_trip(self.driver)
        self.log_in(self.driver.user)
        old_login = self.client._credentials
        self.log_in(self.owner)
        self.assertFalse(self.client.patch(self.member_url(self.driver.user), {'is_active': False}).data['is_active'])
        self.assertEqual(Trips.objects.count(), 1)
        self.client.credentials(**old_login)
        self.assertEqual(self.client.get('/api/trips/').status_code, 401)
        self.client.credentials()
        details = {'username': 'me', 'password': PASSWORD}
        self.assertEqual(self.client.post('/api/Login/', details).status_code, 400)

        self.log_in(self.owner)
        self.client.patch(self.member_url(self.driver.user), {'is_active': True})
        self.client.credentials()
        self.assertEqual(self.client.post('/api/Login/', details).status_code, 200)

    def test_cannot_remove_myself_or_a_platform_administrator(self):
        platform = make_member('platform')
        platform.is_superuser = True
        platform.save()
        for user in (self.owner, platform):
            self.assertEqual(self.client.patch(self.member_url(user), {'is_active': False}).status_code, 400)
            user.refresh_from_db()
            self.assertTrue(user.is_active)


class CompanySeparationTests(LoggedInTestCase):
    """Two companies with the same kinds of data. Nobody may reach across, whatever their role."""

    def setUp(self):
        self.theirs = make_company('Rival')
        self.their_driver = make_driver('rival', self.theirs)
        self.their_truck = make_vehicle(make_country(), company=self.theirs)
        self.their_trip = make_trip(self.their_driver, vehicle=self.their_truck)
        _, self.their_invite = Invite.make(company=self.theirs, role='driver', name='X')
        self.people = [make_member('boss'), make_member('office', 'dispatcher'), make_driver('me').user]

    def test_every_address_hides_the_other_company(self):
        trip, member = self.their_trip.id, self.their_driver.user.membership.id
        invite = Invite.find(self.their_invite).id
        their_client = Client.objects.create(company=self.theirs, company_name='Theirs')
        their_expense = Expense.objects.create(trip=self.their_trip, kind='toll', amount=5, currency='KES')
        their_invoice = Invoice.objects.create(
            company=self.theirs, trip=self.their_trip, number=1, due_on=timezone.localdate() - timedelta(days=1),
            client_name='Theirs', description='Theirs', currency='KES', price=9,
        )
        Trips.objects.filter(id=trip).update(status='completed', drop_off_time=timezone.now(), price=9, price_currency='KES')
        asked = LoadRequest.objects.create(
            company=self.theirs, company_name='Theirs', pickup_name='A', drop_off_name='B', pickup_date=timezone.localdate(), cargo='x')
        theirs = Suggestion.objects.create(company=self.theirs, key='x', title='Theirs', reason='Theirs', action='check')
        attempts = [
            ('post', f'/api/agent/{theirs.id}/'),
            ('get', f'/api/office/trips/{trip}/share/'),
            ('post', f'/api/office/trips/{trip}/share/'), ('delete', f'/api/office/trips/{trip}/share/'),
            ('get', f'/api/office/requests/{asked.id}/'), ('post', f'/api/office/requests/{asked.id}/accept/'),
            ('post', f'/api/office/requests/{asked.id}/decline/'),
            ('get', f'/api/trips/{trip}/'), ('get', f'/api/trips/{trip}/duty/'), ('get', f'/api/trips/{trip}/fuel/'),
            ('get', f'/api/trips/{trip}/steps/'), ('post', f'/api/trips/{trip}/steps/'),
            ('get', f'/api/trips/{trip}/route/'), ('get', f'/api/trips/{trip}/stops/'), ('get', f'/api/trips/{trip}/border/'), ('post', f'/api/trips/{trip}/border/'),
            ('put', f'/api/office/trips/{trip}/border/route/'), ('post', f'/api/office/trips/{trip}/border/papers/'),
            ('get', f'/api/trips/{trip}/expenses/'), ('post', f'/api/trips/{trip}/expenses/'),
            ('delete', f'/api/trips/{trip}/expenses/{their_expense.id}/'),
            ('get', f'/api/trips/{trip}/money/'), ('patch', f'/api/trips/{trip}/money/'), ('post', f'/api/trips/{trip}/invoice/'),
            ('get', f'/api/statements/{their_client.id}/2026-01/'), ('post', f'/api/statements/{their_client.id}/2026-01/'),
            ('get', f'/api/invoices/{their_invoice.id}/'), ('patch', f'/api/invoices/{their_invoice.id}/'),
            ('post', f'/api/trips/{trip}/duty/'), ('post', f'/api/trips/{trip}/fuel/'),
            ('get', f'/api/office/trips/{trip}/'), ('patch', f'/api/office/trips/{trip}/'),
            ('patch', f'/api/office/vehicles/{self.their_truck.id}/'),
            ('post', f'/api/office/vehicles/{self.their_truck.id}/check/'),
            ('patch', f'/api/office/drivers/{self.their_driver.id}/'),
            ('patch', f'/api/office/clients/{their_client.id}/'),
            ('patch', f'/api/team/{member}/'), ('delete', f'/api/team/invites/{invite}/'),
        ]
        for user in self.people:
            self.log_in(user)
            self.assertEqual(self.client.get('/api/trips/').data, [])
            self.assertEqual(self.client.get('/api/notifications/').data['total'], 0)
            for name in ('vehicles', 'clients', 'drivers', 'trips', 'overview'):
                data = self.client.get(f'/api/office/{name}/').data
                self.assertNotRegex(str(data), 'rival|KDA|Theirs')
            if user.membership.is_office:
                self.assertEqual(self.client.get('/api/agent/').data['suggestions'], [])
                self.assertEqual(self.client.get('/api/office/requests/').data['requests'], [])
                self.assertEqual(self.client.get('/api/agent/?show=history').data['suggestions'], [])
            if user.membership.is_owner:
                self.assertEqual(self.client.get('/api/invoices/').data['invoices'], [])
                money = self.client.get('/api/money/').data
                self.assertEqual((money['counted'], money['owed']), (0, []))
            for method, url in attempts:
                with self.subTest(role=user.membership.role, method=method, url=url):
                    response = getattr(self.client, method)(url, {'status': 'driving', 'is_active': False}, format='json')
                    self.assertIn(response.status_code, (403, 404))
        self.assertFalse(DutyChange.objects.exists())
        self.assertFalse(TripStep.objects.exists())
        self.assertEqual((Expense.objects.count(), Invoice.objects.count()), (1, 1))
        self.their_driver.user.refresh_from_db()
        self.assertTrue(self.their_driver.user.is_active)
        self.assertIsNotNone(Invite.find(self.their_invite))

    def test_a_driver_named_on_another_companys_trip_by_mistake_still_cannot_open_it(self):
        me = self.people[2]
        Trips.objects.filter(id=self.their_trip.id).update(co_driver=me.driver)
        self.log_in(me)
        self.assertEqual(self.client.get('/api/trips/').data, [])
        self.assertEqual(self.client.get(f'/api/trips/{self.their_trip.id}/').status_code, 404)

    def test_a_trip_cannot_mix_companies(self):
        mine = make_trip(self.people[2].driver)
        for field, value in (
            ('co_driver', self.their_driver), ('vehicle', self.their_truck),
            ('client', Client.objects.create(company=self.theirs, company_name='Theirs')),
        ):
            with self.subTest(field=field):
                trip = Trips.objects.get(id=mine.id)
                setattr(trip, field, value)
                with self.assertRaises(ValidationError) as caught:
                    trip.full_clean()
                self.assertIn(field, caught.exception.message_dict)

    def test_two_companies_can_own_the_same_registration(self):
        make_vehicle(self.their_truck.registration_country)
        self.assertEqual(Vehicle.objects.count(), 2)


class OfficeTests(LoggedInTestCase):
    def setUp(self):
        self.kenya = make_country()
        self.company = make_company()
        self.driver = make_driver('me')
        self.log_in(make_member('office', 'dispatcher'))

    def send(self, method, page, **data):
        return getattr(self.client, method)(f'/api/office/{page}/', data, format='json')

    def test_drivers_and_visitors_cannot_use_it(self):
        trip = make_trip(self.driver)
        attempts = [('get', name) for name in ('vehicles', 'clients', 'drivers', 'trips', 'towns', 'overview', 'units')]
        attempts += [('post', name) for name in ('vehicles', 'clients', 'trips')]
        attempts += [('patch', f'drivers/{self.driver.id}'), ('get', f'trips/{trip.id}'), ('patch', f'trips/{trip.id}')]
        for user, code in ((self.driver.user, 403), (None, 401)):
            self.log_in(user) if user else self.client.credentials()
            for method, page in attempts:
                with self.subTest(user=user, method=method, page=page):
                    self.assertEqual(self.send(method, page).status_code, code)

    # Trucks

    truck = dict(registration_number='kdb  1a', registration_country='KE', make='MAN', model='TGX', vehicle_type='rigid')

    def test_adds_and_edits_a_truck(self):
        rival = make_company('Rival')
        response = self.send('post', 'vehicles', **self.truck, company=rival.id, insurance_expiry='2020-01-01')
        self.assertEqual(response.status_code, 201)
        truck = Vehicle.objects.get()
        self.assertEqual((truck.company, truck.registration_number), (self.company, 'KDB 1A'))
        self.assertEqual(response.data['expiries']['insurance_expiry']['status'], 'expired')
        self.assertIsNone(response.data['expiries']['inspection_expiry'])
        response = self.send('patch', f'vehicles/{truck.id}', insurance_expiry=None, year=2020)
        self.assertEqual((response.data['insurance_expiry'], response.data['year']), (None, 2020))

    def test_refuses_the_same_truck_twice_and_bad_details(self):
        self.send('post', 'vehicles', **self.truck)
        self.assertIn('registration_number', self.send('post', 'vehicles', **self.truck).data)
        other = self.send('post', 'vehicles', **{**self.truck, 'registration_number': 'KDC 2'}).data['id']
        self.assertIn('registration_number', self.send('patch', f'vehicles/{other}', registration_number='KDB 1a').data)
        for field, value in (('year', 1800), ('capacity_kg', -1), ('registration_country', 'XX'), ('vehicle_type', 'boat')):
            with self.subTest(field=field):
                self.assertIn(field, self.send('post', 'vehicles', **{**self.truck, field: value}).data)
        self.assertEqual(Vehicle.objects.count(), 2)

    def test_the_truck_whose_papers_run_out_first_is_first(self):
        today = timezone.localdate()
        make_vehicle(self.kenya, registration_number='NONE')
        make_vehicle(self.kenya, registration_number='LATER', registration_expiry=today + timedelta(days=90))
        make_vehicle(
            self.kenya, registration_number='EXPIRED',
            registration_expiry=today + timedelta(days=900), inspection_expiry=today - timedelta(days=1),
        )
        numbers = [truck['registration_number'] for truck in self.send('get', 'vehicles').data]
        self.assertEqual(numbers, ['EXPIRED', 'LATER', 'NONE'])

    # Official register checks. The register is always pretend here, so tests need no internet.

    def dutch_truck(self, **fields):
        return make_vehicle(make_country('NL', 'Netherlands', 'EUR'), registration_number='12-abc-3', **fields)

    def check(self, truck, answer=None, error=None):
        with patch('myapp.compliance.urlopen', side_effect=error) as opened:
            opened.return_value.__enter__.return_value = io.StringIO(answer or '')
            response = self.send('post', f'vehicles/{truck.id}/check')
        self.asked = opened.call_args and opened.call_args.args[0]
        return response

    rdw = json.dumps([{
        'kenteken': '12ABC3', 'merk': 'SCANIA', 'handelsbenaming': 'S650', 'vervaldatum_apk': '20200517',
        'vervaldatum_tachograaf': '20990820', 'wam_verzekerd': 'Nee', 'export_indicator': 'Nee',
    }])

    def test_a_check_saves_the_answer_without_changing_the_truck(self):
        truck = self.dutch_truck(inspection_expiry='2030-01-01')
        response = self.check(truck, self.rdw)
        self.assertEqual(response.status_code, 201)
        # Only the registration number leaves the app
        self.assertEqual(self.asked, 'https://opendata.rdw.nl/resource/m9d7-ebf2.json?kenteken=12ABC3')
        check = response.data['last_check']
        self.assertEqual((check['found'], check['truck'], check['insured'], check['exported']), (True, 'SCANIA S650', False, False))
        self.assertEqual(check['expiries']['inspection_expiry'], {'date': '2020-05-17', 'status': 'expired'})
        self.assertEqual(check['expiries']['tachograph_expiry']['status'], 'valid')
        self.assertEqual(response.data['inspection_expiry'], '2030-01-01')
        self.assertEqual(truck.checks.get().checked_by.username, 'office')

    def test_the_list_shows_the_latest_check_until_the_number_changes(self):
        truck = self.dutch_truck()
        self.check(truck, self.rdw)
        self.check(truck, '[]')
        for number in ('A', 'B', 'C'):
            make_vehicle(truck.registration_country, registration_number=number, inspection_expiry='2030-01-01')
        # The login, role, company, trucks, and one for all their checks: never one for each truck
        with self.assertNumQueries(5):
            listed = self.send('get', 'vehicles').data[-1]
        self.assertEqual((listed['can_check'], listed['last_check']['found']), (True, False))
        self.assertEqual(truck.checks.count(), 2)
        self.assertIsNone(self.send('patch', f'vehicles/{truck.id}', registration_number='99-ZZZ-9').data['last_check'])

    def test_missing_details_stay_unknown(self):
        check = self.check(self.dutch_truck(), '[{"kenteken": "12ABC3", "wam_verzekerd": "N.v.t."}]').data['last_check']
        self.assertEqual((check['insured'], check['exported'], check['inspection_expiry']), (None, None, None))

    def test_a_register_problem_saves_nothing(self):
        truck = self.dutch_truck()
        busy = HTTPError('https://opendata.rdw.nl', 429, 'Too many', None, None)
        for answer, error in (
            (None, busy), (None, TimeoutError()), ('<html>', None), ('{"message": "x"}', None),
            ('[{"vervaldatum_apk": "soon"}]', None),
        ):
            with self.subTest(answer=answer, error=error):
                response = self.check(truck, answer, error)
                self.assertEqual(response.status_code, 503)
                self.assertIn('register', response.data['detail'])
        self.assertFalse(truck.checks.exists())

    def test_other_countries_cannot_be_checked_yet(self):
        response = self.check(make_vehicle(self.kenya))
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(self.asked)

    # Clients and drivers

    def test_adds_and_edits_a_client(self):
        client = self.send('post', 'clients', company_name='Tea Exports').data
        self.assertEqual(Client.objects.get().company, self.company)
        self.assertEqual(self.send('patch', f"clients/{client['id']}", phone='0711').data['phone'], '0711')
        self.assertIn('email', self.send('patch', f"clients/{client['id']}", email='nope').data)

    def test_edits_a_licence_but_never_the_name_email_or_account(self):
        response = self.send(
            'patch', f'drivers/{self.driver.id}', licence_number='DL-1', licence_country='KE',
            licence_expiry='2020-01-01', email='thief@example.com', firstname='X', user=None,
        )
        self.assertEqual(response.data['expiries']['licence_expiry']['status'], 'expired')
        self.driver.refresh_from_db()
        self.assertEqual((self.driver.licence_number, self.driver.licence_country), ('DL-1', self.kenya))
        self.assertEqual((self.driver.email, self.driver.firstname), ('me@example.com', 'Asha'))
        self.assertIsNotNone(self.driver.user)

    def test_lists_drivers_and_accounts_without_a_profile(self):
        make_member('newbie', 'driver')
        data = self.send('get', 'drivers').data
        self.assertEqual([driver['name'] for driver in data['drivers']], ['Asha Test'])
        self.assertEqual(data['without_profile'], ['newbie'])

    # Trips

    def trip_details(self, **changes):
        juja, embu = City.objects.filter(name='Juja').first(), City.objects.filter(name='Embu').first()
        return {**dict(
            pickup_town=(juja or make_town(self.kenya, 'Juja', -1.1, 37.02)).id,
            drop_off_town=(embu or make_town(self.kenya)).id,
            pickup_time='2030-01-01T06:00:00Z', drop_off_time='2030-01-01T14:00:00Z', driver=self.driver.id,
        ), **changes}

    def test_distance_uses_the_units_of_the_companys_country(self):
        for code, unit, miles in (('KE', 'km', 217.479), ('US', 'miles', 350), ('GB', 'miles', 350), (None, 'km', 217.479)):
            with self.subTest(code=code):
                self.company.country = self.kenya if code == 'KE' else code and make_country(code, code)
                self.company.save()
                self.assertEqual(self.send('get', 'units').data, {'distance': unit})
                response = self.send('post', 'trips', **self.trip_details(distance='350'))
                self.assertEqual(response.data['distance'], 350)
                trip = Trips.objects.get(id=response.data['id'])
                self.assertAlmostEqual(trip.estimated_distance_miles, miles, places=2)
                shown = self.client.get(f'/api/trips/{trip.id}/').data['distance']
                self.assertEqual(shown, {'value': 350, 'unit': unit})

    def test_saving_a_trip_again_keeps_its_exact_distance(self):
        trip = make_trip(self.driver, estimated_distance_miles=480)
        page = f'trips/{trip.id}'
        self.assertEqual(self.send('get', page).data['distance'], 772.5)
        for changes, miles in (({'distance': 772.5}, 480), ({'status': 'planned'}, 480), ({'distance': None}, None)):
            with self.subTest(changes=changes):
                self.assertEqual(self.send('patch', page, **changes).status_code, 200)
                trip.refresh_from_db()
                self.assertEqual(trip.estimated_distance_miles, miles)
        for bad in (0, -5, 'far', 'NaN', 1_000_000):
            self.assertIn('distance', self.send('patch', page, distance=bad).data)

    def test_creates_a_trip_the_driver_can_open(self):
        truck, client = make_vehicle(self.kenya), Client.objects.create(company=self.company, company_name='Tea')
        response = self.send('post', 'trips', **self.trip_details(
            vehicle=truck.id, client=client.id, cargo=[{'description': 'Tea chests', 'quantity': 40, 'weight_kg': 2000}],
        ))
        self.assertEqual(response.status_code, 201, response.data)
        self.log_in(self.driver.user)
        trip = self.client.get(f"/api/trips/{response.data['id']}/").data
        self.assertEqual((trip['pickup_location']['place'], trip['drop_off_location']['place']), ('Juja', 'Embu'))
        self.assertEqual((trip['status'], trip['current_location']['place']), ('planned', 'Juja'))
        self.assertEqual((trip['vehicle']['registration_number'], trip['client']['company_name']), ('KDA 123A', 'Tea'))
        self.assertEqual(trip['cargo'][0]['quantity'], 40)
        self.assertEqual(trip['warnings'], [])

    def test_editing_changes_only_what_is_sent(self):
        trip = make_trip(self.driver)
        Cargo.objects.create(trip=trip, description='Old')
        self.send('patch', f'trips/{trip.id}', status='in_progress')
        self.assertEqual(trip.cargo.count(), 1)
        self.send('patch', f'trips/{trip.id}', cargo=[{'description': 'New'}, {'description': 'Newer'}])
        self.assertEqual(sorted(trip.cargo.values_list('description', flat=True)), ['New', 'Newer'])
        # A trip on the road keeps its current location when the pickup is corrected
        self.send('patch', f'trips/{trip.id}', pickup_town=make_town(self.kenya).id)
        before = trip.current_location
        trip.refresh_from_db()
        self.assertEqual(trip.current_location, before)
        self.assertAlmostEqual(trip.pickup_location.y, -0.54)

    def test_refuses_bad_trips(self):
        rival = make_company('Rival')
        removed = make_driver('removed')
        User.objects.filter(id=removed.user_id).update(is_active=False)
        for field, value in (
            ('drop_off_time', '2030-01-01T06:00:00Z'), ('co_driver', self.driver.id), ('driver', removed.id),
            ('driver', make_driver('rival', rival).id), ('vehicle', make_vehicle(self.kenya, company=rival).id),
            ('client', Client.objects.create(company=rival, company_name='X').id), ('pickup_town', 0),
            ('status', 'lost'), ('cargo', [{'description': 'X', 'weight_kg': 'nan'}]), ('cargo', [{'quantity': 1}]),
        ):
            with self.subTest(field=field, value=value):
                response = self.send('post', 'trips', **self.trip_details(**{field: value}))
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.data)
        self.assertFalse(Trips.objects.exists())

    def test_lists_open_and_closed_trips_in_pages(self):
        with patch('myapp.office.TRIPS_PER_PAGE', 2):
            soonest = make_trip(self.driver, pickup_time=timezone.now() - timedelta(days=1))
            for status in ('in_progress', '', 'completed', 'cancelled'):
                make_trip(self.driver, status=status)
            first, second = (self.client.get(f'/api/office/trips/?page={page}') for page in (1, 2))
        self.assertEqual((len(first.data['trips']), first.data['more']), (2, True))
        self.assertEqual((len(second.data['trips']), second.data['more']), (1, False))
        self.assertEqual(first.data['trips'][0]['id'], soonest.id)
        closed = self.client.get('/api/office/trips/?show=closed&page=oops').data
        self.assertEqual({trip['status'] for trip in closed['trips']}, {'completed', 'cancelled'})

    def test_warns_about_papers_and_double_booking(self):
        truck = make_vehicle(self.kenya, insurance_expiry=timezone.localdate() - timedelta(days=1))
        trip, other = make_trip(self.driver, vehicle=truck), make_trip(self.driver, vehicle=truck)
        make_trip(self.driver, status='cancelled')
        make_trip(self.driver, pickup_time=timezone.now() + timedelta(days=2), drop_off_time=timezone.now() + timedelta(days=3))
        warnings = self.client.get(f'/api/trips/{trip.id}/').data['warnings']
        self.assertEqual(len(warnings), 3, warnings)
        self.assertIn("KDA 123A's insurance expires on", warnings[0])
        self.assertEqual(warnings[1:], [f'Asha Test is also on trip {other.id} at the same time.', f'KDA 123A is also on trip {other.id} at the same time.'])

    def test_the_office_sees_duty_and_fuel_but_cannot_add_to_them(self):
        trip = make_trip(self.driver, vehicle=make_vehicle(self.kenya))
        old = make_driver('old')
        DutyChange.objects.create(driver=old, trip=trip, status='driving')
        duty, fuel = f'/api/trips/{trip.id}/duty/', f'/api/trips/{trip.id}/fuel/'
        log = self.client.get(duty).data
        self.assertEqual((log['can_change'], log['hours'], log['my_status']), (False, None, None))
        self.assertEqual([person['id'] for person in log['people']], [self.driver.id, old.id])
        self.assertFalse(self.client.get(fuel).data['can_add'])
        for url in (duty, fuel):
            self.assertEqual(self.client.post(url, {'status': 'driving'}, format='json').status_code, 403)

    def test_the_home_page_shows_what_needs_attention(self):
        now, today = timezone.now(), timezone.localdate()
        late = make_trip(self.driver, status='in_progress', drop_off_time=now - timedelta(hours=1), pickup_time=now - timedelta(days=1))
        DutyChange.objects.create(
            driver=self.driver, trip=late, status='driving', location=Point(37.45, -0.54), place='Embu',
        )
        DutyChange.objects.create(driver=self.driver, trip=late, status='off_duty', started_at=now + timedelta(seconds=1))
        moving = make_trip(self.driver, status='in_progress')
        overdue = make_trip(self.driver, pickup_time=now - timedelta(hours=1))
        make_trip(self.driver, pickup_time=now + timedelta(days=8), drop_off_time=now + timedelta(days=9))
        make_trip(self.driver, status='completed')
        make_vehicle(self.kenya, insurance_expiry=today - timedelta(days=1), inspection_expiry=today + timedelta(days=31))
        Driver.objects.filter(id=self.driver.id).update(licence_expiry=today + timedelta(days=30))
        removed = make_driver('removed')
        User.objects.filter(id=removed.user_id).update(is_active=False)
        Driver.objects.filter(id=removed.id).update(licence_expiry=today)
        Driver.objects.create(
            company=self.company, firstname='No', lastname='Login', email='a@example.com', licence_expiry=today,
        )

        data = self.send('get', 'overview').data
        self.assertEqual([(trip['id'], trip['is_late']) for trip in data['on_road']], [(late.id, True), (moving.id, False)])
        self.assertEqual((data['on_road'][0]['last_seen']['place'], data['on_road'][0]['last_seen']['lat']), ('Embu', -0.54))
        self.assertIsNone(data['on_road'][1]['last_seen']['at'])
        self.assertEqual([(trip['id'], trip['is_late']) for trip in data['starting_soon']], [(overdue.id, True)])
        self.assertEqual(
            [(paper['name'], paper['document'], paper['expiry']['status']) for paper in data['papers']],
            [('KDA 123A', 'insurance', 'expired'), ('No Login', 'licence', 'expires_soon'), ('Asha Test', 'licence', 'expires_soon')],
        )
        self.assertEqual(data['counts'], {
            'on_road': 2, 'starting_soon': 1, 'papers': 3, 'late': 2, 'trucks': 1, 'ready': 0,
        })
        self.assertEqual(data['on_road'][0]['duty']['status'], 'off_duty')
        self.assertIsNone(data['on_road'][0]['duty']['driving_left_minutes'])  # no truck, so no country's rules
        self.assertEqual(data['setup'], {'truck': True, 'driver': True, 'client': False, 'trip': True})

    def test_the_yard_shows_what_each_truck_is_doing(self):
        today = timezone.localdate()
        busy = make_vehicle(self.kenya, registration_number='BUSY')
        make_vehicle(self.kenya, registration_number='READY')
        make_vehicle(self.kenya, registration_number='STUCK', insurance_expiry=today - timedelta(days=1))
        make_vehicle(self.kenya, registration_number='THEIRS', company=Company.objects.create(name='Rival'))
        trip = make_trip(self.driver, status='in_progress', vehicle=busy)
        DutyChange.objects.create(driver=self.driver, trip=trip, status='driving')
        data = self.send('get', 'overview').data
        self.assertEqual(
            [(bay['registration_number'], bay['trip_id'], bay['expired']) for bay in data['yard']],
            [('STUCK', None, ['insurance']), ('BUSY', trip.id, []), ('READY', None, [])],
        )
        self.assertEqual(data['counts']['ready'], 1)
        self.assertEqual(data['on_road'][0]['duty']['driving_left_minutes'], 239)  # the minute that has just begun

    def test_business_figures_are_for_owners_only(self):
        now, truck = timezone.now(), make_vehicle(self.kenya)
        make_trip(self.driver, status='completed', drop_off_time=now, estimated_distance_miles=100)
        make_trip(self.driver, status='completed', drop_off_time=now - timedelta(weeks=20), estimated_distance_miles=100)
        make_trip(self.driver, status='planned', drop_off_time=now)
        for days, cost, currency in ((1, 100, 'KES'), (2, 50, 'KES'), (40, 70, 'KES'), (3, 9, 'USD'), (90, 999, 'KES')):
            FillUp.objects.create(
                vehicle=truck, filled_at=now - timedelta(days=days), litres=10, odometer_km=100 - days, cost=cost, currency=currency,
            )
        self.log_in(make_member('owner2'))
        data = self.client.get('/api/office/overview/').data['business']
        self.assertEqual([week['trips'] for week in data['weeks']], [0] * 7 + [1])
        self.assertEqual((data['distance'], data['fuel']), ({'value': 161, 'unit': 'km'}, {'value': 30, 'unit': 'litres'}))
        self.assertEqual(
            [(line['currency'], line['this_month'], line['before']) for line in data['fuel_costs']],
            [('KES', 150, 70), ('USD', 9, 0)],
        )
        self.log_in(make_member('dispatcher2', 'dispatcher'))
        self.assertIsNone(self.client.get('/api/office/overview/').data['business'])

    def test_town_search_puts_my_country_then_the_biggest_first(self):
        self.company.country = self.kenya
        self.company.save()
        brazil = make_country('BR', 'Brazil')
        make_town(brazil, 'Embu das Artes', population=9000)
        make_town(brazil, 'Embu-Guaçu', population=7000)
        make_town(self.kenya)
        names = [town['name'] for town in self.client.get('/api/office/towns/?q=emb').data]
        self.assertEqual(names, ['Embu, Kenya', 'Embu das Artes, Brazil', 'Embu-Guaçu, Brazil'])
        self.assertEqual(self.client.get('/api/office/towns/?q=e').data, [])


class ComplianceTests(TestCase):
    def test_expiry_status(self):
        for days, status in ((-1, 'expired'), (0, 'expires_soon'), (30, 'expires_soon'), (31, 'valid')):
            with self.subTest(days=days):
                expiry = timezone.localdate() + timezone.timedelta(days=days)
                self.assertEqual(ExpiryField().to_representation(expiry)['status'], status)

    def test_registration_is_unique_within_a_country_only(self):
        kenya = make_country()
        make_vehicle(kenya)
        make_vehicle(make_country('UG', 'Uganda'))
        with self.assertRaises(IntegrityError):
            make_vehicle(kenya, registration_number=' kda  123a')

    def test_a_vehicle_with_trips_cannot_be_deleted(self):
        vehicle = make_vehicle(make_country())
        make_trip(make_driver('me'), vehicle=vehicle)
        with self.assertRaises(ProtectedError):
            vehicle.delete()

    def test_driver_and_co_driver_must_differ(self):
        me = make_driver('me')
        with self.assertRaises(ValidationError):
            make_trip(me, co_driver=me).full_clean()


class AdminTests(TestCase):
    def test_every_page_for_entering_trip_details_opens(self):
        self.client.force_login(User.objects.create_superuser('boss', password=PASSWORD))
        trip = make_trip(make_driver('me'))
        pages = [f'/admin/myapp/trips/{trip.id}/change/']
        for name in ('trips', 'vehicle', 'client', 'driver', 'dutychange', 'fillup', 'company', 'tripstep', 'expense'):
            pages += [f'/admin/myapp/{name}/', f'/admin/myapp/{name}/add/']
        pages.append(f'/admin/auth/user/{trip.driver.user_id}/change/')
        for page in pages:
            with self.subTest(page=page):
                self.assertEqual(self.client.get(page).status_code, 200)
        # The record of approvals can be read, but not added to or changed
        for name in ('suggestion', 'loadrequest', 'clientlink'):
            self.assertEqual(self.client.get(f'/admin/myapp/{name}/').status_code, 200)
        self.assertEqual(self.client.get('/admin/myapp/suggestion/add/').status_code, 403)

    def test_free_use_can_be_extended_or_ended_by_paying(self):
        self.client.force_login(User.objects.create_superuser('boss', password=PASSWORD))
        now = timezone.now()
        over, demo = make_company('Over'), make_company('Demo')
        Company.objects.filter(id=over.id).update(trial_ends_at=now - timedelta(days=30))
        Company.objects.filter(id=demo.id).update(trial_ends_at=now, is_demo=True)
        always = make_company('Always open')

        def run(action):
            self.client.post('/admin/myapp/company/', {'action': action, '_selected_action': [over.id, demo.id, always.id]})
            return [Company.objects.get(id=company.id).trial_ends_at for company in (over, demo, always)]

        extended, demo_end, open_end = run('extend_trial')
        self.assertAlmostEqual(extended, now + timedelta(days=14), delta=timedelta(minutes=1))
        self.assertEqual((demo_end, open_end), (now, None))
        self.assertEqual(run('mark_as_paid'), [None, now, None])


class TrialTests(LoggedInTestCase):
    def setUp(self):
        cache.clear()
        self.kenya = make_country()
        self.boss = make_member('boss')
        self.company = self.boss.membership.company
        self.driver = make_driver('me')

    def end_trial(self):
        Company.objects.filter(id=self.company.id).update(trial_ends_at=timezone.now() - timedelta(minutes=1))

    def test_a_new_company_gets_14_days(self):
        self.client.post('/api/SignupForm/', {
            'firstname': 'Asha', 'lastname': 'Test', 'email': 'a@example.com', 'username': 'asha', 'password': PASSWORD,
            'confirm_password': PASSWORD, 'company_name': 'New Haulage', 'company_country': 'KE',
        })
        company = Company.objects.get(name='New Haulage')
        self.assertAlmostEqual(company.trial_ends_at, timezone.now() + timedelta(days=14), delta=timedelta(minutes=1))
        self.log_in(User.objects.get(username='asha'))
        plan = self.client.get('/api/plan/').data
        self.assertEqual((plan['days_left'], plan['can_change'], plan['is_demo']), (14, True, False))

    def test_companies_from_before_trials_have_no_end(self):
        self.log_in(self.boss)
        plan = self.client.get('/api/plan/').data
        self.assertEqual((plan['days_left'], plan['can_change']), (None, True))

    def test_after_the_trial_everything_can_be_seen_but_not_changed(self):
        trip = make_trip(self.driver, status='in_progress', vehicle=make_vehicle(self.kenya))
        client = Client.objects.create(company=self.company, company_name='Tea')
        self.end_trial()
        office = ['team/', 'office/overview/', 'office/vehicles/', 'office/clients/', 'office/drivers/', 'office/trips/',
                  f'office/trips/{trip.id}/', 'notifications/', 'agent/', 'email/', 'plan/']
        cab = ['cab/', 'profile/', 'trips/', f'trips/{trip.id}/', f'trips/{trip.id}/duty/', f'trips/{trip.id}/fuel/', f'trips/{trip.id}/steps/']
        for user, pages in ((self.boss, office), (self.driver.user, cab)):
            self.log_in(user)
            for page in pages:
                with self.subTest(page=page):
                    self.assertEqual(self.client.get(f'/api/{page}').status_code, 200)

        changes = [
            (self.boss, 'post', 'office/vehicles/'), (self.boss, 'post', 'office/clients/'), (self.boss, 'post', 'office/trips/'),
            (self.boss, 'patch', f'office/clients/{client.id}/'), (self.boss, 'patch', f'office/trips/{trip.id}/'),
            (self.boss, 'patch', f'office/vehicles/{trip.vehicle_id}/'), (self.boss, 'patch', f'office/drivers/{self.driver.id}/'),
            (self.boss, 'post', f'office/vehicles/{trip.vehicle_id}/check/'), (self.boss, 'post', 'team/invites/'),
            (self.driver.user, 'post', f'trips/{trip.id}/duty/'), (self.driver.user, 'post', f'trips/{trip.id}/fuel/'),
            (self.driver.user, 'post', f'trips/{trip.id}/steps/'), (self.driver.user, 'post', f'trips/{trip.id}/expenses/'),
            (self.boss, 'patch', f'trips/{trip.id}/money/'), (self.boss, 'post', f'trips/{trip.id}/invoice/'),
            (self.boss, 'post', 'agent/1/'), (self.boss, 'post', 'office/requests/link/'),
            (self.boss, 'post', 'office/requests/1/accept/'), (self.boss, 'post', f'office/trips/{trip.id}/share/'),
            (self.driver.user, 'put', 'profile/'),
        ]
        for user, method, page in changes:
            with self.subTest(page=page):
                self.log_in(user)
                response = getattr(self.client, method)(f'/api/{page}', {}, format='json')
                self.assertEqual(response.status_code, 403)
                self.assertIn('trial has ended', response.data['detail'])

    def test_after_the_trial_accounts_can_still_be_kept_safe(self):
        self.end_trial()
        self.log_in(self.boss)
        member = self.driver.user.membership
        self.assertEqual(self.client.patch(f'/api/team/{member.id}/', {'is_active': False}).status_code, 200)
        self.assertEqual(self.client.post('/api/notifications/', {'ids': []}, format='json').status_code, 200)
        self.assertEqual(self.client.post('/api/password/change/', {
            'current_password': PASSWORD, 'new_password': 'Tanker-Bridge-41', 'confirm_password': 'Tanker-Bridge-41',
        }).status_code, 200)

    def test_one_companys_trial_ending_does_not_stop_another(self):
        self.end_trial()
        self.log_in(make_member('other', company=make_company('Other')))
        self.assertEqual(self.client.post('/api/office/clients/', {'company_name': 'Tea'}).status_code, 201)


class MatcherCase(LoggedInTestCase):
    """Drivers, trucks and towns to match, shared by the two groups of tests below."""
    nairobi, voi, mombasa = (36.82, -1.29), (38.57, -3.39), (39.66, -4.04)

    def setUp(self):
        self.kenya, self.now = make_country(), timezone.now()
        self.towns = {name: make_town(self.kenya, name, lat, lng) for name, (lng, lat) in (
            ('Nairobi', self.nairobi), ('Voi', self.voi), ('Mombasa', self.mombasa))}
        self.asha, self.ben = self.driver('asha', 'Asha'), self.driver('ben', 'Ben')
        self.near, self.far = self.truck('KAA 1'), self.truck('KBB 2')
        self.done(self.asha, self.near, self.mombasa, self.nairobi)  # both are in Nairobi now
        self.done(self.ben, self.far, self.nairobi, self.mombasa)  # and these in Mombasa
        self.log_in(make_member('office', 'dispatcher'))

    def driver(self, username, name, **fields):
        driver = make_driver(username)
        for key, value in {'firstname': name, 'licence_expiry': timezone.localdate() + timedelta(days=300), **fields}.items():
            setattr(driver, key, value)
        driver.save()
        return driver

    def truck(self, number, **fields):
        later = timezone.localdate() + timedelta(days=300)
        return make_vehicle(self.kenya, registration_number=number, **{
            'capacity_kg': 28000, 'registration_expiry': later, 'insurance_expiry': later, 'inspection_expiry': later, **fields})

    def trip(self, driver, truck, start, end, at, to, status='planned', **fields):
        return make_trip(
            driver, vehicle=truck, status=status, pickup_location=Point(*at), drop_off_location=Point(*to),
            pickup_time=self.now + timedelta(hours=start), drop_off_time=self.now + timedelta(hours=end), **fields)

    def done(self, driver, truck, at, to):
        return self.trip(driver, truck, -60, -48, at, to, 'completed')

    def match(self, start=24, end=48, code=200, **fields):
        question = {
            'pickup': self.towns['Nairobi'].id, 'drop_off': self.towns['Voi'].id,
            'start': (self.now + timedelta(hours=start)).isoformat(), **fields}
        if end:
            question['end'] = (self.now + timedelta(hours=end)).isoformat()
        response = self.client.get('/api/office/match/', question)
        self.assertEqual(response.status_code, code, response.data)
        return response.data

    def names(self, found):
        return [(one['truck']['name'], one['driver']['name'].split()[0]) for one in found['options']]

    def why(self, found, name):
        return next(one['why'] for one in found['left_out'] if one['name'].startswith(name))


class FuelPriceTests(MatcherCase):
    """Official prices: reading them, using them in estimates and fuel checks, and warning when they go up."""
    EU_LINK = '/document/download/1_en?filename=Weekly%20Oil%20Bulletin%20Weekly%20prices%20with%20Taxes%20-%202026.xlsx'

    def setUp(self):
        super().setUp()
        pump_prices.country_at.cache_clear()
        self.today, self.company = timezone.localdate(), self.asha.company
        self.company.country = self.kenya
        self.company.save()
        self.boss = make_member('boss')
        self.log_in(self.boss)

    def price(self, price, days_ago=5, country='KE', currency='KES', town='Nairobi', at=(36.82, -1.29)):
        return FuelPrice.objects.create(
            country=country, town=town, location=Point(*at) if town else None, starts_on=self.today - timedelta(days=days_ago), price=price, currency=currency,
            fetched_at=timezone.now())

    def ask(self, **fields):
        return LoadRequest.objects.create(**{
            'company': self.company, 'company_name': 'Tea', 'pickup_town': self.towns['Nairobi'], 'pickup_name': 'Nairobi', 'drop_off_town': self.towns['Voi'],
            'drop_off_name': 'Voi', 'pickup_date': self.today + timedelta(days=5), 'cargo': 'Tea', **fields})

    # --- Reading the sources ---

    def read(self, source, **pages):
        def answer(url):
            return next(body for part, body in pages.items() if part in url)
        with patch('myapp.pump_prices.read', side_effect=answer):
            return source()

    def epra(self, count=1, diesel='224.76'):
        day = f'{self.today:%d-%m-%Y}'
        cell = '<td headers="x" class="views-field views-field-field-{}">{}   </td>'.format
        row = lambda town: f"<tr>{cell('from', day)}{cell('to', day)}{cell('pump-town', town)}{cell('super-pms', '1')}{cell('diesel-ago', diesel)}</tr>"
        return ''.join(row(town) for town in ['Nairobi', *(f'Town {number}' for number in range(count - 1))]).encode()

    def test_kenya(self):
        one, = self.read(pump_prices.kenya, epra=self.epra())
        self.assertEqual((one.country, one.town, one.price, one.starts_on, one.lat_lng), ('KE', 'Nairobi', Decimal('224.76'), self.today, (-1.29, 36.82)))
        self.assertEqual(self.read(pump_prices.kenya, epra=self.epra(diesel='-')), [])

    def test_a_name_for_two_places_gets_no_place(self):
        make_town(self.kenya, 'Mbale', 0.08, 34.72, population=0)
        City.objects.create(name='Mbale', name_std='Mbale', slug='mbale-2', country=self.kenya, location=Point(38.4, -3.38), population=0, kind='PPL', timezone='UTC')
        self.assertEqual(set(pump_prices.town_places({'Mbale', 'Voi', 'Nowhere'})), {'Voi'})

    def test_the_european_file(self):
        def book(diesel='Gas oil automobile Automotive gas oil'):
            texts = ['in EUR', diesel, '1000 l', '2026-12-21', 'Netherlands', 'Sweden']
            space = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
            cells = [('A1', 0), ('C1', 1), ('A2', 3), ('C2', 2), ('A3', 4), ('A4', 5)]
            sheet = ''.join(f'<c r="{place}" t="s"><v>{index}</v></c>' for place, index in cells) + '<c r="C3"><v>2049.03</v></c><c r="C4"><v>2000</v></c>'
            file = io.BytesIO()
            with zipfile.ZipFile(file, 'w') as made:
                made.writestr('xl/sharedStrings.xml', f"<sst {space}>{''.join(f'<si><t>{text}</t></si>' for text in texts)}</sst>")
                made.writestr('xl/worksheets/sheet1.xml', f'<worksheet {space}><sheetData><row>{sheet}</row></sheetData></worksheet>')
            return file.getvalue()

        pages = {'weekly-oil-bulletin_en': f'<a href="{self.EU_LINK}">'.encode(), 'filename': book(), 'eurofxref': b"<Cube currency='SEK' rate='11.5'/>"}
        found = {one.country: (one.price, one.currency) for one in self.read(pump_prices.european_union, **pages)}
        self.assertEqual(found, {'NL': (Decimal('2.04903'), 'EUR'), 'SE': (Decimal('23'), 'SEK')})
        self.assertEqual({one.country for one in self.read(pump_prices.european_union, **{**pages, 'eurofxref': b''})}, {'NL'})
        for change in ({'filename': book('LPG')}, {'weekly-oil-bulletin_en': b''}):
            with self.assertRaises(pump_prices.Unreadable):
                self.read(pump_prices.european_union, **{**pages, **change})

    def test_the_british_file(self):
        lines = 'Date,ULSP Pump price in pence/litre,ULSD (diesel) Pump price in pence/litre\n21/12/2026,148.3,181.7\n28/12/2026,,\n'
        one, = self.read(pump_prices.united_kingdom, **{'weekly-road': b'"https://assets.publishing.service.gov.uk/media/1/a.csv"', 'media': lines.encode('utf-8-sig')})
        self.assertEqual((one.price, one.currency, one.starts_on), (Decimal('1.817'), 'GBP', date(2026, 12, 21)))

    def test_a_broken_source_keeps_the_last_prices(self):
        source = pump_prices.SOURCES[0]
        with patch('myapp.pump_prices.read', return_value=self.epra(120)):
            self.assertEqual(pump_prices.update(source), 120)
            pump_prices.update(source)
        self.assertEqual(FuelPrice.objects.count(), 120)
        for answer in ({'return_value': b'We moved'}, {'side_effect': OSError('down')}):
            with patch('myapp.pump_prices.read', **answer), self.assertLogs('myapp.pump_prices', 'WARNING'):
                self.assertEqual(set(pump_prices.update_all().values()), {None})
        self.assertEqual(FuelPrice.objects.count(), 120)

    def test_the_sources_are_only_asked_once_a_day(self):
        cache.clear()
        with patch('myapp.pump_prices.Thread') as thread:
            pump_prices.update_soon()
            self.assertFalse(thread.called)  # never in tests
            with self.settings(READ_FUEL_PRICES=True):
                pump_prices.update_soon()
                pump_prices.update_soon()
                self.assertEqual(thread.call_count, 1)
                cache.clear()
                for country in ('KE', 'NL', 'GB'):
                    self.price(1, country=country, town='')
                pump_prices.update_soon()
                self.assertEqual(thread.call_count, 1)
        cache.clear()

    # --- Which price counts ---

    def test_the_right_price_for_a_place_and_a_day(self):
        self.price(220, 40)
        new, coast = self.price(230, 5), self.price(221, 5, town='Mombasa', at=self.mombasa)
        official = pump_prices.Official(self.today - timedelta(days=30))
        look = lambda place, days=0, code='KE': official.on(code, Point(*place), self.today - timedelta(days=days))
        self.assertEqual((look(self.nairobi), look(self.mombasa), look(self.nairobi, 10).price), (new, coast, 220))
        for nothing in (look((41, 3)), look(self.nairobi, 50), look(self.nairobi, code='US')):
            self.assertIsNone(nothing)

    def test_prices_that_are_too_old_are_not_used(self):
        self.price(220, 61)
        self.assertIsNone(pump_prices.Official(self.today).on('KE', Point(*self.nairobi), self.today))

    # --- In estimates ---

    def test_an_estimate_uses_the_official_price(self):
        self.price(230)
        make_country('US', 'USA', 'USD')
        url = f'/api/office/requests/{self.ask().id}/estimate/'
        figure = self.client.get(url).data['figures']['fuel_price']
        self.assertEqual((figure['value'], figure['source']), ('230', 'official'))
        self.assertIn('EPRA, the most allowed in Nairobi', figure['note'])
        self.assertEqual(self.client.get(url + '?currency=USD').data['figures']['fuel_price']['source'], 'none')  # never converted
        FillUp.objects.create(vehicle=self.near, litres=10, odometer_km=1, cost=2100, currency='KES')
        self.assertIn('You paid 210 on your last fill-up', self.client.get(url).data['figures']['fuel_price']['note'])
        self.client.put('/api/office/usual-costs/', {'currency': 'KES', 'fuel_price': '190'}, format='json')
        figure = self.client.get(url).data['figures']['fuel_price']
        self.assertEqual((figure['value'], figure['source'], figure['note'][:19]), ('190', 'yours', 'Official price: 230'))

    def test_without_an_official_price_the_last_fill_ups_count(self):
        for number in range(8):  # it was 100 and then became dearer
            FillUp.objects.create(
                vehicle=self.near, litres=10, odometer_km=number, cost=1000 if number < 3 else 2000, currency='KES', filled_at=self.now - timedelta(days=30 - number))
        figure = self.client.get(f'/api/office/requests/{self.ask().id}/estimate/').data['figures']['fuel_price']
        self.assertEqual((figure['value'], figure['note']), ('200', 'your last 5 fill-ups'))

    # --- The warning ---

    def warnings(self):
        return [one for one in self.client.get('/api/agent/').data['suggestions'] if 'dearer' in one['title']]

    def priced(self, days_ago=20, **fields):
        return self.ask(price=90000, price_currency='KES', estimate={
            'units': 'litres per 100 km', 'priced_on': str(self.today - timedelta(days=days_ago)), 'distance': '500', 'empty_percent': '100', 'consumption': '30'}, **fields)

    def test_the_agent_warns_when_fuel_went_up_since_a_price(self):
        self.price(200, 30)
        new = self.price(208)
        one = self.priced()
        self.assertEqual(self.warnings(), [])  # 4% is not worth a warning
        new.price = 220
        new.save()
        line, = self.warnings()
        self.assertEqual(line['title'], 'Fuel is 10% dearer since you priced this: Nairobi to Voi')
        self.assertIn('This job now costs about KES 6,000.00 more in fuel.', line['reason'])  # 1,000 km at 30 litres for 100 km
        self.log_in(make_member('desk', 'dispatcher'))
        self.assertEqual(self.warnings(), [])
        self.log_in(self.boss)
        one.estimate['priced_on'] = str(self.today)
        one.save()
        self.assertEqual(self.warnings(), [])

    def test_saving_a_price_remembers_the_day(self):
        one = self.ask()
        self.client.put(f'/api/office/requests/{one.id}/estimate/', {'currency': 'KES', 'distance': '480', 'price': '95000'}, format='json')
        one.refresh_from_db()
        self.assertEqual(one.estimate['priced_on'], str(self.today))

    def test_planned_trips_are_watched_until_they_leave_or_get_another_price(self):
        self.price(200, 30)
        self.price(220)
        trip = self.trip(self.asha, self.near, 48, 80, self.nairobi, self.voi, price=90000, price_currency='KES')
        self.priced(status='accepted', trip=trip)
        self.assertEqual(self.warnings()[0]['link'], f'/trips/{trip.id}')
        for change in ({'price': 95000}, {'price': 90000, 'status': 'in_progress'}):
            Trips.objects.filter(id=trip.id).update(**change)
            self.assertEqual(self.warnings(), [])

    def test_regular_trips_are_watched_too(self):
        self.price(200, 30)
        self.price(220)
        saved = self.client.post('/api/office/regular/', {
            'pickup_town': self.towns['Nairobi'].id, 'drop_off_town': self.towns['Voi'].id, 'weekdays': [0], 'starts_on': str(self.today), 'pickup_clock': '08:00',
            'drop_off_clock': '20:00', 'drop_off_days': 1, 'price': 50000, 'price_currency': 'KES'}, format='json').data
        regular = RegularTrip.objects.get()
        self.assertEqual((regular.priced_on, self.warnings()), (self.today, []))
        RegularTrip.objects.update(priced_on=self.today - timedelta(days=20))
        line, = self.warnings()
        self.assertNotIn('more in fuel', line['reason'])  # nobody knows what the trucks burn yet
        self.client.patch(f"/api/office/regular/{saved['id']}/", {'price': '50000.00', 'price_currency': 'KES'}, format='json')
        self.assertEqual(len(self.warnings()), 1)  # the same price is not a new one
        self.client.patch(f"/api/office/regular/{saved['id']}/", {'price': 55000}, format='json')
        self.assertEqual(self.warnings(), [])

    # --- Receipts ---

    def test_a_fill_up_is_compared_with_the_official_price(self):
        self.price(200, 30)
        self.price(220, 5)

        def check(price, days_ago=1, currency='KES', at=self.nairobi):
            one = FillUp.objects.create(
                vehicle=self.near, litres=Decimal(100), odometer_km=1, cost=Decimal(price * 100), currency=currency, location=Point(*at), filled_at=self.now - timedelta(days=days_ago))
            return next((line for line in Looker(self.company, [one]).look(one) if line['about'] == 'price'), {'level': None, 'text': ''})

        self.assertEqual([check(price)['level'] for price in (220, 229, 235, 170)], ['ok', 'ok', 'check', 'check'])
        self.assertIn('7% above the highest price allowed in Nairobi', check(235)['text'])
        self.assertEqual(check(235, 10)['level'], 'check')
        self.assertIn('18% above', check(236, 10)['text'])  # by the price of that day
        make_town(make_country('NL', 'Netherlands', 'EUR'), 'Rotterdam', 51.92, 4.48)
        self.price(2, country='NL', currency='EUR', town='')
        self.assertEqual([check(price, currency='EUR', at=(4.5, 51.9))['level'] for price in (Decimal('2.3'), Decimal('2.5'))], ['ok', 'check'])


class SurchargeTests(MatcherCase):
    """A fuel agreement with a client: 200 a litre, fuel is 35% of the price, and nothing changes within 5%."""

    def setUp(self):
        super().setUp()
        pump_prices.country_at.cache_clear()
        self.today, self.company = timezone.localdate(), self.asha.company
        self.company.country = self.kenya
        self.company.save()
        self.customer = Client.objects.create(
            company=self.company, company_name='Tea', fuel_base=200, fuel_currency='KES', fuel_share=35, fuel_limit=5)
        self.job = self.trip(self.asha, self.near, -30, -10, self.nairobi, self.voi, 'completed', client=self.customer, price=100000, price_currency='KES')
        self.day = timezone.localdate(self.job.pickup_time)
        self.diesel = FuelPrice.objects.create(
            country='KE', town='Nairobi', location=Point(*self.nairobi), starts_on=self.day - timedelta(days=5), price=220, currency='KES', fetched_at=self.now)
        FuelPrice.objects.create(  # dearer after the pickup, which must not count
            country='KE', town='Nairobi', location=Point(*self.nairobi), starts_on=self.day + timedelta(days=1), price=300, currency='KES', fetched_at=self.now)
        self.url = f'/api/trips/{self.job.id}/'
        self.boss = make_member('boss')
        self.log_in(self.boss)

    def fuel(self, price=None):
        if price:
            FuelPrice.objects.filter(id=self.diesel.id).update(price=price)
        return self.client.get(self.url + 'money/').data['fuel']

    def bill(self, **details):
        return self.client.post(self.url + 'invoice/', {'due_on': self.today + timedelta(days=30), 'tax_percent': '16', **details}, format='json')

    def test_the_sum(self):
        for price, amount, problem in (
            (220, 3500, None), (210, 1750, None), (Decimal('209.9'), 0, 'within_limit'), (200, 0, 'within_limit'), (Decimal('190.1'), 0, 'within_limit'), (180, -3500, None),
        ):
            with self.subTest(price):
                found = self.fuel(price)
                self.assertEqual((found['amount'], found['problem']), (amount, problem))

    def test_it_is_only_on_the_invoice_when_the_owner_says_so(self):
        plain = self.bill()
        self.assertEqual((plain.data['fuel_surcharge'], plain.data['fuel_note'], plain.data['subtotal']), (0, '', 100000))
        self.client.patch(f"/api/invoices/{plain.data['id']}/", {'action': 'cancel'}, format='json')
        invoice = self.bill(include_fuel=True).data
        self.assertEqual((invoice['fuel_surcharge'], invoice['subtotal'], invoice['tax'], invoice['total']), (3500, 103500, 16560, 120060))
        for words in ('diesel was KES 220.00 a litre in Nairobi', 'EPRA', '10.0% above the agreed KES 200.00', 'Fuel is 35% of the price'):
            self.assertIn(words, invoice['fuel_note'])
        Client.objects.update(fuel_base=1)
        FuelPrice.objects.all().delete()
        self.assertEqual(self.client.get(f"/api/invoices/{invoice['id']}/").data['total'], 120060)  # a sent invoice never changes
        self.assertEqual(self.client.get(self.url + 'money/').data['income'], 103500)

    def test_cheaper_diesel_takes_something_off(self):
        self.fuel(180)
        invoice = self.bill(include_fuel=True).data
        self.assertEqual((invoice['fuel_surcharge'], invoice['subtotal']), (-3500, 96500))
        self.assertIn('Fuel reduction', invoice['fuel_note'])

    def test_when_nothing_can_be_added(self):
        FuelPrice.objects.all().delete()
        self.assertEqual(self.fuel()['problem'], 'no_price')
        self.assertEqual(self.bill(include_fuel=True).data['subtotal'], 100000)
        Client.objects.update(fuel_base=None, fuel_currency='', fuel_share=None)
        self.assertIsNone(self.fuel())

    def test_a_price_that_already_counted_newer_fuel_is_not_charged_twice(self):
        LoadRequest.objects.create(
            company=self.company, company_name='Tea', pickup_name='Nairobi', drop_off_name='Voi', pickup_date=self.day, cargo='Tea', status='accepted', trip=self.job,
            price=100000, price_currency='KES', estimate={'units': 'litres per 100 km', 'fuel_price': '220'})
        self.assertTrue(self.fuel()['was_priced'])
        Trips.objects.filter(id=self.job.id).update(price=90000)  # they agreed on something else since
        self.assertFalse(self.fuel()['was_priced'])

    def test_a_pickup_far_from_any_known_town_uses_nairobi(self):
        Trips.objects.filter(id=self.job.id).update(pickup_location=Point(32.58, 0.32))  # Kampala
        self.assertEqual(self.fuel()['amount'], 3500)

    def test_the_agent_prepares_it(self):
        Invoice.objects.create(company=self.company, trip=self.done(self.ben, self.far, self.voi, self.nairobi), number=1, due_on=self.today + timedelta(days=9),
                               client_name='Tea', description='x', currency='KES', price=1, tax_percent=16)
        line = next(one for one in self.client.get('/api/agent/').data['suggestions'] if one['action'] == 'invoice')
        self.assertEqual((line['offer']['invoice']['fuel_surcharge'], line['offer']['invoice']['subtotal']), ('3500.00', '103500.00'))
        response = self.client.post(f"/api/agent/{line['id']}/", {'decision': 'approve', 'version': line['version']}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(Invoice.objects.get(number=2).fuel_surcharge, 3500)

    def test_the_agreement_is_complete_and_only_for_owners(self):
        url = f'/api/office/clients/{self.customer.id}/'
        for wrong in ({'fuel_base': None}, {'fuel_currency': ''}, {'fuel_share': None}, {'fuel_share': 101}, {'fuel_base': 0}, {'fuel_limit': -1}, {'fuel_currency': 'XXX'}):
            with self.subTest(wrong):
                self.assertEqual(self.client.patch(url, wrong, format='json').status_code, 400)
        shown = self.client.get('/api/office/clients/').data[0]['diesel_now']
        self.assertEqual((shown['price'], shown['change'], shown['adds']), (300, 50, Decimal('17.5')))  # today's, not that of the trip
        self.log_in(make_member('desk', 'dispatcher'))
        self.assertNotRegex(str(self.client.get('/api/office/clients/').data), 'fuel|diesel')
        self.client.patch(url, {'fuel_base': 1}, format='json')
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.fuel_base, 200)
        self.assertEqual(self.client.get(self.url + 'money/').status_code, 403)


class RegularTests(MatcherCase):
    url = '/api/office/regular/'

    def setUp(self):
        super().setUp()
        self.today = self.now.date()  # the test towns are in UTC
        self.day = self.today + timedelta(days=2)
        self.customer = Client.objects.create(company=self.asha.company, company_name='Tea')

    def set_up(self, code=201, **fields):
        response = self.client.post(self.url, {
            'pickup_town': self.towns['Nairobi'].id, 'drop_off_town': self.towns['Voi'].id, 'weekdays': [self.day.weekday()], 'every_weeks': 1,
            'starts_on': str(self.today), 'pickup_clock': '08:00', 'drop_off_clock': '20:00', 'drop_off_days': 1, 'client': self.customer.id,
            'cargo': 'Tea chests', 'quantity': 30, 'weight_kg': 9000, **fields}, format='json')
        self.assertEqual(response.status_code, code, response.data)
        return response.data

    def lines(self):
        return [one for one in self.client.get('/api/agent/').data['suggestions'] if one['offer'].get('regular')]

    def decide(self, line, decision='approve'):
        return self.client.post(f"/api/agent/{line['id']}/", {'decision': decision, 'version': line['version']}, format='json')

    def day_url(self, saved, day=None):
        return f"{self.url}{saved['id']}/days/{day or self.day}/"

    # --- Days and times ---

    def test_the_right_days_come_up(self):
        saved = self.set_up()
        self.assertEqual([one['day'] for one in saved['days']], [self.day + timedelta(days=7 * week) for week in range(6)])
        self.assertEqual((saved['days'][0]['state'], saved['days'][0]['is_preparing'], saved['days'][1]['is_preparing']), ('waiting', True, False))
        other = self.set_up(every_weeks=2, starts_on=str(self.day), ends_on=str(self.day + timedelta(days=28)))
        self.assertEqual([one['day'] for one in other['days']], [self.day + timedelta(days=14 * number) for number in range(3)])
        paused = self.client.patch(f"{self.url}{saved['id']}/", {'is_paused': True}, format='json').data
        self.assertEqual(paused['days'], [])
        self.assertEqual({line['offer']['regular']['id'] for line in self.lines()}, {other['id']})

    def test_the_clock_stays_the_same_in_summer_time(self):
        one = RegularTrip(
            pickup_clock=clock_time(8), drop_off_clock=clock_time(8), drop_off_days=1, pickup_zone='Europe/Amsterdam', drop_off_zone='Africa/Nairobi')
        times = [[time.astimezone(dt_timezone.utc).hour for time in times_on(one, day)] for day in (date(2027, 3, 26), date(2027, 3, 29))]
        self.assertEqual(times, [[7, 5], [6, 5]])

    def test_what_cannot_be_saved(self):
        other = make_company('Other Ltd')
        for fields, wrong in (
            ({'weekdays': []}, 'weekdays'), ({'weekdays': [7]}, 'weekdays'), ({'every_weeks': 0}, 'every_weeks'), ({'drop_off_days': 0, 'drop_off_clock': '07:00'}, 'drop_off_clock'),
            ({'ends_on': str(self.today - timedelta(days=1))}, 'ends_on'), ({'starts_on': '9999-12-31'}, 'starts_on'),
            ({'client': Client.objects.create(company=other, company_name='Theirs').id}, 'client'),
        ):
            with self.subTest(wrong):
                self.assertIn(wrong, self.set_up(400, **fields))

    # --- The agent ---

    def test_approving_creates_the_trip_once_and_asks_the_driver(self):
        saved = self.set_up()
        line, = self.lines()
        self.assertEqual((line['action'], line['offer']['next']['driver']['name'].split()[0], line['offer']['next']['truck']['name']), ('regular', 'Asha', 'KAA 1'))
        self.assertEqual(Trips.objects.filter(status='planned').count(), 0)  # nothing by itself
        response = self.decide(line)
        self.assertEqual(response.status_code, 200, response.data)
        trip = Trips.objects.get(status='planned')
        self.assertEqual((trip.driver, trip.vehicle, trip.client, trip.cargo.get().description), (self.asha, self.near, self.customer, 'Tea chests'))
        self.assertEqual((trip.pickup_time.date(), trip.pickup_time.hour, trip.drop_off_time - trip.pickup_time), (self.day, 8, timedelta(hours=36)))
        self.assertEqual((response.data['link'], trip.offers.get().driver), (f'/trips/{trip.id}', self.asha))
        self.assertEqual((self.lines(), self.decide(line).status_code), ([], 400))
        shown = self.client.get(self.url).data[0]['days'][0]
        self.assertEqual((shown['state'], shown['trip']), ('planned', trip.id))
        self.assertEqual(self.client.post(self.day_url(saved), {'skip': True}, format='json').status_code, 400)

    def test_the_usual_pair_goes_first_and_the_reason_is_given_when_they_cannot(self):
        self.set_up(driver=self.ben.id, vehicle=self.far.id)
        line, = self.lines()
        self.assertEqual((line['offer']['next']['driver']['name'].split()[0], line['offer']['next']['truck']['name']), ('Ben', 'KBB 2'))
        self.trip(self.ben, self.far, 1, 90, self.nairobi, self.mombasa)
        new, = self.lines()
        self.assertEqual(new['offer']['next']['driver']['name'].split()[0], 'Asha')
        self.assertIn('Your usual driver Ben', new['reason'])
        self.assertEqual(self.decide(line).status_code, 400)  # not what they saw

    def test_nobody_free_is_said_and_offered_again_later(self):
        self.set_up()
        busy = [self.trip(driver, truck, 1, 100, self.nairobi, self.mombasa) for driver, truck in ((self.asha, self.near), (self.ben, self.far))]
        line, = self.lines()
        self.assertEqual((line['action'], line['title'].startswith('Nobody is free')), ('check', True))
        self.assertEqual(self.decide(line).status_code, 200)
        self.assertEqual(self.lines(), [])
        for trip in busy:
            trip.status = 'cancelled'
            trip.save()
        self.assertEqual([one['action'] for one in self.lines()], ['regular'])

    def test_skipping_and_bringing_back(self):
        saved = self.set_up()
        line, = self.lines()
        self.assertIn('skipped', self.decide(line, 'dismiss').data['result'])
        self.assertEqual((self.lines(), self.client.get(self.url).data[0]['days'][0]['state']), ([], 'skipped'))
        self.assertEqual(self.client.delete(self.day_url(saved)).status_code, 204)
        again, = self.lines()
        self.assertEqual(self.decide(again).status_code, 200)
        self.assertEqual(self.client.delete(self.day_url(saved)).status_code, 400)  # a trip that is still on
        self.assertEqual(self.client.get('/api/agent/?show=history').data['suggestions'][-1]['status'], 'dismissed')
        Trips.objects.filter(status='planned').update(status='cancelled')
        self.assertEqual(self.client.delete(self.day_url(saved)).status_code, 204)

    # --- By hand ---

    def test_one_day_is_changed_in_the_trip_form(self):
        saved = self.set_up()
        form = self.client.get(self.day_url(saved)).data
        self.assertEqual((form['pickup']['name'], form['client'], form['cargo'][0]['quantity']), ('Nairobi', self.customer.id, 30))
        details = {
            'pickup_town': form['pickup']['id'], 'drop_off_town': form['drop_off']['id'], 'pickup_time': form['pickup_time'], 'drop_off_time': form['drop_off_time'],
            'driver': self.ben.id, 'vehicle': self.far.id, 'client': form['client'], 'cargo': form['cargo']}
        self.assertEqual(self.client.post(self.day_url(saved), {**details, 'driver': 999999}, format='json').status_code, 400)
        self.assertEqual([self.client.post(self.day_url(saved), details, format='json').status_code for _ in range(2)], [201, 400])
        self.assertEqual((self.lines(), Trips.objects.filter(status='planned').count()), ([], 1))
        for day in (self.day + timedelta(days=1), self.today - timedelta(days=5), '2026-02-31', 'hello'):
            self.assertEqual(self.client.get(self.day_url(saved, day)).status_code, 404, day)

    def test_a_trip_can_be_repeated(self):
        trip = self.trip(self.asha, self.near, 24, 60, self.nairobi, self.voi, client=self.customer)
        trip.cargo.create(description='Tea', quantity=4, weight_kg=500)
        data = self.client.get(f'{self.url}from/{trip.id}/').data
        self.assertEqual((data['pickup']['name'], data['drop_off']['name'], data['weekdays'], data['cargo'], data['weight_kg']), (
            'Nairobi', 'Voi', [trip.pickup_time.weekday()], 'Tea', 500))

    def test_the_agent_notices_a_trip_that_is_typed_every_week(self):
        def go(weeks, extra=0, **fields):
            return self.trip(self.asha, self.near, -24 * (7 * weeks + 2 - extra), -24 * (7 * weeks + 1 - extra), self.nairobi, self.voi, 'completed', **{'client': self.customer, **fields})

        def found():
            return [one for one in self.client.get('/api/agent/').data['suggestions'] if one['offer'].get('repeat')]

        for week in (1, 2, 3):
            go(week)
        go(0, client=None)
        go(0, client=Client.objects.create(company=self.asha.company, company_name='Other'))
        go(0, extra=1)  # another weekday
        self.assertEqual(found(), [])
        last = go(0)
        line, = found()
        day = last.pickup_time.weekday()
        self.assertEqual((line['link'], line['action']), (f'/regular/new?trip={last.id}&days={day}', 'check'))
        self.assertIn('4 times', line['reason'])
        self.set_up(weekdays=[day])
        self.assertEqual(found(), [])  # it is a regular trip now

    def test_old_or_cancelled_repeats_are_left_alone(self):
        for week in range(4):
            self.trip(self.asha, self.near, -24 * (7 * week + 16), -24 * (7 * week + 15), self.nairobi, self.voi, 'completed', client=self.customer)
        self.assertEqual(repeated(self.asha.company, self.now), [])
        self.assertEqual(len(repeated(self.asha.company, self.now - timedelta(days=14))), 1)
        Trips.objects.filter(client=self.customer).update(status='cancelled')
        self.assertEqual(repeated(self.asha.company, self.now - timedelta(days=14)), [])

    def test_only_owners_see_the_price_and_it_goes_onto_the_trip(self):
        saved = self.set_up(price=100, price_currency='KES')  # sent by a dispatcher, so it is ignored
        self.assertNotIn('price', saved)
        self.assertIsNone(RegularTrip.objects.get().price)
        self.log_in(make_member('boss'))
        url = f"{self.url}{saved['id']}/"
        self.assertEqual(self.client.patch(url, {'price': 500}, format='json').status_code, 400)
        self.assertEqual(self.client.patch(url, {'price': 500, 'price_currency': 'KES'}, format='json').data['price'], '500.00')
        self.decide(self.lines()[0])
        self.assertEqual(Trips.objects.get(status='planned').price, 500)

    def test_who_may_see_and_change_it(self):
        saved = self.set_up()
        urls = (f"{self.url}{saved['id']}/", self.day_url(saved))
        self.log_in(self.asha.user)
        self.assertEqual([self.client.get(url).status_code for url in (self.url, *urls)], [403, 403, 403])
        self.log_in(make_member('stranger', company=make_company('Other Ltd')))
        self.assertEqual(self.client.get(self.url).data, [])
        self.assertEqual([self.client.get(url).status_code for url in urls], [404, 404])
        self.assertEqual(self.client.post(urls[1], {'skip': True}, format='json').status_code, 404)
        self.assertEqual(self.client.patch(urls[0], {'is_paused': True}, format='json').status_code, 404)


class PriceTests(LoggedInTestCase):
    def setUp(self):
        self.kenya = make_country()
        make_country('US', 'USA', 'USD')
        self.nairobi, self.mombasa = make_town(self.kenya, 'Nairobi', -1.286, 36.817), make_town(self.kenya, 'Mombasa', -4.043, 39.668)
        self.me, self.boss, self.office = make_driver('me'), make_member('boss'), make_member('office', 'dispatcher')
        self.company = self.me.company
        self.company.country = self.kenya
        self.company.save()
        self.truck = make_vehicle(self.kenya)
        self.one = LoadRequest.objects.create(
            company=self.company, company_name='Tea', email='tea@example.com', pickup_town=self.nairobi, pickup_name='Nairobi',
            drop_off_town=self.mombasa, drop_off_name='Mombasa', pickup_date=timezone.localdate() + timedelta(days=2), cargo='Tea')
        self.url = f'/api/office/requests/{self.one.id}/estimate/'
        self.log_in(self.boss)

    def past(self, spent=(('toll', 1000),), currency='KES', **fields):
        now = timezone.now()
        trip = make_trip(self.me, vehicle=self.truck, status='completed', estimated_distance_miles=100 / 1.609344,
                         pickup_time=now - timedelta(days=3), drop_off_time=now - timedelta(days=2), **fields)
        for kind, amount in spent:
            Expense.objects.create(trip=trip, kind=kind, amount=amount, currency=currency)
        return trip

    def fill(self, odometer, litres, cost, full=True, currency='KES', truck=None):
        FillUp.objects.create(vehicle=truck or self.truck, litres=litres, odometer_km=odometer, cost=cost, currency=currency, full_tank=full)

    def look(self, **asked):
        return self.client.get(self.url, asked).data

    def job(self, **changes):
        return {'currency': 'KES', 'distance': '480', 'fuel_price': '185', 'consumption': '32.5', 'price': '95000', **changes}

    def test_only_owners_of_the_company_see_or_change_prices(self):
        stranger = make_member('stranger', company=make_company('Other Ltd'))
        for user, status in ((self.office, 403), (self.me.user, 403), (stranger, 404)):
            self.log_in(user)
            for method in ('get', 'put', 'delete'):
                self.assertEqual(getattr(self.client, method)(self.url, self.job(), format='json').status_code, status)
        for user in (self.office, self.me.user):
            self.log_in(user)
            self.assertEqual(self.client.put('/api/office/usual-costs/', {'currency': 'KES'}, format='json').status_code, 403)
        self.log_in(self.boss)
        self.client.put(self.url, self.job(), format='json')
        self.assertEqual(self.client.get('/api/office/requests/').data['requests'][0]['price'], Decimal('95000'))
        self.log_in(self.office)
        for data in (self.client.get('/api/office/requests/').data['requests'][0], self.client.get(f'/api/office/requests/{self.one.id}/').data):
            self.assertFalse({'price', 'price_currency', 'estimate'} & set(data))

    def test_without_records_nothing_is_made_up(self):
        data = self.look()
        self.assertTrue(400 < data['distance'] < 600)
        self.assertEqual((data['currency'], data['units']['distance'], data['saved'], data['before']), ('KES', 'km', None, []))
        for name in ('consumption', 'fuel_price', 'road_rate', 'truck_rate', 'day_rate'):
            self.assertEqual(data['figures'][name], {'value': '', 'source': 'none', 'note': ''})
        self.assertEqual({data['figures'][name]['source'] for name in ('empty_percent', 'profit_percent', 'stop_hours')}, {'start'})

    def test_figures_come_from_the_records(self):
        self.fill(1000, 300, 60000)  # fills the tank, so it says nothing about what was burned before
        self.fill(1200, 50, 10000, full=False)
        self.fill(1500, 100, 20000)
        self.fill(1600, 100, 20000, full=False)  # after the last full tank
        self.fill(5000, 100, 1, currency='USD', truck=make_vehicle(self.kenya, registration_number='KDB 2'))
        for _ in range(3):
            self.past([('toll', 1000), ('allowance', 500), ('repair', 300)])
        self.past([])  # nobody wrote anything down
        self.past([('toll', 9)], currency='USD')
        figures = self.look()['figures']
        self.assertEqual({name: figures[name]['value'] for name in ('consumption', 'fuel_price', 'road_rate', 'truck_rate', 'day_rate')},
                         {'consumption': '30', 'fuel_price': '200', 'road_rate': '15', 'truck_rate': '3', 'day_rate': ''})
        self.assertEqual(figures['consumption']['note'], '500 km between full tanks')
        self.assertEqual(figures['road_rate']['note'], 'the expenses of 3 trips')
        in_dollars = self.look(currency='USD')  # never converted
        self.assertEqual((in_dollars['currency'], in_dollars['figures']['fuel_price']['value'], in_dollars['figures']['road_rate']['value']), ('USD', '0.01', ''))

    def test_a_us_company_gets_miles_and_gallons(self):
        self.company.country = Country.objects.get(code='US')
        self.company.save()
        self.fill(0, 100, 100, currency='USD')
        self.fill(1000, 392, 392, currency='USD')  # 6 miles per gallon
        data = self.look()
        self.assertEqual((data['units']['distance'], data['units']['volume'], data['currency']), ('miles', 'US gallon', 'USD'))
        self.assertEqual((data['figures']['consumption']['value'], data['figures']['fuel_price']['value']), ('6', '3.785'))
        self.assertEqual(data['units']['volume_per_gallon'], 1)

    def test_usual_figures_come_before_the_records_and_can_be_forgotten(self):
        self.fill(1000, 100, 20000)
        url = '/api/office/usual-costs/'
        self.client.put(url, {'currency': 'KES', 'fuel_price': '190', 'day_rate': '9000', 'profit_percent': '20'}, format='json')
        figures = self.look()['figures']
        self.assertEqual([(figures[name]['value'], figures[name]['source']) for name in ('fuel_price', 'day_rate', 'profit_percent')],
                         [('190', 'yours'), ('9000', 'yours'), ('20', 'yours')])
        dollars = self.look(currency='USD')['figures']
        self.assertEqual((dollars['day_rate']['value'], dollars['profit_percent']['value']), ('', '20'))
        self.client.put(url, {'currency': 'USD', 'profit_percent': '25'}, format='json')  # their amounts in shillings stay
        figures = self.look()['figures']
        self.assertEqual((figures['day_rate']['value'], figures['profit_percent']['value']), ('9000', '25'))
        self.assertTrue(self.look()['has_usual'])
        self.client.delete(url)
        data = self.look()
        self.assertEqual((data['has_usual'], data['figures']['fuel_price']['value'], data['figures']['fuel_price']['source']), (False, '200', 'records'))

    def test_a_saved_price_opens_again_and_goes_onto_the_trip(self):
        saved = self.client.put(self.url, self.job(days=None, extra='1500.50'), format='json').data['saved']
        self.assertEqual((saved['price'], saved['distance'], saved['extra'], 'days' in saved), (Decimal('95000'), '480', '1500.5', False))
        self.assertIsNone(self.look(currency='USD')['saved'])
        self.log_in(self.office)
        start = timezone.now() + timedelta(days=2)
        response = self.client.post(f'/api/office/requests/{self.one.id}/accept/', {
            'pickup_town': self.nairobi.id, 'drop_off_town': self.mombasa.id, 'pickup_time': start, 'drop_off_time': start + timedelta(hours=9),
            'driver': self.me.id, 'cargo': []}, format='json')
        self.assertEqual(response.status_code, 201)
        self.assertNotIn('price', response.data)
        trip = Trips.objects.get(id=response.data['id'])
        self.assertEqual((trip.price, trip.price_currency), (95000, 'KES'))
        self.log_in(self.boss)
        for method in ('put', 'delete'):
            self.assertEqual(getattr(self.client, method)(self.url, self.job(), format='json').status_code, 400)

    def test_a_price_can_be_removed_and_bad_figures_are_refused(self):
        for change in ({'price': None}, {'price': '0'}, {'profit_percent': '91'}, {'fuel_price': '-1'}, {'currency': 'ABC'}, {'distance': 'NaN'}, {'days': '400'}):
            with self.subTest(change):
                self.assertEqual(self.client.put(self.url, self.job(**change), format='json').status_code, 400)
        self.client.put(self.url, self.job(), format='json')
        self.assertIsNone(self.client.delete(self.url).data['saved'])
        self.one.refresh_from_db()
        self.assertEqual((self.one.price, self.one.price_currency, self.one.estimate), (None, '', {}))

    def test_it_shows_what_the_route_was_sold_for(self):
        customer = Client.objects.create(company=self.company, company_name='Coffee Ltd')
        sold = self.past(client=customer, price=90000, price_currency='KES')
        self.past(price=1, price_currency='KES', drop_off_location=Point(34.76, -0.1))  # another route
        self.past()  # never priced
        stranger = make_driver('stranger', make_company('Other Ltd'))
        make_trip(stranger, price=5, price_currency='KES')
        line, = self.look()['before']
        self.assertEqual((line['trip'], line['client'], line['price']), (sold.id, 'Coffee Ltd', 90000))


class CompareTests(LoggedInTestCase):
    def setUp(self):
        self.kenya = make_country()
        self.me, self.boss, self.office = make_driver('me'), make_member('boss'), make_member('office', 'dispatcher')
        self.company = self.me.company
        self.company.country = self.kenya
        self.company.save()
        self.truck, self.now, self.odometer = make_vehicle(self.kenya), timezone.now(), 1000
        self.log_in(self.boss)

    def trip(self, days=2, fuel_price=200, used=30, tolls=1000, currency='KES', status='completed'):
        """100 km, with a full tank before and after."""
        start = self.now - timedelta(days=days)
        trip = make_trip(self.me, vehicle=self.truck, status=status, estimated_distance_miles=100 / 1.609344, price=50000, price_currency='KES',
                         pickup_time=start, drop_off_time=start + timedelta(hours=9))
        for litres, km in ((Decimal('0.3'), 0), (used, 100)):  # 1 km since the last trip
            self.odometer += km
            FillUp.objects.create(vehicle=self.truck, trip=trip, litres=litres, odometer_km=self.odometer, cost=litres * fuel_price,
                                  currency=currency, filled_at=start + timedelta(hours=km / 20))
        self.odometer += 1
        if tolls:
            Expense.objects.create(trip=trip, kind='toll', amount=tolls, currency=currency)
        return trip

    def asked(self, trip, **figures):
        return LoadRequest.objects.create(
            company=self.company, company_name='Tea', pickup_name='A', drop_off_name='B', pickup_date=timezone.localdate(), cargo='Tea', trip=trip,
            status='accepted', price=48000, price_currency='KES', estimate={
                'units': 'litres per 100 km', 'distance': '100', 'fuel_price': '180', 'consumption': '30', 'road_rate': '5', **figures})

    def look(self, trip):
        response = self.client.get(f'/api/trips/{trip.id}/estimate/')
        self.assertEqual(response.status_code, 200)
        return response.data

    def usual(self, **figures):
        self.company.usual_costs = {'currency': 'KES', 'units': 'litres per 100 km', **figures}
        self.company.save()

    def agent(self):
        return [line for line in self.client.get('/api/agent/').data['suggestions'] if line['action'] == 'follow']

    # --- One trip ---

    def test_only_owners_of_the_company_see_it(self):
        trip = self.trip()
        self.asked(trip)
        for user, status in ((self.office, 403), (self.me.user, 403), (make_member('stranger', company=make_company('Other Ltd')), 404)):
            self.log_in(user)
            self.assertEqual(self.client.get(f'/api/trips/{trip.id}/estimate/').status_code, status)

    def test_real_figures_stand_beside_the_estimate(self):
        trip = self.trip()
        self.asked(trip, extra='300')
        Expense.objects.create(trip=trip, kind='repair', amount=7000, currency='KES')
        for kind, hours, extra in (
            ('arrived_pickup', 0, {'planned_at': trip.pickup_time, 'free_minutes': 60}), ('loaded', 1.5, {}), ('left_pickup', 2, {}),
            ('arrived_drop_off', 9, {'planned_at': trip.drop_off_time, 'free_minutes': 60}), ('delivered', 11, {}),
        ):
            TripStep.objects.create(trip=trip, driver=self.me, kind=kind, happened_at=trip.pickup_time + timedelta(hours=hours), **extra)
        data = self.look(trip)
        self.assertEqual((data['expected']['fuel_price'], data['expected']['day_rate'], data['price']), ('180', '', 50000))  # the price it has now
        real = data['real']
        # The border fee that was expected on top isn't counted again for each km
        self.assertEqual({name: real[name] for name in ('fuel_price', 'consumption', 'road_rate', 'extra', 'repairs')},
                         {'fuel_price': '200', 'consumption': '30', 'road_rate': '7', 'extra': '300', 'repairs': '7000'})
        self.assertIn(real['stop_hours'], ('3.5', '4'))

    def test_what_is_not_known_is_left_out(self):
        for trip, known in (
            (self.trip(status='planned'), set()), (self.trip(currency='USD'), {'consumption'}), (self.trip(tolls=0), {'consumption', 'fuel_price'}),
        ):
            self.asked(trip)
            self.assertEqual(set(self.look(trip)['real']), known)
        self.assertEqual(self.look(self.trip()), {'expected': None})  # it never had an estimate
        trip = self.trip()
        self.asked(trip, units='miles per US gallon')
        self.assertEqual(self.look(trip), {'expected': None})

    # --- What the agent learns ---

    def test_a_typed_figure_that_is_wrong_again_and_again(self):
        self.usual(fuel_price='150', day_rate='9000')
        self.trip(3)
        self.trip(4)
        self.assertEqual(self.agent(), [])  # two trips are not a pattern
        self.trip(5)
        line, = self.agent()
        self.assertEqual((line['title'], line['offer']['figure']), (
            'Your usual fuel price looks too low', {'name': 'fuel_price', 'from': '150', 'to': '200'}))
        self.assertIn('3 of the last 3 trips', line['reason'])
        self.log_in(self.office)
        self.assertEqual(self.agent(), [])
        self.log_in(self.boss)
        response = self.client.post(f"/api/agent/{line['id']}/", {'decision': 'approve', 'version': line['version']}, format='json')
        self.assertIn('not fixed any more', response.data['result'])
        self.company.refresh_from_db()
        self.assertEqual(self.company.usual_costs, {'currency': 'KES', 'units': 'litres per 100 km', 'day_rate': '9000'})
        self.assertEqual(self.agent(), [])

    def test_small_mixed_or_other_differences_are_left_alone(self):
        for days, price in ((3, 200), (4, 150), (5, 200), (6, 150)):
            self.trip(days, fuel_price=price)
        self.usual(fuel_price='175')  # too high on two, too low on two
        self.assertEqual(self.agent(), [])
        self.usual(consumption='29', road_rate='10.5')  # nearly right
        self.assertEqual(self.agent(), [])
        self.usual(fuel_price='1', currency='USD')
        self.assertEqual(self.agent(), [])

    def test_dismissing_holds_until_another_figure_is_typed(self):
        for days in (3, 4, 5):
            self.trip(days)
        self.usual(road_rate='20')
        line, = self.agent()
        self.assertIn('may be higher than they need to be', line['reason'])
        self.client.post(f"/api/agent/{line['id']}/", {'decision': 'dismiss', 'version': line['version']}, format='json')
        self.assertEqual(self.agent(), [])
        self.usual(road_rate='25')
        self.assertEqual(len(self.agent()), 1)


class PumpTests(LoggedInTestCase):
    STATION = {'name': 'Total Voi', 'metres': 40.0}

    def setUp(self):
        self.me, self.boss, self.kenya = make_driver('me'), make_member('boss'), make_country()
        self.truck = make_vehicle(self.kenya)
        self.trip = make_trip(self.me, vehicle=self.truck)
        self.log_in(self.me.user)
        near = patch('myapp.pumps.nearest_fuel', return_value=self.STATION)
        self.near = near.start()
        self.addCleanup(near.stop)

    @staticmethod
    def photo(words=b'one'):
        return 'data:image/jpeg;base64,' + base64.b64encode(b'\xff\xd8\xff\xe0' + words + b'\xff\xd9').decode()

    def add(self, volume=100, odometer=1000, **extra):
        return self.client.post(f'/api/trips/{self.trip.id}/fuel/', {
            'volume': volume, 'odometer': odometer, 'cost': volume * 200, 'currency': 'KES', 'full_tank': True, 'lat': -3.39, 'lng': 38.57, **extra}, format='json')

    def check(self, about, response=None):
        """The level and words of one check on the newest fill-up"""
        line = (response or self.client.get(f'/api/trips/{self.trip.id}/fuel/')).data['fill_ups'][-1]
        return next(((one['level'], one['text']) for one in line['checks'] if one['about'] == about), None)

    def old(self, number, odometer, litres=30, price=200, **fields):
        return FillUp.objects.create(vehicle=self.truck, driver=self.me, litres=litres, odometer_km=odometer, cost=litres * price, currency='KES',
                                     filled_at=timezone.now() - timedelta(days=30 - number), **fields)

    # --- Receipts ---

    def test_a_receipt_is_kept_and_only_the_right_people_open_it(self):
        response = self.add(receipt=self.photo(), receipt_number=' A-1 ')
        self.assertEqual(response.status_code, 201)
        line, = response.data['fill_ups']
        self.assertEqual((self.check('receipt', response)[0], line['receipt_number'], line['can_add_receipt']), ('ok', 'A-1', True))
        url = f"/api/fuel/receipts/{line['receipts'][0]}/"
        for user, status in (
            (self.me.user, 200), (self.boss, 200), (make_member('office', 'dispatcher'), 200), (make_driver('other').user, 404),
            (make_member('stranger', company=make_company('Other Ltd')), 404),
        ):
            self.log_in(user)
            self.assertEqual(self.client.get(url).status_code, status, user)
        self.log_in(self.boss)
        response = self.client.get(url)
        self.assertEqual((response.content, response['Content-Type'], response['X-Content-Type-Options']), (
            base64.b64decode(self.photo().split(',')[1]), 'image/jpeg', 'nosniff'))
        self.client.credentials()
        self.assertEqual(self.client.get(url).status_code, 401)

    def test_a_receipt_can_come_later_but_never_be_replaced(self):
        fill_up = self.add().data['fill_ups'][0]
        self.assertEqual(self.check('receipt')[0], 'missing')
        self.trip.status = 'completed'
        self.trip.save()
        url = f"/api/fuel/{fill_up['id']}/receipt/"
        for words in (b'a', b'b', b'c'):
            self.assertEqual(self.client.post(url, {'receipt': self.photo(words)}, format='json').status_code, 201)
        self.assertEqual(self.client.post(url, {'receipt': self.photo(b'd')}, format='json').status_code, 400)
        self.assertEqual(self.client.delete(url).status_code, 405)
        self.assertEqual(self.check('receipt')[0], 'ok')
        self.log_in(make_driver('other').user)
        self.assertEqual(self.client.post(url, {'receipt': self.photo()}, format='json').status_code, 404)

    def test_what_is_not_a_photo_is_refused(self):
        page = 'data:text/html;base64,' + base64.b64encode(b'<script>').decode()
        for number, bad in enumerate((page, 'hello', 'data:image/jpeg;base64,PHNjcmlwdD4=', self.photo(b'x' * 1_600_000), 'data:image/jpeg;base64,***')):
            with self.subTest(number):
                self.assertIn('receipt', self.add(receipt=bad).data)
        self.assertFalse(FillUp.objects.exists())

    def test_the_same_paper_twice(self):
        self.add(receipt=self.photo(), receipt_number='7')
        self.add(odometer=1500, receipt=self.photo())
        self.assertEqual(self.check('receipt'), ('check', 'The same photo is on another fill-up.'))
        self.assertIn('Receipt number 7', self.check('receipt', self.add(odometer=1900, receipt_number='7', receipt=self.photo(b'new')))[1])

    # --- Place and time ---

    def test_the_place(self):
        self.assertEqual(self.check('place', self.add()), ('ok', "At Total Voi, by the phone's place."))
        self.near.return_value = {'name': '', 'metres': 640.0}
        self.assertEqual(self.check('place'), ('ok', 'About 600 m from a fuel station.'))
        self.near.return_value = None
        self.assertEqual(self.check('place')[0], 'check')
        self.assertEqual(self.check('place', self.add(odometer=1200, stopped_seconds=600, stopped_lat=-3.5, stopped_lng=38.57))[0], 'check')
        self.assertIn('moved', self.check('place')[1])
        # The office says that this place is fine, such as the company's own tank
        mark_checked(FillUp.objects.first(), self.boss)
        self.assertEqual(self.check('place', self.add(odometer=1400)), ('ok', 'At a place your office has checked before.'))

    def test_a_phone_without_a_place(self):
        response = self.client.post(f'/api/trips/{self.trip.id}/fuel/', {
            'volume': 50, 'odometer': 10, 'cost': 1, 'currency': 'KES', 'full_tank': True}, format='json')
        self.assertEqual((self.check('place', response)[0], self.check('stay', response)[0]), ('unknown', 'unknown'))

    def test_how_long_the_truck_stopped(self):
        self.assertEqual(self.check('stay', self.add(volume=300, stopped_seconds=1200)), ('ok', 'Stopped for at least 20 min.'))
        self.assertEqual(self.check('stay', self.add(volume=300, odometer=1500, stopped_seconds=60))[0], 'check')

    def test_the_duty_log_fills_in_the_time(self):
        now = timezone.now()
        for status, minutes in (('driving', 300), ('on_duty', 50), ('off_duty', 45), ('driving', 10)):
            DutyChange.objects.create(driver=self.me, trip=self.trip, status=status, started_at=now - timedelta(minutes=minutes))
        self.add(seconds_ago=40 * 60)
        self.assertEqual(self.check('stay'), ('ok', 'Stopped for 40 min.'))
        self.assertEqual(self.check('stay', self.add(odometer=1500, seconds_ago=60))[0], 'unknown')  # still driving, by the log

    def test_which_station_this_is(self):
        self.assertEqual(self.client.get('/api/fuel/here/?lat=-3.39&lng=38.57').data, {'station': {'name': 'Total Voi', 'metres': 40}})
        self.assertEqual(self.client.get('/api/fuel/here/?lat=nan&lng=1').status_code, 400)

    # --- Price and use ---

    def test_an_odd_price_and_too_much_fuel(self):
        for number in range(5):
            self.old(number, 700 + number * 300, litres=90)  # 30 litres for 100 km
        self.assertEqual((self.check('price', self.add(90, 2200))[0], self.check('use')[0]), ('ok', 'ok'))
        response = self.add(180, 2500, cost=180 * 260)
        self.assertEqual(self.check('price', response), ('check', 'The price is 30% higher than you usually pay. Compare it with the receipt.'))
        self.assertEqual(self.check('use', response), ('check', 'That is 100% more fuel than this truck usually burns over the same distance.'))

    def test_one_mistyped_odometer_does_not_spoil_the_rest(self):
        for number in range(5):
            self.old(number, 700 + number * 300, litres=90)
        response = self.add(90, 900000)
        self.assertIn('odometer may have been typed wrong', self.check('use', response)[1])
        good = FillUp.objects.get(odometer_km=1300)
        self.assertIn('fits', Looker(self.me.company, [good]).look(good)[-1]['text'])

    # --- For the office ---

    def test_the_office_checks_it_and_the_driver_sees_that(self):
        self.near.return_value = None
        fill_up = self.add(receipt=self.photo()).data['fill_ups'][0]
        self.assertEqual(self.client.get('/api/office/fuel/').status_code, 403)
        self.assertEqual(self.client.post(f"/api/office/fuel/{fill_up['id']}/", {'note': ''}).status_code, 403)
        self.log_in(make_member('stranger', company=make_company('Other Ltd')))
        self.assertEqual(self.client.get('/api/office/fuel/?show=all').data['fill_ups'], [])
        self.assertEqual(self.client.post(f"/api/office/fuel/{fill_up['id']}/", {'note': ''}).status_code, 404)
        self.log_in(self.boss)
        data = self.client.get('/api/office/fuel/').data
        self.assertEqual((data['counts'], data['fill_ups'][0]['truck']), ({'check': 1, 'missing': 0, 'all': 1}, 'KDA 123A'))
        url = f"/api/office/fuel/{fill_up['id']}/"
        self.assertEqual([self.client.post(url, {'note': 'Our own tank'}).status_code for _ in range(2)], [200, 400])
        self.assertEqual(self.client.get('/api/office/fuel/').data['counts']['check'], 0)
        self.log_in(self.me.user)
        checked = self.client.get(f'/api/trips/{self.trip.id}/fuel/').data['fill_ups'][0]['checked']
        self.assertEqual((checked['by'], checked['note']), ('boss', 'Our own tank'))

    def test_the_agent_asks_for_receipts_and_shows_what_does_not_fit(self):
        self.near.return_value = None
        self.add()
        FillUp.objects.update(filled_at=timezone.now() - timedelta(days=1))
        self.log_in(self.boss)
        found = {line['title']: line for line in self.client.get('/api/agent/').data['suggestions'] if 'uel' in line['title']}
        self.assertEqual(sorted(line['action'] for line in found.values()), ['check', 'message'])
        line = found['Asha Test: 1 fuel receipt is missing']
        self.assertIn('KES 20,000.00', line['message'])
        line = next(line for line in found.values() if line['action'] == 'check')
        self.client.post(f"/api/agent/{line['id']}/", {'decision': 'approve', 'version': line['version']}, format='json')
        self.assertEqual(FillUp.objects.get().checked_by, self.boss)

    def test_a_page_of_fill_ups_stays_quick(self):
        for number in range(12):
            self.old(number, 1000 + number * 300, location=Point(38.57, -3.39))
        self.log_in(self.boss)
        with CaptureQueriesContext(connection) as few:
            self.assertEqual(len(self.client.get('/api/office/fuel/?show=all').data['fill_ups']), 12)
        self.assertLess(len(few), 20)


class ReturnTests(MatcherCase):
    """Asha and KAA 1 are free in Nairobi and came from Mombasa. Ben and KBB 2 are the other way round."""

    def ask_for(self, at='Mombasa', to='Nairobi', days=1, weight=9000, company=None, **fields):
        return LoadRequest.objects.create(
            company=company or self.asha.company, company_name='Sisal Ltd', email='sisal@example.com', pickup_town=self.towns[at], pickup_name=at,
            drop_off_town=self.towns[to], drop_off_name=to, pickup_date=timezone.localdate() + timedelta(days=days), cargo='Sisal',
            weight_kg=weight, **fields)

    def legs(self):
        response = self.client.get('/api/office/returns/')
        self.assertEqual(response.status_code, 200)
        return {leg['truck']: leg for leg in reversed(response.data['legs'])}  # the first drive of each truck

    def test_a_request_the_other_way_fills_the_empty_drive(self):
        request = self.ask_for()
        legs = self.legs()
        option, = legs['KBB 2']['options']
        self.assertEqual((option['kind'], option['id'], option['name'], option['check']), ('request', request.id, 'Sisal Ltd', []))
        self.assertEqual((option['pickup'], option['drop_off'], option['empty']['value']), ('Mombasa', 'Nairobi', 0))
        self.assertEqual(option['saved'], legs['KBB 2']['empty'])  # the whole way back is loaded
        self.assertEqual(option['start'].hour, 8)
        self.assertIn(f'/trips/new?request={request.id}&driver={self.ben.id}&truck={self.far.id}&at=', option['link'])
        self.assertIn('&to=', option['link'])  # the client gave no delivery date
        self.assertEqual(legs['KAA 1']['options'], [])  # it would be the wrong way for this truck
        self.assertEqual(Trips.objects.filter(status='planned').count(), 0)  # looking changes nothing

    def test_part_of_the_way_still_helps(self):
        self.ask_for('Voi', 'Nairobi')
        leg = self.legs()['KBB 2']
        option, = leg['options']
        self.assertAlmostEqual(option['saved']['value'] + option['empty']['value'], leg['empty']['value'], delta=2)
        self.assertGreater(option['empty']['value'], 100)
        self.ask_for('Voi', 'Mombasa')  # back to where it stands
        self.assertEqual(len(self.legs()['KBB 2']['options']), 1)

    def test_a_planned_trip_without_a_truck_counts_too(self):
        trip = self.trip(self.asha, None, 24, 60, self.mombasa, self.nairobi)
        option, = self.legs()['KBB 2']['options']
        self.assertEqual((option['kind'], option['link']), ('trip', f'/trips/{trip.id}/edit?driver={self.ben.id}&truck={self.far.id}'))
        self.assertIn('planned for Asha Test now', ' '.join(option['check']))

    def test_what_makes_it_impossible_is_said(self):
        def why():
            leg = self.legs()['KBB 2']
            self.assertEqual(leg['options'], [])
            return leg['missed'][0]['why']
        request = self.ask_for(weight=30000)
        self.assertEqual(why(), 'KBB 2 can only carry 28,000 kg')
        LoadRequest.objects.filter(id=request.id).update(weight_kg=9000)
        Vehicle.objects.filter(id=self.far.id).update(insurance_expiry=timezone.localdate())
        self.assertIn('papers that run out first: insurance', why())
        Vehicle.objects.filter(id=self.far.id).update(insurance_expiry=timezone.localdate() + timedelta(days=90))
        Driver.objects.filter(id=self.ben.id).update(licence_expiry=timezone.localdate())
        self.assertIn('Ben Test has a licence that runs out', why())
        Driver.objects.filter(id=self.ben.id).update(licence_expiry=None)
        self.assertIn('licence date is not recorded', ' '.join(self.legs()['KBB 2']['options'][0]['check']))
        self.ben.user.is_active = False
        self.ben.user.save()
        self.assertEqual(why(), 'Ben Test no longer has access')

    def test_the_next_trip_must_not_be_missed(self):
        load_at = datetime.combine(timezone.localdate() + timedelta(days=1), datetime.min.time(), timezone.get_current_timezone()) + timedelta(hours=8)
        begins = (load_at - self.now) / timedelta(hours=1)
        self.ask_for()
        after = self.trip(self.ben, self.far, begins + 4, begins + 20, self.nairobi, self.voi)
        leg = self.legs()['KBB 2']
        self.assertEqual((leg['next_trip'], leg['goal'], leg['options']), (after.id, 'Nairobi', []))
        self.assertIn(f'would miss trip {after.id} afterwards', leg['missed'][0]['why'])
        Trips.objects.filter(id=after.id).update(pickup_time=self.now + timedelta(hours=begins + 40), drop_off_time=self.now + timedelta(hours=begins + 60))
        self.assertEqual(len(self.legs()['KBB 2']['options']), 1)

    def test_only_trucks_and_loads_that_are_really_free(self):
        self.ask_for(days=6)  # nobody waits a week
        self.ask_for(days=2, status='declined')
        self.ask_for(days=2, company=make_company('Rival'))
        self.assertEqual(self.legs()['KBB 2']['options'], [])
        late = self.trip(self.ben, self.far, -30, -2, self.nairobi, self.mombasa, 'in_progress')
        self.assertNotIn('KBB 2', self.legs())  # it is late, so nobody knows when it is free
        late.delete()
        self.trip(self.ben, self.far, 5, 30, self.mombasa, self.mombasa)
        self.assertNotIn('KBB 2', self.legs())  # the next pickup is right there

    def test_who_may_look(self):
        self.ask_for()
        self.log_in(self.ben.user)
        self.assertEqual(self.client.get('/api/office/returns/').status_code, 403)
        self.log_in(make_member('rival', company=make_company('Rival')))
        self.assertEqual(self.legs(), {})

    def test_without_a_load_a_client_near_there_is_asked(self):
        sisal = Client.objects.create(company=self.asha.company, company_name='Sisal Ltd', contact_person='Amina', email='sisal@example.com')
        silent = Client.objects.create(company=self.asha.company, company_name='No contact')
        secret = Client.objects.create(company=self.asha.company, company_name='Secret Cargo', email='secret@example.com')
        for client in (sisal, silent):
            self.trip(self.asha, None, -900, -880, self.mombasa, self.voi, 'completed', client=client)
        Trips.objects.filter(vehicle=self.far).update(client=secret)
        leg = self.legs()['KBB 2']
        client, = leg['clients']
        self.assertEqual((client['name'], client['loads'], client['contact']['email']), ('Sisal Ltd', 1, 'sisal@example.com'))
        self.assertIn('empty truck, which can carry 28,000 kg, in Mombasa', client['message'])
        self.assertIn('going towards Nairobi', client['message'])
        self.assertNotIn('Secret', client['message'])

        self.client.get('/api/agent/')
        mine = Suggestion.objects.filter(key=f"empty_return:{leg['trip']}", status='open')
        line = mine.get()
        self.assertEqual((line.action, line.offer['contact']['email']), ('message', 'sisal@example.com'))
        self.ask_for()  # now there is a load, so nobody needs asking
        self.client.get('/api/agent/')
        self.assertFalse(mine.exists())
        self.assertIn('saves', Suggestion.objects.get(key__startswith='return_load', status='open').reason)

    def test_one_load_is_not_promised_to_two_trucks(self):
        self.done(self.driver('cara', 'Cara'), self.truck('KCC 3'), self.nairobi, self.mombasa)
        self.ask_for()
        self.assertEqual([len(leg['options']) for name, leg in self.legs().items() if name != 'KAA 1'], [1, 1])  # the office may choose
        self.client.get('/api/agent/')
        self.assertEqual(Suggestion.objects.filter(key__startswith='return_load').count(), 1)


class MatcherTests(MatcherCase):
    def test_the_nearest_pair_comes_first_and_says_why(self):
        found = self.match(weight=9000)
        self.assertEqual(self.names(found), [('KAA 1', 'Asha'), ('KBB 2', 'Ben')])
        best, other = found['options']
        self.assertIn('KAA 1 is already in the pickup town', best['good'])
        self.assertIn('Carries 28,000 kg, and the load is 9,000 kg', best['good'])
        self.assertEqual((best['check'], best['late_minutes'], best['late_start_minutes']), ([], 0, 0))
        # An hour to load, about 330 km at 60 km an hour, and an hour of rest
        self.assertAlmostEqual((best['arrival'] - self.now) / timedelta(hours=1), 24 + 7.5, delta=0.7)
        self.assertAlmostEqual(other['empty']['value'], 485, delta=30)

    def test_who_is_left_out_and_why(self):
        busy = self.trip(self.asha, self.near, 20, 30, self.nairobi, self.voi)
        self.truck('KCC 3', insurance_expiry=timezone.localdate())
        self.truck('KDD 4', capacity_kg=1000)
        self.driver('old', 'Old', licence_expiry=timezone.localdate())
        gone = self.driver('gone', 'Gone')
        User.objects.filter(id=gone.user_id).update(is_active=False)
        found = self.match(weight=9000)
        self.assertEqual(self.names(found), [('KBB 2', 'Ben')])
        self.assertEqual(self.why(found, 'Asha'), f'is on trip {busy.id} then')
        self.assertIn('insurance on', self.why(found, 'KCC 3'))
        self.assertEqual(self.why(found, 'KDD 4'), 'can only carry 1,000 kg')
        self.assertIn('licence that runs out', self.why(found, 'Old'))
        self.assertNotIn('Gone', str(found))

    def test_a_late_trip_blocks_until_it_is_delivered(self):
        late = self.trip(self.asha, self.near, -10, -1, self.mombasa, self.nairobi, 'in_progress')
        self.assertIn('nobody knows when it ends', self.why(self.match(), 'KAA 1'))
        TripStep.objects.create(trip=late, driver=self.asha, kind='delivered', happened_at=self.now)
        self.assertEqual(self.names(self.match())[0], ('KAA 1', 'Asha'))

    def test_a_truck_that_will_be_there_by_then(self):
        """Ben's truck gets to Nairobi before the pickup, and Asha's has left for Mombasa."""
        self.trip(self.ben, self.far, 1, 14, self.mombasa, self.nairobi)
        self.trip(self.asha, self.near, 1, 14, self.nairobi, self.mombasa)
        best = self.match(start=30, end=60)['options'][0]
        self.assertEqual((best['truck']['name'], best['driver']['name'].split()[0]), ('KBB 2', 'Ben'))
        self.assertTrue(any('is free after trip' in line for line in best['good']))

    def test_too_little_time_or_hours_is_said(self):
        DutyChange.objects.create(
            driver=self.asha, status='driving', started_at=self.now - timedelta(hours=8), location=Point(*self.nairobi))
        fresh = self.driver('cat', 'Cat')
        DutyChange.objects.create(driver=fresh, status='off_duty', started_at=self.now, location=Point(*self.nairobi))
        found = self.match(start=0.1, end=9)
        self.assertEqual(self.names(found)[0], ('KAA 1', 'Cat'))  # Asha has driven her 8 hours
        self.assertEqual(found['options'][0]['late_minutes'], 0)
        self.assertGreater(found['options'][1]['late_start_minutes'], 300)  # from Mombasa

    def test_unknown_things_are_warnings(self):
        DutyChange.objects.all().delete(), Trips.objects.all().delete()
        uganda = make_country('UG', 'Uganda', 'UGX')
        Vehicle.objects.all().delete()
        make_vehicle(uganda, registration_number='UBA 1')
        Driver.objects.update(licence_expiry=None)
        checks = ' '.join(self.match(weight=5000)['options'][0]['check'])
        for words in ('where UBA 1 is', 'where Asha', 'can carry is not recorded', 'No date recorded', 'licence date', 'rules for Uganda'):
            self.assertIn(words, checks)

    def test_the_next_trip_and_equal_drivers(self):
        after = self.trip(self.asha, self.near, 49, 60, self.nairobi, self.voi)
        self.assertIn(f'may not reach trip {after.id} in time', ' '.join(self.match()['options'][0]['check']))
        idle = self.driver('dan', 'Dan')
        DutyChange.objects.create(driver=idle, status='off_duty', started_at=self.now, location=Point(*self.nairobi))
        after.delete()
        self.assertEqual(self.names(self.match())[0], ('KAA 1', 'Dan'))  # Asha already had a trip lately

    def test_changing_a_trip_does_not_count_the_trip_itself(self):
        trip = self.trip(self.asha, self.near, 24, 48, self.nairobi, self.voi)
        question = {'trip': trip.id, 'start': trip.pickup_time.isoformat(), 'end': trip.drop_off_time.isoformat()}
        response = self.client.get('/api/office/match/', question)
        self.assertEqual(self.names(response.data)[0], ('KAA 1', 'Asha'))

    def test_bad_questions_and_other_people(self):
        self.match(start=-100, end=None, code=400)
        self.match(start=30, end=20, code=400)
        self.match(weight='nan', code=400)
        self.assertEqual(self.client.get('/api/office/match/', {'start': self.now.isoformat()}).status_code, 400)
        self.assertEqual(self.names(self.match(end=None))[0], ('KAA 1', 'Asha'))
        self.assertEqual(self.match(type='tanker')['options'], [])
        trip = Trips.objects.first()
        self.log_in(make_member('rival', company=make_company('Rival')))
        found = self.match()
        self.assertEqual((found['options'], found['left_out']), ([], []))
        self.match(trip=trip.id, code=404)
        self.log_in(self.asha.user)
        self.match(code=403)

    def test_a_large_company_is_answered_quickly(self):
        for number in range(40):
            self.done(self.driver(f'd{number}', f'D{number}'), self.truck(f'KX {number}'), self.nairobi, self.voi)
        self.match()  # loads the roads
        with CaptureQueriesContext(connection) as queries:
            begun = time.perf_counter()
            self.assertEqual(len(self.match()['options']), 3)
        print(f'\nmatched 42 trucks in {time.perf_counter() - begun:.2f} s')
        self.assertLess(len(queries), 60)


class OfferTests(MatcherCase):
    """Uses the same drivers and trucks as the matcher: Asha and KAA 1 in Nairobi, Ben and KBB 2 in Mombasa."""

    def setUp(self):
        super().setUp()
        self.office = User.objects.get(username='office')
        self.job = self.trip(self.asha, self.near, 24, 48, self.nairobi, self.voi)

    def ask(self, code=200, trip=None, **who):
        self.log_in(self.office)
        response = self.client.post(f'/api/office/trips/{(trip or self.job).id}/ask/', who, format='json')
        self.assertEqual(response.status_code, code, response.data)
        return TripOffer.objects.filter(trip=trip or self.job, is_current=True).first()

    def answer(self, driver, offer, answer='accept', code=200, **data):
        self.log_in(driver.user)
        response = self.client.post(f'/api/trips/{offer.trip_id}/offer/', {'offer': offer.id, 'answer': answer, **data}, format='json')
        self.assertEqual(response.status_code, code, response.data)
        offer.refresh_from_db()
        return response.data

    def mine(self, driver):
        self.log_in(driver.user)
        return self.client.get('/api/offers/').data['offers']

    def bell(self, user):
        self.log_in(user)
        return [item['kind'] for item in self.client.get('/api/notifications/').data['items']]

    def agent(self):
        self.log_in(self.office)
        return {line['title'].split(':')[0]: line for line in self.client.get('/api/agent/').data['suggestions']}

    def edit(self, **changes):
        self.log_in(self.office)
        self.assertEqual(self.client.patch(f'/api/office/trips/{self.job.id}/', changes, format='json').status_code, 200)

    def test_a_driver_is_asked_and_accepts(self):
        self.assertEqual(self.bell(self.asha.user), ['new_trip'])  # planned without asking, as before
        offer = self.ask()
        self.assertEqual(self.bell(self.asha.user), ['offer'])
        shown, = self.mine(self.asha)
        self.assertEqual((shown['truck'], shown['late_minutes'], shown['clash'], shown['has_rules']), ('KAA 1', 0, '', True))
        self.answer(self.asha, offer)
        self.answer(self.asha, offer)  # sent twice
        self.assertEqual((offer.status, offer.late_minutes), ('accepted', 0))
        self.assertEqual((self.mine(self.asha), self.bell(self.office)), ([], ['accepted']))

    def test_saying_no_takes_it_off_their_list_and_can_be_undone(self):
        offer = self.ask()
        self.answer(self.asha, offer, 'decline', 400)  # needs a reason
        self.answer(self.asha, offer, 'accept', 400, reason='rest')
        self.answer(self.asha, offer, 'decline', reason='personal', note='Family')
        self.assertNotIn(self.job.id, [trip['id'] for trip in self.client.get('/api/trips/').data])
        self.assertEqual(self.client.get(f'/api/trips/{self.job.id}/').status_code, 404)
        self.assertEqual(self.bell(self.asha.user), [])
        self.assertEqual(self.bell(self.office), ['declined'])
        self.assertEqual(self.mine(self.asha)[0]['status'], 'declined')
        self.answer(self.asha, offer)
        self.assertEqual((offer.status, offer.reason, offer.note), ('accepted', '', ''))
        self.answer(self.asha, offer, 'decline', reason='personal')  # and something can come up later
        Trips.objects.filter(id=self.job.id).update(status='in_progress')
        self.answer(self.asha, offer, 'accept', 400)

    def test_the_agent_offers_it_to_the_next_best(self):
        self.answer(self.asha, self.ask(), 'decline', reason='personal')
        line = self.agent()['Asha Test said no']
        self.assertEqual((line['action'], line['offer']['next']['driver']['name'], line['urgent']), ('offer', 'Ben Test', True))
        response = self.client.post(f"/api/agent/{line['id']}/", {'decision': 'approve', 'version': line['version']}, format='json')
        self.assertIn('offered to Ben Test', response.data['result'])
        self.job.refresh_from_db()
        self.assertEqual(self.job.driver, self.ben)
        self.assertEqual(len(self.mine(self.ben)), 1)
        self.assertEqual(self.mine(self.asha), [])
        self.assertEqual(self.job.offers.count(), 2)  # her answer is kept
        found = self.client.get('/api/office/match/', {'trip': self.job.id, 'another': True, 'start': self.job.pickup_time.isoformat()})
        self.assertEqual(found.status_code, 403)  # Asha is not the office
        self.log_in(self.office)
        found = self.client.get('/api/office/match/', {'trip': self.job.id, 'another': True, 'start': self.job.pickup_time.isoformat()}).data
        self.assertEqual((self.why(found, 'Asha'), self.why(found, 'Ben')), ('said no to this trip', 'already has this trip'))

    def test_an_unsafe_trip_is_not_passed_on(self):
        offer = self.ask()
        for reason, words in (('time', 'Give the trip more time first'), ('route', 'Sort out the route')):
            self.answer(self.asha, offer, 'decline', reason=reason, note='Bandits' if reason == 'route' else '')
            offer.status = 'open'
            line = self.agent()['Asha Test said no for safety']
            self.assertEqual(line['action'], 'check')
            self.assertIn(words, line['reason'])
            self.answer(self.asha, offer)
        # Close enough to get there within Kenya's 8 hours. From Mombasa it is just too far.
        Trips.objects.filter(vehicle=self.far).update(drop_off_location=Point(*self.voi))
        self.answer(self.asha, offer, 'decline', reason='truck')
        line = self.agent()['Asha Test said no for safety']
        self.assertEqual(line['offer']['next']['truck']['name'], 'KBB 2')  # never the truck she called unsafe
        self.assertIn('Have KAA 1 checked before anyone drives it', line['reason'])
        Vehicle.objects.filter(id=self.far.id).update(insurance_expiry=timezone.localdate())
        self.assertEqual(self.agent()['Asha Test said no for safety']['action'], 'check')

    def test_what_the_hours_showed_is_kept(self):
        Trips.objects.filter(id=self.job.id).update(drop_off_time=self.job.pickup_time + timedelta(hours=4))
        offer = self.ask()
        self.assertGreater(self.mine(self.asha)[0]['late_minutes'], 120)
        self.answer(self.asha, offer, 'decline', reason='rest', seconds_ago=3600)
        self.assertGreater(offer.late_minutes, 120)
        self.assertIsNotNone(offer.sent_at)
        self.assertGreaterEqual(offer.answered_at, offer.asked_at)
        self.assertIn('late, with every rest', self.agent()['Asha Test said no for safety']['reason'])

    def test_a_clash_a_team_and_no_truck(self):
        self.ask()
        other = self.trip(self.asha, None, 30, 40, self.nairobi, self.voi)
        self.assertEqual(self.mine(self.asha)[0]['clash'], f'is on trip {other.id} then')
        self.answer(self.asha, self.ask(trip=other), 'decline', reason='personal')
        self.assertEqual(self.mine(self.asha)[0]['clash'], '')
        Trips.objects.filter(id=self.job.id).update(co_driver=self.ben)
        self.assertEqual((self.mine(self.asha)[0]['is_team'], self.mine(self.asha)[0]['arrival']), (True, None))
        Trips.objects.filter(id=self.job.id).update(co_driver=None, vehicle=None)
        self.assertIsNone(self.mine(self.asha)[0]['arrival'])

    def test_other_times_ask_again_but_small_changes_do_not(self):
        offer = self.ask()
        self.answer(self.asha, offer)
        self.edit(cargo=[{'description': 'Tea', 'quantity': 1}])
        offer.refresh_from_db()
        self.assertTrue(offer.is_current)
        self.edit(drop_off_time=(self.now + timedelta(hours=60)).isoformat())
        offer.refresh_from_db()
        self.assertEqual((offer.is_current, offer.status), (False, 'accepted'))
        self.assertTrue(self.mine(self.asha)[0]['is_changed'])
        self.answer(self.asha, offer, code=400)  # the old question
        self.edit(status='cancelled')
        self.assertEqual(self.mine(self.asha), [])
        self.assertEqual(self.job.offers.filter(status='withdrawn').count(), 1)

    def test_the_trip_form_can_ask(self):
        self.log_in(self.office)
        details = {
            'pickup_town': self.towns['Nairobi'].id, 'drop_off_town': self.towns['Voi'].id, 'driver': self.asha.id, 'co_driver': self.ben.id,
            'pickup_time': (self.now + timedelta(hours=70)).isoformat(), 'drop_off_time': (self.now + timedelta(hours=90)).isoformat()}
        for ask, count in ((True, 2), (False, 0)):  # both drivers are asked
            made = self.client.post('/api/office/trips/', {**details, 'ask_driver': ask}, format='json').data
            self.assertEqual((made['ask_driver'], TripOffer.objects.filter(trip=made['id']).count()), (ask, count))

    def test_no_answer_reaches_the_office(self):
        offer = self.ask()
        self.assertAlmostEqual((offer.answer_by - self.now) / timedelta(hours=1), 12, delta=0.1)
        self.assertEqual(self.bell(self.office), [])
        TripOffer.objects.update(answer_by=self.now)
        self.assertEqual(self.bell(self.office), ['no_answer'])
        line = self.agent()['Asha Test has not answered']
        self.assertEqual(line['action'], 'message')
        self.assertIn('Saying no is fine', line['message'])

    def test_who_may_ask_and_answer(self):
        offer = self.ask()
        self.answer(self.ben, offer, code=404)
        rival = make_company('Rival')
        self.log_in(make_member('rival', company=rival))
        for method, page in (('get', f'trips/{self.job.id}/offer'), ('post', f'office/trips/{self.job.id}/ask')):
            self.assertEqual(getattr(self.client, method)(f'/api/{page}/').status_code, 404)
        self.log_in(self.asha.user)
        self.assertEqual(self.client.post(f'/api/office/trips/{self.job.id}/ask/').status_code, 403)
        self.ask(400, driver=make_driver('spy', rival).id)
        gone = self.driver('gone', 'Gone')
        User.objects.filter(id=gone.user_id).update(is_active=False)
        self.ask(400, driver=gone.id)
        Trips.objects.filter(id=self.job.id).update(co_driver=self.ben)
        self.ask(400, driver=self.ben.id)
        Trips.objects.filter(id=self.job.id).update(status='in_progress')
        self.ask(400)


class SiteTests(LoggedInTestCase):
    embu, voi = Point(37.45, -0.54), Point(38.57, -3.39)

    def setUp(self):
        self.now, self.kenya = timezone.now(), make_country()
        make_town(self.kenya, 'Embu', -0.54, 37.45), make_town(self.kenya, 'Voi', -3.39, 38.57)
        self.me, self.boss, self.office = make_driver('me'), make_member('boss'), make_member('office', 'dispatcher')
        self.company = self.me.company
        self.tea = Client.objects.create(
            company=self.company, company_name='Tea', email='tea@example.com', free_waiting_minutes=60, waiting_rate=1000, waiting_currency='KES')
        self.log_in(self.boss)

    def visit(self, days_ago, waited, late=0, client='tea', driver=None, end=True, status='completed', **fields):
        """A finished trip that waited this many hours at the drop-off in Voi, and came this many hours late."""
        start = self.now - timedelta(days=days_ago)
        trip = make_trip(
            driver or self.me, client=self.tea if client == 'tea' else client, status=status, pickup_location=self.embu,
            drop_off_location=self.voi, pickup_time=start, drop_off_time=start + timedelta(hours=8), **fields)
        arrived = trip.drop_off_time + timedelta(hours=late)
        self.step(trip, 'arrived_drop_off', arrived, planned_at=trip.drop_off_time, free_minutes=60)
        if end:
            self.step(trip, 'delivered', arrived + timedelta(hours=waited))
        return trip

    def step(self, trip, kind, time, **fields):
        return TripStep.objects.create(trip=trip, driver=trip.driver, kind=kind, happened_at=time, **fields)

    def sites(self):
        response = self.client.get('/api/office/sites/')
        self.assertEqual(response.status_code, 200)
        return response.data['sites']

    def rate(self, trip, stop='drop_off', driver=None, code=200, **answers):
        self.log_in((driver or self.me).user)
        response = self.client.post(f'/api/trips/{trip.id}/sites/', {'stop': stop, **answers}, format='json')
        self.assertEqual(response.status_code, code, response.data)
        return response.data

    def test_the_facts_of_a_slow_site(self):
        for days, waited, late in ((40, 0.5, 0), (30, 3, 0), (20, 4, 1), (10, 5, 0)):
            self.visit(days, waited, late)
        self.visit(5, 0, end=False)  # the last step was missed
        site, = self.sites()
        self.assertEqual(
            (site['place'], site['stop'], site['visits'], site['known'], site['level']), ('Voi', 'drop_off', 5, 4, 'slow'))
        self.assertEqual((site['usual_minutes'], site['worst_minutes'], site['over_visits']), (210, 300, 3))
        self.assertEqual((site['lost_minutes'], site['late_visits']), (120 + 180 + 240, 1))
        self.assertEqual((site['worth']['amount'], site['worth']['currency']), (Decimal('9000.00'), 'KES'))
        self.log_in(self.office)
        self.assertNotIn('worth', self.sites()[0])  # money is for owners
        self.assertNotIn('has_rate', self.sites()[0])

    def test_no_verdict_from_too_few_visits(self):
        self.visit(20, 9), self.visit(10, 9)
        self.assertEqual(self.sites()[0]['level'], 'new')
        self.visit(5, 9, client=None), self.visit(400, 9), self.visit(4, 9, status='cancelled')
        self.assertEqual(self.sites()[0]['visits'], 2)
        self.visit(3, 0.1), self.visit(2, 0.1), self.visit(1.9, 0.1), self.visit(1.8, 0.1)
        self.assertEqual(self.sites()[0]['level'], 'mixed')

    def test_companies_never_see_each_other(self):
        self.visit(10, 5)
        rival = make_company('Rival')
        self.log_in(make_member('rival', company=rival))
        self.assertEqual(self.sites(), [])
        self.log_in(self.me.user)
        self.assertEqual(self.client.get('/api/office/sites/').status_code, 403)

    def test_a_driver_says_what_they_found(self):
        trip = self.visit(1, 3, status='in_progress')
        self.rate(trip, code=400)  # nothing answered
        self.rate(trip, is_safe=False, note='Dark yard')
        stops = self.rate(trip, is_safe=True, has_toilet=False, seconds_ago=7200)['stops']  # changed their mind
        self.assertEqual((stops[1]['mine']['is_safe'], stops[1]['mine']['note']), (True, ''))
        rating = StopRating.objects.get()
        self.assertIsNotNone(rating.sent_at)
        self.rate(trip, stop='pickup', is_safe=True)  # they are past it
        self.log_in(self.boss)
        answers = self.sites()[0]['answers']
        self.assertEqual((answers['is_safe'], answers['has_toilet'], answers['has_parking']), (
            {'yes': 1, 'total': 1}, {'yes': 0, 'total': 1}, {'yes': 0, 'total': 0}))
        self.assertNotIn('Asha', str(self.sites()))
        self.assertEqual(self.client.post(f'/api/trips/{trip.id}/sites/', {'stop': 'pickup', 'is_safe': True}, format='json').status_code, 403)
        self.rate(trip, driver=make_driver('other'), code=404, is_safe=True)
        planned = make_trip(self.me, client=self.tea)
        self.rate(planned, stop='pickup', code=400, is_safe=True)

    def test_a_driver_knows_what_to_expect_before_saying_yes(self):
        for days in (30, 20, 10):
            self.rate(self.visit(days, 4), is_safe=True, note='Gate B')
        soon = self.now + timedelta(days=1)
        trip = make_trip(
            self.me, client=self.tea, pickup_location=self.embu, drop_off_location=self.voi, vehicle=make_vehicle(self.kenya),
            pickup_time=soon, drop_off_time=soon + timedelta(hours=20))
        stops = self.client.get(f'/api/trips/{trip.id}/sites/').data['stops']
        self.assertIsNone(stops[0]['site'])
        self.assertEqual((stops[1]['site']['usual_minutes'], stops[1]['site']['notes'][0]['note']), (240, 'Gate B'))
        self.log_in(self.boss)
        self.client.post(f'/api/office/trips/{trip.id}/ask/')
        self.log_in(self.me.user)
        offer, = self.client.get('/api/offers/').data['offers']
        self.assertEqual([one['site'] and one['site']['level'] for one in offer['sites']], [None, 'slow'])

    def test_slow_loading_moves_the_arrival(self):
        soon = self.now + timedelta(days=1)
        trip = make_trip(
            self.me, client=self.tea, pickup_location=self.embu, drop_off_location=self.voi, vehicle=make_vehicle(self.kenya),
            pickup_time=soon, drop_off_time=soon + timedelta(hours=20))

        def ask():
            found = self.client.get('/api/office/match/', {'trip': trip.id, 'client': self.tea.id, 'start': soon.isoformat()}).data
            return found['loading'], found['options'][0]['arrival']
        loading, before = ask()
        self.assertEqual(loading, {'minutes': 60, 'is_known': False})
        for days in (30, 20, 10):
            start = self.now - timedelta(days=days)
            past = make_trip(self.me, client=self.tea, status='completed', pickup_location=self.embu, drop_off_location=self.voi, pickup_time=start, drop_off_time=start + timedelta(hours=9))
            self.step(past, 'arrived_pickup', start, planned_at=start, free_minutes=60)
            self.step(past, 'left_pickup', start + timedelta(hours=4))
        loading, after = ask()
        self.assertEqual(loading, {'minutes': 240, 'is_known': True})
        self.assertAlmostEqual((after - before) / timedelta(hours=1), 3, delta=0.1)

    def test_the_agent_writes_to_a_slow_client_once_a_month(self):
        def found(kind):
            self.log_in(self.boss)
            self.client.get('/api/agent/')
            return [one for one in Suggestion.objects.filter(status='open') if one.key.startswith(kind)]
        first, second = self.visit(30, 4), self.visit(20, 4, late=1)
        self.assertEqual(found('slow_stop'), [])
        self.visit(10, 4)
        line, = found('slow_stop')
        self.assertEqual((line.action, line.offer['contact']['email']), ('message', 'tea@example.com'))
        self.assertIn('Your own truck was late on 1 of 3 visits', line.reason)
        self.assertIn('usually wait 4h 0m', line.message)
        line.status = 'dismissed'
        line.save()
        self.visit(9, 4)
        self.assertEqual(found('slow_stop'), [])
        self.rate(first, is_safe=False)
        self.assertEqual(found('unsafe_stop'), [])  # one bad day is not a pattern
        self.rate(second, is_safe=False, note='Robbed at the gate')
        line, = found('unsafe_stop')
        self.assertIn('2 of 2 said so. One wrote: "Robbed at the gate"', line.reason)


class RestAheadTests(SimpleTestCase):
    now = datetime(2026, 12, 24, 12, tzinfo=dt_timezone.utc)  # a Thursday

    def log(self, *log):
        start, changes = self.now - timedelta(hours=sum(length for _, length in log)), []
        for status, length in log:
            changes.append(DutyChange(status=status, started_at=start))
            start += timedelta(hours=length)
        return make_periods(changes, self.now)

    def options(self, rules, *log):
        return [(one['rest_minutes'] / 60, one['driving_minutes'] / 60) for one in rest_options(rules, self.log(*log), self.now)]

    def test_what_a_rest_would_give(self):
        self.assertEqual(self.options(kenya), [])  # rested
        self.assertEqual(self.options(kenya, ('driving', 4)), [(1, 4)])
        self.assertEqual(self.options(kenya, ('driving', 1.5), ('off_duty', 1), ('driving', 3)), [(1, 3.5)])  # not all night for 30 minutes more
        self.assertEqual(self.options(usa, ('driving', 8)), [(0.5, 3), (10, 8)])  # a short break, or a whole night
        self.assertEqual(self.options(europe, ('driving', 4.5)), [(0.75, 4.5)])
        self.assertEqual(self.options(europe, ('driving', 4.5), ('off_duty', 0.75), ('driving', 4.5)), [(11, 4.5)])
        self.assertEqual(self.options(usa, ('driving', 8), ('off_duty', 0.25))[0], (0.25, 3))  # already part of the way

    def test_when_they_can_arrive(self):
        hours = lambda rules, driving, *log: (arrival(rules, self.log(*log), self.now, driving * 60) - self.now) / timedelta(hours=1)
        self.assertEqual(hours(kenya, 3), 3)
        self.assertEqual(hours(kenya, 6), 7)  # an hour of rest
        self.assertEqual(hours(usa, 11), 11.5)
        self.assertEqual(hours(usa, 12), 22.5)  # a night
        self.assertEqual(hours(europe, 9), 9.75)


class RestPlannerTests(LoggedInTestCase):
    def setUp(self):
        self.kenya, self.now = make_country(), timezone.now()
        self.me, self.partner = make_driver('me'), make_driver('partner')
        self.boss = make_member('boss')
        self.truck = make_vehicle(self.kenya)
        self.trip = make_trip(  # Nairobi to Mombasa, about 485 km
            self.me, status='in_progress', vehicle=self.truck, pickup_time=self.now - timedelta(hours=5), drop_off_time=self.now + timedelta(hours=30))
        self.url = f'/api/trips/{self.trip.id}/rest/'
        self.log_in(self.me.user)

    def duty(self, status, hours_ago, driver=None, **fields):
        return DutyChange.objects.create(
            driver=driver or self.me, trip=self.trip, status=status, started_at=self.now - timedelta(hours=hours_ago),
            **{'location': Point(36.82, -1.29), **fields})

    def plan(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return response.data

    def choose(self, choice, **data):
        return self.client.post(self.url, {'choice': choice, **data}, format='json')

    def agent(self, *kinds):
        self.log_in(self.boss)
        self.client.get('/api/agent/')
        return [one for one in Suggestion.objects.filter(status='open') if one.key.split(':')[0] in kinds]

    def bell(self, user):
        self.log_in(user)
        return [item['kind'] for item in self.client.get('/api/notifications/').data['items'] if item['kind'] in ('rest', 'over_hours')]

    def test_the_plan(self):
        self.duty('driving', 2)
        plan = self.plan()
        self.assertAlmostEqual(plan['left_minutes'], 120, delta=1)  # the clock runs on during the test
        self.assertEqual((plan['limit'], plan['speed']), ('Driving before a 1-hour rest', 60))
        self.assertAlmostEqual(plan['at'], 120, delta=5)  # two hours of driving since the last record
        self.assertGreater(plan['arrival'], self.now + timedelta(hours=6.5))  # about 6 hours of driving and an hour of rest
        self.assertTrue(plan['can_choose'])

    def test_a_trip_without_a_truck_or_known_rules(self):
        self.duty('driving', 2)
        Trips.objects.update(vehicle=None)
        self.assertIsNone(self.plan()['left_minutes'])
        Trips.objects.update(vehicle=make_vehicle(make_country('UG', 'Uganda', 'UGX'), registration_number='UBA 1'))
        self.assertEqual((self.plan()['left_minutes'], self.plan()['country']), (None, 'Uganda'))
        self.assertEqual(self.choose('tired').status_code, 200)
        self.assertIsNone(RestChoice.objects.get().driving_left_minutes)

    def test_choices_are_saved_with_the_hours_at_that_moment(self):
        self.duty('driving', 3)
        answer = self.choose('keep', reason='fresh', seconds_ago=3600, phone_key='a')
        self.assertAlmostEqual(answer.data['choice']['driving_left_minutes'], 120, delta=1)  # an hour ago there was more
        self.choose('keep', reason='fresh', seconds_ago=3700, phone_key='a')
        saved = RestChoice.objects.get()  # sent twice, saved once
        self.assertIsNotNone(saved.sent_at)
        self.assertEqual(self.choose('tired').data['choice']['choice'], 'tired')

    def test_bad_choices(self):
        for data in ({'choice': 'keep'}, {'choice': 'tired', 'reason': 'fresh'}, {'choice': 'maybe'}, {'choice': 'keep', 'reason': 'co_driver'}):
            self.assertEqual(self.client.post(self.url, data, format='json').status_code, 400, data)
        Trips.objects.update(status='completed')
        self.assertEqual(self.choose('tired').status_code, 400)
        self.assertFalse(RestChoice.objects.exists())

    def test_who_may_look_and_choose(self):
        self.log_in(self.boss)
        self.assertFalse(self.plan()['can_choose'])
        self.assertEqual(self.choose('tired').status_code, 403)
        for stranger in (self.partner.user, make_member('other', company=make_company('Other'))):
            self.log_in(stranger)
            self.assertEqual(self.client.get(self.url).status_code, 404)
            self.assertEqual(self.choose('tired').status_code, 404)

    def test_the_office_hears_before_the_hours_run_out(self):
        self.duty('driving', 3.5)
        found, = self.agent('rest', 'over_hours')
        self.assertEqual((found.key.split(':')[0], found.action), ('rest', 'message'))
        self.assertRegex(found.reason, '0h (29|30)m more')
        self.assertIn('Read this only when you have stopped', found.message)
        self.assertEqual((self.bell(self.me.user), self.bell(self.boss)), (['rest'], []))

    def test_driving_past_the_hours_comes_back_when_they_choose_it(self):
        self.duty('driving', 4.5)
        found, = self.agent('rest', 'over_hours')
        Suggestion.objects.filter(id=found.id).update(status='dismissed')
        self.assertEqual(self.agent('over_hours'), [])
        self.log_in(self.me.user)
        self.choose('keep', reason='no_place')
        found, = self.agent('over_hours')
        self.assertIn('They chose to keep driving: no safe place to stop.', found.reason)
        self.assertEqual((self.bell(self.me.user), self.bell(self.boss)), (['over_hours'], ['over_hours']))

    def test_nobody_is_warned_when_it_is_not_needed(self):
        self.duty('driving', 3.5, location=Point(39.6, -4.0))  # nearly there
        self.assertEqual(self.agent('rest', 'over_hours'), [])
        DutyChange.objects.all().delete()
        self.duty('driving', 5), self.duty('off_duty', 0.5)  # resting
        self.assertEqual(self.agent('rest', 'over_hours'), [])
        self.assertEqual(self.bell(self.me.user), [])

    def test_a_tired_driver_until_they_rest(self):
        self.duty('driving', 1)
        self.choose('tired')
        found, = self.agent('tired')
        self.assertIn('They did the right thing', found.reason)
        DutyChange.objects.create(driver=self.me, trip=self.trip, status='off_duty')
        self.assertEqual(self.agent('tired'), [])

    def test_two_drivers_each_have_their_own_hours(self):
        Trips.objects.update(co_driver=self.partner)
        self.duty('driving', 4.5), self.duty('off_duty', 0.2)
        self.duty('driving', 0.2, driver=self.partner)
        self.log_in(self.partner.user)
        plan = self.plan()
        self.assertAlmostEqual(plan['left_minutes'], 228, delta=1)
        self.assertEqual((plan['co_driver'], plan['arrival']), ('Asha', None))
        self.assertEqual(self.choose('keep', reason='co_driver').status_code, 200)
        self.assertEqual(self.agent('rest', 'over_hours'), [])

    def test_a_trip_planned_too_tight(self):
        start = self.now + timedelta(days=1)
        Trips.objects.update(status='planned', pickup_time=start, drop_off_time=start + timedelta(hours=5))
        found, = self.agent('tight')  # 6 hours of driving, and an hour of rest
        self.assertIn('add a co-driver', found.reason)
        Trips.objects.update(drop_off_time=start + timedelta(hours=9))
        self.assertEqual(self.agent('tight'), [])
        Trips.objects.update(drop_off_time=start + timedelta(hours=5), co_driver=self.partner)
        self.assertEqual(self.agent('tight'), [])


class PaymentTests(LoggedInTestCase):
    """How late clients pay, and the warning when one who owes money asks for another truck."""

    def setUp(self):
        self.kenya, self.today = make_country(), timezone.localdate()
        self.me, self.boss, self.office = make_driver('me'), make_member('boss'), make_member('office', 'dispatcher')
        self.company = self.me.company
        self.customer = Client.objects.create(company=self.company, company_name='Tea', contact_person='Mary', email='mary@example.com')
        self.log_in(self.boss)

    def bill(self, due, paid=None, price=1000, client=None, **details):
        """due and paid are days from today, so a day before today is below zero."""
        client = client or self.customer
        trip = make_trip(self.me, client=client, status='completed', price=0)
        return Invoice.objects.create(
            company=client.company, trip=trip, client=client, number=Invoice.objects.count() + 1, issued_on=self.today - timedelta(days=300),
            due_on=self.today + timedelta(days=due), paid_on=None if paid is None else self.today + timedelta(days=paid),
            client_name=client.company_name, description='x', price=price, **{'currency': 'KES', **details})

    def ask(self, **details):
        return LoadRequest.objects.create(**{
            'company': self.company, 'company_name': 'Tea', 'contact_person': 'Someone', 'email': 'MARY@example.com', 'pickup_name': 'Embu', 'drop_off_name': 'Voi',
            'pickup_date': self.today + timedelta(days=3), 'cargo': 'Tea', **details})

    def record(self):
        return self.client.get('/api/office/clients/').data[0]['payments']

    def warnings(self):
        return [one for one in self.client.get('/api/agent/').data['suggestions'] if 'asks for a truck' in one['title']]

    def test_the_usual_days_late(self):
        self.assertIsNone(self.record())
        self.bill(-50, -40), self.bill(-90, -70)
        self.assertEqual((self.record()['usual_days'], self.record()['counted']), (None, 2))
        self.bill(-60, -65)  # early
        found = self.record()
        self.assertEqual((found['usual_days'], found['late'], found['level'], found['owed']), (10, 2, 'slow', []))
        self.bill(-500, -400), self.bill(-5, -4, cancelled_at=timezone.now())  # over a year ago, and cancelled
        self.assertEqual(self.record()['counted'], 3)
        self.bill(-30), self.bill(20)  # overdue counts so far, and one that is not due does not
        self.assertEqual((self.record()['counted'], self.record()['usual_days']), (4, 15))

    def test_paying_on_time_is_good(self):
        for paid in (-40, -45, -41):
            self.bill(-40, paid)
        self.assertEqual((self.record()['usual_days'], self.record()['level']), (-1, 'good'))
        self.bill(-1)
        self.assertEqual(self.record()['level'], '')

    def test_what_they_owe_keeps_currencies_apart_and_counts_tax(self):
        self.bill(-20, tax_percent=16), self.bill(10), self.bill(-2, currency='USD')
        found = self.record()
        self.assertEqual(found['owed'], [{'currency': 'KES', 'amount': 2160, 'overdue': 1160}, {'currency': 'USD', 'amount': 1000, 'overdue': 1000}])
        self.assertEqual((found['overdue'], found['oldest_days'], found['level']), (['INV-0001', 'INV-0003'], 20, 'owes'))

    def test_the_agent_warns_before_another_truck(self):
        self.ask()
        self.bill(-13)
        self.assertEqual(self.warnings(), [])  # one invoice, not very late
        self.bill(-1)
        line, = self.warnings()
        self.assertIn('KES 2,000.00 is overdue (INV-0001, INV-0002), the oldest by 13 days.', line['reason'])
        self.assertEqual((line['action'], line['urgent'], line['offer']['contact']['email']), ('message', True, 'mary@example.com'))
        self.assertIn('from Embu to Voi', line['message'])
        Invoice.objects.update(paid_on=self.today)
        self.assertEqual(self.warnings(), [])

    def test_a_stranger_using_the_name_learns_nothing(self):
        self.bill(-20)
        self.ask(email='stranger@example.com', phone='0799')
        line, = self.warnings()
        self.assertIn('Only the name matches', line['reason'])
        self.assertEqual((line['offer']['contact']['email'], line['offer']['contact']['phone']), ('mary@example.com', ''))
        self.assertNotIn('Embu', line['message'])  # the real client may know nothing about it
        self.assertTrue(self.client.get('/api/office/requests/').data['requests'][0]['same_name'])

    def test_only_owners_of_the_same_company_see_it(self):
        self.bill(-20)
        one = self.ask()
        for url in ('/api/office/requests/', f'/api/office/requests/{one.id}/'):
            self.assertIn("'level': 'owes'", str(self.client.get(url).data))
        self.log_in(self.office)
        for url in ('/api/office/requests/', f'/api/office/requests/{one.id}/', '/api/office/clients/', '/api/agent/'):
            with self.subTest(url):
                self.assertNotRegex(str(self.client.get(url).data), 'payments|overdue|owes|INV-')
        other = make_member('rival', company=Company.objects.create(name='Rival'))
        Client.objects.create(company=other.membership.company, company_name='Tea', email='mary@example.com')
        self.log_in(other)
        self.assertIsNone(self.record())

    def test_the_owner_says_when_the_money_came(self):
        invoice = self.bill(-20)
        url = f'/api/invoices/{invoice.id}/'
        for wrong in (self.today + timedelta(days=2), self.today - timedelta(days=301), 'soon'):
            with self.subTest(wrong):
                self.assertEqual(self.client.patch(url, {'action': 'paid', 'paid_on': wrong}, format='json').status_code, 400)
        day = self.today - timedelta(days=18)
        self.assertEqual(self.client.patch(url, {'action': 'paid', 'paid_on': day}, format='json').data['paid_on'], day)

    def test_older_invoices_get_their_client_if_the_name_still_fits(self):
        same, changed = self.bill(-5), self.bill(-5)
        Invoice.objects.update(client=None)
        Invoice.objects.filter(id=changed.id).update(client_name='Coffee')
        import_module('myapp.migrations.0035_fill_invoice_client').fill_in(apps, None)
        self.assertEqual([Invoice.objects.get(id=one.id).client for one in (same, changed)], [self.customer, None])

    def test_a_new_invoice_knows_its_client(self):
        trip = make_trip(self.me, client=self.customer, status='completed', price=1000, price_currency='KES')
        self.client.post(f'/api/trips/{trip.id}/invoice/', {'due_on': self.today, 'tax_percent': 0}, format='json')
        self.assertEqual(Invoice.objects.get().client, self.customer)


class BillTests(LoggedInTestCase):
    """The private link for one invoice: what a client sees, and what they can say about it."""

    def setUp(self):
        cache.clear()
        self.kenya, self.today = make_country(), timezone.localdate()
        self.me, self.boss = make_driver('me'), make_member('boss')
        self.company, self.now = self.me.company, timezone.now()
        self.customer = Client.objects.create(
            company=self.company, company_name='Tea', contact_person='Mary', email='mary@example.com', phone='+254700', free_waiting_minutes=120)
        self.trip = make_trip(self.me, client=self.customer, status='completed', price=1000, price_currency='KES', pickup_time=self.now - timedelta(hours=20))
        for kind, hours in zip(TripStep.Kind.values, (20, 16, 15, 10, 9)):  # five hours at the pickup, one at the drop-off
            arrives = 'arrived' in kind
            TripStep.objects.create(
                trip=self.trip, driver=self.me, kind=kind, happened_at=self.now - timedelta(hours=hours), location=self.trip.pickup_location,
                planned_at=self.now - timedelta(hours=hours) if arrives else None, free_minutes=120 if arrives else None,
                receiver_name='Peter' if kind == 'delivered' else '', signature=[[[1, 2], [3, 4]]] if kind == 'delivered' else [])
        self.invoice = Invoice.objects.create(
            company=self.company, trip=self.trip, client=self.customer, number=1, due_on=self.today - timedelta(days=2), client_name='Tea',
            client_contact='Mary', client_email='mary@example.com', description='Transport', currency='KES', price=1000,
            waiting_minutes=180, waiting_rate=100, waiting_fee=300)
        self.url = f'/api/invoices/{self.invoice.id}/link/'
        self.log_in(self.boss)
        self.code = self.client.post(self.url).data['code']

    def as_client(self, path='', **data):
        """Sent without a login, like a client's browser does."""
        return APIClient().post(f'/api/bill/{path}', {'code': self.code, **data}, format='json')

    def question(self, about='waiting', **data):
        return self.as_client('answer/', kind='wrong', about=about, name='Mary', note='Too long', **data)

    def suggestions(self):
        return self.client.get('/api/agent/').data['suggestions']

    def test_the_client_sees_the_bill_and_its_proof_and_nothing_else(self):
        self.assertIsNone(self.client.get(self.url).data['opened_at'])
        Driver.objects.update(firstname='Wafula', lastname='Otieno')
        Expense.objects.create(trip=self.trip, kind='toll', amount=77777, currency='KES')
        found = self.as_client().data
        self.assertEqual((found['invoice']['name'], found['invoice']['total'], found['invoice']['company']), ('INV-0001', 1300, 'Test Haulage'))
        self.assertEqual([stop['over_minutes'] for stop in found['stops']], [180, 0])
        self.assertEqual((found['delivery']['receiver_name'], found['can_answer']), ('Peter', True))
        self.assertNotRegex(str(found), r'77777|Wafula|Otieno|\+254700|-1\.29|replied_by')
        self.assertIsNotNone(self.client.get(self.url).data['opened_at'])

    def test_bad_codes_and_links_that_ended(self):
        for code in ('', 'x', None, 5, ['a']):
            with self.subTest(code):
                self.assertEqual(self.as_client(code=code).status_code, 404)
        share = ClientLink.objects.create(company=self.company, trip=self.trip)
        self.assertEqual(self.as_client(code=share.code).status_code, 404)
        self.assertEqual(APIClient().post('/api/follow/', {'code': self.code}).status_code, 404)
        self.assertEqual(APIClient().post('/api/ask/', {'code': self.code}).status_code, 404)
        self.assertEqual(self.client.post(self.url).data['code'], self.code)  # the same one until it is switched off
        self.assertIsNone(self.client.delete(self.url).data['code'])
        self.assertEqual((self.as_client().status_code, self.question().status_code), (404, 404))
        self.assertNotEqual(self.client.post(self.url).data['code'], self.code)

    def test_it_ends_a_month_after_it_was_paid_or_cancelled(self):
        for days, status in ((30, 200), (31, 404)):
            with self.subTest(days):
                Invoice.objects.update(paid_on=self.today - timedelta(days=days), cancelled_at=None)
                self.assertEqual(self.as_client().status_code, status)
                Invoice.objects.update(paid_on=None, cancelled_at=self.now - timedelta(days=days))
                self.assertEqual(self.as_client().status_code, status)

    def test_only_owners_of_the_company_can_use_the_links(self):
        rival = make_member('rival', company=Company.objects.create(name='Rival'))
        self.question()
        answer = {'answer': InvoiceAnswer.objects.get().id, 'reply': 'No'}
        for user, status in ((make_member('office', 'dispatcher'), 403), (self.me.user, 403), (rival, 404)):
            self.log_in(user)
            for method in ('get', 'post', 'delete'):
                with self.subTest(user=user, method=method):
                    self.assertEqual(getattr(self.client, method)(self.url).status_code, status)
            self.assertEqual(self.client.post(self.url.replace('link', 'reply'), answer).status_code, status)
            if status == 403 and user != self.me.user:
                self.assertNotIn('INV-0001', str(self.suggestions()))
                self.assertNotIn('INV-0001', str(self.client.get('/api/notifications/').data))
        self.assertIsNone(InvoiceLink.objects.get().ended_at)

    def test_saying_it_is_right(self):
        found = self.as_client('answer/', kind='right', name='Mary', note='ignored').data
        self.assertEqual([(one['kind'], one['note']) for one in found['answers']], [('right', '')])
        self.as_client('answer/', kind='right', name='Mary')  # pressed twice
        self.assertEqual(InvoiceAnswer.objects.count(), 1)
        self.assertEqual(self.client.get('/api/invoices/').data['invoices'][0]['said'], 'right')
        self.assertIsNone(Invoice.objects.get().paid_on)
        line, = [one for one in self.suggestions() if 'INV-0001 is overdue' in one['title']]
        self.assertIn('They said it looks right.', line['reason'])
        self.assertIn(f'/bill#{self.code}', line['message'])

    def test_what_a_question_needs(self):
        for wrong in ({}, {'kind': 'maybe', 'name': 'M'}, {'kind': 'right'}, {'kind': 'wrong', 'name': 'M', 'note': 'x'},
                      {'kind': 'wrong', 'name': 'M', 'about': 'price'}, {'kind': 'wrong', 'name': 'M', 'about': 'price', 'note': 'x' * 1001}):
            with self.subTest(wrong):
                self.assertEqual(self.as_client('answer/', **wrong).status_code, 400)
        self.assertEqual(self.question().status_code, 200)
        self.assertEqual(self.question().status_code, 400)  # one at a time

    def test_the_agent_prepares_an_answer_from_the_record(self):
        self.question()
        self.assertIn('question', [one['kind'] for one in self.client.get('/api/notifications/').data['items']])
        titles = [one['title'] for one in self.suggestions()]
        self.assertEqual([title for title in titles if 'INV-0001' in title], ['Tea has a question about INV-0001'])  # and no reminder to pay
        line = next(one for one in self.suggestions() if 'question' in one['title'])
        self.assertIn('so it waited 5h 0m. The agreed free time is 2h 0m.', line['message'])
        self.assertIn('charges 3h 0m at KES 100.00 an hour', line['message'])
        self.assertEqual((line['action'], line['urgent'], line['offer']['contact']['phone']), ('reply', True, '+254700'))
        url, decision = f"/api/agent/{line['id']}/", {'decision': 'approve', 'version': line['version']}
        self.assertEqual(self.client.post(url, decision).status_code, 400)  # needs words
        self.assertEqual(self.client.post(url, {**decision, 'message': 'It waited.'}).status_code, 200)
        answer, = self.as_client().data['answers']
        self.assertEqual(answer['reply'], 'It waited.')
        self.assertEqual(InvoiceAnswer.objects.get().replied_by, self.boss)
        self.assertTrue([one for one in self.suggestions() if 'is overdue' in one['title']])  # now it is a late payment again
        self.assertEqual(self.question(about='price').status_code, 200)  # they may ask again

    def test_the_words_for_each_question(self):
        self.question()
        for about, words in (('fuel', 'We are checking'), ('delivery', 'received by Peter'), ('paid', 'looking for your payment'),
                             ('price', 'KES 1,000.00'), ('details', 'We are checking'), ('other', 'We are checking')):
            with self.subTest(about):
                InvoiceAnswer.objects.update(about=about)
                self.assertIn(words, next(one for one in self.suggestions() if 'question' in one['title'])['message'])
        Invoice.objects.update(fuel_note='Diesel was dearer.')
        InvoiceAnswer.objects.update(about='fuel')
        self.assertIn('Diesel was dearer.', next(one for one in self.suggestions() if 'question' in one['title'])['message'])
        TripStep.objects.all().delete()  # nothing on record, so nothing is claimed
        InvoiceAnswer.objects.update(about='waiting')
        self.assertIn('We are checking', next(one for one in self.suggestions() if 'question' in one['title'])['message'])
        self.assertIsNone(self.as_client().data['delivery'])

    def test_the_owner_replies_once(self):
        self.question()
        url, answer = self.url.replace('link', 'reply'), InvoiceAnswer.objects.get().id
        self.assertEqual(self.client.post(url, {'answer': answer, 'reply': ' '}).status_code, 400)
        self.assertEqual(self.client.post(url, {'answer': answer, 'reply': 'Sorry'}).data['answers'][0]['reply'], 'Sorry')
        self.assertEqual(self.client.post(url, {'answer': answer, 'reply': 'Again'}).status_code, 400)
        self.assertEqual(self.client.get('/api/invoices/').data['invoices'][0]['said'], 'answered')

    def test_agreeing_after_all_closes_the_question(self):
        self.question()
        self.as_client('answer/', kind='right', name='Mary')
        self.assertFalse([one for one in self.suggestions() if 'question' in one['title']])
        self.assertEqual(Invoice.objects.get().said, 'right')

    def test_a_paid_or_cancelled_invoice_takes_no_answers(self):
        self.question()
        for change in ({'paid_on': self.today}, {'paid_on': None, 'cancelled_at': self.now}):
            with self.subTest(change):
                Invoice.objects.update(**change)
                self.assertFalse(self.as_client().data['can_answer'])
                self.assertEqual(self.as_client('answer/', kind='right', name='M').status_code, 400)
                self.assertFalse([one for one in self.suggestions() if 'question' in one['title']])
        self.client.delete(self.url)
        self.assertEqual(self.client.post(self.url).status_code, 400)

    def test_answers_are_limited(self):
        with patch('myapp.bills.ANSWERS_PER_ADDRESS', 2):
            self.assertEqual([self.as_client('answer/', kind='right', name='M').status_code for _ in range(3)], [200, 200, 429])
        cache.clear()
        with patch('myapp.bills.ANSWERS_PER_INVOICE', 1):
            self.assertEqual(self.question().status_code, 400)


class StatementTests(LoggedInTestCase):
    """The monthly statement: the sums, the proof, the private link, and the message the agent prepares."""

    def setUp(self):
        cache.clear()
        self.kenya, self.today = make_country(), timezone.localdate()
        self.me, self.boss = make_driver('me'), make_member('boss')
        self.company = self.me.company
        self.customer = Client.objects.create(company=self.company, company_name='Tea', contact_person='Mary', email='mary@example.com', phone='+254700')
        self.this = self.today.replace(day=1)
        self.last = (self.this - timedelta(days=1)).replace(day=1)
        self.before = (self.last - timedelta(days=1)).replace(day=1)
        self.url = f'/api/statements/{self.customer.id}/{self.last:%Y-%m}/'
        self.log_in(self.boss)

    def bill(self, issued, price=1000, due=None, paid=None, cancelled=None, **details):
        client = details.pop('client', self.customer)
        trip = make_trip(self.me, client=client, status='completed', price=0)
        return Invoice.objects.create(**{
            'company': client.company, 'trip': trip, 'client': client, 'number': Invoice.objects.count() + 1, 'issued_on': issued,
            'due_on': due or issued + timedelta(days=30), 'paid_on': paid, 'client_name': client.company_name, 'description': 'x', 'price': price, 'currency': 'KES',
            'cancelled_at': cancelled and datetime.combine(cancelled, clock_time(12), dt_timezone.utc), **details})

    def on(self, start, day):
        return start.replace(day=day)

    def sums(self, month=None):
        response = self.client.get(self.url if month is None else f'/api/statements/{self.customer.id}/{month:%Y-%m}/')
        self.assertEqual(response.status_code, 200)
        return response.data['currencies']

    def fill(self):
        """INV-0001 old and paid last month, 0002 new and open, 0003 new and paid this month, 0004 new and cancelled, 0005 of this month."""
        self.bill(self.on(self.before, 10), 500, paid=self.on(self.last, 5))
        self.bill(self.on(self.last, 6), 1000, due=self.on(self.last, 20), tax_percent=10)
        self.bill(self.on(self.last, 7), 200, paid=self.this)
        self.bill(self.on(self.last, 8), 50, cancelled=self.on(self.last, 9))
        self.bill(self.this, 7)

    def test_the_sums_agree(self):
        self.fill()
        one, = self.sums()
        self.assertEqual(
            [one[name] for name in ('opening', 'invoiced', 'paid', 'cancelled', 'closing', 'overdue', 'owed_today')], [500, 1350, 500, 50, 1300, 1100, 1100])
        self.assertEqual(
            [(line['kind'], line['invoice'], line['amount'], line['balance']) for line in one['lines']],
            [('payment', 'INV-0001', -500, 0), ('invoice', 'INV-0002', 1100, 1100), ('invoice', 'INV-0003', 200, 1300), ('invoice', 'INV-0004', 50, 1350), ('cancelled', 'INV-0004', -50, 1300)])
        self.assertEqual([(line['invoice'], line['days_late'] > 0, line['paid_since']) for line in one['open']], [('INV-0002', True, None), ('INV-0003', False, self.this)])

    def test_each_month_starts_where_the_last_one_ended(self):
        self.fill()
        closing = 0
        for month in (self.before, self.last, self.this):
            one, = self.sums(month)
            self.assertEqual(one['opening'], closing)
            self.assertEqual(one['opening'] + one['invoiced'] - one['paid'] - one['cancelled'], one['closing'])
            self.assertEqual(sum(line['amount'] for line in one['open']), one['closing'])
            closing = one['closing']
        self.assertEqual(closing, sum(invoice.total for invoice in Invoice.objects.filter(paid_on=None, cancelled_at=None)))

    def test_a_later_cancellation_does_not_change_an_old_month(self):
        invoice = self.bill(self.on(self.last, 3))
        before = self.sums()[0]['closing']
        Invoice.objects.filter(id=invoice.id).update(cancelled_at=timezone.now())
        one, = self.sums()
        self.assertEqual((one['closing'], one['owed_today'], one['open'][0]['cancelled_since']), (before, 0, self.today))

    def test_currencies_are_never_added_together(self):
        self.bill(self.on(self.last, 3), 10), self.bill(self.on(self.last, 3), 20, currency='USD')
        self.assertEqual([(one['currency'], one['closing']) for one in self.sums()], [('KES', 10), ('USD', 20)])

    def test_other_clients_and_empty_months(self):
        other = Client.objects.create(company=self.company, company_name='Coffee')
        self.bill(self.on(self.last, 3), client=other)
        self.assertEqual(self.sums(), [])
        data = self.client.get(f'/api/statements/?month={self.last:%Y-%m}').data
        self.assertEqual([line['client'] for line in data['clients']], ['Coffee'])
        self.assertEqual((data['months'], data['is_so_far']), ([f'{self.this:%Y-%m}', f'{self.last:%Y-%m}'], False))
        self.assertTrue(self.client.get('/api/statements/').data['is_so_far'])
        Invoice.objects.update(client=None)
        self.assertEqual(self.client.get(f'/api/statements/?month={self.last:%Y-%m}').data['without_client'], 1)

    def test_months_that_are_not_months(self):
        ahead = (self.this + timedelta(days=32)).strftime('%Y-%m')
        for month in ('2026-13', '2026-1', 'x', '1999-01', '٢٠٢٦-01', ahead):
            with self.subTest(month):
                self.assertEqual(self.client.get(f'/api/statements/{self.customer.id}/{month}/').status_code, 404)
                self.assertEqual(self.client.get('/api/statements/', {'month': month}).status_code, 404)

    def test_the_proof_beside_each_invoice(self):
        invoice = self.bill(self.on(self.last, 3), waiting_minutes=60, waiting_rate=100, waiting_fee=100)
        found = self.client.get(self.url).data['proofs'][0]
        self.assertEqual((found['delivered_at'], found['waited_minutes'], found['is_signed']), (None, None, False))
        now = timezone.now()
        for kind, hours in zip(TripStep.Kind.values, (20, 16, 15, 10, 9)):
            arrives = 'arrived' in kind
            TripStep.objects.create(
                trip=invoice.trip, driver=self.me, kind=kind, happened_at=now - timedelta(hours=hours), planned_at=now - timedelta(hours=hours) if arrives else None,
                free_minutes=120 if arrives else None, receiver_name='Peter' if kind == 'delivered' else '', signature=[[[1, 2], [3, 4]]] if kind == 'delivered' else [])
        found = self.client.get(self.url).data['proofs'][0]
        self.assertEqual((found['receiver_name'], found['is_signed'], found['waited_minutes'], found['charged_minutes']), ('Peter', True, 360, 60))

    def test_the_owner_sees_delivered_trips_without_an_invoice(self):
        when = datetime.combine(self.on(self.last, 4), clock_time(12), dt_timezone.utc)
        make_trip(self.me, client=self.customer, status='completed', pickup_time=when - timedelta(hours=5), drop_off_time=when)
        make_trip(self.me, client=self.customer, status='planned', pickup_time=when - timedelta(hours=5), drop_off_time=when)
        self.assertEqual(len(self.client.get(self.url).data['not_billed']), 1)

    def test_the_client_opens_it_without_an_account(self):
        Driver.objects.update(firstname='Wafula', lastname='Otieno')
        invoice = self.bill(self.on(self.last, 3))
        Expense.objects.create(trip=invoice.trip, kind='toll', amount=77777, currency='KES')
        link = self.client.post(self.url).data['link']
        self.assertEqual(self.client.post(self.url).data['link']['code'], link['code'])
        self.assertIsNone(link['opened_at'])

        def as_client(code=link['code']):
            return APIClient().post('/api/statement/', {'code': code}, format='json')
        found = as_client()
        self.assertEqual((found.status_code, found.data['client'], found.data['currencies'][0]['closing']), (200, 'Tea', 1000))
        self.assertNotRegex(str(found.data), r'77777|Wafula|Otieno|254700|mary@|not_billed|-1\.29')
        self.assertIsNotNone(self.client.get(self.url).data['link']['opened_at'])
        for code in ('', 'x', None, 5, ['a'], InvoiceLink.objects.create(invoice=invoice).code):
            with self.subTest(code):
                self.assertEqual(as_client(code).status_code, 404)
        self.assertEqual(as_client().data['proofs'][0]['code'], InvoiceLink.objects.get().code)
        Invoice.objects.update(paid_on=self.today - timedelta(days=31))
        proofs = as_client().data['proofs']
        self.assertTrue(all(proof['code'] is None for proof in proofs))
        self.assertIsNone(self.client.delete(self.url).data['link'])
        self.assertEqual(as_client().status_code, 404)

    def test_a_link_ends_after_three_months_and_can_be_made_again(self):
        self.bill(self.on(self.last, 3))
        code = self.client.post(self.url).data['link']['code']
        StatementLink.objects.update(created_at=timezone.now() - timedelta(days=90))
        self.assertEqual(APIClient().post('/api/statement/', {'code': code}).status_code, 404)
        self.assertIsNone(self.client.get(self.url).data['link'])
        self.assertNotEqual(self.client.post(self.url).data['link']['code'], code)

    def test_only_owners_of_the_company_see_statements(self):
        self.bill(self.on(self.last, 3))
        rival = make_member('rival', company=Company.objects.create(name='Rival'))
        for user, status in ((make_member('office', 'dispatcher'), 403), (self.me.user, 403), (rival, 404)):
            self.log_in(user)
            for method in ('get', 'post', 'delete'):
                with self.subTest(user=user, method=method):
                    self.assertEqual(getattr(self.client, method)(self.url).status_code, status)
            every = self.client.get('/api/statements/')
            self.assertEqual(every.status_code, 200 if user == rival else 403)
            self.assertNotIn('Tea', str(every.data))
        self.assertFalse(StatementLink.objects.exists())

    def agent(self, day):
        """The agent's statement suggestions, on a day of this month."""
        noon = datetime.combine(self.on(self.this, day), clock_time(12), dt_timezone.utc)
        self.enterContext(patch('django.utils.timezone.now', lambda: noon))
        return [one for one in self.client.get('/api/agent/').data['suggestions'] if 'statement for' in one['title']]

    def test_the_agent_prepares_the_message_and_approving_makes_the_link(self):
        self.fill()
        line, = self.agent(3)
        for words in ('New invoices: KES 1,350.00', 'Payments: KES 500.00', 'Owed at the end of the month: KES 1,300.00', 'Still owed today: KES 1,100.00', 'the private link goes here'):
            self.assertIn(words, line['message'])
        self.assertFalse(StatementLink.objects.exists())
        done = self.client.post(f"/api/agent/{line['id']}/", {'decision': 'approve', 'version': line['version'], 'message': line['message']}, format='json')
        self.assertEqual(done.status_code, 200)
        self.assertIn(f'/statement#{StatementLink.objects.get().code}', done.data['message'])
        self.assertNotIn('goes here', done.data['message'])
        self.assertEqual(self.agent(4), [])

    def test_the_agent_is_quiet_later_in_the_month_and_when_nothing_happened(self):
        self.assertEqual(self.agent(1), [])
        self.bill(self.on(self.last, 3))
        self.assertEqual((len(self.agent(15)), len(self.agent(16))), (1, 0))

    def test_the_agent_does_not_ask_again_for_a_statement_already_shared_or_tell_dispatchers(self):
        self.bill(self.on(self.last, 3))
        self.log_in(make_member('office', 'dispatcher'))
        self.assertEqual(self.agent(3), [])
        self.log_in(self.boss)
        self.client.post(self.url)
        self.assertEqual(self.agent(3), [])

    def test_the_list_stays_quick_with_many_invoices(self):
        for day in range(1, 4):
            self.bill(self.on(self.last, day))
        with CaptureQueriesContext(connection) as few:
            self.client.get(self.url)
        for day in range(4, 12):
            self.bill(self.on(self.last, day))
        with CaptureQueriesContext(connection) as many:
            self.client.get(self.url)
        self.assertLessEqual(len(many), len(few) + 1)


class DockSlotTests(LoggedInTestCase):
    """Nairobi to Voi: about 330 km, so 5.5 hours of driving and an hour of rest."""
    nairobi, voi = Point(36.82, -1.29), Point(38.57, -3.39)

    def setUp(self):
        cache.clear()
        self.kenya, self.now = make_country(), timezone.now()
        make_town(self.kenya, 'Nairobi', -1.29, 36.82), make_town(self.kenya, 'Voi', -3.39, 38.57)
        self.me, self.boss = make_driver('me'), make_member('boss')
        self.depot = Warehouse.objects.create(company=self.me.company, name='Voi Depot', location=self.voi, phone='+254 700 1', needs_booking=True, how_to_book='Call a day before.')
        self.trip = make_trip(
            self.me, status='in_progress', vehicle=make_vehicle(self.kenya), drop_off_location=self.voi, drop_off_site=self.depot,
            pickup_time=self.at(-3), drop_off_time=self.at(8))
        self.url = f'/api/trips/{self.trip.id}/slots/'
        self.log_in(self.boss)

    def at(self, hours):
        return self.now + timedelta(hours=hours)

    def leave(self):
        TripStep.objects.create(trip=self.trip, driver=self.me, kind='left_pickup', happened_at=self.at(-2), location=self.nairobi)
        DutyChange.objects.create(driver=self.me, trip=self.trip, status='driving', started_at=self.at(-2), location=self.nairobi)

    def book(self, start, end, **more):
        return self.client.post(self.url, {'stop': 'drop_off', 'starts_at': self.at(start).isoformat(), 'ends_at': self.at(end).isoformat(), **more}, format='json')

    def slot(self):
        return self.client.get(self.url).data['stops'][0]['slot']

    def agent(self, start):
        self.client.get('/api/agent/')
        return Suggestion.objects.filter(key__startswith=start, status='open')

    def test_booking_moving_and_giving_back(self):
        stop, = self.client.get(self.url).data['stops']  # the pickup is only a town
        self.assertEqual((stop['place'], stop['slot'], stop['can_change'], stop['needs_booking']), ('Voi Depot', None, True, True))
        stop, = self.book(7, 8, reference='A1', dock='3').data['stops']
        self.assertEqual((stop['slot']['reference'], stop['slot']['state'], stop['earlier']), ('A1', 'booked', []))
        self.assertEqual(self.book(7, 8, reference='A2').data['stops'][0]['earlier'], [])  # the same time was not moved
        stop, = self.book(9, 10, reference='A2').data['stops']
        self.assertEqual((len(stop['earlier']), stop['earlier'][0]['starts_at'], stop['slot']['off_plan']), (1, self.at(7), False))
        self.assertTrue(self.book(10, 11).data['stops'][0]['slot']['off_plan'])
        self.assertIsNone(self.client.delete(self.url, {'stop': 'drop_off'}, format='json').data['stops'][0]['slot'])
        self.assertEqual(self.trip.slots.filter(ended_at=None).count(), 0)

    def test_what_is_refused(self):
        for start, end in ((8, 7), (7, 7), (7, 32), (-3, -2), (9000, 9001)):
            with self.subTest((start, end)):
                self.assertEqual(self.book(start, end).status_code, 400)
        self.assertEqual(self.client.post(self.url, {'stop': 'pickup', 'starts_at': self.at(1).isoformat(), 'ends_at': self.at(2).isoformat()}, format='json').status_code, 400)
        TripStep.objects.create(trip=self.trip, kind='arrived_drop_off', happened_at=self.now, planned_at=self.now, free_minutes=120)
        self.assertIn('already arrived', self.book(7, 8).data['detail'])
        Trips.objects.update(status='completed')
        self.assertEqual(self.book(7, 8).status_code, 400)

    def test_only_the_office_books_and_nobody_outside_sees_it(self):
        self.book(7, 8, reference='A1')
        self.log_in(self.me.user)
        stop, = self.client.get(self.url).data['stops']
        self.assertEqual((stop['slot']['reference'], stop['can_change'], stop['how_to_book']), ('A1', False, ''))
        self.assertEqual((self.book(8, 9).status_code, self.client.delete(self.url, {'stop': 'drop_off'}, format='json').status_code), (403, 403))
        self.assertEqual(self.client.get('/api/office/slots/').status_code, 403)
        self.log_in(make_driver('other').user)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.log_in(make_member('rival', company=Company.objects.create(name='Rival')))
        self.assertEqual((self.client.get(self.url).status_code, self.book(8, 9).status_code), (404, 404))
        self.assertEqual(self.client.get('/api/office/slots/').data, {'slots': [], 'to_book': [], 'has_places': False})

    def test_whether_the_truck_will_make_it(self):
        self.leave()  # it should arrive in about 4.5 hours
        for start, end, state in ((8, 9, 'on_time'), (3.5, 4.6, 'close'), (1, 2, 'will_miss')):
            with self.subTest(state):
                self.book(start, end)
                self.assertEqual(self.slot()['state'], state)
        self.assertAlmostEqual((self.slot()['at'] - self.now) / timedelta(hours=1), 4.5, delta=0.4)
        line = self.agent('slot_will_miss').get()
        self.assertIn('Will miss its slot at Voi Depot', line.title)
        self.assertIn('we now expect it around', line.message)
        self.assertIn('Our truck KDA 123A has a slot at Voi Depot from', line.message)
        self.assertIn('slot_will_miss', [one['kind'] for one in self.client.get('/api/notifications/').data['items']])
        self.book(8, 9)  # a new time was found
        self.assertFalse(self.agent('slot_will_miss').exists())

    def test_a_slot_that_passed_without_an_arrival(self):
        DockSlot.objects.create(trip=self.trip, site=self.depot, stop='drop_off', starts_at=self.at(-2), ends_at=self.at(-1), reference='A1')
        self.assertEqual(self.slot()['state'], 'missed')
        line = self.agent('slot_missed').get()
        self.assertIn('booking number A1. It could not make it.', line.message)
        Warehouse.objects.update(phone='')
        self.client.get('/api/agent/')
        line.refresh_from_db()
        self.assertEqual((line.action, line.message), ('check', ''))
        Trips.objects.update(status='cancelled')
        self.assertFalse(self.agent('slot_missed').exists())

    def test_waiting_counts_from_the_slot(self):
        """Planned for 8 hours from now, booked an hour ago: two hours later the truck has waited since the slot, not the plan."""
        slot = DockSlot.objects.create(trip=self.trip, site=self.depot, stop='drop_off', starts_at=self.at(-1), ends_at=self.at(1))
        self.log_in(self.me.user)
        stop, = self.client.post(f'/api/trips/{self.trip.id}/steps/', {'kind': 'arrived_drop_off'}).data['stops']
        self.assertEqual((stop['planned_at'], stop['booked_until'], stop['late_minutes']), (slot.starts_at, slot.ends_at, 0))
        self.assertEqual(stop['counts_from'], stop['arrived_at'])
        self.assertEqual(self.slot()['state'], 'in_time')
        # Nothing that happens to the slot later changes the report
        DockSlot.objects.all().delete()
        self.assertEqual(self.client.get(f'/api/trips/{self.trip.id}/steps/').data['stops'][0]['booked_until'], slot.ends_at)

    def test_arriving_after_the_slot_is_late(self):
        DockSlot.objects.create(trip=self.trip, site=self.depot, stop='drop_off', starts_at=self.at(-3), ends_at=self.at(-2))
        self.log_in(self.me.user)
        stop, = self.client.post(f'/api/trips/{self.trip.id}/steps/', {'kind': 'arrived_drop_off'}).data['stops']
        self.assertIn(stop['late_minutes'], (120, 121))
        self.assertEqual(self.slot()['state'], 'late')

    def test_places_that_need_booking(self):
        line = self.agent('slot_book').get()
        self.assertIn('How to book: Call a day before.', line.reason)
        self.assertIn('to deliver', line.message)
        data = self.client.get('/api/office/slots/').data
        self.assertEqual(([one['trip'] for one in data['to_book']], data['slots'], data['has_places']), ([self.trip.id], [], True))
        self.book(7, 8, dock='3')
        self.assertFalse(self.agent('slot_book').exists())
        data = self.client.get('/api/office/slots/').data
        self.assertEqual((data['to_book'], data['slots'][0]['dock'], data['slots'][0]['driver']), ([], '3', 'Asha Test'))

    def test_two_trucks_at_the_same_time(self):
        other = make_trip(self.me, drop_off_site=self.depot)
        DockSlot.objects.create(trip=other, site=self.depot, stop='drop_off', starts_at=self.at(7.5), ends_at=self.at(9))
        self.assertEqual(self.book(7, 8).data['stops'][0]['slot']['same_time'], [other.id])
        self.assertEqual(self.book(6, 7.5).data['stops'][0]['slot']['same_time'], [])

    def test_another_place_ends_the_slot(self):
        self.book(7, 8)
        other = Warehouse.objects.create(company=self.me.company, name='Store', location=self.voi)
        self.assertEqual(self.client.patch(f'/api/office/trips/{self.trip.id}/', {'cargo': []}, format='json').status_code, 200)
        self.assertIsNotNone(self.slot())
        self.assertEqual(self.client.patch(f'/api/office/trips/{self.trip.id}/', {'drop_off_site': other.id}, format='json').status_code, 200)
        stop, = self.client.get(self.url).data['stops']
        self.assertEqual((stop['place'], stop['slot'], stop['earlier']), ('Store', None, []))

    def test_the_driver_hears_about_it_again_when_it_moves(self):
        self.book(7, 8)
        self.log_in(self.me.user)
        first, = [one for one in self.client.get('/api/notifications/').data['items'] if one['kind'] == 'slot']
        self.log_in(self.boss)
        self.book(9, 10)
        self.log_in(self.me.user)
        second, = [one for one in self.client.get('/api/notifications/').data['items'] if one['kind'] == 'slot']
        self.assertNotEqual(first['id'], second['id'])
        self.assertEqual((second['name'], second['time']), ('Voi Depot', self.at(9)))


class SearchTests(LoggedInTestCase):
    """The search box above every office page."""

    def setUp(self):
        cache.clear()
        self.kenya = make_country()
        make_town(self.kenya, 'Juja', -1.10, 37.01)
        self.me, self.boss = make_driver('me'), make_member('boss')
        self.me.firstname, self.me.lastname = 'Asha', 'Otieno'
        self.me.save()
        self.company = self.me.company
        self.truck = make_vehicle(self.kenya, registration_number='KDA 123A')
        self.buyer = Client.objects.create(company=self.company, company_name='Highland Tea', contact_person='Mary')
        self.trip = make_trip(self.me, vehicle=self.truck, client=self.buyer)
        Warehouse.objects.create(company=self.company, name='Tea Depot', location=Point(36.9, -1.3))
        self.log_in(self.boss)

    def find(self, words):
        response = self.client.get('/api/office/search/', {'q': words})
        self.assertEqual(response.status_code, 200, response.data)
        return [(one['kind'], one['link']) for one in response.data]

    def test_it_finds_every_kind_of_record(self):
        trip = ('Trip', f'/trips/{self.trip.id}')
        self.assertEqual(self.find('tea'), [trip, ('Client', '/clients'), ('Place', '/warehouses')])
        self.assertEqual(self.find('kda 123'), [trip, ('Truck', f'/maintenance/{self.truck.id}')])
        self.assertEqual(self.find('OTIENO asha'), [trip, ('Driver', '/drivers')])
        self.assertEqual(self.find('asha tea'), [trip])  # words from two different fields
        self.assertIn(trip, self.find(f'trip {self.trip.id}'))
        self.assertEqual(self.find('nothing like this'), [])

    def test_only_owners_find_invoices(self):
        bill = Invoice.objects.create(company=self.company, trip=self.trip, number=7, client_name='Highland Tea', currency='KES', price=100, due_on=timezone.localdate())
        self.assertIn(('Invoice', f'/invoices/{bill.id}'), self.find('inv-0007'))
        self.log_in(make_member('dispatch', 'dispatcher'))
        self.assertEqual(self.find('inv-0007'), [])
        self.assertNotIn('Invoice', [kind for kind, _ in self.find('highland')])

    def test_it_stays_inside_the_company_and_the_office(self):
        self.log_in(make_member('rival', company=Company.objects.create(name='Rival')))
        for words in ('tea', 'kda', 'asha', f'trip {self.trip.id}'):
            self.assertEqual(self.find(words), [])
        self.log_in(self.me.user)
        self.assertEqual(self.client.get('/api/office/search/', {'q': 'tea'}).status_code, 403)

    def test_what_cannot_be_searched(self):
        for words in ('', 'a', 'x' * 61):
            self.assertEqual(self.client.get('/api/office/search/', {'q': words}).status_code, 400)
        self.find('99999999999999999999')  # too big for a trip number, and not a problem


class WarehouseTests(LoggedInTestCase):
    """A company's own places with their gates, and the world's warehouses from OpenStreetMap."""

    def setUp(self):
        cache.clear()
        self.kenya = make_country()
        self.me, self.boss = make_driver('me'), make_member('boss')
        self.company = self.me.company
        self.log_in(self.boss)
        self.photo = 'data:image/jpeg;base64,' + base64.b64encode(b'\xff\xd8\xff' + b'x' * 50 + b'\xff\xd9').decode()

    def add(self, **details):
        return self.client.post('/api/warehouses/', {'name': 'Tea Depot', 'lat': -1.3, 'lng': 36.9, **details}, format='json')

    def place(self, **details):
        response = self.add(**details)
        self.assertEqual(response.status_code, 201, response.data)
        return Warehouse.objects.get(id=response.data['id'])

    def trip_details(self, **details):
        start = timezone.now() + timedelta(days=2)
        return {'pickup_time': start, 'drop_off_time': start + timedelta(hours=9), 'driver': self.me.id, **details}

    def test_adding_changing_and_the_list(self):
        found = self.add(phone='+254 700', hours='7 to 18', directions='Second gate', has_parking=True).data
        self.assertEqual((found['lat'], found['lng'], found['has_parking'], found['has_toilet'], found['trips']), (-1.3, 36.9, True, None, 0))
        self.assertEqual(self.add(name='tea depot').status_code, 400)
        for bad in ({'lat': 91}, {'lat': 'nan'}, {'lng': None}, {'name': ''}, {'kind': 'castle'}):
            with self.subTest(bad):
                self.assertEqual(self.add(**{'name': 'Other', **bad}).status_code, 400)
        url = f"/api/warehouses/{found['id']}/"
        self.assertEqual(self.client.patch(url, {'hours': 'Always', 'name': 'Tea Depot'}, format='json').data['hours'], 'Always')
        self.assertEqual(self.client.patch(url, {'lat': 5}, format='json').status_code, 400)
        self.assertEqual([one['name'] for one in self.client.get('/api/warehouses/').data['places']], ['Tea Depot'])
        self.assertEqual(self.client.delete(url).status_code, 204)

    def test_a_trip_goes_to_the_gate(self):
        depot, store = self.place(), self.place(name='Store', lat=-4.05, lng=39.6)
        made = self.client.post('/api/office/trips/', self.trip_details(pickup_site=depot.id, drop_off_site=store.id), format='json')
        self.assertEqual(made.status_code, 201, made.data)
        trip = Trips.objects.get(id=made.data['id'])
        self.assertEqual((trip.pickup_location.coords, trip.current_location.coords, trip.drop_off_location.coords), ((36.9, -1.3), (36.9, -1.3), (39.6, -4.05)))
        self.assertEqual(self.client.get(f'/api/trips/{trip.id}/').data['pickup_site']['name'], 'Tea Depot')
        self.assertEqual(self.client.delete(f'/api/warehouses/{depot.id}/').status_code, 400)
        # The gate moves before the trip starts, and stays once it has
        self.client.patch(f'/api/warehouses/{depot.id}/', {'lat': -1.31, 'lng': 36.91}, format='json')
        trip.refresh_from_db()
        self.assertEqual(trip.pickup_location.coords, (36.91, -1.31))
        Trips.objects.update(status='in_progress')
        self.client.patch(f'/api/warehouses/{depot.id}/', {'lat': -1.4, 'lng': 36.91}, format='json')
        trip.refresh_from_db()
        self.assertEqual(trip.pickup_location.coords, (36.91, -1.31))

    def test_choosing_a_town_again_forgets_the_exact_place(self):
        town, depot = make_town(self.kenya, 'Embu', -0.53, 37.45), self.place()
        trip = self.client.post('/api/office/trips/', self.trip_details(pickup_site=depot.id, drop_off_town=town.id), format='json').data
        url = f"/api/office/trips/{trip['id']}/"
        self.assertEqual(self.client.patch(url, {'cargo': []}, format='json').data['pickup_site'], depot.id)
        changed = self.client.patch(url, {'pickup_town': town.id}, format='json').data
        self.assertEqual((changed['pickup_site'], changed['pickup_location']['lat']), (None, -0.53))
        missing = self.client.post('/api/office/trips/', self.trip_details(pickup_site=depot.id), format='json')
        self.assertEqual(list(missing.data), ['drop_off_town'])

    def test_the_road_and_the_matcher_use_the_gate(self):
        depot, store = self.place(), self.place(name='Store', lat=-4.05, lng=39.6)
        road = self.client.get('/api/office/road/', {'start_site': depot.id, 'end_site': store.id})
        self.assertEqual(road.status_code, 200, road.data)
        self.assertEqual(list(self.client.get('/api/office/road/', {'start_site': depot.id}).data), ['end'])
        load = {'pickup_site': depot.id, 'drop_off_site': store.id, 'start': (timezone.now() + timedelta(days=1)).isoformat()}
        self.assertEqual(self.client.get('/api/office/match/', load).status_code, 200)
        self.log_in(make_member('rival', company=Company.objects.create(name='Rival')))
        self.assertEqual(self.client.get('/api/office/match/', load).status_code, 400)
        self.assertEqual(self.client.get('/api/office/road/', {'start_site': depot.id, 'end_site': store.id}).status_code, 400)

    def test_a_place_not_used_any_more_cannot_be_chosen(self):
        depot = self.place(is_closed=True)
        response = self.client.post('/api/office/trips/', self.trip_details(pickup_site=depot.id, drop_off_site=depot.id), format='json')
        self.assertEqual(list(response.data), ['pickup_site'])

    def test_how_far_from_the_gate_the_driver_was(self):
        depot = self.place()
        trip = make_trip(self.me, pickup_site=depot, pickup_location=depot.location)
        self.log_in(self.me.user)
        steps = self.client.post(f'/api/trips/{trip.id}/steps/', {'kind': 'arrived_pickup', 'lat': -1.301, 'lng': 36.9}).data['steps']
        self.assertEqual((steps[0]['gate']['name'], 105 < steps[0]['gate']['metres'] < 116), ('Tea Depot', True))
        self.assertIsNone(self.client.post(f'/api/trips/{trip.id}/steps/', {'kind': 'loaded'}).data['steps'][1]['gate'])

    def test_photos_are_private(self):
        depot = self.place()
        for _ in range(4):
            photos = self.client.post(f'/api/warehouses/{depot.id}/photos/', {'photo': self.photo}, format='json').data['photos']
        self.assertEqual(self.client.post(f'/api/warehouses/{depot.id}/photos/', {'photo': self.photo}, format='json').status_code, 400)
        self.assertEqual(self.client.post(f'/api/warehouses/{depot.id}/photos/', {'photo': 'data:text/html;base64,xx'}, format='json').status_code, 400)
        url = f'/api/warehouses/photos/{photos[0]}/'
        self.assertEqual(self.client.get(url)['Content-Type'], 'image/jpeg')
        self.log_in(self.me.user)
        self.assertEqual(self.client.get(url).status_code, 404)
        make_trip(self.me, pickup_site=depot)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.delete(url).status_code, 403)
        self.log_in(make_member('rival', company=Company.objects.create(name='Rival')))
        self.assertEqual((self.client.get(url).status_code, self.client.delete(url).status_code), (404, 404))
        self.log_in(self.boss)
        self.assertEqual(self.client.delete(url).status_code, 204)

    def test_places_never_cross_companies(self):
        depot = self.place()
        rival = Company.objects.create(name='Rival')
        for user, status in ((self.me.user, 403), (make_member('rival', company=rival), 404)):
            self.log_in(user)
            for method in ('get', 'patch', 'delete'):
                with self.subTest(user=user, method=method):
                    self.assertEqual(getattr(self.client, method)(f'/api/warehouses/{depot.id}/', {'name': 'Mine'}, format='json').status_code, status)
            self.assertEqual(self.client.post(f'/api/warehouses/{depot.id}/photos/', {'photo': self.photo}, format='json').status_code, status)
            self.assertNotIn('Tea Depot', str(self.client.get('/api/warehouses/').data))
        theirs = self.client.post('/api/office/trips/', {**self.trip_details(pickup_site=depot.id)}, format='json')
        self.assertIn('pickup_site', theirs.data)
        with self.assertRaises(ValidationError):
            Trips(company=rival, pickup_site=depot).clean()

    def test_clients_following_a_trip_do_not_see_the_place(self):
        depot = self.place(phone='+254 711', directions='Secret gate')
        trip = make_trip(self.me, pickup_site=depot, status='in_progress')
        link = ClientLink.objects.create(company=trip.company, trip=trip)
        found = APIClient().post('/api/follow/', {'code': link.code}).data
        self.assertNotRegex(str(found), 'Tea Depot|711|Secret')

    def test_the_worlds_warehouses(self):
        view = {'west': 39.4, 'east': 39.8, 'south': -4.2, 'north': -3.9}  # Mombasa
        found = self.client.get('/api/warehouses/world/', view).data
        self.assertTrue(found)
        self.assertTrue(all(39.4 <= one['lng'] <= 39.8 and one['kind'] in ('warehouse', 'logistics', 'port') for one in found))
        self.assertEqual(self.client.get('/api/warehouses/world/', {**view, 'west': 0}).status_code, 400)
        self.log_in(self.me.user)
        self.assertEqual(self.client.get('/api/warehouses/world/', view).status_code, 200)
        self.assertEqual(self.client.get('/api/warehouses/find/?q=dhl').status_code, 403)

    def test_searching_the_world_by_name(self):
        found = self.client.get('/api/warehouses/find/', {'q': 'container depot', 'lat': -1.3, 'lng': 36.9}).data
        self.assertTrue(all('container' in one['name'].lower() and 'depot' in one['name'].lower() for one in found))
        self.assertLess(abs(found[0]['lat'] + 1.3), 0.5)  # the one in Nairobi comes first
        self.assertEqual(self.client.get('/api/warehouses/find/?q=x').status_code, 400)
        self.assertEqual(self.client.get('/api/warehouses/find/?q=qqzzxxqq').data, [])


class AskTests(LoggedInTestCase):
    """The answers on the agent's page (see ask.py)."""
    url = '/api/agent/today/'

    def setUp(self):
        self.kenya, self.now = make_country(), timezone.now()
        self.me, self.boss, self.office = make_driver('me'), make_member('boss'), make_member('office', 'dispatcher')
        self.company = self.me.company
        Company.objects.filter(id=self.company.id).update(country=self.kenya)
        self.log_in(self.boss)

    def hours(self, number):
        return self.now + timedelta(hours=number)

    def trip(self, start, end, driver=None, **fields):
        return make_trip(driver or self.me, pickup_time=self.hours(start), drop_off_time=self.hours(end), **fields)

    def step(self, trip, kind, hours, **fields):
        planned = {'planned_at': trip.drop_off_time, 'free_minutes': 60} if kind.startswith('arrived') else {}
        return TripStep.objects.create(trip=trip, driver=trip.driver, kind=kind, happened_at=self.hours(hours), **planned, **fields)

    def truck(self, number, days=300, **fields):
        dates = {f'{name}_expiry': timezone.localdate() + timedelta(days=days) for name in ('registration', 'insurance', 'inspection')}
        return make_vehicle(self.kenya, registration_number=number, **{**dates, **fields})

    def ask(self, key):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return next((answer for answer in response.data['answers'] if answer['key'] == key), None)

    def names(self, key):
        return [line['name'] for line in self.ask(key)['rows']]

    def test_a_new_company_gets_an_honest_answer_to_everything(self):
        Driver.objects.all().delete()
        data = self.client.get(self.url).data
        self.assertEqual([(answer['count'], answer['rows']) for answer in data['answers']], [(0, [])] * 11)
        self.assertEqual(data['briefing'], 'No truck is on the road and nothing leaves in the next 24 hours. Nothing is late.')
        self.assertIn('not added any trucks', self.ask('trucks')['text'])
        self.assertIn('not enough records', self.ask('costs')['text'])

    def test_only_the_office_can_ask_and_only_owners_about_money(self):
        self.client.credentials()
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.log_in(self.me.user)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        for number in range(3):
            self.spend(self.trip(-30, -20, status='completed', vehicle=self.truck(f'T{number}'), estimated_distance_miles=100, price=77777, price_currency='KES'), 54321)
        self.log_in(self.office)
        self.assertIsNone(self.ask('costs'))
        self.assertNotRegex(str(self.client.get(self.url).data), '54,?321|77,?777|KES')

    def test_another_company_never_shows(self):
        other = make_company('Rival')
        rival = make_driver('rival', other)
        truck = self.truck('RIVAL 1', days=-3, company=other)
        self.trip(-40, -20, rival, status='in_progress', vehicle=truck)
        self.trip(-60, -50, rival, status='completed', vehicle=truck)
        data = self.client.get(self.url).data
        self.assertEqual({answer['key']: answer['count'] for answer in data['answers'] if answer['count']}, {'drivers': 1})
        self.assertNotIn('RIVAL', str(data))

    def test_free_trucks_are_the_ones_the_control_room_counts(self):
        make_town(self.kenya, 'Mombasa', -4.04, 39.66)
        moving, delivered, free, soon = (self.truck(name) for name in ('MOVING', 'DONE', 'FREE', 'SOON'))
        self.truck('OLD', days=-1)
        self.truck('NODATE', insurance_expiry=None)
        self.trip(-2, 5, status='in_progress', vehicle=moving)
        self.step(self.trip(-9, 1, status='in_progress', vehicle=delivered), 'delivered', -1)
        self.trip(-60, -50, status='completed', vehicle=free)
        next_trip = self.trip(50.5, 60, vehicle=soon)
        answer = self.ask('trucks')
        self.assertEqual(answer['count'], self.client.get('/api/office/overview/').data['counts']['ready'])
        self.assertEqual(answer['text'], "3 of 6 trucks are free. 1 more has delivered, and is free once you close the trip. 1 truck can't go because of expired papers.")
        lines = {line['name']: line['text'] for line in answer['rows']}
        self.assertEqual(list(lines)[-1], 'SOON')
        self.assertIn('ended near Mombasa. No trip planned.', lines['FREE'])
        self.assertIn('No date saved for its insurance.', lines['NODATE'])
        self.assertIn(f'Next is trip {next_trip.id}, in 2 days.', lines['SOON'])

    def test_drivers_without_a_trip(self):
        helper, planned, idle = make_driver('helper'), make_driver('planned'), make_driver('idle')
        gone = make_driver('gone')
        User.objects.filter(id=gone.user_id).update(is_active=False)
        for driver, name in ((helper, 'Helper'), (planned, 'Planned'), (idle, 'Idle'), (gone, 'Gone')):
            Driver.objects.filter(id=driver.id).update(firstname=name, licence_expiry=timezone.localdate() - timedelta(days=1))
        self.trip(-2, 5, status='in_progress', co_driver=helper)
        self.trip(5, 9, planned)
        answer = self.ask('drivers')
        self.assertEqual((answer['count'], answer['text']), (1, '1 of 4 drivers has no trip at all. 1 more is not driving now, but has a trip planned.'))
        self.assertEqual([(line['name'], line['status']) for line in answer['rows']], [('Idle Test', 'expired'), ('Planned Test', 'expired')])

    def test_late_trips_come_with_the_fix_the_agent_prepared(self):
        late, unstarted = self.trip(-9, -3, status='in_progress'), self.trip(-1, 9)
        self.step(self.trip(-9, -3, status='in_progress'), 'delivered', -4)  # not late
        answer = self.ask('late')
        self.assertEqual((answer['count'], answer['text']), (2, '2 trips are late now.'))
        self.assertEqual([line['link'] for line in answer['rows']], [f'/trips/{late.id}', f'/trips/{unstarted.id}'])
        fixes = {line['id']: line['trip'] for line in Suggestion.objects.values('id', 'trip')}
        self.assertEqual([fixes[line['fix']] for line in answer['rows']], [late.id, unstarted.id])
        self.assertIn('2 trips are late, or will be.', self.client.get(self.url).data['briefing'])

    def test_a_truck_that_will_arrive_late_is_said_before_it_is(self):
        self.trip(-3, 5, status='in_progress')
        with patch('myapp.ask.expect', return_value={'late_minutes': 95}):
            answer = self.ask('late')
        self.assertEqual((answer['count'], answer['text']), (1, '1 trip will probably arrive late.'))
        self.assertIn('expected about 1h 35m after the plan', answer['rows'][0]['text'])

    def test_quiet_trips(self):
        never, old, duty = (self.trip(-20, 9, status='in_progress') for _ in range(3))
        self.step(old, 'arrived_pickup', -14)
        self.step(duty, 'arrived_pickup', -14)
        DutyChange.objects.create(trip=duty, driver=self.me, status='driving', started_at=self.hours(-2))
        self.step(self.trip(-30, 9, status='in_progress'), 'delivered', -20)
        self.trip(-11, 9, status='in_progress')
        answer = self.ask('quiet')
        self.assertEqual([line['link'] for line in answer['rows']], [f'/trips/{never.id}', f'/trips/{old.id}'])
        self.assertIn('Nothing was recorded since', answer['rows'][0]['text'])
        self.assertIn('Asha Test last recorded something 14h 0m ago', answer['rows'][1]['text'])

    def test_papers_running_out(self):
        self.truck('OLD', insurance_expiry=timezone.localdate() - timedelta(days=2), inspection_expiry=timezone.localdate() + timedelta(days=9))
        answer = self.ask('papers')
        self.assertEqual(answer['text'], '2 papers need to be renewed, and 1 has already expired.')
        self.assertEqual([line['status'] for line in answer['rows']], ['expired', 'expires_soon'])
        titles = [Suggestion.objects.get(id=line['fix']).title for line in answer['rows']]
        self.assertEqual(titles, ['OLD: insurance has expired', 'OLD: inspection expires soon'])

    def test_deliveries_without_proof(self):
        missing, unsigned, signed = (self.trip(-30, -20 - number, status='completed') for number in range(3))
        self.trip(-1000, -900, status='completed')  # too long ago
        self.step(unsigned, 'delivered', -21)
        self.step(signed, 'delivered', -22, signature=[[[1, 1], [2, 2]]])
        answer = self.ask('proof')
        self.assertEqual((answer['count'], answer['text']), (2, 'Of 3 trips completed in the last 30 days: 1 without a recorded delivery and 1 without a signature.'))
        self.assertEqual([line['link'] for line in answer['rows']], [f'/trips/{missing.id}', f'/trips/{unsigned.id}'])

    def test_deliveries_that_need_someone(self):
        self.trip(-2, 9, status='in_progress')
        done = self.trip(-9, 1, status='in_progress')
        self.step(done, 'delivered', -1)
        answer = self.ask('attention')
        self.assertEqual((answer['count'], answer['text']), (1, '1 of 2 deliveries on the road needs you.'))
        self.assertEqual((answer['rows'][0]['link'], answer['rows'][0]['text']), (f'/trips/{done.id}', 'Delivered, ready to close.'))

    def test_the_biggest_problems_start_with_the_urgent_ones(self):
        self.truck('OLD', days=-1)
        self.trip(-9, -3, status='in_progress')
        answer = self.ask('problems')
        self.assertEqual((answer['count'], answer['text']), (4, '4 things are waiting for you to decide, and 1 is urgent.'))
        self.assertEqual([line['status'] for line in answer['rows']], ['expired'] + ['expires_soon'] * 3)

    # --- Costs ---

    def spend(self, trip, amount, currency='KES', kind='toll'):
        return Expense.objects.create(trip=trip, added_by=self.me.user, kind=kind, amount=amount, currency=currency)

    def fleet(self, *amounts, trips=3, **fields):
        """A truck for each amount, which is what each of its trips of 100 km cost."""
        for number, amount in enumerate(amounts):
            truck = self.truck(f'T{number}', **fields)
            for _ in range(trips):
                self.spend(self.trip(-30, -20, status='completed', vehicle=truck, estimated_distance_miles=62.1371), amount)

    def test_a_truck_that_costs_too_much(self):
        self.fleet(1000, 1500, 1100)
        answer = self.ask('costs')
        self.assertEqual((answer['count'], answer['text']), (1, '1 truck costs clearly more than your similar trucks.'))
        self.assertEqual([line['name'] for line in answer['rows']], ['T1', 'T2', 'T0'])
        self.assertEqual(answer['rows'][0]['text'], 'KES 15.00 per km over 3 trips. Similar trucks cost about KES 10.50. The biggest difference is toll, KES 4.50 more.')

    def test_too_few_trucks_or_trips_are_never_called_costly(self):
        self.fleet(1000, 9000)
        answer = self.ask('costs')
        self.assertEqual((answer['count'], len(answer['rows'])), (0, 2))
        self.assertIn('Comparing needs 3 trucks', answer['text'])
        Trips.objects.all().delete()
        Vehicle.objects.all().delete()
        self.fleet(1000, 1000, 9000, trips=2)
        self.assertIn('not enough records', self.ask('costs')['text'])

    def test_vans_are_not_compared_with_tractors_and_currencies_never_mix(self):
        self.fleet(1000, 1000, 1000)
        van = self.truck('VAN', vehicle_type='van')
        for _ in range(3):
            self.spend(self.trip(-30, -20, status='completed', vehicle=van, estimated_distance_miles=62.1371), 5000)
        mixed = self.trip(-30, -20, status='completed', vehicle=van, estimated_distance_miles=62.1371)
        self.spend(mixed, 1), self.spend(mixed, 1, 'USD')
        self.trip(-30, -20, status='completed', vehicle=van, estimated_distance_miles=62.1371)  # no costs
        answer = self.ask('costs')
        self.assertEqual((answer['count'], answer['text']), (0, 'No truck costs clearly more than your similar trucks.'))
        self.assertIn('2 trips are not counted', answer['note'])

    def test_long_answers_are_cut_but_counted_in_full(self):
        for number in range(12):
            self.truck(f'T{number:02}')
        answer = self.ask('trucks')
        self.assertEqual((answer['count'], len(answer['rows']), answer['more']), (12, 10, 2))


class TruckCareTests(MatcherCase):
    """Problems, services and repairs (see truck_care.py and maintenance.py). The numbers are in km, because the trucks are Kenyan."""

    def setUp(self):
        super().setUp()
        self.company, self.today = self.asha.company, timezone.localdate()
        self.office = User.objects.get(username='office')

    def ago(self, days):
        return self.today - timedelta(days=days)

    def page(self, truck=None):
        return f'/api/office/maintenance/{(truck or self.near).id}/'

    def report(self, by=None, code=201, truck=None, **fields):
        self.log_in((by or self.asha).user)
        response = self.client.post('/api/truck/', {'truck': (truck or self.near).id, 'part': 'brakes', 'safety': 'unsafe', **fields}, format='json')
        self.assertEqual(response.status_code, code, response.data)
        self.log_in(self.office)
        return TruckProblem.objects.order_by('id').last() if code == 201 else response.data

    def fuel(self, truck, days, km):
        return FillUp.objects.create(
            vehicle=truck, filled_at=self.now - timedelta(days=days), litres=50, odometer_km=km, cost=100, currency='KES')

    def plan(self, code=201, truck=None, **fields):
        details = {'name': 'Oil', 'every': 10000, 'every_months': None, 'starts_on': str(self.ago(60)), 'start_odometer': 100000, **fields}
        response = self.client.post(self.page(truck) + 'plans/', details, format='json')
        self.assertEqual(response.status_code, code, response.data)
        return response.data

    def repair(self, code=201, **fields):
        response = self.client.post(self.page() + 'repairs/', {'done_on': str(self.today), 'work': 'New pads', **fields}, format='json')
        self.assertEqual(response.status_code, code, response.data)
        return response.data

    def found(self, start):
        """What the agent says about one kind of problem."""
        self.client.get('/api/agent/')
        return list(Suggestion.objects.filter(key__startswith=start, status='open'))

    # --- Problems ---

    def test_a_driver_reports_only_trucks_they_drive(self):
        self.log_in(self.asha.user)
        Trips.objects.filter(driver=self.asha).update(drop_off_time=self.now - timedelta(days=31))
        self.assertEqual(self.client.get('/api/truck/').data['trucks'], [])
        Trips.objects.filter(driver=self.asha).update(drop_off_time=self.now - timedelta(days=20))
        self.assertEqual([truck['name'] for truck in self.client.get('/api/truck/').data['trucks']], ['KAA 1'])
        self.report()
        self.assertIn('truck', self.report(truck=self.far, code=400))
        rival = make_vehicle(self.kenya, registration_number='RIVAL', company=make_company('Rival'))
        self.assertIn('truck', self.report(truck=rival, code=400))

    def test_a_driver_who_refused_a_truck_can_still_report_it(self):
        trip = self.trip(self.asha, self.far, 20, 30, self.nairobi, self.voi)
        TripOffer.objects.create(
            trip=trip, driver=self.asha, vehicle=self.far, status='declined', reason='truck', terms='x', answer_by=self.now, answered_at=self.now)
        self.assertEqual(self.report(truck=self.far).vehicle, self.far)

    def test_a_report_is_kept_once_with_its_place_and_trip(self):
        trip = self.trip(self.asha, self.near, -1, 5, self.nairobi, self.mombasa, 'in_progress')
        for _ in range(2):
            self.log_in(self.asha.user)
            response = self.client.post('/api/truck/', {
                'truck': self.near.id, 'part': 'tyres', 'safety': 'unsure', 'lat': -3.39, 'lng': 38.57, 'phone_key': 'a1', 'seconds_ago': 3600}, format='json')
        self.assertEqual(response.status_code, 200)
        problem = TruckProblem.objects.get()
        self.assertEqual((problem.trip, problem.place, problem.sent_at is not None), (trip, 'Voi', True))
        self.assertAlmostEqual(problem.reported_at, self.now - timedelta(hours=1), delta=timedelta(minutes=2))

    def test_something_else_needs_words(self):
        self.assertIn('note', self.report(part='other', code=400))

    def test_an_unsafe_truck_is_kept_off_new_trips(self):
        planned = self.trip(self.asha, self.near, 20, 30, self.nairobi, self.voi)
        before = self.client.get('/api/office/overview/').data['counts']['ready']
        self.report()
        found = self.match(start=60, end=90)
        self.assertEqual(self.why(found, 'KAA 1'), 'is off the road until it is repaired: brakes')
        self.assertNotIn('KAA 1', [truck for truck, _ in self.names(found)])
        overview = self.client.get('/api/office/overview/').data
        self.assertEqual(overview['counts']['ready'], before - 1)
        self.assertEqual((overview['yard'][0]['registration_number'], overview['yard'][0]['off_road']), ('KAA 1', 'brakes'))
        self.assertIn('KAA 1 should not be driven: brakes reported as not safe.', self.client.get(f'/api/trips/{planned.id}/').data['warnings'])
        self.log_in(self.asha.user)
        self.assertEqual(self.client.get('/api/cab/').data['off_road'], 'brakes')

    def test_a_safe_problem_only_warns(self):
        planned = self.trip(self.asha, self.near, 20, 30, self.nairobi, self.voi)
        self.report(part='lights', safety='safe')
        found = self.match(start=60, end=90)
        mine = next(one for one in found['options'] if one['truck']['name'] == 'KAA 1')
        self.assertIn('KAA 1 has an open problem: lights.', mine['check'])
        self.assertIn('KAA 1 has an open problem: lights.', self.client.get(f'/api/trips/{planned.id}/').data['warnings'])
        self.assertEqual(self.client.get('/api/office/maintenance/').data['counts'], {'off_road': 0, 'problems': 1, 'overdue': 0, 'soon': 0})

    def test_the_office_can_be_more_careful_and_never_less_without_words(self):
        self.trip(self.asha, self.near, 20, 30, self.nairobi, self.voi)
        problem = self.report(safety='unsure')
        url = f'{self.page()}problems/{problem.id}/'
        self.assertEqual(self.client.post(url, {'action': 'hold'}).data['off_road'], 'brakes')
        self.assertIn('outcome', self.client.post(url, {'action': 'close'}).data)
        data = self.client.post(url, {'action': 'close', 'outcome': 'Ben checked it, only dust.'}).data
        self.assertEqual((data['off_road'], data['problems'], data['ended'][0]['outcome']), ('', [], 'Ben checked it, only dust.'))
        problem.refresh_from_db()
        self.assertEqual((problem.safety, problem.closed_by, problem.held_by), ('unsure', self.office, self.office))
        self.assertEqual(self.client.post(url, {'action': 'hold'}).status_code, 400)

    def test_a_repair_ends_the_problem_and_the_driver_hears_it(self):
        self.trip(self.asha, self.near, 20, 30, self.nairobi, self.voi)
        problem = self.report()
        data = self.repair(problems=[problem.id], cost='5000', currency='KES', workshop='Quick Fix')
        self.assertEqual((data['off_road'], data['history'][0]['finished'], data['totals'][0]['amount']), ('', ['Brakes'], Decimal('5000')))
        self.repair(problems=[problem.id], code=400)  # already closed
        self.log_in(self.asha.user)
        bell = [one for one in self.client.get('/api/notifications/').data['items'] if one['kind'] == 'truck_done']
        self.assertEqual([one['text'] for one in bell], ['New pads'])
        self.assertNotIn('5000', str(self.client.get('/api/truck/').data))
        # Taking back a wrong repair opens the problem again
        self.log_in(self.office)
        data = self.client.delete(f"{self.page()}repairs/{data['history'][0]['id']}/").data
        self.assertEqual((data['off_road'], data['history']), ('brakes', []))

    # --- Services ---

    def test_a_service_by_distance_follows_the_odometer(self):
        self.fuel(self.near, 60, 100000), self.fuel(self.near, 0, 106000)
        line, = self.plan()['services']
        self.assertEqual((line['status'], line['due']), ('valid', f'due in 4,000 km, around {day_text(self.today + timedelta(days=40))}'))
        self.fuel(self.near, 0, 109500)
        self.assertEqual(self.client.get(self.page()).data['services'][0]['status'], 'expires_soon')
        self.fuel(self.near, 0, 110300)
        line, = self.client.get(self.page()).data['services']
        self.assertEqual((line['status'], line['due']), ('expired', '300 km over'))

    def test_a_service_by_time_or_whichever_comes_first(self):
        line, = self.plan(name='Brakes', every=None, every_months=1, start_odometer=None)['services']
        self.assertEqual(line['status'], 'expired')
        self.assertIn('was due on', line['due'])
        both = next(one for one in self.plan(name='Both', every=50000, every_months=2, starts_on=str(self.ago(45)))['services'] if one['name'] == 'Both')
        self.assertEqual(both['status'], 'expires_soon')  # the distance is far away, but the months are nearly over

    def test_the_last_day_of_a_month_is_not_skipped(self):
        self.assertEqual(months_later(date(2027, 1, 31), 1), date(2027, 2, 28))
        self.assertEqual(months_later(date(2027, 12, 15), 13), date(2029, 1, 15))

    def test_a_repair_restarts_its_plan_and_removing_it_goes_back(self):
        self.fuel(self.near, 2, 111000)
        plan, = self.plan()['services']
        self.assertEqual(plan['status'], 'expired')
        self.assertIn('odometer', self.repair(plans=[plan['id']], code=400))
        data = self.repair(plans=[plan['id']], odometer=111200)
        self.assertEqual(data['history'][0]['finished'], ['Oil'])
        self.assertTrue(data['services'][0]['due'].startswith('due in 10,000 km'))
        self.assertEqual(data['services'][0]['last_on'], self.today)
        back = self.client.delete(f"{self.page()}repairs/{data['history'][0]['id']}/").data
        self.assertEqual(back['services'][0]['due'], '1,000 km over')

    def test_a_wrong_odometer_is_not_accepted(self):
        self.fuel(self.near, 10, 100000)
        self.assertIn('already at 100,000 km', str(self.repair(odometer=90000, code=400)))
        self.assertIn('too high', str(self.repair(odometer=1000000, code=400)))
        self.assertIn('only at 100,000 km', str(self.repair(odometer=120000, done_on=str(self.ago(20)), code=400)))
        self.assertIn('done_on', self.repair(done_on=str(self.today + timedelta(days=5)), code=400))
        self.repair(odometer=100400)

    def test_a_plan_is_checked_and_can_change(self):
        self.assertIn('every', self.plan(every=None, start_odometer=None, code=400))
        self.assertIn('start_odometer', self.plan(start_odometer=None, code=400))
        plan, = self.plan()['services']
        self.assertIn('name', self.plan(name='OIL', code=400))
        url = f"{self.page()}plans/{plan['id']}/"
        changed = {'name': 'Oil and filters', 'every': 20000, 'every_months': 12, 'starts_on': str(self.ago(60)), 'start_odometer': 100000}
        self.assertEqual(self.client.put(url, changed, format='json').data['services'][0]['every'], 20000)
        self.assertEqual(self.client.delete(url).data['services'], [])

    def test_miles_for_a_truck_from_the_usa(self):
        truck = make_vehicle(make_country('US', 'USA', 'USD'), registration_number='TX 1')
        self.fuel(truck, 1, Decimal('170590.5'))  # 106,000 miles
        line = self.plan(truck=truck)
        self.assertEqual((line['unit'], line['odometer'], line['services'][0]['every'], line['services'][0]['start_odometer']), ('miles', 106000, 10000, 100000))
        self.assertIn('due in 4,000 miles', line['services'][0]['due'])

    # --- The agent ---

    def test_the_agent_offers_another_truck_for_a_planned_trip(self):
        planned = self.trip(self.asha, self.near, 20, 30, self.nairobi, self.voi)
        self.report()
        swap, = self.found('truck_held')
        self.assertIn('off the road until it is repaired: brakes. KBB 2 is free then', swap.reason)
        off, = self.found('truck_off')
        self.assertEqual(off.link, f'/maintenance/{self.near.id}')
        line = next(one for one in self.client.get('/api/agent/').data['suggestions'] if one['id'] == swap.id)
        self.assertTrue(line['urgent'])
        self.assertEqual(self.client.post(f'/api/agent/{swap.id}/', {'decision': 'approve', 'version': line['version']}).status_code, 200)
        planned.refresh_from_db()
        self.assertEqual(planned.vehicle, self.far)

    def test_two_broken_trucks_never_replace_each_other(self):
        self.trip(self.asha, self.near, 20, 30, self.nairobi, self.voi)
        self.trip(self.ben, self.far, 60, 70, self.nairobi, self.voi)
        self.report(), self.report(self.ben, truck=self.far)
        for swap in self.found('truck_held'):
            self.assertEqual(swap.action, 'check')
            self.assertIn('so have it repaired, or move the trip', swap.reason)

    def test_the_agent_helps_with_a_breakdown_on_the_road(self):
        self.trip(self.asha, self.near, -2, 6, self.nairobi, self.mombasa, 'in_progress')
        self.report(part='engine')
        line, = self.found('breakdown')
        self.assertIn('Engine or a leak reported as not safe.', line.reason)
        self.assertIn('Someone has to bring it and move the cargo', line.reason)
        self.assertEqual(line.offer['truck']['to'], 'KBB 2')
        Vehicle.objects.filter(id=self.far.id).update(insurance_expiry=self.ago(1))
        self.assertEqual(self.found('breakdown')[0].action, 'check')

    def test_the_agent_finds_a_free_day_for_a_service(self):
        self.trip(self.asha, self.near, 20, 30, self.nairobi, self.voi)
        self.plan(every=None, every_months=1, start_odometer=None)
        line, = self.found('service')
        self.assertIn('KAA 1: Oil is overdue', line.title)
        first = timezone.localdate(self.now + timedelta(hours=30)) + timedelta(days=1)
        self.assertIn(f'KAA 1 has no trip on {day_text(first)}', line.reason)
        self.assertIn('KAA 1 needs a service: Oil', ' '.join(self.client.get(f"/api/trips/{Trips.objects.get(status='planned').id}/").data['warnings']))

    def test_the_agent_answers_who_needs_the_workshop(self):
        self.trip(self.asha, self.near, 20, 30, self.nairobi, self.voi)
        def answers():
            return {one['key']: one for one in self.client.get('/api/agent/today/').data['answers']}
        self.assertIn('no service plan yet', answers()['workshop']['note'])
        self.report()
        self.plan(every=None, every_months=1, start_odometer=None)
        found = answers()
        self.assertEqual((found['workshop']['count'], found['workshop']['text']), (1, '1 truck needs the workshop, and 1 is off the road until then.'))
        self.assertEqual([one['name'] for one in found['workshop']['rows']], ['KAA 1: brakes', 'KAA 1: Oil'])
        self.assertTrue(all(one['fix'] for one in found['workshop']['rows']))
        self.assertIn('1 truck is off the road until repaired.', found['trucks']['text'])

    # --- Who may see what ---

    def test_only_the_office_opens_the_workshop_pages(self):
        self.trip(self.asha, self.near, 20, 30, self.nairobi, self.voi)
        problem, plan = self.report(), self.plan()['services'][0]
        calls = [
            ('get', '/api/office/maintenance/'), ('get', self.page()), ('post', self.page() + 'plans/'), ('put', f"{self.page()}plans/{plan['id']}/"),
            ('delete', f"{self.page()}plans/{plan['id']}/"), ('post', self.page() + 'repairs/'), ('post', f'{self.page()}problems/{problem.id}/')]
        self.log_in(self.asha.user)
        for method, url in calls:
            self.assertEqual(getattr(self.client, method)(url).status_code, 403, url)
        self.log_in(make_member('rival', company=make_company('Rival')))
        self.assertEqual(self.client.get('/api/office/maintenance/').data['trucks'], [])
        for method, url in calls[1:]:
            self.assertEqual(getattr(self.client, method)(url).status_code, 404, url)

    def test_records_of_another_truck_are_not_accepted(self):
        self.trip(self.ben, self.far, 20, 30, self.nairobi, self.voi)
        problem, plan = self.report(self.ben, truck=self.far), self.plan(truck=self.far)['services'][0]
        self.repair(problems=[problem.id], code=400)
        self.assertEqual(self.repair(plans=[plan['id']])['history'][0]['finished'], [])
        self.assertEqual(self.client.post(f'{self.page()}problems/{problem.id}/', {'action': 'hold'}).status_code, 404)

    def test_the_page_stays_quick_with_many_trucks(self):
        def questions():
            with CaptureQueriesContext(connection, ) as found:
                self.client.get('/api/office/maintenance/')
            return len(found)
        self.plan()
        few = questions()
        for number in range(6):
            self.plan(truck=self.truck(f'MORE {number}'))
        self.assertEqual(questions(), few)


def jpeg(words=b'a photo'):
    return 'data:image/jpeg;base64,' + base64.b64encode(b'\xff\xd8\xff\xe0' + words + b'\xff\xd9').decode()


class CargoCheckTests(MatcherCase):
    """Counting the goods (see goods.py and cargo.py)."""

    def setUp(self):
        super().setUp()
        self.office = User.objects.get(username='office')
        self.job = self.trip(self.asha, self.near, -5, 3, self.nairobi, self.voi, 'in_progress')
        self.job.client = Client.objects.create(company=self.job.company, company_name='Tea Ltd', email='tea@example.com')
        self.job.save()
        Cargo.objects.create(trip=self.job, description='Tea', quantity=40)
        self.url = f'/api/trips/{self.job.id}/cargo/'

    def count(self, stop='pickup', counted=40, damaged=0, code=201, by=None, lines=None, **fields):
        self.log_in((by or self.asha).user)
        lines = [{'name': 'Tea', 'counted': counted, 'damaged': damaged}] if lines is None else lines
        response = self.client.post(self.url, {'stop': stop, 'lines': lines, **fields}, format='json')
        self.assertEqual(response.status_code, code, response.data)
        self.log_in(self.office)
        return response.data

    def problems(self):
        return [text for check in self.client.get(self.url).data['checks'] for text in check['problems']]

    def settle(self, check, outcome='The rest came later.'):
        return self.client.post(f'/api/office/trips/{self.job.id}/cargo/{check}/', {'outcome': outcome})

    def suggestions(self):
        self.client.get('/api/agent/')
        return list(Suggestion.objects.filter(key__startswith='cargo:', status='open'))

    def test_goods_that_match_say_nothing(self):
        self.assertEqual(self.client.get(self.url).data['planned'], [{'name': 'Tea', 'count': 40}])
        self.count(seal='AB-123 456')
        self.count('drop_off', seal='ab123456')
        self.assertEqual((self.problems(), self.suggestions()), ([], []))

    def test_what_does_not_match_at_each_stop(self):
        self.count(counted=38, damaged=1, seal='A1')
        self.assertEqual(self.problems(), ['Tea: 40 planned, but 38 loaded.', 'Tea: 1 already damaged at the pickup.'])
        self.count('drop_off', counted=35, damaged=3, seal='B2')
        self.assertEqual(self.problems()[2:], [
            'Tea: 3 missing. 38 were loaded, and 35 arrived.', 'Tea: 2 damaged since the pickup.', 'The seal is different: A1 before, and B2 at the delivery.'])

    def test_a_missing_seal_more_goods_and_goods_nobody_counted(self):
        self.count(lines=[{'name': 'Tea', 'counted': 40}, {'name': 'Cups', 'counted': 5}], seal='A1')
        self.count('drop_off', counted=41)
        self.assertEqual(self.problems(), [
            'Tea: 41 arrived, but only 40 were counted at the pickup.', 'Cups: 5 were loaded, but it was not counted at the delivery.',
            'No seal was written down at the delivery. It was A1 before.'])

    def test_without_a_count_at_the_pickup_the_plan_is_used(self):
        self.count('drop_off', counted=39, damaged=1, seal='B2')
        self.assertEqual(self.problems(), ['Tea: 40 planned, and 39 arrived. Nobody counted at the pickup.', 'Tea: 1 damaged at the delivery.'])

    def test_customs_can_change_the_seal(self):
        self.count(seal='A1')
        self.assertIn('note', self.count('on_way', seal='C3', code=400))
        self.assertIn('seal', self.count('on_way', note='Customs', code=400))
        self.count('on_way', seal='C3', note='Customs opened it at Malaba')
        self.assertEqual(self.client.get(self.url).data['seal'], 'C3')
        self.count('drop_off', seal='C3')
        self.assertEqual(self.problems(), [])

    def test_counting_again_keeps_the_first_count(self):
        self.count(counted=4)
        self.count(counted=40)
        checks = self.client.get(self.url).data['checks']
        self.assertEqual([(check['lines'][0]['counted'], check['is_old']) for check in checks], [(4, True), (40, False)])
        self.assertEqual(self.problems(), [])

    def test_changing_the_trip_later_changes_no_check(self):
        self.count(counted=40)
        self.job.cargo.update(quantity=50)
        self.assertEqual(self.problems(), [])

    def test_checks_that_are_refused(self):
        for lines in ([], [{'name': 'Tea', 'counted': 1, 'damaged': 2}], [{'name': 'Tea', 'counted': -1}], [{'name': 'Tea', 'counted': 1}] * 2, [{'name': '', 'counted': 1}]):
            self.assertIn('lines', self.count(lines=lines, code=400))
        for photos in (['hello'], [jpeg()] * 5, ['data:image/jpeg;base64,PHNjcmlwdD4=']):
            self.assertIn('photos', self.count(photos=photos, code=400))
        self.assertFalse(self.job.cargo_checks.exists())
        Trips.objects.filter(id=self.job.id).update(status='completed')
        self.assertIn('closed', self.count(code=400)['detail'])

    def test_only_the_drivers_of_the_trip_can_count(self):
        self.assertEqual(self.client.post(self.url, {'stop': 'pickup'}, format='json').status_code, 403)
        self.count(by=self.ben, code=404)

    def test_a_check_sent_twice_or_late_is_saved_once_with_its_real_time(self):
        for _ in range(2):
            self.log_in(self.asha.user)
            self.client.post(self.url, {'stop': 'pickup', 'lines': [{'name': 'Tea', 'counted': 40}], 'phone_key': 'k1', 'seconds_ago': 3600, 'photos': [jpeg()]}, format='json')
        check = self.job.cargo_checks.get()
        self.assertAlmostEqual((timezone.now() - check.checked_at).total_seconds(), 3600, delta=20)
        self.assertEqual((check.sent_at is not None, check.photos.count()), (True, 1))

    def test_photos_are_private(self):
        data = self.count(photos=[jpeg(b'seal')])
        photo = f"/api/cargo/photos/{data['checks'][0]['photos'][0]}/"
        response = self.client.get(photo)
        self.assertEqual((response.status_code, response['Content-Type'], b'seal' in response.content), (200, 'image/jpeg', True))
        for user in (self.ben.user, make_member('stranger', 'owner', make_company('Other'))):
            self.log_in(user)
            self.assertEqual(self.client.get(photo).status_code, 404)
        self.client.credentials()
        self.assertEqual(self.client.get(photo).status_code, 401)

    def test_the_office_closes_a_difference_once(self):
        check = self.count(counted=38)['checks'][0]['id']
        self.assertEqual(self.settle(check, '').status_code, 400)
        data = self.settle(check).data['checks'][0]
        self.assertEqual((data['outcome'], data['settled_by']), ('The rest came later.', 'office'))
        self.assertEqual(self.settle(check).status_code, 400)
        self.assertEqual(self.suggestions(), [])
        again = self.count(counted=37)['checks'][1]['id']  # another count is a new difference
        self.assertEqual([one.key for one in self.suggestions()], [f'cargo:{again}'])
        self.assertEqual(self.settle(check).status_code, 400)  # replaced by the newer count
        self.log_in(self.asha.user)
        self.assertEqual(self.settle(again).status_code, 403)
        self.log_in(make_member('stranger', 'owner', make_company('Other')))
        self.assertEqual(self.settle(again).status_code, 404)

    def test_the_agent_writes_to_the_client_and_a_person_sends_it(self):
        self.count(counted=38, note='The shipper had no more.')
        first = self.suggestions()[0]
        self.assertEqual((first.action, first.offer['contact']['email']), ('message', 'tea@example.com'))
        self.assertIn('- Tea: 40 planned, but 38 loaded.', first.message)
        self.assertIn('has not left the pickup yet', first.reason)
        self.assertIn('The shipper had no more.', first.reason)
        self.assertNotIn('The shipper', first.message)  # what a driver wrote for the office stays there
        self.settle(self.job.cargo_checks.get().id)
        self.count('drop_off', counted=30)
        TripStep.objects.create(trip=self.job, driver=self.asha, kind='delivered', receiver_name='Rita', signature=[[[1, 1], [2, 2]]])
        self.assertIn('Rita signed after this count.', self.suggestions()[0].reason)
        TripStep.objects.update(happened_at=self.now - timedelta(hours=1))
        self.assertIn('so it proves less', self.suggestions()[0].reason)

    def test_the_bell_and_the_daily_question(self):
        def bell():
            return [one for one in self.client.get('/api/notifications/').data['items'] if one['kind'] == 'cargo']

        def question():
            return next(one for one in self.client.get('/api/agent/today/').data['answers'] if one['key'] == 'cargo')
        self.assertIn('No driver has counted', question()['text'])
        check = self.count(counted=38, damaged=1)['checks'][0]['id']
        self.assertEqual([(one['text'], one['more'], one['link']) for one in bell()], [('Tea: 40 planned, but 38 loaded.', 1, f'/trips/{self.job.id}')])
        self.assertEqual((question()['count'], bool(question()['rows'][0]['fix'])), (1, True))
        self.settle(check)
        TripStep.objects.create(trip=self.job, driver=self.asha, kind='delivered', receiver_name='Rita')
        self.assertEqual((bell(), question()['count']), ([], 0))
        self.assertIn('not at the delivery', question()['rows'][0]['text'])

    def test_a_cancelled_trip_and_another_company_say_nothing(self):
        self.count(counted=38)
        self.log_in(make_member('stranger', 'owner', make_company('Other')))
        self.assertEqual((self.client.get(self.url).status_code, len(self.client.get('/api/agent/').data['suggestions'])), (404, 0))
        self.log_in(self.office)
        Trips.objects.filter(id=self.job.id).update(status='cancelled')
        self.assertEqual(self.suggestions(), [])


class DocumentTests(MatcherCase):
    """Papers of trips, trucks and drivers (see documents.py)."""
    pdf = 'data:application/pdf;base64,' + base64.b64encode(b'%PDF-1.7 words %%EOF\n').decode()

    def setUp(self):
        super().setUp()
        self.office, self.today = User.objects.get(username='office'), timezone.localdate()
        self.job = self.trip(self.asha, self.near, -5, 3, self.nairobi, self.voi, 'in_progress')

    def add(self, owner='truck', record=None, code=201, by=None, **fields):
        self.log_in(by or self.office)
        record = record or {'truck': self.near, 'trip': self.job, 'driver': self.asha}[owner]
        details = {'owner': owner, 'owner_id': record.id, 'kind': 'permit', 'file': jpeg(str(Document.objects.count()).encode()), **fields}
        response = self.client.post('/api/documents/', details, format='json')
        self.assertEqual(response.status_code, code, response.data)
        self.log_in(self.office)
        return Document.objects.order_by('-id').first() if code == 201 else response.data

    def seen(self, user, query=''):
        self.log_in(user)
        found = [one['id'] for one in self.client.get(f'/api/documents/{query}').data['documents']]
        for document in Document.objects.all():  # the list and the file always agree
            if not query:
                self.assertEqual(self.client.get(f'/api/documents/{document.id}/file/').status_code, 200 if document.id in found else 404)
        self.log_in(self.office)
        return set(found)

    def test_who_can_open_what(self):
        truck, trip, licence = self.add(), self.add('trip'), self.add('driver', kind='licence')
        hidden, other = self.add('trip', kind='contract', office_only=True), self.add(record=self.far)
        everything = {one.id for one in (truck, trip, licence, hidden, other)}
        self.assertEqual(self.seen(self.office), everything)
        self.assertEqual(self.seen(self.asha.user), {truck.id, trip.id, licence.id})
        self.assertEqual(self.seen(self.ben.user), set())
        self.assertEqual(self.seen(make_member('stranger', 'owner', make_company('Other'))), set())
        self.job.co_driver = self.ben  # sees the trip and the truck, never someone else's licence
        self.job.save()
        self.assertEqual(self.seen(self.ben.user), {truck.id, trip.id})
        Trips.objects.filter(id=self.job.id).update(status='completed', drop_off_time=self.now - timedelta(days=3))
        self.assertEqual(self.seen(self.asha.user), {trip.id, licence.id})  # no longer drives this truck
        self.client.credentials()
        self.assertEqual(self.client.get(f'/api/documents/{trip.id}/file/').status_code, 401)

    def test_drivers_add_to_their_own_trips_and_themselves_only(self):
        mine = self.add('trip', by=self.asha.user, office_only=True)
        self.assertFalse(mine.office_only)  # they could not see their own paper
        self.add('driver', by=self.asha.user)
        for owner, record in (('truck', self.near), ('driver', self.ben), ('trip', self.trip(self.ben, self.far, 1, 5, self.nairobi, self.voi))):
            self.assertIn('owner_id', self.add(owner, record, 400, self.asha.user))
        self.log_in(self.asha.user)
        self.assertEqual(self.client.delete(f'/api/documents/{mine.id}/').status_code, 403)
        self.assertEqual(self.client.get('/api/documents/').data['owners']['truck'], [])

    def test_another_company_can_add_or_remove_nothing_here(self):
        document, stranger = self.add(), make_member('stranger', 'owner', make_company('Other'))
        for owner in ('truck', 'trip', 'driver'):
            self.add(owner, code=400, by=stranger)
        self.log_in(stranger)
        self.assertEqual(self.client.delete(f'/api/documents/{document.id}/').status_code, 404)
        self.log_in(self.office)
        self.assertEqual(self.client.delete(f'/api/documents/{document.id}/').status_code, 204)
        self.assertFalse(Document.objects.exists())

    def test_only_real_photos_and_pdfs(self):
        page = base64.b64encode(b'<script>alert(1)</script>').decode()
        for bad in ('hello', f'data:text/html;base64,{page}', f'data:application/pdf;base64,{page}', 'data:application/pdf;base64,***', 'data:application/pdf;base64,' + 'A' * 6_700_000):
            self.assertIn('file', self.add(code=400, file=bad))
        response = self.client.get(f'/api/documents/{self.add(file=self.pdf).id}/file/')
        self.assertEqual((response['Content-Type'], response['X-Content-Type-Options']), ('application/pdf', 'nosniff'))
        self.assertTrue(response['Content-Disposition'].startswith('attachment'))
        self.assertIn('sandbox', response['Content-Security-Policy'])

    def test_other_details_that_are_refused(self):
        self.assertIn('name', self.add(kind='other', code=400))
        self.assertIn('expires_on', self.add(kind='insurance', expires_on=str(self.today), code=400))
        self.assertIn('expires_on', self.add('driver', kind='licence', expires_on=str(self.today), code=400))
        self.add('trip', kind='insurance', expires_on=str(self.today))  # cargo insurance has no other place
        Trips.objects.filter(id=self.job.id).update(status='cancelled')
        self.add('trip', code=400)

    def test_the_same_file_is_kept_once(self):
        for _ in range(2):
            self.add(file=self.pdf, seconds_ago=60)
        self.assertEqual(Document.objects.count(), 1)

    def test_a_company_cannot_fill_the_database(self):
        first = self.add()
        Document.objects.filter(id=first.id).update(size=999_999_999)
        self.assertIn('no space', self.add(code=400)['detail'])

    def test_a_paper_that_runs_out_warns_until_it_is_renewed(self):
        def lights():
            return [(one['name'], one['document'], one['expiry']['status']) for one in self.client.get('/api/office/overview/').data['papers'] if one['page'] == 'documents']
        old = self.add(name='Road permit', expires_on=str(self.today - timedelta(days=1)))
        self.assertEqual(lights(), [('KAA 1', 'Road permit', 'expired')])
        self.client.get('/api/agent/')
        line = Suggestion.objects.get(key__startswith=f'paper:documents:{old.id}:')
        self.assertEqual((line.title, line.link), ('KAA 1: Road permit has expired', '/documents'))
        self.assertIn('/documents', [one['link'] for one in self.client.get('/api/notifications/').data['items']])
        self.assertEqual(self.client.get('/api/documents/?show=soon').data['counts']['soon'], 1)
        self.add(name='Road permit', expires_on=str(self.today + timedelta(days=300)))
        self.assertEqual((lights(), self.client.get('/api/documents/?show=soon').data['documents']), ([], []))

    def test_papers_of_a_closed_trip_do_not_warn(self):
        self.add('trip', expires_on=str(self.today))
        self.assertEqual(len(self.client.get('/api/office/overview/').data['papers']), 1)
        Trips.objects.filter(id=self.job.id).update(status='completed')
        self.assertEqual(self.client.get('/api/office/overview/').data['papers'], [])

    def test_finding_a_paper(self):
        truck, trip, licence = self.add(), self.add('trip', kind='customs'), self.add('driver', kind='licence')
        for query, wanted in (
            ('?q=kaa', truck), ('?q=customs', trip), (f'?q=trip {self.job.id}', trip), ('?q=asha', licence), ('?show=driver', licence),
            (f'?truck={self.near.id}', truck), (f'?trip={self.job.id}', trip),
        ):
            self.assertEqual(self.seen(self.office, query), {wanted.id}, query)
        for query in ('?q=nothing', '?truck=x', '?trip=99999999999999999999', '?page=2'):
            self.assertEqual(self.seen(self.office, query), set(), query)

    def test_a_paper_needs_exactly_one_owner(self):
        for owners in ({}, {'vehicle': self.near, 'trip': self.job}):
            with self.assertRaises(IntegrityError), transaction.atomic():
                Document.objects.create(company=self.job.company, kind='permit', file=b'x', size=1, fingerprint='x', **owners)


class DemoTests(LoggedInTestCase):
    def setUp(self):
        cache.clear()
        for code, name, currency in (
            ('KE', 'Kenya', 'KES'), ('US', 'USA', 'USD'), ('NL', 'Netherlands', 'EUR'),
            ('UG', 'Uganda', 'UGX'), ('MX', 'Mexico', 'MXN'), ('GB', 'United Kingdom', 'GBP'),  # for the trip abroad
        ):
            make_country(code, name, currency)

    def start(self, role='owner', country='KE'):
        self.client.credentials()
        response = self.client.post('/api/demo/', {'role': role, 'country': country})
        if response.status_code == 200:
            self.client.credentials(HTTP_AUTHORIZATION=f"Token {response.data['token']}")
        return response

    def test_the_demo_shows_a_load_for_the_way_back(self):
        kenya = Country.objects.get(code='KE')
        make_town(kenya, 'Nairobi', -1.29, 36.82), make_town(kenya, 'Mombasa', -4.04, 39.66)
        self.start()
        found = [option for leg in self.client.get('/api/office/returns/').data['legs'] for option in leg['options']]
        self.assertEqual([option['name'] for option in found], ['Crossroads Supplies (new)'])

    def test_the_demo_warns_about_a_client_who_pays_late(self):
        self.start()
        self.assertTrue([one for one in self.client.get('/api/agent/').data['suggestions'] if 'asks for a truck, and still owes you' in one['title']])

    def test_the_demo_has_a_question_about_an_invoice(self):
        self.start()
        line, = [one for one in self.client.get('/api/agent/').data['suggestions'] if one['action'] == 'reply']
        self.assertIn('so it waited', line['message'])

    def test_the_demo_has_an_answer_to_every_question(self):
        self.start()
        data = self.client.get('/api/agent/today/').data
        self.assertEqual([answer['key'] for answer in data['answers'] if not answer['rows']], ['drivers', 'quiet', 'proof'])
        self.assertEqual({answer['key']: answer['count'] for answer in data['answers']}['costs'], 1)
        costly = next(answer['rows'][0]['text'] for answer in data['answers'] if answer['key'] == 'costs')
        self.assertIn('The biggest difference is repair', costly)

    def test_the_demo_has_a_dock_slot_to_move_and_one_to_book(self):
        kenya = Country.objects.get(code='KE')
        make_town(kenya, 'Nairobi', -1.29, 36.82), make_town(kenya, 'Mombasa', -4.04, 39.66)
        self.start()
        data = self.client.get('/api/office/slots/').data
        self.assertEqual(([one['state'] for one in data['slots']], len(data['to_book'])), (['will_miss'], 1))
        titles = [one['title'] for one in self.client.get('/api/agent/').data['suggestions']]
        self.assertTrue([one for one in titles if 'Will miss its slot at Demo Distribution Centre' in one])

    def test_the_demo_has_counted_cargo_and_papers(self):
        self.start()
        answers = {one['key']: one for one in self.client.get('/api/agent/today/').data['answers']}
        self.assertEqual((answers['cargo']['count'], len(answers['cargo']['rows'])), (1, 1))
        self.assertEqual({name: count for name, count in self.client.get('/api/documents/').data['counts'].items()}, {'all': 6, 'soon': 1, 'trip': 2, 'truck': 3, 'driver': 1})
        self.start('driver')
        self.assertEqual(self.client.get('/api/documents/').data['counts']['all'], 4)

    def test_the_demo_has_trucks_for_the_workshop(self):
        self.start()
        data = self.client.get('/api/office/maintenance/').data
        self.assertEqual(data['counts'], {'off_road': 1, 'problems': 2, 'overdue': 1, 'soon': 2})
        self.assertEqual((data['trucks'][0]['name'], data['trucks'][0]['off_road']), ('DEMO 05E', 'brakes'))

    def test_every_country_and_role_opens_a_full_company(self):
        for country in ('KE', 'US', 'NL'):
            for role in ('owner', 'dispatcher', 'driver'):
                with self.subTest(country=country, role=role):
                    cache.clear()
                    self.assertEqual(self.start(role, country).data['role'], role)
                    self.assertTrue(self.client.get('/api/plan/').data['is_demo'])
                    if role == 'driver':
                        cab = self.client.get('/api/cab/').data
                        self.assertEqual(cab['trip']['status'], 'in_progress')
                        self.assertGreater(cab['hours']['driving_left_minutes'], 0)
                        continue
                    day = self.client.get('/api/office/overview/').data
                    counts = day['counts']
                    self.assertEqual((counts['on_road'], counts['late'], counts['trucks']), (3, 1, 5))
                    self.assertGreater(counts['papers'], 0)
                    waits = [trip['stage']['waiting'] for trip in day['on_road']]
                    self.assertEqual([wait and wait['over_minutes'] > 0 for wait in waits], [True, None, None])
                    self.assertEqual(day['business'] is not None, role == 'owner')
                    self.assertEqual(len(self.client.get('/api/office/requests/').data['requests']), 3)
                    found = {line['action'] for line in self.client.get('/api/agent/').data['suggestions']}
                    self.assertEqual(found, {'message', 'swap_truck', 'offer', 'close_trip', 'check', 'regular'} | ({'invoice', 'follow', 'reply'} if role == 'owner' else set()))
                    if role == 'owner':
                        money = self.client.get('/api/money/?days=90').data
                        self.assertEqual((money['counted'], money['losing'], money['no_price']), (16, 1, 0))
                        self.assertGreater(money['owed'][0]['overdue'], 0)
                        done = LoadRequest.objects.filter(status='accepted').latest('id').trip_id
                        compared = self.client.get(f'/api/trips/{done}/estimate/').data['real']
                        self.assertEqual(set(compared), {'fuel_price', 'consumption', 'road_rate', 'extra', 'repairs', 'stop_hours'})

    def test_the_agent_has_a_regular_trip_to_approve_at_any_hour(self):
        now = timezone.now()
        for country, hours in (('US', 0), ('US', 6), ('US', 12), ('US', 18), ('KE', 9), ('NL', 9)):
            with self.subTest(country=country, hours=hours), patch('django.utils.timezone.now', return_value=now + timedelta(hours=hours)):
                cache.clear()
                self.start('owner', country)
                self.assertIn('regular', {line['action'] for line in self.client.get('/api/agent/').data['suggestions']})

    def test_a_visitor_can_change_roles_and_records(self):
        self.start()
        self.assertEqual(self.client.post('/api/office/clients/', {'company_name': 'My client'}).status_code, 201)
        response = self.client.post('/api/demo/role/', {'role': 'driver'})
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {response.data['token']}")
        trip = self.client.get('/api/cab/').data['trip']['id']
        self.assertEqual(self.client.post(f'/api/trips/{trip}/duty/', {'status': 'off_duty'}).status_code, 201)

    def test_two_visitors_never_share_a_company(self):
        self.start()
        self.client.post('/api/office/clients/', {'company_name': 'Only mine'})
        self.start()
        self.assertNotIn('Only mine', [client['company_name'] for client in self.client.get('/api/office/clients/').data])

    def test_a_demo_cannot_send_email_invite_people_or_use_a_register(self):
        self.start()
        company = Company.objects.get(is_demo=True)
        member, truck = company.members.get(role='driver'), company.vehicles.first()
        for method, page in (
            ('put', 'email/'), ('post', 'email/send/'), ('post', 'password/change/'), ('post', 'team/invites/'),
            ('patch', f'team/{member.id}/'), ('post', f'office/vehicles/{truck.id}/check/'),
        ):
            with self.subTest(page=page):
                self.assertEqual(getattr(self.client, method)(f'/api/{page}', {}, format='json').status_code, 403)

    def test_only_a_demo_can_change_roles(self):
        self.log_in(make_member('worker', 'driver'))
        self.assertEqual(self.client.post('/api/demo/role/', {'role': 'owner'}).status_code, 403)

    def test_ended_demos_are_deleted_and_nothing_else_is(self):
        real = make_driver('real')
        make_trip(real, vehicle=make_vehicle(Country.objects.get(code='KE')))
        ended = make_company('Trial over')
        Company.objects.filter(id=ended.id).update(trial_ends_at=timezone.now() - timedelta(days=90))
        self.start()
        self.start()
        old, fresh = Company.objects.filter(is_demo=True).order_by('id')
        Company.objects.filter(id=old.id).update(trial_ends_at=timezone.now() - timedelta(minutes=1))
        self.start()
        self.assertFalse(Company.objects.filter(id=old.id).exists())
        self.assertTrue(Company.objects.filter(id=fresh.id).exists())
        self.assertTrue(Company.objects.filter(id=ended.id).exists())
        self.assertEqual(Trips.objects.filter(company=real.company).count(), 1)
        self.assertEqual(User.objects.filter(username__startswith='demo-').count(), 6)
        self.assertTrue(User.objects.filter(username='real').exists())

    def test_an_ended_demo_can_only_be_looked_at(self):
        self.start()
        Company.objects.update(trial_ends_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.client.get('/api/office/overview/').status_code, 200)
        response = self.client.post('/api/office/clients/', {'company_name': 'Late'})
        self.assertEqual(response.status_code, 403)
        self.assertIn('demo has ended', response.data['detail'])

    def test_wrong_choices_and_too_many_demos_are_refused(self):
        self.assertEqual(self.start('admin').status_code, 400)
        self.assertEqual(self.start(country='FR').status_code, 400)
        with patch('myapp.trials.DEMOS_PER_ADDRESS', 1):
            self.assertEqual(self.start().status_code, 200)
            self.assertEqual(self.start().status_code, 429)


class ContactTests(LoggedInTestCase):
    def setUp(self):
        cache.clear()

    def send(self, **changes):
        details = {'name': 'Asha', 'email': 'asha@example.com', 'message': 'Do you\nserve Kisumu?', **changes}
        return self.client.post('/api/contact/', details, format='json')

    def test_emails_the_office_which_can_reply_to_the_visitor(self):
        self.assertEqual(self.send(company='Tea Exports').status_code, 200)
        email = mail.outbox[0]
        self.assertEqual((email.to, email.reply_to), ([settings.CONTACT_EMAIL], ['asha@example.com']))
        for text in ('Asha', 'Tea Exports', 'Do you\nserve Kisumu?'):
            self.assertIn(text, email.body)

    def test_refuses_bad_messages(self):
        for field, value in (
            ('name', ''), ('message', ' '), ('message', 'x' * 5001), ('email', 'nope'),
            ('email', 'a@example.com\nBcc: many@example.com'),
        ):
            with self.subTest(field=field, value=value[:20]):
                self.assertIn(field, self.send(**{field: value}).data)
        self.assertEqual(mail.outbox, [])

    def test_says_so_when_it_could_not_be_sent(self):
        with patch('myapp.contact.EmailMessage.send', side_effect=OSError), self.assertLogs('myapp.contact', 'ERROR'):
            self.assertEqual(self.send().status_code, 503)

    def test_is_limited(self):
        self.assertEqual([self.send().status_code for _ in range(6)], [200] * 5 + [429])


class LaunchSettingsTests(SimpleTestCase):
    """Starts Django the way it runs on the internet, and asks it to check its own safety."""
    online = {
        'DJANGO_DEBUG': '', 'DJANGO_SECRET_KEY': 'only-for-this-test-' + 'k3y9x' * 10, 'DB_PASSWORD': 'x',
        'DJANGO_ALLOWED_HOSTS': 'api.example.com', 'FRONTEND_URL': 'https://app.example.com',
        'EMAIL_HOST': 'mail.example.com', 'DJANGO_PROXIES': '1',
    }

    def start(self, **changes):
        return subprocess.run(
            [sys.executable, 'manage.py', 'check', '--deploy'], cwd=settings.BASE_DIR, capture_output=True, text=True,
            env={**os.environ, **self.online, **changes},
        )

    def test_the_online_settings_are_safe(self):
        result = self.start()
        self.assertEqual(result.returncode, 0, result.stderr)
        warnings = set(re.findall(r'security\.\w+', result.stderr))
        # W005 and W021 are about other sites on the same domain, which we know nothing about
        self.assertLessEqual(warnings, {'security.W005', 'security.W021'})

    def test_forgetting_an_important_setting_stops_it_from_starting(self):
        for name in ('DJANGO_ALLOWED_HOSTS', 'FRONTEND_URL', 'EMAIL_HOST'):
            with self.subTest(name=name):
                result = self.start(**{name: ''})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f'Set {name} in .env', result.stderr)


class RedirectTests(TestCase):
    def test_old_django_pages_go_to_react(self):
        old_pages = [
            '/', '/login/', '/logout/', '/signup/', '/contact/', '/about/',
            '/protected/', '/dashboard/', '/profile', '/accounts/login/',
            '/accounts/logout/', '/accounts/signup/', '/registration/protected',
        ]
        for page in old_pages:
            with self.subTest(page=page):
                self.assertRedirects(
                    self.client.get(page), settings.FRONTEND_URL, fetch_redirect_response=False,
                )

    def test_django_admin_still_has_its_own_login(self):
        self.assertEqual(self.client.get('/admin/login/').status_code, 200)
