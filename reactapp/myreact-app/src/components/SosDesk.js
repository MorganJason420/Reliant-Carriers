import { useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { answerSos, saveSosPhone } from '../api';
import { formatTime } from '../tripText';
import { SendButtons } from './SendButtons';

const callLink = (phone) => `tel:${phone.replace(/[^+\d]/g, '')}`;
const agoOf = (now, time) => {
    const minutes = Math.max(Math.round((new Date(now) - new Date(time)) / 60000), 0);
    return minutes < 60 ? `${minutes} min ago` : `${Math.floor(minutes / 60)}h ${minutes % 60}m ago`;
};

function Alert({ alert, now, isBusy, onAnswer }) {
    const [outcome, setOutcome] = useState('');
    const { where, partner } = alert;
    return (
        <li className="trip-section sos-alert">
            <div className="record-title">
                <h2>{alert.name}{alert.kind && `: ${alert.kind}`}</h2>
                <span className={`chip ${alert.taken_by ? 'planned' : 'late'}`}>{alert.taken_by ? `${alert.taken_by} is helping` : 'Nobody has answered'}</span>
            </div>
            <p><strong>Pressed {agoOf(now, alert.raised_at)}</strong>, {formatTime(alert.raised_at)}.{alert.sent_at && ` The phone had no signal, so it only arrived ${formatTime(alert.sent_at)}.`}</p>
            {alert.note && <blockquote className="site-note">{alert.note}</blockquote>}
            {alert.safe_at && <p className="sos-warning"><strong>They pressed &quot;I am safe&quot; {agoOf(now, alert.safe_at)}.</strong> Someone could have forced them. Hear their voice before you close this.</p>}
            <div className="form-buttons">
                {!alert.taken_by && <button type="button" className="sos-confirm" disabled={isBusy} onClick={() => onAnswer(alert.id, { action: 'take' })}>I will help</button>}
                {alert.phone && <a className="profile-save button-link" href={callLink(alert.phone)}>Call {alert.phone}</a>}
                {partner?.phone && <a className="plain-button button-link" href={callLink(partner.phone)}>Call {partner.name}, on the same trip</a>}
                {alert.taken_by && <button type="button" className="plain-button" disabled={isBusy} onClick={() => onAnswer(alert.id, { action: 'take' })}>Take over</button>}
            </div>
            {!alert.phone && <p>There is no phone number on this driver&apos;s profile.</p>}
            <p className="trip-note">In danger, a ringing phone can make it worse. If they said they are being robbed, call the police first.</p>
            <dl className="trip-facts">
                <div><dt>Where</dt><dd>{where ? <>{where.place ? `Near ${where.place}` : 'No town near'}<br />{where.lat}, {where.lng}</> : 'Not known'}</dd></div>
                <div><dt>Place from</dt><dd>{!where ? 'No record' : where.is_from_alert ? `The phone, ${agoOf(now, where.at)}` : `The last trip record, ${agoOf(now, where.at)}. The phone gave no place.`}</dd></div>
                <div><dt>Truck</dt><dd>{alert.truck || 'Not known'}</dd></div>
                <div><dt>Cargo</dt><dd>{alert.cargo.join(', ') || 'Not known'}</dd></div>
            </dl>
            {alert.trip && <p><Link className="back-link" to={`/trips/${alert.trip}`}>Open trip {alert.trip}</Link></p>}
            <h3>Emergency numbers there</h3>
            <ul className="sos-numbers">
                {alert.numbers.map(({ code, country, police, ambulance }) => <li key={code}><strong>{country}</strong> Police {police || 'not confirmed'}, ambulance {ambulance || 'not confirmed'}</li>)}
            </ul>
            <p className="trip-note">Short numbers like these only work inside that country. From abroad, call someone who is there.</p>
            <details>
                <summary>What to tell the police</summary>
                <p className="offer invoice-notes">{alert.words}</p>
                <SendButtons message={alert.words} subject={`Emergency: ${alert.name}`} />
            </details>
            <form className="sos-note" onSubmit={(e) => { e.preventDefault(); onAnswer(alert.id, { action: 'close', outcome: outcome.trim() }); }}>
                <label htmlFor={`outcome-${alert.id}`}>Once they are safe, how did it end?</label>
                <input id={`outcome-${alert.id}`} maxLength={500} value={outcome} onChange={(e) => setOutcome(e.target.value)} />
                <button type="submit" className="plain-button" disabled={isBusy || !outcome.trim()}>Close this alert</button>
            </form>
        </li>
    );
}

function OfficePhone({ phone, isBusy, onSave }) {
    const [typed, setTyped] = useState(phone);
    return (
        <section className="trip-section">
            <h2>YOUR EMERGENCY PHONE NUMBER</h2>
            {!phone && <p><strong>Drivers cannot call you from their SOS page yet.</strong> Add a number that someone answers day and night.</p>}
            <form className="sos-note" onSubmit={(e) => { e.preventDefault(); onSave(typed.trim()); }}>
                <label htmlFor="sos-phone">Number with country code</label>
                <input id="sos-phone" type="tel" maxLength={20} placeholder="+254 711 000 111" value={typed} onChange={(e) => setTyped(e.target.value)} />
                <button type="submit" className="plain-button" disabled={isBusy || typed.trim() === phone}>Save number</button>
            </form>
        </section>
    );
}

// For owners and dispatchers. sos comes from useLive in App.js, like the alarm above every page.
function SosDesk({ sos, onLogout }) {
    const { data, reload, message: loading } = sos;
    const [message, setMessage] = useState('');
    const [isBusy, setIsBusy] = useState(false);
    const [permission, setPermission] = useState(window.Notification?.permission);
    const run = async (ask, done) => {
        setIsBusy(true);
        setMessage('');
        try {
            await ask();
            await reload();
            setMessage(done);
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage(error.response?.data?.detail || error.response?.data?.phone?.[0] || 'That did not work. Please try again.');
        } finally {
            setIsBusy(false);
        }
    };
    return (
        <div className="trips-page">
            <header className="page-head">
                <div><h1 className="info-title">SOS ALERTS</h1><p>Drivers who asked for help. An alert stays on every page until someone answers it.</p></div>
                {permission === 'default' && <button type="button" className="plain-button" onClick={async () => setPermission(await Notification.requestPermission())}>Show alerts over other windows</button>}
            </header>
            <p role="status">{message || loading}</p>
            {data?.open && (
                <>
                    {data.open.length === 0 && <section className="trip-section"><p>Nobody needs help right now.</p></section>}
                    <ul className="suggestions">{data.open.map((alert) => (
                        <Alert key={alert.id} alert={alert} now={data.now} isBusy={isBusy} onAnswer={(id, answer) => run(() => answerSos(id, answer), answer.action === 'take' ? 'The driver can see that you are helping.' : 'The alert is closed.')} />
                    ))}</ul>
                    <OfficePhone key={data.phone} phone={data.phone} isBusy={isBusy} onSave={(phone) => run(() => saveSosPhone(phone), 'Saved. Drivers see it on their SOS page.')} />
                    {data.past.length > 0 && (
                        <section className="trip-section">
                            <h2>EARLIER ALERTS</h2>
                            <ul className="money-list">
                                {data.past.map((one) => (
                                    <li key={one.id}><span><strong>{one.name}{one.kind && `: ${one.kind}`}</strong><small>{formatTime(one.raised_at)}{one.place && `, near ${one.place}`}. {one.outcome} Closed by {one.closed_by || 'someone who left'}, {formatTime(one.closed_at)}.</small></span></li>
                                ))}
                            </ul>
                        </section>
                    )}
                    <p className="trip-note">Alerts only show while Reliant Carriers is open on a screen. Keep it open where someone can hear it, day and night.</p>
                </>
            )}
        </div>
    );
}

export default SosDesk;
