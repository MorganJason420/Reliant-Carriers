import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { changeSos } from '../api';
import { addToItem, keepAndSend, removeItem, sendAll, useOutbox } from '../outbox';
import { formatTime } from '../tripText';
import { whereAmI } from '../whereAmI';

const HOLD = 1500; // milliseconds, so a pocket does not send it
const CHECK_EVERY = 10 * 1000;
const RETRY_EVERY = 5 * 1000;
const NO_ANSWER = 3 * 60 * 1000;

// Works without internet, because calls and texts do not need it
export function CallButtons({ numbers }) {
    if (!numbers?.length) {
        return <div className="sos-calls"><a className="sos-call" href="tel:112"><strong>112</strong><span>Emergency number on most mobile phones</span></a></div>;
    }
    const known = numbers.filter(({ police, ambulance }) => police || ambulance);
    return (
        <>
            {known.map(({ code, country, police, ambulance }) => (
                <div key={code}>
                    <h3>{country}</h3>
                    <div className="sos-calls">
                        {police && <a className="sos-call" href={`tel:${police}`}><strong>{police}</strong><span>{police === ambulance ? 'Police and ambulance' : 'Police'}</span></a>}
                        {ambulance && ambulance !== police && <a className="sos-call" href={`tel:${ambulance}`}><strong>{ambulance}</strong><span>Ambulance</span></a>}
                    </div>
                    {(!police || !ambulance) && <p className="trip-note">We could not confirm the number for {police ? 'an ambulance' : 'the police'} here. Ask on this one.</p>}
                </div>
            ))}
            {known.length < numbers.length && (
                <div>
                    <h3>{numbers.filter((one) => !known.includes(one)).map(({ country }) => country).join(', ')}</h3>
                    <div className="sos-calls"><a className="sos-call" href="tel:112"><strong>112</strong><span>Try this one</span></a></div>
                    <p className="trip-note">We could not confirm the local number. Most mobile phones connect 112 to emergency services. If it does not work, ask someone near you.</p>
                </div>
            )}
        </>
    );
}

// Hold it, or tap it and confirm, for anyone who cannot hold
function HoldButton({ onSend }) {
    const [isHolding, setIsHolding] = useState(false);
    const [asks, setAsks] = useState(false);
    const timer = useRef(null);
    useEffect(() => () => clearTimeout(timer.current), []);
    const start = () => {
        if (timer.current) return; // a key that is held down repeats
        setIsHolding(true);
        timer.current = setTimeout(() => { timer.current = null; setIsHolding(false); onSend(); }, HOLD);
    };
    const stop = () => {
        if (!timer.current) return;
        clearTimeout(timer.current);
        timer.current = null;
        setIsHolding(false);
        setAsks(true);
    };
    const isKey = (e) => e.key === ' ' || e.key === 'Enter';
    return (
        <>
            <button
                type="button" className={`sos-hold ${isHolding ? 'holding' : ''}`}
                onPointerDown={start} onPointerUp={stop} onPointerLeave={stop} onPointerCancel={stop} onContextMenu={(e) => e.preventDefault()}
                onKeyDown={(e) => isKey(e) && start()} onKeyUp={(e) => isKey(e) && stop()} onBlur={stop}
                onClick={() => !timer.current && setAsks(true)}
            >
                <strong>SOS</strong><span>{isHolding ? 'Keep holding' : 'Hold to alert your office'}</span>
            </button>
            {asks && <div className="form-buttons"><button type="button" className="sos-confirm" onClick={onSend}>Send the alert now</button><button type="button" className="plain-button" onClick={() => setAsks(false)}>Cancel</button></div>}
        </>
    );
}

function Sent({ sos, isBusy, onChange }) {
    const { alert, now, kinds } = sos;
    const [note, setNote] = useState(alert.note);
    const isSlow = !alert.taken_by && new Date(now) - new Date(alert.raised_at) > NO_ANSWER;
    return (
        <section className="trip-section sos-sent">
            <h2>ALERT SENT {formatTime(alert.raised_at)}</h2>
            <p role="status" className="sos-state">{alert.taken_by ? `${alert.taken_by} is helping you, since ${formatTime(alert.taken_at)}.` : 'Your office can see it. Nobody has answered yet.'}</p>
            {isSlow && <p className="sos-warning"><strong>Do not wait for the office. Call for help yourself.</strong></p>}
            <p className="trip-note">{alert.located_at ? `Your office knows where you were at ${formatTime(alert.located_at)}${alert.place && `, near ${alert.place}`}.` : 'Your phone has not given a place yet.'} It is sent again while this app is open on your screen.</p>
            <h3>What is happening?</h3>
            <div className="sos-kinds" role="group" aria-label="What is happening?">
                {kinds.map(([value, label]) => <button key={value} type="button" className="plain-button" aria-pressed={alert.kind === value} disabled={isBusy} onClick={() => onChange({ kind: value })}>{label}</button>)}
            </div>
            {alert.kind === 'breakdown' && <p>Safe for now? <Link className="back-link" to="/maintenance">Say what is wrong with the truck</Link>, so nobody drives it before it is repaired. Your alert stays on.</p>}
            <form className="sos-note" onSubmit={(e) => { e.preventDefault(); onChange({ note: note.trim() }); }}>
                <label htmlFor="sos-note">Anything else, if you can</label>
                <input id="sos-note" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
                <button type="submit" className="plain-button" disabled={isBusy || note.trim() === alert.note}>Send</button>
            </form>
            {alert.safe_at ? (
                <p>You said you are safe at {formatTime(alert.safe_at)}. Your office will contact you before it closes the alert. <button type="button" className="plain-button" disabled={isBusy} onClick={() => onChange({ is_safe: false })}>I still need help</button></p>
            ) : <button type="button" className="profile-save" disabled={isBusy} onClick={() => onChange({ is_safe: true })}>I am safe, or I pressed it by mistake</button>}
        </section>
    );
}

// For drivers. sos comes from useLive in App.js, which also keeps the numbers on the phone.
function SosPage({ sos, onLogout }) {
    const { data, reload } = sos;
    const waiting = useOutbox().find((item) => item.type === 'sos' && !item.problem);
    const [place, setPlace] = useState({});
    const [message, setMessage] = useState('');
    const [isBusy, setIsBusy] = useState(false);
    const alert = data?.alert;
    const others = data?.numbers?.slice(1) || [];
    const before = useRef(null);

    // Finding the place takes a while, so it starts before anyone presses
    useEffect(() => {
        let isOn = true;
        whereAmI().then((found) => { if (isOn) setPlace(found); });
        return () => { isOn = false; };
    }, []);
    useEffect(() => {
        const timer = setInterval(reload, CHECK_EVERY);
        return () => clearInterval(timer);
    }, [reload]);

    // An alert that waits: add the place once it is known, and keep trying
    const waitingId = waiting?.id;
    const hasPlace = waiting?.data.lat !== undefined;
    useEffect(() => { if (waitingId && !hasPlace && place.lat !== undefined) addToItem(waitingId, place); }, [waitingId, hasPlace, place]);
    useEffect(() => {
        if (!waitingId) return undefined;
        const timer = setInterval(() => sendAll().catch(onLogout), RETRY_EVERY);
        return () => { clearInterval(timer); reload(); };
    }, [waitingId, onLogout, reload]);

    const alertId = alert?.id;
    useEffect(() => {
        if (before.current && data && !alertId) setMessage('Your office has closed the alert. Send a new one if you need help.');
        before.current = alertId;
    }, [alertId, data]);

    const send = async () => {
        setMessage('');
        try {
            await keepAndSend('sos', null, place, Date.now());
            await reload();
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage('Your office did not get the alert. Call for help yourself.');
        }
    };
    const change = async (details) => {
        setIsBusy(true);
        setMessage('');
        try {
            await changeSos(alert.id, details);
            await reload();
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage(error.response?.data?.detail || 'That was not sent. Your alert is still on. Please try again.');
        } finally {
            setIsBusy(false);
        }
    };

    const where = place.lat === undefined ? '' : ` I am at ${place.lat.toFixed(5)}, ${place.lng.toFixed(5)}.`;
    const text = `SOS. I need help.${data?.name ? ` This is ${data.name}` : ''}${data?.truck ? `, truck ${data.truck}` : ''}.${where}`;
    const phone = data?.office_phone?.replace(/[^+\d]/g, '');

    return (
        <div className="trips-page sos-page">
            <header className="page-head"><div><h1 className="info-title">SOS</h1><p>In danger? Call first. The app cannot call for you.</p></div></header>
            <p role="alert">{message}</p>
            <div className="dash-pair">
                <section className="trip-section">
                    <h2>1. CALL FOR HELP</h2>
                    <CallButtons numbers={data?.numbers?.slice(0, 1)} />
                    {others.length > 0 && <p className="trip-note">Near a border? Numbers for {others.map(({ country }) => country).join(', ')} are below.</p>}
                </section>
                {!waiting && !alert && (
                    <section className="trip-section">
                        <h2>2. TELL YOUR OFFICE</h2>
                        <HoldButton onSend={send} />
                        <p className="trip-note">Your office sees your name, truck, cargo and place. Your phone makes no sound.</p>
                    </section>
                )}
                {waiting && (
                    <section className="trip-section sos-unsent" role="alert">
                        <h2>NOT SENT YET</h2>
                        <p><strong>There is no signal, so your office does not know yet.</strong> The phone tries again every few seconds while this app is open. Call or text if you can.</p>
                        <button type="button" className="plain-button" onClick={() => removeItem(waiting.id)}>I do not need help any more</button>
                    </section>
                )}
                {!waiting && alert && <Sent key={alert.id} sos={data} isBusy={isBusy} onChange={change} />}
            </div>
            {data?.is_demo && <p className="sos-warning"><strong>This is a demo.</strong> Only the made-up office sees this alert. The phone numbers are real, so please do not call them to test.</p>}
            <section className="trip-section">
                <h2>CALL OR TEXT WITHOUT INTERNET</h2>
                <div className="form-buttons">
                    {phone && <a className="profile-save button-link" href={`tel:${phone}`}>Call your office</a>}
                    <a className="plain-button button-link" href={`sms:${phone || ''}?&body=${encodeURIComponent(text)}`}>{phone ? 'Text your office' : 'Text someone you trust'}</a>
                </div>
                <p className="trip-note">The text is written for you{where && ', with your place'}. {!phone && 'Your office has not added a phone number for emergencies yet.'}</p>
            </section>
            {others.length > 0 && <section className="trip-section"><h2>OTHER COUNTRIES ON THIS TRIP</h2><CallButtons numbers={others} /></section>}
            {data?.sources && <p className="trip-note">Numbers checked {data.checked} against {data.sources.map(({ name, url }, i) => <span key={url}>{i > 0 && ', '}<a className="back-link" href={url} target="_blank" rel="noopener noreferrer">{name}</a></span>)}. Tell us if one is wrong.</p>}
        </div>
    );
}

export default SosPage;
