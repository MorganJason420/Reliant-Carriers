import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import '../components.css';
import { acceptRequest, addRecord, getLoadRequest, getRoadBetween, getOfficeTrip, getRecords, getRegularDay, planRegularDay, getUnits, saveRecord } from '../api';
import { statuses } from '../tripText';
import FormBox from './FormBox';
import LoadMatcher from './LoadMatcher';
import TownPicker from './TownPicker';

// Django stores UTC. The date box shows and gives the time where this computer is.
const toBox = (time) => {
    if (!time) return '';
    const date = new Date(time);
    return new Date(date - date.getTimezoneOffset() * 60 * 1000).toISOString().slice(0, 16);
};
const toUtc = (boxTime) => new Date(boxTime).toISOString();

// From /trips/new?request=7&at=20261228T1300, a time in UTC
const fromLink = (text) => (/^\d{8}T\d{4}$/.test(text || '')
    ? toBox(text.replace(/(\d{4})(\d\d)(\d\d)T(\d\d)(\d\d)/, '$1-$2-$3T$4:$5:00Z')) : '');

const emptyCargo = { description: '', quantity: 1, weight_kg: '', notes: '' };
let nextKey = 0;
const withKey = (item) => ({ ...item, weight_kg: item.weight_kg ?? '', key: nextKey++ }); // tells React which row is which

const people = ['driver', 'co_driver', 'vehicle', 'client'];

function CargoRows({ cargo, errors, onChange }) {
    const setItem = (key, change) => onChange(cargo.map((item) => (item.key === key ? { ...item, ...change } : item)));
    return (
        <>
            {cargo.map((item, index) => (
                <fieldset className="cargo-row" key={item.key}>
                    <legend>Item {index + 1}</legend>
                    {[
                        { name: 'description', label: 'What is it?', maxLength: 200, required: true },
                        { name: 'quantity', label: 'Quantity', type: 'number', min: 0, required: true },
                        { name: 'weight_kg', label: 'Total weight (kg)', type: 'number', min: 0, step: 'any' },
                        { name: 'notes', label: 'Notes' },
                    ].map(({ name, ...field }) => (
                        <FormBox
                            key={name} id={`cargo-${item.key}-${name}`} value={item[name]} error={errors?.[index]?.[name]}
                            onChange={(value) => setItem(item.key, { [name]: value })} {...field}
                        />
                    ))}
                    <button className="plain-button" type="button" onClick={() => onChange(cargo.filter(({ key }) => key !== item.key))}>
                        Remove item {index + 1}
                    </button>
                </fieldset>
            ))}
            <button className="plain-button" type="button" onClick={() => onChange([...cargo, withKey(emptyCargo)])}>Add cargo</button>
        </>
    );
}

const NEW_CLIENT = 'new';
// Usual working hours on the days a client asked for. The office can change them.
const atHour = (day, hour) => (day ? `${day}T${hour}` : '');

// How far it is by road between the two towns chosen, to copy into the distance box
function RoadHint({ start, end, onUse }) {
    const [road, setRoad] = useState(null);
    useEffect(() => {
        setRoad(null);
        if (!start || !end) return undefined;
        let isCurrent = true;
        getRoadBetween(start, end).then(({ data }) => { if (isCurrent) setRoad(data); }).catch(() => {}); // only a help
        return () => { isCurrent = false; };
    }, [start, end]);
    if (!road) return null;
    if (!road.distance) return <p className="trip-note" role="status">We found no road between these towns.</p>;
    const { value, unit } = road.distance;
    return (
        <p className="trip-note road-hint" role="status">
            About {value.toLocaleString()} {unit} along main roads{road.has_ferry && ', with a ferry'}.
            {value > 0 && <button className="plain-button" type="button" onClick={() => onUse(value)}>Use this distance</button>}
        </p>
    );
}

// request is a client's load request to accept, when there is one (see RequestsPage.js)
// fill is a driver, truck and times suggested by the return loads page
// day is one day of a regular trip to plan by hand (see RegularPage.js)
function TripForm({ trip, request, day, fill, choices, units, onLogout }) {
    const navigate = useNavigate();
    const [form, setForm] = useState({
        status: trip?.status ?? 'planned',
        pickup_time: request ? atHour(request.pickup_date, '08:00') : toBox((trip || day)?.pickup_time),
        drop_off_time: request ? atHour(request.drop_off_date, '17:00') : toBox((trip || day)?.drop_off_time),
        distance: trip?.distance ?? '',
        ask_driver: trip || day ? Boolean((trip || day).ask_driver) : true,
        ...Object.fromEntries(people.map((name) => [name, (trip || day)?.[name] ?? ''])),
        ...(request && { client: request.client ?? NEW_CLIENT }),
        ...Object.fromEntries(Object.entries(fill).filter(([, value]) => value)),
    });
    const [towns, setTowns] = useState(() => (request || day ? { // a town may have left the list since
        pickup_town: (request || day).pickup.id ? (request || day).pickup : null, drop_off_town: (request || day).drop_off.id ? (request || day).drop_off : null,
    } : {})); // only towns chosen now: { pickup_town: { id, name } }
    const [cargo, setCargo] = useState(() => (request
        ? [{ description: request.cargo, quantity: request.quantity, weight_kg: request.weight_kg, notes: request.notes }] : (trip || day)?.cargo || []).map(withKey));
    const [errors, setErrors] = useState({});
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);

    const handleSubmit = async (e) => {
        e.preventDefault();
        const missing = {};
        for (const [name, saved] of [['pickup_town', trip?.pickup_location], ['drop_off_town', trip?.drop_off_location]]) {
            // null means something was typed but no town was chosen
            if (towns[name] === null || (!towns[name] && !saved)) missing[name] = 'Choose a town from the list.';
        }
        setErrors(missing);
        setMessage('');
        if (Object.keys(missing).length > 0) return;

        const details = {
            pickup_time: toUtc(form.pickup_time),
            drop_off_time: toUtc(form.drop_off_time),
            distance: form.distance === '' ? null : form.distance,
            ...Object.fromEntries(people.map((name) => [name, form[name] === '' ? null : Number(form[name])])),
            ...Object.fromEntries(Object.entries(towns).map(([name, town]) => [name, town?.id])),
            cargo: cargo.map(({ key, ...item }) => ({ ...item, weight_kg: item.weight_kg === '' ? null : item.weight_kg })),
        };
        if (form.client === NEW_CLIENT) Object.assign(details, { client: null, new_client: true });
        if (form.status === 'planned') details.ask_driver = form.ask_driver;
        if (form.status) details.status = form.status; // trips from before statuses existed have none

        setIsSaving(true);
        try {
            const response = await (request ? acceptRequest(request.id, details) : day ? planRegularDay(day.regular, day.day, details) : trip ? saveRecord('trips', trip.id, details) : addRecord('trips', details));
            navigate(`/trips/${response.data.id}`);
        } catch (error) {
            setIsSaving(false);
            if (error.response?.status === 401) onLogout();
            else if (error.response?.status === 400) {
                setErrors(error.response.data);
                setMessage(error.response.data.detail || 'Please check the details above.'); // detail: someone else was first
            } else setMessage(error.response?.data?.detail || 'We could not save this trip. Please try again.');
        }
    };

    const box = (name) => ({
        id: `trip-${name}`, value: form[name], error: errors[name], onChange: (value) => setForm({ ...form, [name]: value }),
    });
    const town = (name) => ({
        id: `trip-${name}`, error: errors[name], initial: towns[name],
        onChoose: (chosen) => setTowns((old) => ({ ...old, [name]: chosen })),
    });
    // What the matcher needs to know. null until there is enough to go on.
    const weight = cargo.reduce((total, item) => total + (Number(item.weight_kg) || 0), 0);
    const hasPlaces = ['pickup_town', 'drop_off_town'].every((name) => towns[name] || (trip && towns[name] === undefined));
    const load = hasPlaces && form.pickup_time ? {
        ...(towns.pickup_town && { pickup: towns.pickup_town.id }), ...(towns.drop_off_town && { drop_off: towns.drop_off_town.id }),
        start: toUtc(form.pickup_time), ...(form.drop_off_time && { end: toUtc(form.drop_off_time) }),
        ...(weight > 0 && { weight }), ...(form.client && form.client !== NEW_CLIENT && { client: form.client }), ...(trip && { trip: trip.id }),
    } : null;
    // Someone whose access was removed stays on the trips they already have
    const drivers = (name) => choices.drivers
        .filter((driver) => driver.can_drive || driver.id === trip?.[name])
        .map((driver) => [driver.id, driver.name]);

    return (
        <form className="trip-form" onSubmit={handleSubmit}>
            <section className="trip-section">
                <h2>JOURNEY</h2>
                <div className="profile-form fuel-form">
                    <TownPicker label="Pickup town" current={trip && (trip.pickup_location.place || 'a place with no town nearby')} {...town('pickup_town')} />
                    <TownPicker label="Drop-off town" current={trip && (trip.drop_off_location.place || 'a place with no town nearby')} {...town('drop_off_town')} />
                    <FormBox label="Pickup time" type="datetime-local" required {...box('pickup_time')} />
                    <FormBox label="Drop-off time" type="datetime-local" required {...box('drop_off_time')} />
                    <FormBox label={`Distance (${units.distance})`} type="number" min="0.1" step="0.1" {...box('distance')} />
                    {trip && <FormBox label="Status" type="select" options={Object.entries(statuses)} required {...box('status')} />}
                </div>
                <RoadHint start={towns.pickup_town?.id} end={towns.drop_off_town?.id} onUse={(distance) => setForm({ ...form, distance })} />
                <p className="trip-note">Times are in your own time zone.</p>
            </section>

            <section className="trip-section">
                <h2>TRUCK AND PEOPLE</h2>
                <LoadMatcher
                    load={load} startNow={Boolean(request || day) && !fill.driver} chosen={{ driver: Number(form.driver), vehicle: Number(form.vehicle) }} onLogout={onLogout}
                    onChoose={({ driver, truck, arrival }) => setForm((old) => ({
                        ...old, driver: driver.id, vehicle: truck.id, co_driver: Number(old.co_driver) === driver.id ? '' : old.co_driver,
                        drop_off_time: old.drop_off_time || toBox(arrival),
                    }))}
                />
                <div className="profile-form fuel-form">
                    <FormBox label="Driver" type="select" options={drivers('driver')} required {...box('driver')} />
                    <FormBox label="Co-driver" type="select" options={drivers('co_driver')} optionalLabel="No co-driver" {...box('co_driver')} />
                    <FormBox label="Truck" type="select" options={choices.vehicles.map((truck) => [truck.id, `${truck.registration_number} (${truck.make} ${truck.model})`])} {...box('vehicle')} />
                    <FormBox label="Client" type="select" options={[...(request && !request.client ? [[NEW_CLIENT, `Add ${request.company_name} as a new client`]] : []), ...choices.clients.map((client) => [client.id, client.company_name])]} {...box('client')} />
                </div>
            </section>

            {form.status === 'planned' && (
                <label className="ask-driver">
                    <input type="checkbox" checked={form.ask_driver} onChange={(e) => setForm({ ...form, ask_driver: e.target.checked })} />
                    <span><strong>Ask the driver to accept this trip</strong> They see the times, the load and whether it fits their hours, and can say no. If you change the times or towns later, they are asked again.</span>
                </label>
            )}

            <section className="trip-section">
                <h2>CARGO</h2>
                <CargoRows cargo={cargo} errors={errors.cargo} onChange={setCargo} />
            </section>

            <p role="status">{message}</p>
            <button className="profile-save" type="submit" disabled={isSaving}>{isSaving ? 'Saving...' : 'Save trip'}</button>
        </form>
    );
}

// /trips/new and /trips/3/edit
function TripFormPage({ onLogout }) {
    const { tripId } = useParams();
    const [asked] = useSearchParams(); // /trips/new?request=7
    const requestId = asked.get('request');
    const [regularId, regularDay] = [asked.get('regular'), asked.get('day')];
    const fill = { driver: asked.get('driver'), vehicle: asked.get('truck'), pickup_time: fromLink(asked.get('at')), drop_off_time: fromLink(asked.get('to')) };
    const [loaded, setLoaded] = useState(null); // { trip, request, choices, units }
    const [message, setMessage] = useState('Loading...');

    useEffect(() => {
        const kinds = ['vehicles', 'clients', 'drivers'];
        Promise.all([tripId ? getOfficeTrip(tripId) : null, !tripId && requestId ? getLoadRequest(requestId) : null, !tripId && regularId && regularDay ? getRegularDay(regularId, regularDay) : null, getUnits(), ...kinds.map(getRecords)])
            .then(([trip, request, day, units, vehicles, clients, drivers]) => {
                if (request && request.data.status !== 'open') {
                    setMessage('Someone has already answered this request.');
                    return;
                }
                setLoaded({
                    trip: trip && trip.data,
                    request: request && request.data,
                    day: day && { ...day.data, regular: regularId },
                    units: units.data,
                    choices: { vehicles: vehicles.data, clients: clients.data, drivers: drivers.data.drivers },
                });
                setMessage('');
            })
            .catch((error) => {
                if (error.response?.status === 401) onLogout();
                else if (error.response?.status === 404) setMessage(requestId ? 'We could not find this request.' : regularId ? 'This day is not coming up any more.' : 'We could not find this trip.');
                else if (regularId && error.response?.data?.detail) setMessage(error.response.data.detail); // already planned
                else setMessage('We could not load this page. Please refresh it to try again.');
            });
    }, [tripId, requestId, regularId, regularDay, onLogout]);

    return (
        <div className="trips-page">
            <Link className="back-link" to={tripId ? `/trips/${tripId}` : '/trips'}>{tripId ? 'Back to this trip' : 'Back to trips'}</Link>
            <h1 className="info-title">{tripId ? `EDIT TRIP ${tripId}` : 'CREATE A TRIP'}</h1>
            <p role="status">{message}</p>
            {loaded?.request && <p>From the request of {loaded.request.company_name}. Choose a driver and check the times. Saving it accepts the request.</p>}
            {loaded?.day && <p>One day of a regular trip. What you change here counts for this day only.</p>}
            {loaded && fill.driver && <p>The driver, truck and times for the return load are filled in. Nothing is saved until you press Save.</p>}
            {loaded && <TripForm {...loaded} fill={fill} onLogout={onLogout} />}
        </div>
    );
}

export default TripFormPage;
