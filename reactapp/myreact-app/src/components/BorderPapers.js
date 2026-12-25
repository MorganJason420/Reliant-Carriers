import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { getBorder, saveBorderPaper, saveBorderRoute } from '../api';
import { formatMinutes } from '../dutyTime';
import { keepAndSend, useWaiting } from '../outbox';
import { formatTime } from '../tripText';
import { useLive } from '../useLive';
import { whereAmI } from '../whereAmI';
import { PaperList, PapersNote, RouteEditor } from './BorderParts';

// Adds what still waits on this phone to what Django sent
function withWaiting({ crossings, next }, waiting) {
    if (!next || waiting.length === 0) return { crossings, next };
    const all = crossings.map((crossing) => {
        const mine = Object.fromEntries(waiting.filter(({ data }) => data.position === crossing.position).map(({ data, at }) => [data.moment, at]));
        if (!mine.arrived && !mine.left) return crossing;
        const arrived = crossing.arrived_at || new Date(mine.arrived).toISOString();
        const left = mine.left ? new Date(mine.left).toISOString() : crossing.left_at;
        return { ...crossing, arrived_at: arrived, left_at: left, minutes: left ? Math.round((new Date(left) - new Date(arrived)) / 60000) : null, isWaiting: true };
    });
    const { position, moment } = waiting[waiting.length - 1].data;
    if (moment === 'arrived') return { crossings: all, next: { position, moment: 'left' } };
    return { crossings: all, next: position + 1 < all.length ? { position: position + 1, moment: 'arrived' } : null };
}

function crossingText({ arrived_at: arrived, left_at: left, minutes, place }) {
    if (!arrived) return 'Not reached yet';
    const near = place ? `, near ${place}` : '';
    if (left) return `${formatMinutes(minutes)} at the border. Arrived ${formatTime(arrived)}${near}, left ${formatTime(left)}.`;
    return `Arrived ${formatTime(arrived)}${near}.${minutes === null ? '' : ` Waiting for ${formatMinutes(minutes)}.`}`;
}

// The borders of a trip: papers for the office to mark, and times for the driver to record. Shows nothing on a trip
// inside one country. isShort is for the driver's home page: only the next button and how many papers are ready.
function BorderPapers({ tripId, isShort = false, onChanged, onLogout }) {
    const getData = useCallback(() => getBorder(tripId), [tripId]);
    const { data: live, message: loading, reload } = useLive(getData, onLogout, 'We could not load the border papers. Please check your connection.', true, `border-${tripId}`);
    const waiting = useWaiting('border', tripId);
    const [message, setMessage] = useState('');
    const [isBusy, setIsBusy] = useState(false);
    const [isRouting, setIsRouting] = useState(false);
    const [own, setOwn] = useState('');

    // What waited was sent, so show what Django made of it
    const before = useRef(0);
    useEffect(() => {
        if (waiting.length < before.current && !isBusy) {
            setMessage('');
            reload();
            onChanged?.();
        }
        before.current = waiting.length;
    }, [waiting.length, isBusy, reload, onChanged]);

    if (live && !live.countries?.length) return null; // inside one country, also without a signal
    if (!live) return loading && loading !== 'Loading...' ? <p role="status">{loading}</p> : null;
    const { countries, papers, ready, counted, can_change: canChange, can_change_route: canChangeRoute } = live;

    const { crossings, next } = withWaiting(live, waiting);

    const run = async (send, done) => {
        setIsBusy(true);
        setMessage('Saving...');
        try {
            if (await send() === false) {
                setMessage('No signal. This is kept on your phone and sent when the signal returns.');
                return true;
            }
            await Promise.all([reload(), onChanged?.()]);
            setMessage(done);
            return true;
        } catch (error) {
            const reasons = error.response?.data;
            if (error.response?.status === 401) onLogout();
            else setMessage(reasons?.detail || Object.values(reasons || {}).flat().find((reason) => typeof reason === 'string' && reason.length < 200)
                || 'That did not work. Please check your connection and try again.');
            return false;
        } finally {
            setIsBusy(false);
        }
    };
    const border = next && crossings[next.position];
    const button = border && (next.moment === 'arrived' ? `Arrived at the ${border.enters} border` : `Left the border, now in ${border.enters}`);
    const record = () => {
        const at = Date.now();
        return run(async () => keepAndSend('border', tripId, { ...next, ...await whereAmI() }, at), 'Saved.');
    };
    const addOwn = async (e) => {
        e.preventDefault();
        if (await run(() => saveBorderPaper(tripId, { name: own }), 'The paper was added.')) setOwn('');
    };

    return (
        <section className="trip-section border-pack">
            <div className="record-title">
                <h2>BORDER PAPERS <span className={`chip ${ready === counted ? 'completed' : 'late'}`}>{ready} of {counted} ready</span></h2>
                {isShort && <Link className="plain-button button-link" to={`/trips/${tripId}`}>See the papers</Link>}
                {canChangeRoute && !isRouting && <button className="plain-button" type="button" onClick={() => setIsRouting(true)}>Change the route</button>}
            </div>
            <p className="border-route">{countries.map(({ code, name }, index) => <span key={`${code}-${index}`}>{name}</span>)}</p>
            {!live.is_saved && canChangeRoute && !isRouting && <p className="trip-note">This route is our guess, along the main roads. Change it if the truck drives another way.</p>}
            {isRouting && (
                <RouteEditor
                    codes={countries.map(({ code }) => code)} isBusy={isBusy} onCancel={() => setIsRouting(false)}
                    onSave={async (codes) => { if (await run(() => saveBorderRoute(tripId, codes), 'The route was saved.')) setIsRouting(false); }}
                />
            )}
            {button && <button className="orange-button next-step" type="button" disabled={isBusy} onClick={record}>{button}</button>}
            <p role="status">{message || loading}</p>
            {(!isShort || crossings.some((crossing) => crossing.arrived_at)) && (
                <ol className="step-list">
                    {crossings.map((crossing) => (
                        <li key={crossing.position} className={crossing.left_at ? 'done' : ''}>
                            <strong>{crossing.leaves} to {crossing.enters}</strong>
                            <span>{crossingText(crossing)}{crossing.isWaiting && ' Kept on this phone.'}{crossing.was_late && ' Sent later, because the phone had no signal.'}</span>
                        </li>
                    ))}
                </ol>
            )}
            {!isShort && (
                <>
                    <PapersNote data={live} />
                    <PaperList
                        papers={papers} isBusy={isBusy}
                        onAnswer={canChange ? (key, status) => run(() => saveBorderPaper(tripId, { key, status }), 'Saved.') : undefined}
                    />
                    {canChange && (
                        <form className="own-paper" onSubmit={addOwn}>
                            <label htmlFor="own-paper">Did your clearing agent ask for something else?</label>
                            <div className="form-buttons">
                                <input id="own-paper" type="text" required maxLength={100} placeholder="Name of the paper" value={own} onChange={(e) => setOwn(e.target.value)} />
                                <button className="plain-button" type="submit" disabled={isBusy}>Add this paper</button>
                            </div>
                        </form>
                    )}
                </>
            )}
        </section>
    );
}

export default BorderPapers;
