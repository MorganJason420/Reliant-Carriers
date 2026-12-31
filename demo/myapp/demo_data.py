"""The made-up companies visitors see in the demo. Nobody here is real, and all emails go nowhere."""
from datetime import time, timedelta
from decimal import Decimal
from hashlib import sha256
from math import asin, cos, radians, sin, sqrt
from pathlib import Path

from cities.models import City
from django.contrib.gis.geos import Point
from django.utils import timezone

from .fuel import KM_PER_MILE, METRIC
from .models import (
    Cargo, CargoCheck, CargoPhoto, Client, ClientLink, DockSlot, Document, Driver, DutyChange, Expense, FillUp, FuelReceipt, Invoice, InvoiceAnswer, InvoiceLink, LoadRequest, RegularTrip, Repair, ServicePlan, StopRating, TripOffer, TripPaper, Trips, TripStep, TruckProblem, Vehicle, Warehouse,
)

# Towns are (name, latitude, longitude). The first one is home.
SAMPLES = {
    'KE': {
        'company': 'Savanna Haulage (demo)',
        'people': {'owner': ('Wanjiru', 'Kamau'), 'dispatcher': ('Otieno', 'Ouma'), 'driver': ('Baraka', 'Mwangi')},
        'drivers': [('Achieng', 'Odhiambo'), ('Kiptoo', 'Rotich')],
        'towns': [('Nairobi', -1.286, 36.817), ('Mombasa', -4.043, 39.668), ('Kisumu', -0.102, 34.762),
                  ('Eldoret', 0.514, 35.27), ('Nakuru', -0.303, 36.08)],
        'abroad': ('Kampala', 0.316, 32.582), 'route': ['KE', 'UG'],
        'trucks': ['DEMO 01A', 'DEMO 02B', 'DEMO 03C', 'DEMO 04D', 'DEMO 05E'],
        'clients': ['Highland Tea Exports', 'Coast Cement Supplies', 'Lakeside Grain Millers'],
        'cargo': ['Tea chests', 'Bags of cement', 'Bags of maize'],
        'currency': 'KES', 'litre': Decimal('222'), 'km': 130, 'wait': 2500, 'fee': 1500, 'day': 9000,
    },
    'US': {
        'company': 'Lone Star Freight (demo)',
        'people': {'owner': ('Dana', 'Brooks'), 'dispatcher': ('Luis', 'Romero'), 'driver': ('Casey', 'Walker')},
        'drivers': [('Jordan', 'Hayes'), ('Marcus', 'Reed')],
        'towns': [('Dallas', 32.777, -96.797), ('Atlanta', 33.749, -84.388), ('Memphis', 35.15, -90.049),
                  ('Houston', 29.76, -95.37), ('Oklahoma City', 35.468, -97.516)],
        'abroad': ('Monterrey', 25.671, -100.309), 'route': ['US', 'MX'],
        'trucks': ['DEMO 101', 'DEMO 102', 'DEMO 103', 'DEMO 104', 'DEMO 105'],
        'clients': ['Red River Foods', 'Gulf Coast Building Supply', 'Prairie Home Goods'],
        'cargo': ['Pallets of canned food', 'Bundles of lumber', 'Boxed furniture'],
        'currency': 'USD', 'litre': Decimal('1.05'), 'km': Decimal('1.5'), 'wait': 60, 'fee': 25, 'day': 340,
    },
    'NL': {
        'company': 'Delta Wegtransport (demo)',
        'people': {'owner': ('Sanne', 'de Vries'), 'dispatcher': ('Tomasz', 'Nowak'), 'driver': ('Daan', 'Bakker')},
        'drivers': [('Elif', 'Kaya'), ('Lars', 'Jansen')],
        'towns': [('Rotterdam', 51.924, 4.478), ('Berlin', 52.52, 13.405), ('Hamburg', 53.551, 9.994),
                  ('Antwerp', 51.219, 4.402), ('Cologne', 50.938, 6.96)],
        'abroad': ('London', 51.507, -0.128), 'route': ['NL', 'GB'],
        'trucks': ['DEMO-1-NL', 'DEMO-2-NL', 'DEMO-3-NL', 'DEMO-4-NL', 'DEMO-5-NL'],
        'clients': ['Noordzee Flowers', 'Rhine Machine Parts', 'Polder Dairy'],
        'cargo': ['Trolleys of flowers', 'Crates of machine parts', 'Pallets of cheese'],
        'currency': 'EUR', 'litre': Decimal('2.02'), 'km': Decimal('1.6'), 'wait': 55, 'fee': 20, 'day': 320,
    },
}
MODELS = [('Scania', 'R450'), ('Volvo', 'FH16'), ('Mercedes-Benz', 'Actros'), ('DAF', 'XF'), ('MAN', 'TGX')]


def road_km(start, end):
    """Straight-line distance, plus a quarter because roads bend."""
    lat1, lng1, lat2, lng2 = (radians(number) for number in (*start[1:], *end[1:]))
    part = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 2 * 6371 * asin(sqrt(part)) * 1.25


def fill(company, driver_user, sample):
    """Gives a new demo company trucks, drivers, clients, two months of trips, and something to fix today."""
    now, today = timezone.now(), timezone.localdate()
    towns, country = [*sample['towns'], sample['abroad']], company.country

    def days(number):
        return today + timedelta(days=number)

    def driver(names, user, expiry):
        return Driver.objects.create(
            company=company, user=user, firstname=names[0], lastname=names[1], email='driver@example.com',
            city=towns[0][0], licence_number=f'DEMO-{names[0].upper()}', licence_country=country, licence_expiry=expiry,
        )

    me = driver(sample['people']['driver'], driver_user, days(400))
    second, third = driver(sample['drivers'][0], None, days(21)), driver(sample['drivers'][1], None, days(250))
    # The last truck has expired insurance, and the second one needs an inspection soon
    dates = [(300, 200, 150), (260, 120, 12), (190, 90, 210), (340, 45, 75), (150, -4, 60)]
    trucks = [
        Vehicle.objects.create(
            company=company, registration_number=number, registration_country=country, make=make, model=model,
            year=today.year - 3, vehicle_type=Vehicle.Type.TRACTOR, capacity_kg=28000,
            registration_expiry=days(registration), insurance_expiry=days(insurance), inspection_expiry=days(inspection),
        )
        for number, (make, model), (registration, insurance, inspection) in zip(sample['trucks'], MODELS, dates)
    ]
    clients = [
        Client.objects.create(company=company, company_name=name, contact_person='Demo contact', email='client@example.com',
                              free_waiting_minutes=free, waiting_rate=sample['wait'], waiting_currency=sample['currency'])
        for name, free in zip(sample['clients'], (120, 180, 120))
    ]

    def trip(who, truck, start, end, pickup, drop_off, status, load, seen=0.0):
        a, b = towns[start], towns[end]
        made = Trips.objects.create(
            company=company, driver=who, vehicle=truck, client=clients[load], status=status, current_cycle_used_hrs=0,
            pickup_location=Point(a[2], a[1]), drop_off_location=Point(b[2], b[1]),
            current_location=Point(a[2] + (b[2] - a[2]) * seen, a[1] + (b[1] - a[1]) * seen),
            pickup_time=pickup, drop_off_time=drop_off, estimated_distance_miles=road_km(a, b) / float(KM_PER_MILE),
            price=round(sample['km'] * Decimal(road_km(a, b)) + 150 * sample['litre']), price_currency=sample['currency'],
        )
        Cargo.objects.create(trip=made, description=sample['cargo'][load], quantity=40 + load * 100, weight_kg=9000 + load * 4000)
        return made

    def fuel(truck, on_trip, who, when, litres, odometer, place):
        FillUp.objects.create(
            vehicle=truck, trip=on_trip, driver=who, filled_at=when, litres=litres, odometer_km=round(Decimal(odometer), 1),
            cost=round(litres * sample['litre'], 2), currency=sample['currency'], place=place,
        )

    # A made-up signature: a few loops
    scribble = [[[60 + n * 6, int(100 - 45 * sin(n / 3) - 20 * sin(n / 1.3))] for n in range(70)]]

    def steps(on_trip, times):
        """times are when each step happened, in order. A trip still on the road has fewer."""
        def place(kind):
            return on_trip.pickup_location if 'drop_off' not in kind and kind != 'delivered' else on_trip.drop_off_location
        planned = {'arrived_pickup': on_trip.pickup_time, 'arrived_drop_off': on_trip.drop_off_time}
        TripStep.objects.bulk_create(
            TripStep(
                trip=on_trip, driver=on_trip.driver, kind=kind, happened_at=time, location=place(kind),
                place=next(town[0] for town in towns if town[2] == place(kind).x), planned_at=planned.get(kind),
                free_minutes=on_trip.client.free_waiting_minutes if kind in planned else None,
                receiver_name='Demo Receiver' if kind == 'delivered' else '', signature=scribble if kind == 'delivered' else [],
            )
            for kind, time in zip(TripStep.Kind.values, times)
        )

    def spend(on_trip, who, when, is_costly):
        costs = [(Expense.Kind.TOLL, 1, ''), (Expense.Kind.ALLOWANCE, 2, '')]
        if on_trip.id % 5 == 0 or is_costly:
            costs.append((Expense.Kind.PARKING, 1, 'Overnight'))
        for kind, times, note in costs:
            Expense.objects.create(
                trip=on_trip, added_by=who.user, kind=kind, amount=sample['fee'] * times, currency=sample['currency'],
                spent_at=when + timedelta(hours=3), note=note,
            )

    def bill(on_trip, number, day, trips_after):
        """The older ones are paid, some are overdue, and the last two trips still need an invoice."""
        if number == 11:  # a repair that turned a good trip into a loss
            Expense.objects.create(
                trip=on_trip, kind=Expense.Kind.REPAIR, amount=on_trip.price, currency=sample['currency'],
                spent_at=on_trip.drop_off_time, note='New tyres after a puncture',
            )
        if trips_after <= 2:
            return
        over = 120 if number % 3 == 1 else 0
        due = day + timedelta(days=14 if number % 3 else 7)  # the first client pays late, and asks for another truck
        invoice = Invoice.objects.create(
            company=company, trip=on_trip, number=number + 1, issued_on=day, due_on=due,
            paid_on=due + timedelta(days=(10, 0, 2)[number % 3]) if trips_after > 9 else None, client=on_trip.client, client_name=on_trip.client.company_name, client_contact='Demo contact',
            client_email='client@example.com', description=f'Transport, trip {on_trip.id}, truck {on_trip.vehicle.registration_number}',
            currency=sample['currency'], price=on_trip.price, waiting_minutes=over,
            waiting_rate=sample['wait'] if over else None, waiting_fee=Decimal(sample['wait']) * over / 60,
            notes='This is a demo invoice. Please do not pay it.',
        )
        if number == 10:  # its client opened the private link and does not agree with the waiting time (see bills.py)
            InvoiceLink.objects.create(invoice=invoice, opened_at=now - timedelta(hours=20))
            InvoiceAnswer.objects.create(
                invoice=invoice, kind=InvoiceAnswer.Kind.WRONG, about=InvoiceAnswer.About.WAITING, name='Demo contact',
                note='You charged us for waiting, but our gate was open. How long did the truck wait?')

    # Two months of finished trips: more in recent weeks, each starting and ending with a full tank
    odometers = {truck.id: 210000 + number * 35000 for number, truck in enumerate(trucks)}
    past = [54, 47, 45, 39, 33, 31, 26, 24, 19, 17, 15, 12, 10, 8, 5, 3]
    for number, days_ago in enumerate(past):
        who, truck, town = (me, second, third)[number % 3], trucks[number % 3], number % 4 + 1
        start, finish = (0, town) if number % 2 else (town, 0)
        if number % 3 == 1:  # one client always has cargo brought to the same place, which is slow
            start, finish = 0, 1
        leaves = now - timedelta(days=days_ago, hours=6)
        done = trip(who, truck, start, finish, leaves, leaves + timedelta(hours=10), Trips.Status.COMPLETED, number % 3)
        km = road_km(towns[start], towns[finish])
        fuel(truck, done, who, leaves, Decimal(14), odometers[truck.id], towns[start][0])
        odometers[truck.id] += km
        used = Decimal(km * (30 + number * 7 % 5) / 100).quantize(Decimal('0.1'))
        fuel(truck, done, who, leaves + timedelta(hours=9), used, odometers[truck.id], towns[finish][0])
        odometers[truck.id] += 40
        # Every third trip was held up at the drop-off
        held = 5 if number % 3 == 1 else 1
        steps(done, [leaves + timedelta(hours=hours) for hours in (-0.2, 0.8, 1, 9.5, 10 + held)])
        if number % 3 == 1:
            StopRating.objects.create(
                trip=done, driver=who, stop='drop_off', is_safe=number != 7, has_parking=number > 7, has_toilet=False, is_respectful=True,
                note='Come before 7 in the morning, the queue is shorter.' if number == 13 else '', rated_at=leaves + timedelta(hours=16),
            )
        spend(done, who, leaves, number % 3 == 0)
        bill(done, number, today - timedelta(days=days_ago), len(past) - number)

    # Today: one trip going well, one running late, one to close, and two still to leave.
    # The last of them has a truck without insurance
    hour = timedelta(hours=1)
    current = trip(me, trucks[0], 0, 1, now - 3 * hour, now + 6 * hour, Trips.Status.IN_PROGRESS, 0, seen=0.35)
    # Exact places, so the driver of the first trip sees the gate and what to know there (see warehouses.py)
    depot = Warehouse.objects.create(
        company=company, name='Demo Tea Warehouse', client=clients[0], location=current.pickup_location,
        hours='Monday to Saturday, 7:00 to 18:00', directions='Use the second gate, for trucks. Show the waybill at the guard house.', has_parking=True, has_toilet=True,
        phone='+254 700 000 001')
    store = Warehouse.objects.create(
        company=company, name='Demo Distribution Centre', kind=Warehouse.Kind.WAREHOUSE, location=current.drop_off_location,
        hours='Every day, 6:00 to 22:00', directions='Wait in the parking on the left until the dock calls you.', has_parking=True,
        phone='+254 700 000 002', needs_booking=True, how_to_book='Call the dock a day before')
    Trips.objects.filter(id=current.id).update(pickup_site=depot, drop_off_site=store)
    # The warehouse moved this dock slot to an earlier time, and the truck will not make it (see slots.py)
    opens = now.replace(minute=0, second=0, microsecond=0) + 2 * hour
    DockSlot.objects.create(trip=current, site=store, stop='drop_off', starts_at=opens + 4 * hour, ends_at=opens + 5 * hour, reference='DEMO-4417', ended_at=now)
    DockSlot.objects.create(trip=current, site=store, stop='drop_off', starts_at=opens, ends_at=opens + hour, reference='DEMO-4417', dock='Dock 3')
    late = trip(second, trucks[1], 2, 0, now - 11 * hour, now - 4 * hour, Trips.Status.IN_PROGRESS, 2, seen=1)
    asked = trip(me, trucks[0], 1, 0, now + 30 * hour, now + 40 * hour, Trips.Status.PLANNED, 1)
    asked.pickup_site = store  # nobody booked a slot there yet
    asked.save(update_fields=['pickup_site'])
    delivered = trip(third, trucks[2], 0, 4, now - 9 * hour, now - hour, Trips.Status.IN_PROGRESS, 1, seen=1)
    refused = trip(third, trucks[4], 0, 3, now + 90 * hour, now + 102 * hour, Trips.Status.PLANNED, 2)
    # One driver still has to answer, and one said no because of that truck
    from .asking import terms_of
    for on_trip, who, answer in ((asked, me, {}), (refused, third, {
        'status': 'declined', 'reason': 'truck', 'note': 'The insurance sticker is out of date.', 'answered_at': now - hour, 'vehicle': trucks[4],
    })):
        TripOffer.objects.create(
            trip=on_trip, driver=who, terms=terms_of(on_trip), asked_at=now - 2 * hour, answer_by=now + 10 * hour, **answer)

    # The late one is being held at the drop-off, past the free time
    steps(current, [now - number * hour for number in (3.2, 3, 2.8)])
    steps(late, [now - number * hour for number in (11, 10, 9.5, 3.5)])
    steps(delivered, [now - number * hour for number in (9.2, 8.5, 8.2, 2, 1.5)])

    # A trip abroad in four days, with half of its border papers ready
    abroad = trip(second, trucks[3], 0, 5, now + 96 * hour, now + 114 * hour, Trips.Status.PLANNED, 0)
    from .borders import trip_papers  # borders.py needs this file first, through trials.py
    papers = trip_papers(abroad, sample['route'])
    TripPaper.objects.bulk_create(
        TripPaper(trip=abroad, key=paper['key'], status=TripPaper.Status.READY)
        for paper in [paper for paper in papers if not paper['depends']][::2]
    )

    # Keeping the trucks fit (see truck_care.py): one service is over, one comes soon, and the brakes of one truck are not safe
    for number, truck in enumerate(trucks):
        km = odometers[truck.id]
        served = Repair.objects.create(
            vehicle=truck, done_on=days(-140 - number), odometer_km=round(Decimal(km) - (41000, 28500, 12000, 9000, 6000)[number], 1),
            work='New oil and filters', workshop='Demo workshop', cost=sample['fee'] * 8, currency=sample['currency'])
        plan = ServicePlan.objects.create(
            vehicle=truck, name='Oil and filters', every_km=Decimal(30000 if number < 2 else 40000), every_months=12, starts_on=days(-480), start_km=max(Decimal(km) - 80000, 0))
        plan.repairs.add(served)
        ServicePlan.objects.create(vehicle=truck, name='Brake check', every_months=6, starts_on=days(-40 * (number + 1) + 30))
    found = TruckProblem.Safety
    for truck, who, part, safety, note, hours_ago, place in (
        (trucks[4], third.user, 'brakes', found.UNSAFE, 'It pulls to the left, and the pedal is soft.', 7, towns[0]),
        (trucks[0], me.user, 'lights', found.SAFE, 'The left marker light does not work.', 3.1, towns[0]),
    ):
        TruckProblem.objects.create(
            vehicle=truck, reported_by=who, part=part, safety=safety, note=note, reported_at=now - hours_ago * hour, location=Point(place[2], place[1]), place=place[0],
            trip=current if truck == trucks[0] else None)

    # Counted cargo (see goods.py): one delivery is short, with another seal than at the pickup, and one is still on the way
    def count(on_trip, stop, hours_ago, missing=0, damaged=0, seal='', note=''):
        item, at = on_trip.cargo.get(), on_trip.pickup_location if stop == 'pickup' else on_trip.drop_off_location
        return CargoCheck.objects.create(
            trip=on_trip, driver=on_trip.driver, stop=stop, seal=seal, note=note, checked_at=now - hours_ago * hour, location=at,
            place=next(town[0] for town in towns if town[2] == at.x),
            lines=[{'name': item.description, 'planned': item.quantity, 'counted': item.quantity - missing, 'damaged': damaged}])
    count(current, 'pickup', 2.9, seal='DEMO-7731')
    count(delivered, 'pickup', 8.4, seal='DEMO-5520')
    short = count(delivered, 'drop_off', 1.6, missing=3, damaged=2, seal='DEMO-5591', note='The doors were closed, but the seal was not ours.')

    # Receipts for the last three fill-ups. Two have the same photo, so there is something to check (see pumps.py)
    paper = Path(__file__).with_name('demo_receipt.jpg').read_bytes()
    CargoPhoto.objects.create(check_made=short, photo=paper)
    # Papers to open (see documents.py). They all show the same made-up page, and one permit runs out soon.
    for number, (owner, kind, name, expires) in enumerate((
        ({'vehicle': trucks[0]}, 'insurance', '', None), ({'vehicle': trucks[1]}, 'permit', 'Road permit', days(12)),
        ({'vehicle': trucks[0]}, 'permit', 'Road permit', days(200)), ({'driver': me}, 'licence', '', None), ({'trip': delivered}, 'delivery_note', '', None),
        ({'trip': current}, 'waybill', '', None),
    )):
        file = paper + b'\n' * (number + 1)
        Document.objects.create(company=company, kind=kind, name=name, expires_on=expires, file=file, size=len(file), fingerprint=sha256(file).hexdigest(), added_by=me.user, **owner)
    recent = FillUp.objects.filter(vehicle__company=company).order_by('-filled_at')[:3]
    for number, one in enumerate(recent):
        photo = paper if number < 2 else paper + b'\n'
        FuelReceipt.objects.create(fill_up=one, photo=photo, fingerprint=sha256(photo).hexdigest(), added_by=one.driver.user)
        town = next(town for town in towns if town[0] == one.place)
        one.location = one.arrived_location = Point(town[2], town[1])
        one.arrived_at, one.receipt_number = one.filled_at - timedelta(minutes=18 - number), f'DEMO-{4410 + number}'
        one.save()

    # Clients asking for a truck: one the company knows, and two new ones
    ClientLink.objects.create(company=company)
    # For price estimates (see prices.py). Everything else there comes from the trips above.
    from .prices import number, units_of
    old_price = number(sample['litre'] * Decimal('0.85'))  # typed long ago, so the agent has something to say
    company.usual_costs = {'day_rate': str(sample['day']), 'fuel_price': number(Decimal(old_price) * units_of(company).litres),  'currency': sample['currency'], 'units': units_of(company).consumption}
    company.save(update_fields=['usual_costs'])
    # A finished trip that began as a request, to compare with what it was expected to cost (see compare.py)
    km = Decimal(done.estimated_distance_miles) * KM_PER_MILE / units_of(company).km
    LoadRequest.objects.create(
        company=company, company_name=done.client.company_name, contact_person='Demo contact', email='client@example.com',
        pickup_name=towns[start][0], drop_off_name=towns[finish][0], pickup_date=done.pickup_time.date(),
        cargo=done.cargo.first().description, quantity=40, status=LoadRequest.Status.ACCEPTED, trip=done, decided_at=done.pickup_time - 48 * hour,
        price=done.price, price_currency=sample['currency'], estimate={
            **company.usual_costs, 'distance': number(km, '1'), 'consumption': '35' if units_of(company) is METRIC else '7',
            'road_rate': number(3 * sample['fee'] / km, '0.001'), 'empty_percent': '50', 'stop_hours': '2', 'profit_percent': '15',
        },
    )
    for name, email, start, end, wanted, load in (
        (sample['clients'][0], 'client@example.com', 0, 2, 4, 0), ('Sunrise Traders (new)', 'sunrise@example.com', 3, 0, 6, 2),
        # On the way for the driver who would drive back empty after the next trip (see returns.py)
        ('Crossroads Supplies (new)', 'crossroads@example.com', 0, 1, 3, 1),
    ):
        LoadRequest.objects.create(
            company=company, company_name=name, contact_person='Demo contact', email=email, pickup_date=days(wanted),
            drop_off_date=days(wanted + 1), cargo=sample['cargo'][load], quantity=200, weight_kg=12000,
            **{f'{stop}_name': towns[index][0] for stop, index in (('pickup', start), ('drop_off', end))},
            **{
                f'{stop}_town': City.objects.filter(
                    name=towns[index][0], location__dwithin=(Point(towns[index][2], towns[index][1]), 0.5)).first()
                for stop, index in (('pickup', start), ('drop_off', end))
            },
        )

    # One client agreed to share the risk of dearer fuel (see surcharge.py)
    company.clients.filter(company_name=sample['clients'][0]).update(
        fuel_base=sample['litre'] * Decimal('0.9'), fuel_currency=sample['currency'], fuel_share=35, fuel_limit=5)
    # A load that goes out every week, for the agent to prepare (see regular.py)
    home, away = (City.objects.filter(name=town[0], location__dwithin=(Point(town[2], town[1]), 0.5)).first() for town in (towns[0], towns[4]))
    RegularTrip.objects.create(
        company=company, client=company.clients.get(company_name=sample['clients'][2]), weekdays=sorted({days(3).weekday(), days(6).weekday()}),
        prepare_days=8,  # so there is a day that someone can take, at whatever hour the visitor comes
        starts_on=today, pickup_clock=time(8), drop_off_clock=time(18), drop_off_days=1, cargo=sample['cargo'][2], quantity=300, weight_kg=15000,
        price=done.price, price_currency=sample['currency'], pickup_town=home, pickup_name=towns[0][0], pickup_location=Point(towns[0][2], towns[0][1]),
        pickup_zone=home.timezone if home else 'UTC', drop_off_town=away, drop_off_name=towns[4][0], drop_off_location=Point(towns[4][2], towns[4][1]),
        drop_off_zone=away.timezone if away else 'UTC',
    )

    status = DutyChange.Status
    log = [
        (me, current, status.OFF_DUTY, 15, 0), (me, current, status.ON_DUTY, 3.2, 0), (me, current, status.DRIVING, 2.8, 0.35),
        (second, late, status.OFF_DUTY, 22, 0), (second, late, status.ON_DUTY, 11, 0), (second, late, status.DRIVING, 9.5, 0),
        (second, late, status.OFF_DUTY, 8, 0.4), (second, late, status.DRIVING, 6.5, 0.4), (second, late, status.ON_DUTY, 3.5, 1),
    ]
    for who, on_trip, duty, hours_ago, along in log:
        a, b = on_trip.pickup_location, on_trip.drop_off_location
        DutyChange.objects.create(
            driver=who, trip=on_trip, status=duty, started_at=now - hours_ago * hour,
            location=Point(a.x + (b.x - a.x) * along, a.y + (b.y - a.y) * along),
        )
