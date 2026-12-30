import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { getRegularTrips, restoreRegularDay, saveRegularTrip, skipRegularDay } from '../api';
import { formatDate, formatMoney, statuses } from '../tripText';

export const weekdays = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

// "Every Monday and Thursday", "Every 2 weeks on Friday"
export function rhythm({ weekdays: chosen, every_weeks: weeks }) {
    const names = chosen.length === 7 ? ['day'] : chosen.map((day) => weekdays[day]);
    const list = names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}` : names[0];
    return weeks > 1 ? `Every ${weeks} weeks on ${chosen.length === 7 ? 'every day' : list}` : `Every ${list}`;
}

// Times are on the clock in each town, wherever this computer is
const clock = (time) => time.slice(11, 16);
const dayName = (day) => weekdays[(new Date(`${day}T00:00:00Z`).getUTCDay() + 6) % 7].slice(0, 3);

function Day({ one, regular, isBusy, onSkip, onRestore }) {
    const { state } = one;
    const label = state === 'waiting' ? (one.is_preparing ? 'To decide' : 'Later') : state === 'skipped' ? 'Skipped' : statuses[state];
    return (
        <li>
            <span>
                <strong>{dayName(one.day)}, {formatDate(one.day)}</strong>
                <small>{[`${clock(one.pickup_time)} pickup`, one.driver, one.truck].filter(Boolean).join(', ')}</small>
            </span>
            <span className={`chip ${{ waiting: one.is_preparing ? 'in_progress' : '', cancelled: 'late' }[state] ?? state}`}>{label}</span>
            <span className="day-buttons">
                {one.trip && <Link className="back-link" to={`/trips/${one.trip}`}>Open trip {one.trip}</Link>}
                {state === 'waiting' && <Link className="back-link" to={`/trips/new?regular=${regular.id}&day=${one.day}`} aria-label={`Plan ${formatDate(one.day)} yourself`}>Plan it</Link>}
                {state === 'waiting' && <button className="plain-button" type="button" disabled={isBusy} aria-label={`Skip ${formatDate(one.day)}`} onClick={onSkip}>Skip</button>}
                {['skipped', 'cancelled'].includes(state) && <button className="plain-button" type="button" disabled={isBusy} aria-label={`Bring back ${formatDate(one.day)}`} onClick={onRestore}>Bring back</button>}
            </span>
        </li>
    );
}

function RegularCard({ regular, onChanged, onLogout }) {
    const [isBusy, setIsBusy] = useState(false);
    const [problem, setProblem] = useState('');
    const run = async (action) => {
        setIsBusy(true);
        setProblem('');
        try {
            await action();
        } catch (error) {
            if (error.response?.status === 401) { onLogout(); return; }
            setProblem(error.response?.data?.detail || 'That was not saved. Please try again.');
        }
        await onChanged(); // also after a problem, because someone else may have decided
        setIsBusy(false);
    };
    const facts = [
        ['Client', regular.client_name || 'Not set'],
        ['Pickup', regular.pickup_clock.slice(0, 5)],
        ['Drop-off', `${regular.drop_off_clock.slice(0, 5)}${regular.drop_off_days ? `, ${regular.drop_off_days} ${regular.drop_off_days === 1 ? 'day' : 'days'} later` : ', same day'}`],
        ['Cargo', regular.cargo ? `${regular.quantity.toLocaleString()} x ${regular.cargo}` : 'Not set'],
        ['Usual driver', regular.driver_name || 'Whoever fits best'], ['Usual truck', regular.truck_name || 'Whichever fits best'],
        ...(regular.price != null ? [['Price each trip', formatMoney(regular.price, regular.price_currency)]] : []),
    ];
    return (
        <li className="trip-section suggestion">
            <h2><span>{regular.pickup.name} to {regular.drop_off.name}</span>{regular.is_paused && <span className="chip">Paused</span>}</h2>
            <p className="trip-note">{rhythm(regular)}{regular.ends_on && `, until ${formatDate(regular.ends_on)}`}</p>
            <dl className="trip-facts">{facts.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
            {regular.days.length > 0 && (
                <ul className="regular-days" aria-label="Next days">
                    {regular.days.map((one) => (
                        <Day
                            key={one.day} one={one} regular={regular} isBusy={isBusy}
                            onSkip={() => run(() => skipRegularDay(regular.id, one.day))} onRestore={() => run(() => restoreRegularDay(regular.id, one.day))}
                        />
                    ))}
                </ul>
            )}
            {!regular.is_paused && regular.days.length === 0 && <p>No days are coming up. Check the first and last day.</p>}
            <div className="form-buttons">
                <Link className="plain-button button-link" to={`/regular/${regular.id}/edit`}>Edit</Link>
                <button className="plain-button" type="button" disabled={isBusy} onClick={() => run(() => saveRegularTrip(regular.id, { is_paused: !regular.is_paused }))}>{regular.is_paused ? 'Start again' : 'Pause'}</button>
            </div>
            <p role="alert" className="after-form">{problem}</p>
        </li>
    );
}

// Trips that repeat every week (see regular.py). The agent prepares each one, and people decide.
function RegularPage({ onLogout }) {
    const [trips, setTrips] = useState(null);
    const [failed, setFailed] = useState(false);
    const load = useCallback(() => getRegularTrips().then(({ data }) => { setTrips(data); setFailed(false); }).catch((error) => {
        if (error.response?.status === 401) onLogout();
        else setFailed(true);
    }), [onLogout]);
    useEffect(() => { load(); }, [load]);

    return (
        <div className="trips-page">
            <header className="page-head">
                <div>
                    <h1 className="info-title">Regular trips</h1>
                    <p>Set a weekly trip once. The agent finds a free, rested driver and a truck for each day, and you decide.</p>
                </div>
                <Link className="profile-save button-link" to="/regular/new">Add a regular trip</Link>
            </header>
            <p role="status">{failed ? 'We could not load your regular trips. Please refresh the page to try again.' : !trips && 'Loading regular trips...'}</p>
            {trips?.length === 0 && <section className="trip-section"><p>You have no regular trips yet. Add one here, or open a trip and choose "Repeat this trip".</p></section>}
            {trips?.length > 0 && <ul className="suggestions">{trips.map((one) => <RegularCard key={one.id} regular={one} onChanged={load} onLogout={onLogout} />)}</ul>}
            {trips?.length > 0 && <p className="trip-note">Days marked "To decide" are waiting on the <Link className="back-link" to="/agent">Agent</Link> page. Nothing is planned until someone approves it.</p>}
        </div>
    );
}

export default RegularPage;
