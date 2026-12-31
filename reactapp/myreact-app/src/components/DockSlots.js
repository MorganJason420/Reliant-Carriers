import { useCallback, useState } from 'react';
import { Link } from 'react-router-dom';
import { bookSlot, endSlot, getTripSlots } from '../api';
import { toBox, toUtc } from '../dateBox';
import { slotStates, slotTime } from '../slotText';
import { stopNames } from '../stepText';
import { formatTime } from '../tripText';
import { useLive } from '../useLive';
import FormBox from './FormBox';

const HOUR = 60 * 60 * 1000;

function SlotForm({ stop, isBusy, errors, onSave, onCancel }) {
    const { slot, planned_at: planned } = stop;
    const [form, setForm] = useState({
        starts_at: toBox(slot?.starts_at || planned), ends_at: toBox(slot?.ends_at || new Date(planned).getTime() + HOUR), reference: slot?.reference || '', dock: slot?.dock || '',
    });
    const box = (name) => ({ id: `slot-${stop.stop}-${name}`, value: form[name], error: errors[name], onChange: (value) => setForm({ ...form, [name]: value }) });
    // The end follows the start, so moving a slot is one change
    const start = (value) => {
        const length = new Date(form.ends_at) - new Date(form.starts_at);
        setForm({ ...form, starts_at: value, ends_at: value && length > 0 ? toBox(new Date(value).getTime() + length) : form.ends_at });
    };
    const save = (e) => {
        e.preventDefault();
        onSave({ stop: stop.stop, ...form, starts_at: toUtc(form.starts_at), ends_at: toUtc(form.ends_at) });
    };
    return (
        <form className="profile-form" onSubmit={save}>
            <FormBox label="Slot starts" type="datetime-local" required {...box('starts_at')} onChange={start} />
            <FormBox label="Slot ends" type="datetime-local" required {...box('ends_at')} />
            <FormBox label="Booking number" maxLength={60} {...box('reference')} />
            <FormBox label="Dock or door" maxLength={40} {...box('dock')} />
            <div className="form-buttons">
                <button className="profile-save" type="submit" disabled={isBusy}>Save the slot</button>
                <button className="plain-button" type="button" onClick={onCancel}>Cancel</button>
            </div>
            <p className="trip-note wide-box">Agree the time with {stop.place} first. The app does not book it for you. Times are in your own time zone.</p>
        </form>
    );
}

function Slot({ stop, isBusy, isOpen, onOpen, onEnd }) {
    const { slot, earlier } = stop;
    if (!slot) {
        return (
            <>
                <p>{stop.needs_booking ? <strong>Trucks need a slot here, and none is booked.</strong> : 'No slot booked.'}{stop.how_to_book && ` How to book: ${stop.how_to_book}`}</p>
                {stop.can_change && !isOpen && <button type="button" className="plain-button" onClick={onOpen}>Add a slot<span className="screen-reader"> at the {stopNames[stop.stop].toLowerCase()}</span></button>}
            </>
        );
    }
    const [words, colour, about] = slotStates[slot.state];
    return (
        <>
            <p className="slot-time"><strong>{slotTime(slot)}</strong> <span className={`expiry-label ${colour}`}>{words}</span></p>
            <p>{[slot.dock, slot.reference && `Booking number ${slot.reference}`, about && slot.at && `${about} ${formatTime(slot.at)}`].filter(Boolean).join('. ')}</p>
            {slot.off_plan && <p className="slot-warning">The trip is planned for {formatTime(stop.planned_at)}, which does not fit this slot.{stop.can_change && ' Edit the trip if the plan changed.'}</p>}
            {slot.same_time.length > 0 && <p className="slot-warning">Also due there then: {slot.same_time.map((id, i) => <span key={id}>{i > 0 && ', '}<Link className="back-link" to={`/trips/${id}`}>trip {id}</Link></span>)}. Check that both can be handled at once.</p>}
            {earlier.length > 0 && (
                <details>
                    <summary>{earlier.length === 1 ? '1 earlier slot' : `${earlier.length} earlier slots`}</summary>
                    <ul>{earlier.map((one) => <li key={one.id}>{slotTime(one)}</li>)}</ul>
                </details>
            )}
            {stop.can_change && !isOpen && (
                <div className="form-buttons">
                    <button type="button" className="plain-button" onClick={onOpen}>Change<span className="screen-reader"> the {stopNames[stop.stop].toLowerCase()} slot</span></button>
                    <button type="button" className="plain-button" disabled={isBusy} onClick={onEnd}>Remove<span className="screen-reader"> the {stopNames[stop.stop].toLowerCase()} slot</span></button>
                </div>
            )}
        </>
    );
}

// The booked time at each exact place of a trip. The office writes it, and the driver sees it, also without a signal.
// isShort is for the driver's home page: only the slots still ahead.
function DockSlots({ tripId, isShort = false, onLogout }) {
    const getData = useCallback(() => getTripSlots(tripId), [tripId]);
    const { data, message: loading, reload } = useLive(getData, onLogout, 'We could not load the dock appointments.', true, `slots-${tripId}`);
    const [open, setOpen] = useState(null);
    const [errors, setErrors] = useState({});
    const [message, setMessage] = useState('');
    const [isBusy, setIsBusy] = useState(false);

    const stops = (data?.stops || []).filter(({ slot }) => !isShort || (slot && !['in_time', 'late', 'unknown'].includes(slot.state)));
    if (stops.length === 0) return !isShort && !data && loading !== 'Loading...' ? <p role="status">{loading}</p> : null;

    const run = async (action, done) => {
        setIsBusy(true);
        setErrors({});
        setMessage('Saving...');
        try {
            await action();
            setOpen(null);
            setMessage(done);
            await reload();
        } catch (error) {
            const reasons = error.response?.data;
            if (error.response?.status === 401) onLogout();
            else {
                if (error.response?.status === 400 && !reasons.detail) setErrors(reasons);
                setMessage(reasons?.detail || (error.response?.status === 400 ? 'Please check the boxes marked in red.' : 'We could not save that. Please try again.'));
            }
        } finally {
            setIsBusy(false);
        }
    };
    const openForm = (stop) => { setErrors({}); setMessage(''); setOpen(stop); };
    return (
        <section className="trip-section">
            <h2>Dock appointments</h2>
            <div className="site-pair">
                {stops.map((stop) => (
                    <div key={stop.stop} className="slot">
                        <h3>{stopNames[stop.stop]}: {stop.place}</h3>
                        <Slot
                            stop={stop} isBusy={isBusy} isOpen={open === stop.stop} onOpen={() => openForm(stop.stop)}
                            onEnd={() => window.confirm('Remove this slot? Tell the warehouse too, so another truck can use it.') && run(() => endSlot(tripId, stop.stop), 'The slot was removed.')}
                        />
                        {open === stop.stop && stop.can_change && (
                            <SlotForm stop={stop} isBusy={isBusy} errors={errors} onCancel={() => setOpen(null)} onSave={(slot) => run(() => bookSlot(tripId, slot), 'The slot is saved, and the driver can see it.')} />
                        )}
                    </div>
                ))}
            </div>
            <p role="status">{message}</p>
        </section>
    );
}

export default DockSlots;
