import { useEffect, useRef } from 'react';
import { Link } from 'react-router-dom';
import { changeSos } from '../api';
import { useOutbox } from '../outbox';
import { whereAmI } from '../whereAmI';

const CHECK_EVERY = 15 * 1000;
const PLACE_EVERY = 30 * 1000;

// Two short tones. Browsers only allow sound after someone has clicked on the page, so it can stay silent.
function beep() {
    try {
        const audio = new (window.AudioContext || window.webkitAudioContext)();
        [0, 0.35].forEach((start) => {
            const tone = audio.createOscillator();
            const volume = audio.createGain();
            tone.frequency.value = 880;
            volume.gain.value = 0.2;
            tone.connect(volume).connect(audio.destination);
            tone.start(audio.currentTime + start);
            tone.stop(audio.currentTime + start + 0.22);
        });
        setTimeout(() => audio.close(), 1500);
    } catch { /* no sound here: the red line is still on every page */ }
}

function tell(alert) {
    try {
        if (window.Notification?.permission === 'granted') {
            new Notification(`SOS: ${alert.name} needs help`, { body: alert.where?.place ? `Near ${alert.where.place}` : '', tag: `sos-${alert.id}`, requireInteraction: true });
        }
    } catch { /* some phones do not allow this from a page */ }
}

// Above every page of the office, until someone answers. sos comes from useLive in App.js.
export function SosAlarm({ sos }) {
    const { data, reload } = sos;
    const open = data?.open || [];
    const unanswered = open.filter((alert) => !alert.taken_by);
    const told = useRef(new Set());
    useEffect(() => {
        const timer = setInterval(reload, CHECK_EVERY);
        return () => clearInterval(timer);
    }, [reload]);
    // Runs with every answer from Django, so it sounds again until someone takes it
    useEffect(() => {
        const calls = (data?.open || []).filter((alert) => !alert.taken_by);
        if (calls.length === 0) return;
        beep();
        calls.filter(({ id }) => !told.current.has(id)).forEach((alert) => { told.current.add(alert.id); tell(alert); });
    }, [data]);

    if (open.length === 0) return null;
    const first = unanswered[0] || open[0];
    return (
        <div className={`sos-line ${unanswered.length > 0 ? 'loud' : ''}`} role="alert">
            <strong>SOS: {first.name} {first.taken_by ? `is being helped by ${first.taken_by}` : 'needs help'}</strong>
            {first.where?.place && <span>Near {first.where.place}</span>}
            {open.length > 1 && <span>{open.length} open alerts</span>}
            <Link to="/sos">{first.taken_by ? 'Open' : 'Answer now'}</Link>
        </div>
    );
}

// Above every page of a driver. While an alert is open it also sends where they are.
export function SosButton({ sos }) {
    const alertId = sos.data?.alert?.id;
    const isWaiting = useOutbox().some((item) => item.type === 'sos' && !item.problem);
    useEffect(() => {
        if (!alertId) return undefined;
        const send = () => whereAmI().then((place) => place.lat !== undefined && changeSos(alertId, place)).catch(() => {}); // the next one may work
        send();
        const timer = setInterval(send, PLACE_EVERY);
        return () => clearInterval(timer);
    }, [alertId]);
    return <Link className="sos-link" to="/sos" aria-label={isWaiting ? 'SOS, not sent yet' : alertId ? 'SOS, alert sent' : 'SOS, get help'}>{isWaiting ? 'NOT SENT' : alertId ? 'SOS ON' : 'SOS'}</Link>;
}
