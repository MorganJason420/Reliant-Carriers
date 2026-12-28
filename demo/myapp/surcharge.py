"""
Fuel surcharges: what a client agreed to pay on top when diesel gets dearer, and what they get off when it gets cheaper.

An owner agrees four things with a client: a diesel price, how much of the price is fuel, and how far diesel may move
before anything changes. Once it has moved further than that, the whole change counts:

    price of the trip  x  the share that is fuel  x  how much diesel changed

The client can check this alone, because it uses the official price on the day of the pickup (see pump_prices.py) and
nothing from inside the company. The owner decides on each invoice whether it is added. Only owners see any of it here.
"""
from decimal import ROUND_HALF_UP, Decimal

from django.contrib.gis.geos import Point
from django.utils import timezone

from .pump_prices import COUNTRY_OF_MONEY, SOURCE_OF, Official, country_at, day_of

NAIROBI = Point(36.817, -1.286, srid=4326)  # for Kenyan prices, when no town with a price is near
CENT = Decimal('0.01')


def diesel_for(official, company, point, day, currency):
    """The official price an agreement in this money follows, or None. Without a point, the one for the company's own country."""
    here = point and country_at(round(point.x, 2), round(point.y, 2))
    for code in dict.fromkeys((here, COUNTRY_OF_MONEY.get(currency), company.country and company.country.code)):
        found = official.on(code, point, day) or (official.on(code, NAIROBI, day) if code == 'KE' else None)
        if found and found.currency == currency:
            return found
    return None


def percent(share):
    return f'{abs(share) * 100:.1f}%'


def change_since(client, diesel):
    """(how much diesel changed since the agreement, whether that is past the limit)"""
    change = diesel.price / client.fuel_base - 1
    return change, abs(change) * 100 >= client.fuel_limit and change != 0


def fuel_surcharge(trip, official=None):
    """
    None without an agreement. Otherwise the amount, which is below zero when diesel got cheaper, and the words for the invoice.
    was_priced means the price already counted a newer fuel price, so adding this could charge the client twice.
    """
    client = trip.client
    if not client or client.fuel_base is None or trip.price is None:
        return None
    day = timezone.localdate(trip.pickup_time)
    diesel = diesel_for(official or Official(day), trip.company, trip.pickup_location, day, client.fuel_currency)
    nothing = {'amount': Decimal(0), 'note': '', 'problem': None, 'was_priced': False, 'change': None}
    if not diesel:
        return {**nothing, 'problem': 'no_price'}
    change, counts = change_since(client, diesel)
    if not counts:
        return {**nothing, 'problem': 'within_limit', 'change': percent(change)}
    amount = (trip.price * client.fuel_share / 100 * change).quantize(CENT, ROUND_HALF_UP)
    asked = trip.load_requests.exclude(price=None).order_by('-decided_at', '-id').first()
    where = f' in {diesel.town}' if diesel.town else ''
    return {
        **nothing, 'amount': amount, 'change': percent(change),
        'was_priced': bool(asked and asked.estimate.get('fuel_price') and (asked.price, asked.price_currency) == (trip.price, trip.price_currency)),
        'note': (
            f"Fuel {'surcharge' if change > 0 else 'reduction'}: diesel was {diesel.currency} {diesel.price:,.2f} a litre{where} on {day_of(day)} "
            f"({SOURCE_OF[diesel.country].name}), {percent(change)} {'above' if change > 0 else 'below'} the agreed {client.fuel_currency} {client.fuel_base:,.2f}. "
            f'Fuel is {client.fuel_share.normalize():f}% of the price.'),
    }


def is_added(surcharge):
    """Whether it goes onto an invoice unless the owner says otherwise"""
    return bool(surcharge and surcharge['amount'] and not surcharge['was_priced'])
