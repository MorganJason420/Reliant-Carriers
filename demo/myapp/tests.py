from unittest.mock import patch

from cities.models import City, Country
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.gis.geos import Point
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models import ProtectedError
from django.test import TestCase
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from .models import Cargo, Client, Driver, Trips, Vehicle
from .serializers import ExpiryField

PASSWORD = 'Lorry-Route-88'


def make_driver(username, **user_fields):
    user = User.objects.create_user(username=username, password=PASSWORD, **user_fields)
    return Driver.objects.create(
        user=user, firstname='Asha', lastname='Test', email=f'{username}@example.com',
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
    return Trips.objects.create(driver=driver, **{**details, **fields})


def make_country(code='KE', name='Kenya'):
    return Country.objects.create(code=code, code3=code + 'X', name=name, population=1)


def make_vehicle(country, **fields):
    details = dict(registration_number='KDA 123A', make='Scania', model='R450', vehicle_type='tractor')
    return Vehicle.objects.create(registration_country=country, **{**details, **fields})


class SignupTests(APITestCase):
    url = '/api/SignupForm/'

    def signup(self, **changes):
        data = {
            'firstname': 'Asha', 'lastname': 'Test', 'email': 'asha@example.com',
            'username': 'asha1', 'password': PASSWORD, 'confirm_password': PASSWORD,
        }
        return self.client.post(self.url, {**data, **changes}, format='json')

    def test_creates_a_user_with_a_driver_profile(self):
        self.assertEqual(self.signup().status_code, 201)
        user = User.objects.get(username='asha1')
        self.assertEqual(user.driver.firstname, 'Asha')
        self.assertTrue(user.check_password(PASSWORD))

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
        with patch.object(Driver.objects, 'create', side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.signup()
        self.assertFalse(User.objects.exists())


class LoginTests(APITestCase):
    url = '/api/Login/'

    def test_driver_gets_a_token_and_is_not_staff(self):
        driver = make_driver('driver1')
        response = self.client.post(self.url, {'username': 'driver1', 'password': PASSWORD}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['token'], Token.objects.get(user=driver.user).key)
        self.assertFalse(response.data['is_staff'])

    def test_admin_is_marked_as_staff(self):
        make_driver('boss', is_staff=True)
        response = self.client.post(self.url, {'username': 'boss', 'password': PASSWORD}, format='json')
        self.assertTrue(response.data['is_staff'])

    def test_rejects_a_wrong_password(self):
        make_driver('driver1')
        response = self.client.post(self.url, {'username': 'driver1', 'password': 'wrong'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertNotIn('token', response.data)


class LoggedInTestCase(APITestCase):
    def log_in(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')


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
        self.client.put(self.url, {'firstname': 'Amina', 'email': 'new@example.com'}, format='json')
        driver.user.refresh_from_db()
        self.assertEqual(driver.user.first_name, 'Amina')
        self.assertEqual(driver.user.email, 'new@example.com')

    def test_rejects_a_bad_email_without_changing_anything(self):
        driver = make_driver('me')
        self.log_in(driver.user)
        response = self.client.put(self.url, {'city': 'Mombasa', 'email': 'not-an-email'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('email', response.data)
        driver.refresh_from_db()
        self.assertIsNone(driver.city)

    def test_user_without_a_driver_profile_can_view_then_create_one(self):
        user = User.objects.create_user('newbie', email='newbie@example.com', password=PASSWORD)
        self.log_in(user)
        response = self.client.get(self.url)
        self.assertEqual(response.data['email'], 'newbie@example.com')
        self.assertFalse(Driver.objects.exists())

        # A new profile needs a name and email
        self.assertEqual(self.client.put(self.url, {'city': 'Nakuru'}, format='json').status_code, 400)

        details = {'firstname': 'New', 'lastname': 'Driver', 'email': 'newbie@example.com', 'city': 'Nakuru'}
        self.assertEqual(self.client.put(self.url, details, format='json').status_code, 200)
        self.assertEqual(Driver.objects.get(user=user).city, 'Nakuru')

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
        make_trip(Driver.objects.create(firstname='No', lastname='Account', email='a@example.com'))
        self.log_in(User.objects.create_user('newbie', password=PASSWORD))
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
            client=Client.objects.create(company_name='Tea Exports', phone='123'),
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
        for field in ('vehicle', 'co_driver', 'client', 'estimated_distance_miles'):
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
        for name in ('trips', 'vehicle', 'client', 'driver'):
            pages += [f'/admin/myapp/{name}/', f'/admin/myapp/{name}/add/']
        for page in pages:
            with self.subTest(page=page):
                self.assertEqual(self.client.get(page).status_code, 200)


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
