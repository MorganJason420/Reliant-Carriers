import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import '../components.css';
import { addRecord, getOfficeTrip, getRecords, getUnits, saveRecord } from '../api';
import { statuses } from '../tripText';
import FormBox from './FormBox';
import TownPicker from './TownPicker';

// Django stores UTC. The date box shows and gives the time where this computer is.
const toBox = (time) => {
    if (!time) return '';
    const date = new Date(time);
    return new Date(date - date.getTimezoneOffset() * 60 * 1000).toISOString().slice(0, 16);
};
const toUtc = (boxTime) => new Date(boxTime).toISOString();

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

function TripForm({ trip, choices, units, onLogout }) {
    const navigate = useNavigate();
    const [form, setForm] = useState({
        status: trip?.status ?? 'planned',
        pickup_time: toBox(trip?.pickup_time),
        drop_off_time: toBox(trip?.drop_off_time),
        distance: trip?.distance ?? '',
        ...Object.fromEntries(people.map((name) => [name, trip?.[name] ?? ''])),
    });
    const [towns, setTowns] = useState({}); // only towns chosen now: { pickup_town: { id, name } }
    const [cargo, setCargo] = useState(() => (trip?.cargo || []).map(withKey));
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
        if (form.status) details.status = form.status; // trips from before statuses existed have none

        setIsSaving(true);
        try {
            const response = await (trip ? saveRecord('trips', trip.id, details) : addRecord('trips', details));
            navigate(`/trips/${response.data.id}`);
        } catch (error) {
            setIsSaving(false);
            if (error.response?.status === 401) onLogout();
            else if (error.response?.status === 400) {
                setErrors(error.response.data);
                setMessage('Please check the details above.');
            } else setMessage(error.response?.data?.detail || 'We could not save this trip. Please try again.');
        }
    };

    const box = (name) => ({
        id: `trip-${name}`, value: form[name], error: errors[name], onChange: (value) => setForm({ ...form, [name]: value }),
    });
    const town = (name) => ({
        id: `trip-${name}`, error: errors[name],
        onChoose: (chosen) => setTowns((old) => ({ ...old, [name]: chosen })),
    });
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
                <p className="trip-note">Times are in your own time zone.</p>
            </section>

            <section className="trip-section">
                <h2>TRUCK AND PEOPLE</h2>
                <div className="profile-form fuel-form">
                    <FormBox label="Driver" type="select" options={drivers('driver')} required {...box('driver')} />
                    <FormBox label="Co-driver" type="select" options={drivers('co_driver')} optionalLabel="No co-driver" {...box('co_driver')} />
                    <FormBox label="Truck" type="select" options={choices.vehicles.map((truck) => [truck.id, `${truck.registration_number} (${truck.make} ${truck.model})`])} {...box('vehicle')} />
                    <FormBox label="Client" type="select" options={choices.clients.map((client) => [client.id, client.company_name])} {...box('client')} />
                </div>
            </section>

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
    const [loaded, setLoaded] = useState(null); // { trip, choices, units }
    const [message, setMessage] = useState('Loading...');

    useEffect(() => {
        const kinds = ['vehicles', 'clients', 'drivers'];
        Promise.all([tripId ? getOfficeTrip(tripId) : null, getUnits(), ...kinds.map(getRecords)])
            .then(([trip, units, vehicles, clients, drivers]) => {
                setLoaded({
                    trip: trip && trip.data,
                    units: units.data,
                    choices: { vehicles: vehicles.data, clients: clients.data, drivers: drivers.data.drivers },
                });
                setMessage('');
            })
            .catch((error) => {
                if (error.response?.status === 401) onLogout();
                else if (error.response?.status === 404) setMessage('We could not find this trip.');
                else setMessage('We could not load this page. Please refresh it to try again.');
            });
    }, [tripId, onLogout]);

    return (
        <div className="trips-page">
            <Link className="back-link" to={tripId ? `/trips/${tripId}` : '/trips'}>{tripId ? 'Back to this trip' : 'Back to trips'}</Link>
            <h1 className="info-title">{tripId ? `EDIT TRIP ${tripId}` : 'CREATE A TRIP'}</h1>
            <p role="status">{message}</p>
            {loaded && <TripForm {...loaded} onLogout={onLogout} />}
        </div>
    );
}

export default TripFormPage;
