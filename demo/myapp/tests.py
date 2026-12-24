from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.gis.geos import Point
from django.test import TestCase
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from .models import Driver, Trips

PASSWORD = 'Lorry-Route-88'


def make_driver(username, **user_fields):
    user = User.objects.create_user(username=username, password=PASSWORD, **user_fields)
    return Driver.objects.create(
        user=user, firstname='Asha', lastname='Test', email=f'{username}@example.com',
    )


def make_trip(driver):
    return Trips.objects.create(
        driver=driver,
        current_location=Point(36.82, -1.29),
        pickup_location=Point(36.82, -1.29),
        drop_off_location=Point(39.66, -4.04),
        current_cycle_used_hrs=10,
        pickup_time=timezone.now(),
        drop_off_time=timezone.now() + timezone.timedelta(hours=8),
    )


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


class ProfileTests(APITestCase):
    url = '/api/profile/'

    def log_in(self, user):
        token = Token.objects.create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def test_needs_a_valid_token(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION='Token made-up')
        self.assertEqual(self.client.get(self.url).status_code, 401)

    def test_shows_only_my_own_trips(self):
        me, someone_else = make_driver('me'), make_driver('other')
        my_trip = make_trip(me)
        make_trip(someone_else)
        self.log_in(me.user)
        response = self.client.get(self.url)
        self.assertEqual(response.data['username'], 'me')
        self.assertEqual([trip['id'] for trip in response.data['trips']], [my_trip.id])

    def test_trip_has_what_the_map_and_trip_list_need(self):
        driver = make_driver('me')
        make_trip(driver)
        self.log_in(driver.user)
        trip = self.client.get(self.url).json()['trips'][0]
        self.assertEqual(trip['current_location'], {'lat': -1.29, 'lng': 36.82})
        self.assertEqual(trip['pickup_location'], {'lat': -1.29, 'lng': 36.82})
        self.assertEqual(trip['drop_off_location'], {'lat': -4.04, 'lng': 39.66})
        for field in ('estimated_distance_miles', 'estimated_duration_hours', 'fuel_stops_required'):
            self.assertIsNone(trip[field])

    def test_driver_cannot_change_their_trips(self):
        driver = make_driver('me')
        trip = make_trip(driver)
        self.log_in(driver.user)
        self.client.put(self.url, {'trips': [{'id': trip.id, 'estimated_distance_miles': 1}]}, format='json')
        trip.refresh_from_db()
        self.assertIsNone(trip.estimated_distance_miles)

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
