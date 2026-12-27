import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import '../components.css';
import { getCountries, getRecords, getRegularFrom, getRegularTrip, saveRegularTrip } from '../api';
import FormBox from './FormBox';
import { weekdays } from './RegularPage';
import TownPicker from './TownPicker';

const today = () => { // here, not in UTC
    const now = new Date();
    return new Date(now - now.getTimezoneOffset() * 60 * 1000).toISOString().slice(0, 10);
};
const empty = {
    weekdays: [], every_weeks: 1, starts_on: '', ends_on: '', pickup_clock: '08:00', drop_off_days: 0, drop_off_clock: '17:00', client: '', driver: '',
    vehicle: '', cargo: '', quantity: 1, weight_kg: '', notes: '', price: '', price_currency: '', prepare_days: 5, ask_driver: true,
};
const orNull = (value) => (value === '' ? null : value);

function RegularForm({ saved, choices, isOwner, onLogout }) {
    const navigate = useNavigate();
    const [form, setForm] = useState(() => Object.fromEntries(Object.entries({ ...empty, starts_on: today() }).map(([name, value]) => [
        name, name.endsWith('_clock') ? (saved?.[name] ?? value).slice(0, 5) : saved?.[name] ?? value])));
    const [towns, setTowns] = useState({ pickup_town: saved?.pickup, drop_off_town: saved?.drop_off });
    const [errors, setErrors] = useState({});
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);

    const handleSubmit = async (e) => {
        e.preventDefault();
        const missing = {};
        for (const name of ['pickup_town', 'drop_off_town']) if (!towns[name]?.id) missing[name] = 'Choose a town from the list.';
        if (form.weekdays.length === 0) missing.weekdays = 'Choose at least one day.';
        setErrors(missing);
        setMessage(Object.keys(missing).length ? 'Please check the details above.' : '');
        if (Object.keys(missing).length) return;
        const { price, price_currency: currency, ...rest } = form;
        const details = {
            ...rest, pickup_town: towns.pickup_town.id, drop_off_town: towns.drop_off_town.id,
            ...Object.fromEntries(['ends_on', 'client', 'driver', 'vehicle', 'weight_kg'].map((name) => [name, orNull(form[name])])),
            ...(isOwner && { price: orNull(price), price_currency: price === '' ? '' : currency }),
        };
        setIsSaving(true);
        try {
            await saveRegularTrip(saved?.id, details);
            navigate('/regular');
        } catch (error) {
            setIsSaving(false);
            if (error.response?.status === 401) onLogout();
            else if (error.response?.status === 400) {
                setErrors(error.response.data);
                setMessage('Please check the details above.');
            } else setMessage(error.response?.data?.detail || 'We could not save this. Please try again.');
        }
    };
    const box = (name) => ({ id: `regular-${name}`, value: form[name], error: errors[name], onChange: (value) => setForm({ ...form, [name]: value }) });
    const town = (name) => ({
        id: `regular-${name}`, error: errors[name], initial: towns[name], onChoose: (chosen) => setTowns((old) => ({ ...old, [name]: chosen })),
    });
    const toggle = (day) => setForm({ ...form, weekdays: form.weekdays.includes(day) ? form.weekdays.filter((one) => one !== day) : [...form.weekdays, day].sort() });

    return (
        <form className="trip-form" onSubmit={handleSubmit}>
            <section className="trip-section">
                <h2>JOURNEY</h2>
                <div className="profile-form fuel-form">
                    <TownPicker label="Pickup town" {...town('pickup_town')} />
                    <TownPicker label="Drop-off town" {...town('drop_off_town')} />
                    <FormBox label="Pickup time" type="time" required {...box('pickup_clock')} />
                    <FormBox label="Drop-off time" type="time" required {...box('drop_off_clock')} />
                    <FormBox label="Drop-off, days after the pickup" type="number" min="0" max="14" required {...box('drop_off_days')} />
                </div>
                <p className="trip-note">Each time is on the clock in its own town, also when summer time changes.</p>
            </section>

            <section className="trip-section">
                <h2>WHICH DAYS</h2>
                <fieldset className="day-choice" aria-describedby={errors.weekdays ? 'regular-weekdays-error' : undefined}>
                    <legend>Days of the pickup</legend>
                    {weekdays.map((name, day) => (
                        <label key={name}><input type="checkbox" checked={form.weekdays.includes(day)} onChange={() => toggle(day)} /><span>{name}</span></label>
                    ))}
                </fieldset>
                {errors.weekdays && <p id="regular-weekdays-error" className="field-error">{[].concat(errors.weekdays).join(' ')}</p>}
                <div className="profile-form fuel-form">
                    <FormBox label="How often" type="select" required options={[[1, 'Every week'], [2, 'Every 2 weeks'], [3, 'Every 3 weeks'], [4, 'Every 4 weeks']]} {...box('every_weeks')} />
                    <FormBox label="Prepare how many days ahead" type="number" min="1" max="14" required {...box('prepare_days')} />
                    <FormBox label="First day" type="date" required {...box('starts_on')} />
                    <FormBox label="Last day (empty for no end)" type="date" {...box('ends_on')} />
                </div>
            </section>

            <section className="trip-section">
                <h2>TRUCK, PEOPLE AND CARGO</h2>
                <p>The agent asks the usual driver and truck first. When they are not free, it finds someone else and tells you why.</p>
                <div className="profile-form fuel-form">
                    <FormBox label="Client" type="select" options={choices.clients.map(({ id, company_name: name }) => [id, name])} {...box('client')} />
                    <FormBox label="Usual driver" type="select" optionalLabel="Whoever fits best" options={choices.drivers.filter((one) => one.can_drive || one.id === saved?.driver).map(({ id, name }) => [id, name])} {...box('driver')} />
                    <FormBox label="Usual truck" type="select" optionalLabel="Whichever fits best" options={choices.vehicles.map((truck) => [truck.id, `${truck.registration_number} (${truck.make} ${truck.model})`])} {...box('vehicle')} />
                    <FormBox label="Cargo" maxLength={200} {...box('cargo')} />
                    <FormBox label="Quantity" type="number" min="1" required {...box('quantity')} />
                    <FormBox label="Total weight (kg)" type="number" min="0" step="any" {...box('weight_kg')} />
                    <FormBox label="Notes" {...box('notes')} />
                    {isOwner && <FormBox label="Price for each trip, without tax" type="number" min="0" step="0.01" {...box('price')} />}
                    {isOwner && <FormBox label="Currency" type="select" required={form.price !== ''} options={choices.currencies.map((code) => [code, code])} {...box('price_currency')} />}
                </div>
            </section>
            <label className="ask-driver">
                <input type="checkbox" checked={form.ask_driver} onChange={(e) => setForm({ ...form, ask_driver: e.target.checked })} />
                <span><strong>Ask the driver to accept each trip</strong> After you approve a day, the driver sees it and can still say no.</span>
            </label>
            {saved?.id && <p className="trip-note">Changes count for days that are not planned yet. Trips you already have stay as they are.</p>}
            <p role="status">{message}</p>
            <button className="profile-save" type="submit" disabled={isSaving}>{isSaving ? 'Saving...' : 'Save regular trip'}</button>
        </form>
    );
}

// /regular/new, /regular/new?trip=3 to repeat a trip, and /regular/2/edit
function RegularFormPage({ isOwner, onLogout }) {
    const { regularId } = useParams();
    const [asked] = useSearchParams();
    const tripId = asked.get('trip');
    const days = asked.get('days'); // like 0,3 from the agent, for Monday and Thursday
    const [loaded, setLoaded] = useState(null);
    const [message, setMessage] = useState('Loading...');
    useEffect(() => {
        const kinds = ['vehicles', 'clients', 'drivers'];
        Promise.all([regularId ? getRegularTrip(regularId) : tripId ? getRegularFrom(tripId) : null, getCountries(), ...kinds.map(getRecords)])
            .then(([saved, countries, vehicles, clients, drivers]) => {
                const chosen = (days || '').split(',').filter((day) => /^[0-6]$/.test(day)).map(Number);
                setLoaded({ saved: saved && { ...saved.data, ...(!regularId && chosen.length > 0 && { weekdays: chosen }) }, choices: {
                    vehicles: vehicles.data, clients: clients.data, drivers: drivers.data.drivers,
                    currencies: [...new Set(countries.data.map(({ currency }) => currency).filter(Boolean))].sort(),
                } });
                setMessage('');
            }).catch((error) => {
                if (error.response?.status === 401) onLogout();
                else setMessage(error.response?.status === 404 ? 'We could not find this trip.' : 'We could not load this page. Please refresh it to try again.');
            });
    }, [regularId, tripId, days, onLogout]);
    return (
        <div className="trips-page">
            <Link className="back-link" to="/regular">Back to regular trips</Link>
            <h1 className="info-title">{regularId ? 'EDIT REGULAR TRIP' : 'ADD A REGULAR TRIP'}</h1>
            <p role="status">{message}</p>
            {loaded && tripId && !regularId && <p>Filled in from trip {tripId}. Choose the days and check the rest.</p>}
            {loaded && <RegularForm {...loaded} isOwner={isOwner} onLogout={onLogout} />}
        </div>
    );
}

export default RegularFormPage;
