"""
Asking drivers whether they take a trip. The pages are in offers.py.

The office may ask, or just plan the trip as before. An answer never locks anything: a driver can say yes and later no,
until the trip starts. An answer only counts for the times and places it was given for, so when those change the
driver is asked again.
"""
from datetime import timedelta

from django.utils import timezone

from .models import TripOffer, Trips

Status = TripOffer.Status
SOONEST, LATEST = timedelta(minutes=30), timedelta(hours=24)


def terms_of(trip):
    """What a driver says yes to. Another client or note does not change it, but other times or places do."""
    places = ' '.join(f'{point.x:.3f},{point.y:.3f}' for point in (trip.pickup_location, trip.drop_off_location))
    return f'{trip.pickup_time:%Y%m%d%H%M} {trip.drop_off_time:%Y%m%d%H%M} {places}'


def answer_by(trip, now):
    """Half of the time that is left, so there is still time to ask someone else."""
    return now + min(max((trip.pickup_time - now) / 2, SOONEST), LATEST)


def retire(offer):
    offer.is_current = False
    if offer.status == Status.OPEN:
        offer.status = Status.WITHDRAWN
    offer.save(update_fields=['is_current', 'status'])


def bring_up_to_date(trip, by, ask=False, again=False):
    """
    Run after a trip changed. ask also asks people who were not asked yet, and again asks even those who already
    answered. Use it inside a transaction.
    """
    people = {person.id: person for person in (trip.driver, trip.co_driver) if person}
    now, terms, known = timezone.now(), terms_of(trip), {}
    for offer in trip.offers.filter(is_current=True):
        if offer.driver_id in people and trip.status in (Trips.Status.PLANNED, Trips.Status.IN_PROGRESS):
            known[offer.driver_id] = offer
        else:
            retire(offer)
    if trip.status != Trips.Status.PLANNED:
        return
    for person in people.values():
        offer = known.get(person.id)
        if not person.user_id or not (again or (offer.terms != terms if offer else ask)):
            continue
        if offer:
            retire(offer)
        TripOffer.objects.create(
            trip=trip, driver=person, asked_by=by, terms=terms, answer_by=answer_by(trip, now), is_changed=bool(offer and offer.terms != terms),
        )


def offer_to(trip, driver, vehicle, by):
    """Gives the trip to someone else, and asks them. Returns a reason if it cannot be done."""
    if trip.status != Trips.Status.PLANNED:
        return 'Only a trip that has not started can be offered.'
    if trip.co_driver_id == driver.id:
        return 'This person is already the co-driver.'
    if not driver.user or not driver.user.is_active:
        return 'This driver cannot log in, so they cannot answer.'
    is_same = trip.driver_id == driver.id
    trip.driver, trip.vehicle = driver, vehicle or trip.vehicle
    trip.save(update_fields=['driver', 'vehicle'])
    if is_same:
        for offer in trip.offers.filter(is_current=True, driver=driver):
            retire(offer)
    bring_up_to_date(trip, by, ask=True)
    return None
