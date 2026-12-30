import { useCallback, useState } from 'react';
import { getFuel } from '../api';
import { keepAndSend, useWaiting } from '../outbox';
import { formatMoney, formatTime } from '../tripText';
import { useLive } from '../useLive';
import { useWhenSent } from '../useSaved';
import { whereAmI } from '../whereAmI';
import { AddReceipt, FuelChecks, PhotoButton, Receipts } from './FuelProof';
import FuelStop, { currentStop, endStop, stopDetails } from './FuelStop';
import WaitingList from './WaitingList';

const emptyForm = { volume: '', odometer: '', cost: '', receipt_number: '', full_tank: true };

function FuelForm({ fuel, onSaved, onLogout, tripId }) {
    const { units, currencies, last_odometer: lastOdometer } = fuel;
    const [form, setForm] = useState({ ...emptyForm, currency: fuel.currency || '' });
    const [photo, setPhoto] = useState('');
    const [stop, setStop] = useState(() => currentStop(tripId));
    const [errors, setErrors] = useState({});
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);

    const handleChange = ({ target }) => {
        setForm({ ...form, [target.name]: target.type === 'checkbox' ? target.checked : target.value });
        setMessage('');
    };

    const handleSubmit = async (e) => {
        e.preventDefault();
        const at = Date.now(); // finding the place takes a moment
        setErrors({});
        setMessage('Saving...');
        setIsSaving(true);
        try {
            const { receipt_number: number, ...typed } = form;
            const details = { ...typed, ...(number.trim() && { receipt_number: number.trim() }), ...stopDetails(tripId, at), ...await whereAmI() };
            let isSent, isPhotoLost = false;
            try {
                isSent = await keepAndSend('fuel', tripId, { ...details, ...(photo && { receipt: photo }) }, at);
            } catch (error) {
                if (error.response || !photo) throw error;
                isPhotoLost = true; // this phone has no room for it, and the fuel matters more
                isSent = await keepAndSend('fuel', tripId, details, at);
            }
            if (isSent) await onSaved();
            setForm({ ...emptyForm, currency: form.currency });
            setPhoto('');
            endStop();
            setStop(null);
            setMessage(`${isSent ? 'Your fill-up has been saved.' : 'No signal. Your fill-up is kept on your phone and sent when the signal returns.'}${isPhotoLost ? ' There was no room for the photo, so please add the receipt later.' : ''}`);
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
        <>
        <FuelStop tripId={tripId} stop={stop} onChange={setStop} />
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
            <div>
                <label htmlFor="fuel-receipt_number">Receipt number (if it has one)</label>
                <input type="text" maxLength={40} {...box('receipt_number')} required={false} />
                {errorFor('receipt_number')}
            </div>
            <div className="fuel-full receipt-choice">
                {photo && <img src={photo} alt="Your receipt" />}
                <PhotoButton id="fuel-receipt" label={photo ? 'Take it again' : 'Photo of the receipt'} disabled={isSaving} onPhoto={(taken) => { setPhoto(taken); setMessage(''); }} onProblem={setMessage} />
                {photo ? <button className="plain-button" type="button" onClick={() => setPhoto('')}>Remove</button> : <small>Check that the amount and the total can be read.</small>}
                {errorFor('receipt')}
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
        </>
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
    const getData = useCallback(() => getFuel(tripId), [tripId]);
    const { data, message, reload } = useLive(getData, onLogout, 'We could not load the fuel for this trip. Please check your connection.', true, `fuel-${tripId}`);
    const fuel = data?.fill_ups ? data : null;
    const waiting = useWaiting('fuel', tripId);
    useWhenSent(waiting.length, false, reload);

    return (
        <section className="trip-section">
            <h2>Fuel</h2>
            {message && <p role="status">{message === 'Loading...' ? 'Loading fuel...' : message}</p>}
            <WaitingList items={waiting} text={({ volume, cost, currency }) => `${volume} ${fuel?.units.volume || ''} for ${formatMoney(cost, currency)}`} />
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
                                        {fillUp.sent_at && ', sent later'}
                                        {fillUp.added_by && ` (${fillUp.added_by})`}
                                        {fillUp.checks && (
                                            <>
                                                <FuelChecks fillUp={fillUp} />
                                                <div className="fuel-buttons">
                                                    <Receipts ids={fillUp.receipts} />
                                                    {fillUp.can_add_receipt && <AddReceipt fillUp={fillUp} onAdded={reload} onLogout={onLogout} />}
                                                </div>
                                            </>
                                        )}
                                    </li>
                                ))}
                            </ul>
                        </>
                    )}
                    {fuel.can_add && <FuelForm fuel={fuel} tripId={tripId} onSaved={reload} onLogout={onLogout} />}
                    {!fuel.has_truck && <p>Fuel can be added once this trip has a truck.</p>}
                </>
            )}
        </section>
    );
}

export default FuelLog;
