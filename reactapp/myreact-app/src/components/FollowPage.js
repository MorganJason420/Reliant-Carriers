import { useCallback, useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';
import '../components.css';
import { followTrip } from '../api';
import { stepNames } from '../stepText';
import { formatTime } from '../tripText';
import Expected from './Expected';
import { Signature } from './SignaturePad';
import { Road } from './TruckParts';

const REFRESH_EVERY = 60 * 1000;

function stateOf(trip) {
    if (trip.delivery) return ['completed', 'Delivered'];
    if (trip.status === 'cancelled') return ['', 'Cancelled'];
    if (trip.status === 'completed') return ['completed', 'Completed'];
    if (trip.expected?.state === 'arrived') return ['completed', 'At the drop-off'];
    if (trip.is_late) return ['late', trip.status === 'planned' ? 'Not started yet' : 'Running late'];
    return trip.status === 'planned' ? ['planned', 'Planned'] : ['in_progress', 'On the way'];
}

function Trip({ trip }) {
    const [kind, text] = stateOf(trip);
    const from = trip.pickup || 'Pickup';
    const to = trip.drop_off || 'Drop-off';
    return (
        <>
            <header className="page-head">
                <div>
                    <h1 className="info-title">{from} to {to}</h1>
                    <p>{trip.company}, trip {trip.trip} <span className={`chip ${kind}`}>{text}</span></p>
                </div>
            </header>
            <section className="board follow-road">
                <Road from={from} to={to} progress={trip.progress} isMoving={kind === 'in_progress' && trip.progress > 0} />
                {trip.last_seen && <p>Last recorded near <strong>{trip.last_seen.place}</strong> on {formatTime(trip.last_seen.at)}.</p>}
            </section>
            {trip.expected && <section className="trip-section"><Expected expected={trip.expected} now={trip.now} planned={trip.drop_off_time} /></section>}
            <section className="trip-section">
                <h2>PLAN</h2>
                <dl className="trip-facts">
                    <div><dt>Pickup</dt><dd>{formatTime(trip.pickup_time)}</dd></div>
                    <div><dt>Drop-off</dt><dd>{formatTime(trip.drop_off_time)}</dd></div>
                    <div><dt>Truck</dt><dd>{trip.truck || 'Not set yet'}</dd></div>
                    <div><dt>Cargo</dt><dd>{trip.cargo.map((item) => `${item.quantity.toLocaleString()} x ${item.description}`).join(', ') || 'Not set'}</dd></div>
                </dl>
            </section>
            <section className="trip-section">
                <h2>STEPS</h2>
                {trip.steps.length === 0 ? <p>The driver has not recorded a step yet.</p> : (
                    <ul className="money-list">
                        {trip.steps.map((step) => (
                            <li key={step.kind}><span><strong>{stepNames[step.kind]}</strong><small>{formatTime(step.happened_at)}{step.place && `, near ${step.place}`}</small></span></li>
                        ))}
                    </ul>
                )}
            </section>
            {trip.delivery && (
                <section className="trip-section report">
                    <h2>Proof of delivery</h2>
                    <p>Received by <strong>{trip.delivery.receiver_name}</strong> on {formatTime(trip.delivery.happened_at)}.</p>
                    {trip.delivery.signature.length > 0
                        ? <Signature lines={trip.delivery.signature} label={`Signature of ${trip.delivery.receiver_name}`} /> : <p>They could not sign.</p>}
                </section>
            )}
            <p className="trip-note">Times are in your own time zone. This is what the driver last recorded, not live tracking. The page updates by itself every minute.</p>
        </>
    );
}

// /follow#code, for someone without an account. Refreshes by itself, like useLive but without a login.
function FollowPage() {
    const code = useLocation().hash.slice(1);
    const [trip, setTrip] = useState(null);
    const [message, setMessage] = useState('Loading your delivery...');

    const load = useCallback((isCurrent) => followTrip(code).then(({ data }) => {
        if (!isCurrent()) return;
        setTrip(data);
        setMessage('');
    }).catch((error) => {
        if (!isCurrent()) return;
        if (error.response?.status === 404) {
            setTrip(null); // switched off while the page was open
            setMessage(error.response.data.detail);
        } else setMessage('We could not load the latest news. Please check your connection.');
    }), [code]);

    useEffect(() => {
        let isOn = true;
        const isCurrent = () => isOn;
        load(isCurrent);
        const timer = setInterval(() => load(isCurrent), REFRESH_EVERY);
        return () => {
            isOn = false;
            clearInterval(timer);
        };
    }, [load]);

    return (
        <div className="trips-page">
            {!trip && <h1 className="info-title">FOLLOW A DELIVERY</h1>}
            <p role="status">{message}</p>
            {trip && <Trip trip={trip} />}
        </div>
    );
}

export default FollowPage;
