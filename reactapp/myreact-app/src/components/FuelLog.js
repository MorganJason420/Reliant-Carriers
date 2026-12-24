import { useEffect, useState } from 'react';
import { addFuel, getFuel } from '../api';
import { formatTime } from '../tripText';
import { whereAmI } from '../whereAmI';

const formatMoney = (cost, currency) =>
    new Intl.NumberFormat(undefined, { style: 'currency', currency, currencyDisplay: 'code' }).format(cost);

const emptyForm = { volume: '', odometer: '', cost: '', full_tank: true };

function FuelForm({ fuel, onSaved, onLogout, tripId }) {
    const { units, currencies, last_odometer: lastOdometer } = fuel;
    const [form, setForm] = useState({ ...emptyForm, currency: fuel.currency || '' });
    const [errors, setErrors] = useState({});
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);

    const handleChange = ({ target }) => {
        setForm({ ...form, [target.name]: target.type === 'checkbox' ? target.checked : target.value });
        setMessage('');
    };

    const handleSubmit = async (e) => {
        e.preventDefault();
        setErrors({});
        setMessage('Saving...');
        setIsSaving(true);
        try {
            const response = await addFuel(tripId, { ...form, ...await whereAmI() });
            onSaved(response.data);
            setForm({ ...emptyForm, currency: form.currency });
            setMessage('Your fill-up has been saved.');
        } catch (error) {
            const reasons = error.response?.status === 400 ? error.response.data : {};
            setErrors(reasons);
            if (error.response?.status === 401) onLogout();
            else if (reasons.detail) setMessage([].concat(reasons.detail).join(' '));
            else if (error.response?.status === 400) setMessage('Please check the details above.');
            else setMessage('We could not save your fill-up. Please try again.');
        } finally {
            setIsSaving(false);
        }
    };

    // Shared by every box, so each shows its own error underneath
    const box = (name) => ({
        id: `fuel-${name}`,
        name,
        value: form[name],
        onChange: handleChange,
        required: true,
        'aria-invalid': Boolean(errors[name]),
        'aria-describedby': errors[name] ? `fuel-${name}-error` : undefined,
    });
    const errorFor = (name) => errors[name] && (
        <p id={`fuel-${name}-error`} className="field-error">{[].concat(errors[name]).join(' ')}</p>
    );

    return (
        <form className="profile-form fuel-form" onSubmit={handleSubmit}>
            <div>
                <label htmlFor="fuel-volume">Fuel added ({units.volume})</label>
                <input type="number" min="0.01" step="0.01" inputMode="decimal" {...box('volume')} />
                {errorFor('volume')}
            </div>
            <div>
                <label htmlFor="fuel-odometer">Odometer ({units.distance})</label>
                <input
                    type="number" min="0" step="1" inputMode="numeric" {...box('odometer')}
                    placeholder={lastOdometer == null ? '' : `Last: ${lastOdometer.toLocaleString()}`}
                />
                {errorFor('odometer')}
            </div>
            <div>
                <label htmlFor="fuel-cost">Total cost</label>
                <input type="number" min="0" step="0.01" inputMode="decimal" {...box('cost')} />
                {errorFor('cost')}
            </div>
            <div>
                <label htmlFor="fuel-currency">Currency</label>
                <select {...box('currency')}>
                    <option value="" disabled>Choose one</option>
                    {currencies.map((currency) => <option key={currency}>{currency}</option>)}
                </select>
                {errorFor('currency')}
            </div>
            <label className="fuel-full">
                <input type="checkbox" name="full_tank" checked={form.full_tank} onChange={handleChange} />
                I filled the tank to the top
            </label>
            <button className="profile-save" type="submit" disabled={isSaving}>
                {isSaving ? 'Saving...' : 'Add fill-up'}
            </button>
            <p className="fuel-message" role="status">{message}</p>
        </form>
    );
}

function FuelTotals({ fuel }) {
    const { consumption, units } = fuel;
    return (
        <>
            <dl className="trip-facts">
                <div>
                    <dt>Fuel added</dt>
                    <dd>{fuel.total_volume.toLocaleString()} {units.volume}</dd>
                </div>
                <div>
                    <dt>Fuel cost</dt>
                    <dd>{fuel.total_costs.map(({ cost, currency }) => formatMoney(cost, currency)).join(' + ')}</dd>
                </div>
                <div>
                    <dt>Consumption</dt>
                    <dd>{consumption ? `${consumption.value} ${consumption.unit}` : 'Not known yet'}</dd>
                </div>
            </dl>
            <p className="trip-note">
                {consumption
                    ? `Measured over ${consumption.distance.toLocaleString()} ${units.distance}, from one full tank to another.`
                    : 'Consumption shows after the tank has been filled to the top twice.'}
            </p>
        </>
    );
}

function FuelLog({ tripId, onLogout }) {
    const [fuel, setFuel] = useState(null);
    const [message, setMessage] = useState('Loading fuel...');

    useEffect(() => {
        getFuel(tripId)
            .then((response) => {
                setFuel(response.data);
                setMessage('');
            })
            .catch((error) => {
                if (error.response?.status === 401) onLogout();
                else setMessage('We could not load the fuel for this trip. Please refresh the page to try again.');
            });
    }, [tripId, onLogout]);

    return (
        <section className="trip-section">
            <h2>FUEL</h2>
            {message && <p role="status">{message}</p>}
            {fuel && (
                <>
                    {fuel.fill_ups.length === 0 ? <p>No fuel has been added on this trip yet.</p> : (
                        <>
                            <FuelTotals fuel={fuel} />
                            <ul className="duty-list">
                                {fuel.fill_ups.map((fillUp) => (
                                    <li key={fillUp.id}>
                                        {formatTime(fillUp.filled_at)}: {fillUp.volume.toLocaleString()} {fuel.units.volume}
                                        {' '}for {formatMoney(fillUp.cost, fillUp.currency)}
                                        {fillUp.place && `, near ${fillUp.place}`}
                                        , at {fillUp.odometer.toLocaleString()} {fuel.units.distance}
                                        {!fillUp.full_tank && ', part fill'}
                                        {fillUp.added_by && ` (${fillUp.added_by})`}
                                    </li>
                                ))}
                            </ul>
                        </>
                    )}
                    {fuel.can_add && <FuelForm fuel={fuel} tripId={tripId} onSaved={setFuel} onLogout={onLogout} />}
                    {!fuel.has_truck && <p>Fuel can be added once this trip has a truck.</p>}
                </>
            )}
        </section>
    );
}

export default FuelLog;
