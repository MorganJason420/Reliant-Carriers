import { useCallback, useState } from 'react';
import { getTripSites } from '../api';
import { keepAndSend, useWaiting } from '../outbox';
import { questions } from '../siteText';
import { stopNames } from '../stepText';
import { useLive } from '../useLive';
import { useWhenSent } from '../useSaved';
import { SiteExpect } from './SiteCard';

const choices = [[true, 'Yes'], [false, 'No']];

function RatingForm({ stop, mine, isSaving, onSave, onCancel }) {
    const [form, setForm] = useState({ ...Object.fromEntries(questions.map(([name]) => [name, mine?.[name] ?? null])), note: mine?.note ?? '' });
    const isEmpty = !form.note.trim() && questions.every(([name]) => form[name] === null);
    return (
        <form className="rating-form" onSubmit={(e) => { e.preventDefault(); onSave({ stop, ...form, note: form.note.trim() }); }}>
            {questions.map(([name, question]) => (
                <div key={name} className="rating-line" role="group" aria-label={question}>
                    <span>{question}</span>
                    {choices.map(([value, label]) => (
                        <button
                            key={label} type="button" className="plain-button" aria-pressed={form[name] === value}
                            onClick={() => setForm({ ...form, [name]: form[name] === value ? null : value })}
                        >
                            {label}
                        </button>
                    ))}
                </div>
            ))}
            <label htmlFor={`rating-note-${stop}`}>A tip for the next driver (optional)</label>
            <input id={`rating-note-${stop}`} maxLength={300} value={form.note} placeholder="Like which gate to use" onChange={(e) => setForm({ ...form, note: e.target.value })} />
            <div className="form-buttons">
                <button type="submit" className="profile-save" disabled={isSaving || isEmpty}>{isSaving ? 'Saving...' : 'Save'}</button>
                {onCancel && <button type="button" className="plain-button" onClick={onCancel}>Cancel</button>}
            </div>
            <p className="trip-note">Your office and other drivers of your company see the answers without your name. Skip what you do not know.</p>
        </form>
    );
}

// What to expect at the two stops of a trip, and after arriving, four quick questions for the driver.
// isShort is for the home page: only the next stop, and the stops they have not told us about.
function TripSites({ tripId, isShort = false, onLogout }) {
    const getData = useCallback(() => getTripSites(tripId), [tripId]);
    const { data, message: loading, reload } = useLive(getData, onLogout, 'We could not load what we know about these stops.', true, `sites-${tripId}`);
    const waiting = useWaiting('rating', tripId);
    const waitingSteps = useWaiting('step', tripId);
    const [open, setOpen] = useState(null); // the stop being changed
    const [isSaving, setIsSaving] = useState(false);
    const [message, setMessage] = useState('');
    useWhenSent(waiting.length + waitingSteps.length, isSaving, reload);

    if (!data?.stops) return !isShort && loading && loading !== 'Loading...' ? <p role="status">{loading}</p> : null;
    const kept = Object.fromEntries(waiting.map((item) => [item.data.stop, item.data]));
    const next = data.stops.find((one) => !one.has_arrived);
    const mayRate = (one) => data.can_rate && one.has_arrived;
    const shown = data.stops.filter((one) => !isShort || one === next || (mayRate(one) && !one.mine && !kept[one.stop]));
    if (shown.length === 0 && !message) return null;

    const save = async (rating) => {
        setIsSaving(true);
        try {
            const isSent = await keepAndSend('rating', tripId, rating, Date.now());
            setOpen(null);
            setMessage(isSent ? 'Thank you. The next driver will know.' : 'No signal. Your answers are kept on your phone and sent later.');
            if (isSent) await reload();
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage(error.response?.data?.detail || 'We could not save that. Please try again.');
        } finally {
            setIsSaving(false);
        }
    };

    return (
        <section className="trip-section">
            <h2>{isShort ? 'YOUR STOPS' : 'WHAT TO EXPECT AT THE STOPS'}</h2>
            {!data.has_client && !isShort && <p>This trip has no client, so we cannot compare it with earlier visits.</p>}
            <div className="site-pair">
                {shown.map((one) => {
                    const mine = kept[one.stop] || one.mine;
                    return (
                        <div key={one.stop}>
                            <h3>{stopNames[one.stop]}{one.place && `: ${one.place}`}</h3>
                            {data.has_client && (!isShort || one === next) && <SiteExpect site={one.site} />}
                            {mayRate(one) && (!mine || open === one.stop) && (
                                <RatingForm stop={one.stop} mine={mine} isSaving={isSaving} onSave={save} onCancel={mine && (() => setOpen(null))} />
                            )}
                            {mayRate(one) && mine && open !== one.stop && (
                                <p>You told us about this stop{kept[one.stop] && ', and it waits for a signal'}. <button type="button" className="plain-button" onClick={() => setOpen(one.stop)}>Change my answers</button></p>
                            )}
                        </div>
                    );
                })}
            </div>
            <p role="status">{message}</p>
        </section>
    );
}

export default TripSites;
