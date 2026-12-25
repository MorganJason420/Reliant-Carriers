import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { getSteps, saveRecord } from '../api';
import { formatMinutes } from '../dutyTime';
import { keepAndSend, useWaiting } from '../outbox';
import { stepNames, stopNames, waitingText } from '../stepText';
import { formatTime } from '../tripText';
import { useLive } from '../useLive';
import { whereAmI } from '../whereAmI';
import FormBox from './FormBox';
import SignaturePad from './SignaturePad';

// Turns orange once the free time agreed with the client is used up
function WaitingClock({ stop }) {
    const isOver = stop.over_minutes > 0;
    const isEarly = new Date(stop.counts_from) > new Date(stop.arrived_at) && stop.waited_minutes === 0;
    return (
        <div className={`waiting ${isOver ? 'over' : ''}`}>
            <span>Waiting at the {stopNames[stop.stop].toLowerCase()}</span>
            <strong>{formatMinutes(stop.waited_minutes)}</strong>
            <span>
                {isOver && `${formatMinutes(stop.over_minutes)} over the free time`}
                {!isOver && isEarly && `Early. The clock starts at ${formatTime(stop.counts_from)}`}
                {!isOver && !isEarly && `${formatMinutes(stop.free_minutes - stop.waited_minutes)} of free time left`}
            </span>
        </div>
    );
}

function DeliveryForm({ isSaving, onSave, onCancel }) {
    const [name, setName] = useState('');
    const [lines, setLines] = useState([]);
    const [couldNotSign, setCouldNotSign] = useState(false);
    const [problem, setProblem] = useState('');

    const handleSubmit = (e) => {
        e.preventDefault();
        if (!couldNotSign && lines.length === 0) {
            setProblem('Please ask them to sign, or tick that they could not.');
            return;
        }
        setProblem('');
        onSave({ receiver_name: name, ...(couldNotSign ? { could_not_sign: true } : { signature: lines }) });
    };

    return (
        <form className="profile-form delivery-form" onSubmit={handleSubmit}>
            <FormBox id="receiver" label="Who received the cargo?" required maxLength={100} autoComplete="off" value={name} onChange={setName} />
            {!couldNotSign && <SignaturePad lines={lines} onChange={setLines} />}
            <label className="tick"><input type="checkbox" checked={couldNotSign} onChange={(e) => setCouldNotSign(e.target.checked)} /> They could not sign</label>
            <div className="form-buttons">
                <button className="orange-button" type="submit" disabled={isSaving}>{isSaving ? 'Saving...' : 'Save delivery'}</button>
                <button className="plain-button" type="button" onClick={onCancel}>Cancel</button>
            </div>
            <p role="alert">{problem}</p>
        </form>
    );
}

// The steps of a trip. Drivers get one big button for the next one. Everyone sees the times and the waiting.
function TripSteps({ tripId, isOffice = false, isClosed = false, isOnTripPage = false, onChanged, onLogout }) {
    const getData = useCallback(() => getSteps(tripId), [tripId]);
    const { data, message: loading, reload } = useLive(getData, onLogout, 'We could not load the steps of this trip. Please check your connection.', true, `steps-${tripId}`);
    const waiting = useWaiting('step', tripId);
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);
    const [isDelivering, setIsDelivering] = useState(false);

    // What waited was sent, so show what Django made of it
    const before = useRef(0);
    useEffect(() => {
        if (waiting.length < before.current && !isSaving) {
            setMessage('');
            reload();
            onChanged?.();
        }
        before.current = waiting.length;
    }, [waiting.length, isSaving, reload, onChanged]);

    if (!data?.steps) return loading && loading !== 'Loading...' ? <p role="status">{loading}</p> : null;
    const { steps, left, stops } = data;
    const kept = Object.fromEntries(waiting.map((item) => [item.data.kind, item])); // not at Django yet
    const [next, ...later] = left.slice(Math.max(...Object.keys(kept).map((kind) => left.indexOf(kind)), -1) + 1);
    const running = waiting.length === 0 && stops.find((stop) => stop.is_running);
    const isDelivered = steps.some(({ kind }) => kind === 'delivered');
    const saved = Object.fromEntries(steps.map((step) => [step.kind, step]));

    const run = async (send, done) => {
        setIsSaving(true);
        setMessage('Saving...');
        try {
            const isSent = await send() !== false;
            setIsDelivering(false);
            if (!isSent) {
                setMessage('No signal. This step is kept on your phone and sent when the signal returns.');
                return;
            }
            await Promise.all([reload(), onChanged?.()]);
            setMessage(done);
        } catch (error) {
            const reasons = error.response?.data;
            if (error.response?.status === 401) onLogout();
            else setMessage(reasons?.detail || Object.values(reasons || {}).flat().find((reason) => typeof reason === 'string' && reason.length < 200)
                || 'We could not save that step. Please check your signal and press it again.');
        } finally {
            setIsSaving(false);
        }
    };
    const handleStep = (kind, extra = {}) => {
        const at = Date.now(); // finding the place takes a moment
        return run(async () => keepAndSend('step', tripId, { kind, ...extra, ...await whereAmI() }, at), `Saved: ${stepNames[kind].toLowerCase()}.`);
    };
    const press = (kind) => (kind === 'delivered' ? setIsDelivering(true) : handleStep(kind));

    return (
        <section className="trip-section trip-steps">
            <div className="record-title">
                <h2>TRIP STEPS</h2>
                {isOffice && steps.length > 0 && <Link className="plain-button button-link" to={`/trips/${tripId}/report`}>Waiting-time report</Link>}
            </div>
            {running && <WaitingClock stop={running} />}

            {next && !isDelivering && (
                <>
                    <button className="orange-button next-step" type="button" disabled={isSaving} onClick={() => press(next)}>{stepNames[next]}</button>
                    {later.length > 0 && (
                        <details className="missed-step">
                            <summary>Forgot to press a step?</summary>
                            <p>Press where you are now. The missed step stays empty, so its waiting time can't be proved.</p>
                            <div className="form-buttons">
                                {later.map((kind) => <button key={kind} className="plain-button" type="button" disabled={isSaving} onClick={() => press(kind)}>{stepNames[kind]}</button>)}
                            </div>
                        </details>
                    )}
                </>
            )}
            {isDelivering && <DeliveryForm isSaving={isSaving} onCancel={() => setIsDelivering(false)} onSave={(proof) => handleStep('delivered', proof)} />}
            {isOffice && isDelivered && !isClosed && (
                <div className="form-buttons">
                    <button className="profile-save" type="button" disabled={isSaving} onClick={() => run(() => saveRecord('trips', tripId, { status: 'completed' }), 'This trip is completed.')}>Mark as completed</button>
                </div>
            )}
            <p role="status">{message || loading}</p>

            {(isOnTripPage || steps.length > 0) && (
                <ol className="step-list">
                    {Object.entries(stepNames).map(([kind, name]) => (
                        <li key={kind} className={saved[kind] ? 'done' : ''}>
                            <strong>{name}</strong>
                            <span>
                                {saved[kind] ? formatTime(saved[kind].happened_at) : kept[kind] ? `${formatTime(new Date(kept[kind].at).toISOString())}, kept on this phone` : 'Not recorded'}
                                {saved[kind]?.place && `, near ${saved[kind].place}`}
                                {saved[kind]?.receiver_name && `. Received by ${saved[kind].receiver_name}`}
                                {saved[kind]?.sent_at && `. The phone had no signal and sent it ${formatTime(saved[kind].sent_at)}`}
                            </span>
                        </li>
                    ))}
                </ol>
            )}
            {stops.filter((stop) => !stop.is_running).map((stop) => (
                <p key={stop.stop} className="trip-note">Waiting at the {stopNames[stop.stop].toLowerCase()}: {waitingText(stop)}.</p>
            ))}
        </section>
    );
}

export default TripSteps;
