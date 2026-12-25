"""
The rest planner: when a driver has to rest, where they could, and what they decided.

The app advises, and the driver decides. It never blocks anyone. Within the hours, a driver who still feels fresh can
pick a later stop. Past them, the app says so plainly, saves the choice and tells the office, because feeling fresh is
not an exception in any of the rules. Saying "I'm tired" is always right, however many hours are left.

The driver's own screen works out the stops on the phone, from its real position (see restPlan.js). What is here gives
it the hours, and does the same from the last record for the office, the agent and the bell.
"""
from collections import namedtuple
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .borders import route_of
from .dashboard import last_seen
from .fuel import KM_PER_MILE, distance_unit
from .hours import DRIVING, EUROPE, REST, arrival, least_left, periods_of, rest_options, rules_for, time_in
from .maps import in_unit, progress
from .models import Driver, RestChoice, Trips
from .permissions import InCompany
from .roads import find_road
from .serializers import MaybeLateSerializer
from .stops import find_stops
from .views import CLOSED, my_trip, refuse

Choice, Reason = RestChoice.Choice, RestChoice.Reason
SOON = 60  # minutes of driving left when the office and the driver hear about it
SPARE = 15  # minutes kept in hand for finding a place to park
CHOICE_LASTS = timedelta(hours=12)

# km in an hour. usual is a normal day with hills and towns. best is a truck that never slows down, which is
# used before saying that a delivery time cannot be met, so the app does not cry wolf.
Speed = namedtuple('Speed', 'usual best')
SPEEDS = {'US': Speed(80, 100)}
EUROPE_SPEED, OTHER_SPEED = Speed(70, 80), Speed(60, 80)


def speed_in(code):
    return SPEEDS.get(code) or (EUROPE_SPEED if code in EUROPE else OTHER_SPEED)


def country_of(trip):
    return trip.vehicle.registration_country.code if trip.vehicle else None


def way_of(trip):
    """(road, the countries the office chose) for a trip."""
    codes, _, is_chosen = route_of(trip)
    through = codes if is_chosen else ()
    return find_road(trip.pickup_location, trip.drop_off_location, through), through


def position(trip, road, periods, speed):
    """How many metres from the pickup the truck is by now, or None. The driving since the last record is added."""
    _, left = progress(trip, road)
    if left is None:
        return None
    seen = last_seen(trip)['at']
    driven = time_in(DRIVING, periods, seen).total_seconds() / 3600 if seen else 0
    return min(road['metres'] - left + driven * speed.usual * 1000, road['metres'])


def stop_within(stops, here, reach):
    """The last place to rest that can be reached, so nobody stops earlier than they need to. A fuel station if there is none."""
    near = [stop for stop in stops if here < stop['at'] <= here + reach]
    for wanted in (lambda stop: stop['kind'] != 'fuel', lambda stop: stop['trucks'], lambda stop: True):
        found = [stop for stop in near if wanted(stop)]
        if found:
            return found[-1]
    return None


def look_ahead(trip, driver, now, only_below=None):
    """Everything known about one driver's hours on a trip. None without the country's rules, or with more minutes than only_below."""
    code = country_of(trip)
    _, rules = rules_for(code)
    if not rules:
        return None
    speed, periods = speed_in(code), periods_of(driver, now)
    left = least_left(rules, periods, now)
    if only_below is not None and left > only_below:
        return None  # before the road, which takes longer to work out
    found = {'left': left, 'rules': rules, 'periods': periods, 'speed': speed, 'stop': None, 'here': None, 'to_go': None, 'is_team': trip.co_driver_id is not None}
    road, through = way_of(trip)
    here = position(trip, road, periods, speed) if road else None
    if here is not None:
        reach = max(left - SPARE, 0) / 60 * speed.usual * 1000
        found.update(
            here=here, to_go=road['metres'] - here, can_finish=road['metres'] - here <= reach,
            stop=stop_within(find_stops(trip.pickup_location, trip.drop_off_location, through), here, reach),
        )
    return found


def due_at(found, now, speed):
    """When the truck can be at the drop-off with every rest taken. Not for two drivers, who can take turns."""
    if found['to_go'] is None or found['is_team']:
        return None
    return arrival(found['rules'], found['periods'], now, int(found['to_go'] / 1000 / speed * 60))


def at_the_wheel(trip):
    """(driver, their last change of duty) for whoever is recorded as driving this trip."""
    for person in (trip.driver, trip.co_driver):
        latest = person and person.duty_changes.last()
        if latest and latest.trip_id == trip.id and latest.status in DRIVING:
            yield person, latest


def choice_now(trip, driver, now):
    """What the driver last decided, until they rest or it is too old to mean anything."""
    last = trip.rest_choices.filter(driver=driver, made_at__gt=now - CHOICE_LASTS).last()
    if last and driver.duty_changes.filter(status__in=REST, started_at__gt=last.made_at).exists():
        return None
    return last


def needs_rest(trips, now):
    """(trip, driver, their duty, what is ahead) for those with an hour or less to drive and too far still to go."""
    for trip in trips:
        for driver, duty in at_the_wheel(trip):
            found = look_ahead(trip, driver, now, only_below=SOON)
            if found and not found.get('can_finish'):
                yield trip, driver, duty, found


def too_tight(trip, now):
    """When a planned trip could end at the very best, if that is after its drop-off time. Not for two drivers."""
    _, rules = rules_for(country_of(trip))
    if not rules or trip.co_driver_id:
        return None
    road, _ = way_of(trip)
    if not road:
        return None
    best = arrival(rules, [], trip.pickup_time, int(road['metres'] / 1000 / speed_in(country_of(trip)).best * 60))
    return best if best and best > trip.drop_off_time else None


# --- For the driver's screen and the trip's page ---

class NewChoiceSerializer(MaybeLateSerializer):
    choice = serializers.ChoiceField(choices=Choice.choices)
    reason = serializers.ChoiceField(choices=Reason.choices, required=False)
    stop_name = serializers.CharField(max_length=80, required=False, allow_blank=True)
    phone_key = serializers.CharField(max_length=40, required=False)

    def validate(self, data):
        data = super().validate(data)
        if (data['choice'] == Choice.KEEP) != ('reason' in data):
            raise serializers.ValidationError({'reason': 'Say why you keep driving.' if data['choice'] == Choice.KEEP else 'Only for keeping on.'})
        return data


def show_choice(choice):
    return choice and {
        'choice': choice.choice, 'reason': choice.reason, 'reason_name': choice.get_reason_display() if choice.reason else '',
        'stop_name': choice.stop_name, 'made_at': choice.made_at, 'sent_at': choice.sent_at,
        'driving_left_minutes': choice.driving_left_minutes, 'by': choice.driver.firstname,
    }


def show(trip, me):
    now = timezone.now()
    driver = me or next((person for person, _ in at_the_wheel(trip)), trip.driver)
    latest = driver.duty_changes.last()
    name, rules = rules_for(country_of(trip))
    partner = trip.co_driver if driver == trip.driver else trip.driver
    data = {
        'now': now, 'driver': driver.firstname, 'co_driver': partner and partner.firstname,
        'status': latest and latest.status, 'since': latest and latest.started_at,
        'can_choose': me is not None and trip.is_open, 'reasons': Reason.choices, 'spare_minutes': SPARE,
        'choice': show_choice(choice_now(trip, driver, now)),
        'country': trip.vehicle.registration_country.name if trip.vehicle else None,
        'drop_off_time': trip.drop_off_time, 'rules': name, 'left_minutes': None, 'limit': None, 'options': [], 'arrival': None, 'at': None,
    }
    speed = speed_in(country_of(trip)).usual
    data['speed'] = round(speed / float(KM_PER_MILE)) if distance_unit(trip.company) == 'miles' else speed
    if rules:
        found = look_ahead(trip, driver, now)
        limits = rules(found['periods'], now)
        data.update(
            left_minutes=found['left'], limit=min(limits, key=lambda item: item['left_minutes'])['label'],
            options=rest_options(rules, found['periods'], now), arrival=due_at(found, now, speed),
        )
        if found['here'] is not None:  # how far from the pickup, in the unit of the map
            data['at'] = in_unit(found['here'], trip.company)['value']
    return Response(data)


@api_view(['GET', 'POST'])
@permission_classes([InCompany])
def api_trip_rest(request, trip_id):
    """GET gives the hours and what a rest would give. POST saves what the driver logged in decided."""
    trip, me = my_trip(request, trip_id)
    if request.method == 'GET':
        return show(trip, me)
    serializer = NewChoiceSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    if data.get('reason') == Reason.CO_DRIVER and not trip.co_driver_id:
        return refuse('This trip has no co-driver.')
    with transaction.atomic():
        Driver.objects.select_for_update().get(id=me.id)  # a double press waits its turn
        key = data.get('phone_key')
        if key and trip.rest_choices.filter(driver=me, phone_key=key).exists():
            return show(trip, me)  # sent twice, which happens when the signal is poor
        if not trip.is_open:
            return refuse(CLOSED)
        data['made_at'], data['sent_at'] = serializer.moment(data.pop('seconds_ago'))
        _, rules = rules_for(country_of(trip))
        left = least_left(rules, periods_of(me, data['made_at']), data['made_at']) if rules else None
        RestChoice.objects.create(trip=trip, driver=me, driving_left_minutes=left, **data)
    return show(trip, me)
