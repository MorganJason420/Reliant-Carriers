import { useCallback, useState } from 'react';
import '../components.css';
import { getCargo, getCargoPhoto, settleCargo } from '../api';
import { checkNames, countText } from '../cargoText';
import { keepAndSend, useWaiting } from '../outbox';
import { formatTime } from '../tripText';
import { useLive } from '../useLive';
import { useWhenSent } from '../useSaved';
import { whereAmI } from '../whereAmI';
import FormBox from './FormBox';
import { PhotoButton } from './FuelProof';
import PrivateFile from './PrivateFile';
import { Lamp } from './TruckParts';
import WaitingList from './WaitingList';

const wordsOf = (reasons) => {
    const found = [];
    const look = (one) => (typeof one === 'string' ? found.push(one) : one && Object.values(one).forEach(look));
    look(reasons);
    return found.find((one) => one.length < 200);
};

// Counting at the pickup or the delivery. The numbers start empty, so nobody confirms a count they did not make.
function CountForm({ tripId, stop, data, onSaved, onCancel, onLogout }) {
    const isSeal = stop === 'on_way';
    const [lines, setLines] = useState(() => {
        const known = (stop === 'drop_off' && data.loaded) || data.planned;
        return known.length ? known.map(({ name, count }) => ({ name, expected: count, counted: '', damaged: '' })) : [{ name: '', counted: '', damaged: '', isNew: true }];
    });
    const [form, setForm] = useState({ seal: '', note: '' });
    const [photos, setPhotos] = useState([]);
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);
    const setLine = (index, changes) => setLines(lines.map((line, i) => (i === index ? { ...line, ...changes } : line)));

    const save = async (e) => {
        e.preventDefault();
        const at = Date.now(); // finding the place takes a moment
        setMessage('Saving...');
        setIsSaving(true);
        try {
            const check = {
                stop, seal: form.seal.trim(), note: form.note.trim(), ...await whereAmI(),
                ...(!isSeal && { lines: lines.map(({ name, counted, damaged }) => ({ name: name.trim(), counted: Number(counted), damaged: Number(damaged || 0) })) }),
            };
            let isSent, isPhotoLost = false;
            try {
                isSent = await keepAndSend('cargo', tripId, { ...check, ...(photos.length && { photos }) }, at);
            } catch (error) {
                if (error.response || !photos.length) throw error;
                isPhotoLost = true; // this phone has no room for them, and the count matters more
                isSent = await keepAndSend('cargo', tripId, check, at);
            }
            onSaved(`${isSent ? 'Saved.' : 'No signal. It is kept on your phone and sent when the signal returns.'}${isPhotoLost ? ' There was no room for the photos, so keep them on your phone.' : ''}`, isSent);
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage(wordsOf(error.response?.data) || 'We could not save that. Please try again.');
            setIsSaving(false);
        }
    };
    const box = (name) => ({ id: `cargo-${name}`, value: form[name], onChange: (value) => setForm({ ...form, [name]: value }) });

    return (
        <form className="profile-form cargo-form" onSubmit={save}>
            <h3>{isSeal ? 'A new seal' : `Count at the ${stop === 'pickup' ? 'pickup' : 'delivery'}`}</h3>
            {!isSeal && lines.map((line, i) => (
                <fieldset key={i} className="cargo-line">
                    <legend>{line.isNew ? 'Goods' : line.name}</legend>
                    {line.isNew ? <FormBox id={`cargo-name-${i}`} label="What is it?" required maxLength={200} value={line.name} onChange={(name) => setLine(i, { name })} />
                        : <p>{line.expected.toLocaleString()} {stop === 'drop_off' && data.loaded ? 'were loaded' : 'planned'}</p>}
                    <FormBox id={`cargo-counted-${i}`} label="You count" type="number" required min="0" step="1" inputMode="numeric" value={line.counted} onChange={(counted) => setLine(i, { counted })} />
                    <FormBox id={`cargo-damaged-${i}`} label="Of these, damaged" type="number" min="0" max={line.counted || undefined} step="1" inputMode="numeric" placeholder="0" value={line.damaged} onChange={(damaged) => setLine(i, { damaged })} />
                </fieldset>
            ))}
            {!isSeal && <button className="plain-button add-goods" type="button" onClick={() => setLines([...lines, { name: '', counted: '', damaged: '', isNew: true }])}>Add other goods</button>}
            <FormBox label={isSeal ? 'Number of the new seal' : 'Seal number (empty if there is no seal)'} required={isSeal} maxLength={60} autoComplete="off" {...box('seal')} />
            <FormBox label={isSeal ? 'Who opened it, and why?' : 'Anything to add? (optional)'} required={isSeal} maxLength={300} {...box('note')} />
            <div className="receipt-choice cargo-photos">
                {photos.map((photo, i) => (
                    <span key={photo.slice(-60) + i}><img src={photo} alt={`Your ${i + 1}`} /><button className="plain-button" type="button" aria-label={`Remove photo ${i + 1}`} onClick={() => setPhotos(photos.filter((_, j) => j !== i))}>Remove</button></span>
                ))}
                {photos.length < data.most_photos && <PhotoButton id="cargo-photo" label={photos.length ? 'Add another photo' : 'Add a photo'} disabled={isSaving} onPhoto={(photo) => { setPhotos([...photos, photo]); setMessage(''); }} onProblem={setMessage} />}
                <small>{isSeal ? 'The new seal, so its number can be read.' : 'The goods, the seal, and anything that is damaged.'}</small>
            </div>
            <div className="form-buttons">
                <button className="profile-save" type="submit" disabled={isSaving}>{isSeal ? 'Save the new seal' : 'Save the count'}</button>
                <button className="plain-button" type="button" onClick={onCancel}>Cancel</button>
            </div>
            <p className="fuel-message" role="status">{message}</p>
        </form>
    );
}

function Settle({ tripId, check, onSaved, onLogout }) {
    const [outcome, setOutcome] = useState('');
    const [isOpen, setIsOpen] = useState(false);
    const [message, setMessage] = useState('');
    if (!isOpen) return <span className="form-buttons"><button className="plain-button" type="button" onClick={() => setIsOpen(true)}>Write how it ended</button></span>;
    const save = async (e) => {
        e.preventDefault();
        setMessage('Saving...');
        try {
            await settleCargo(tripId, check.id, outcome.trim());
            onSaved('This difference is closed.', true);
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage(wordsOf(error.response?.data) || 'We could not save that. Please try again.');
        }
    };
    return (
        <form className="care-close" onSubmit={save}>
            <FormBox id={`outcome-${check.id}`} label="What happened? The drivers of this trip see this." required maxLength={300} value={outcome} onChange={setOutcome} />
            <div className="form-buttons">
                <button className="profile-save" type="submit" disabled={!outcome.trim()}>Close this difference</button>
                <button className="plain-button" type="button" onClick={() => setIsOpen(false)}>Cancel</button>
            </div>
            <p role="status">{message}</p>
        </form>
    );
}

function Photos({ ids }) {
    const [isOpen, setIsOpen] = useState(false);
    if (ids.length === 0) return null;
    return (
        <>
            <span className="form-buttons"><button className="plain-button" type="button" aria-expanded={isOpen} onClick={() => setIsOpen(!isOpen)}>{isOpen ? 'Hide the photos' : `See the photos (${ids.length})`}</button></span>
            {isOpen && <span className="receipt-photos">{ids.map((id, i) => <PrivateFile key={id} getFile={getCargoPhoto} id={id} name={`Cargo photo ${i + 1}`} />)}</span>}
        </>
    );
}

const lampOf = ({ problems, settled_at: settled }) => (problems.length === 0 || settled ? 'valid' : 'expired');

// What was counted at each stop, and what does not match. Drivers add checks, and the office closes differences.
function CargoChecks({ tripId, isOffice, onLogout }) {
    const getData = useCallback(() => getCargo(tripId), [tripId]);
    const { data, message: loading, reload } = useLive(getData, onLogout, 'We could not load the cargo checks. Please check your connection.', true, `cargo-${tripId}`);
    const waiting = useWaiting('cargo', tripId);
    const [stop, setStop] = useState('');
    const [message, setMessage] = useState('');
    useWhenSent(waiting.length, false, reload);
    if (!data?.checks) return loading && loading !== 'Loading...' ? <p role="status">{loading}</p> : null;

    const handleSaved = (words, isSent) => {
        setStop('');
        setMessage(words);
        if (isSent) reload();
    };
    const buttons = { pickup: 'Count at the pickup', on_way: 'New seal on the way', drop_off: 'Count at the delivery' };
    const ordered = [data.next, ...Object.keys(buttons).filter((one) => one !== data.next)];
    return (
        <section className="trip-section">
            <h2>CARGO CHECK</h2>
            {data.checks.length === 0 && waiting.length === 0 && <p>{data.can_add ? 'Count the goods at the pickup and at the delivery. It protects you if something is missing later.' : 'Nobody has counted the cargo of this trip.'}</p>}
            {data.seal && !data.checks.some((check) => check.stop === 'drop_off') && <p className="trip-note">Seal on the truck: <strong>{data.seal}</strong></p>}
            <ul className="lamp-list care-list">
                {data.checks.map((check) => (
                    <li key={check.id} className={check.is_old ? 'old-check' : undefined}>
                        <Lamp status={check.is_old ? undefined : lampOf(check)} />
                        <span>
                            {checkNames[check.stop]}{check.is_old && ' (counted again later)'}
                            <small>{countText(check)}.{check.note && ` "${check.note}"`}</small>
                            <small>{[check.by, formatTime(check.checked_at), check.place && `near ${check.place}`, check.sent_at && 'sent later'].filter(Boolean).join(', ')}.</small>
                            {check.is_signed != null && !check.is_old && <small>{check.is_signed ? 'The receiver signed after this count.' : 'The receiver did not sign after this count.'}</small>}
                            {check.problems.map((text) => <strong className="cargo-problem" key={text}>{text}</strong>)}
                            {check.settled_at && check.problems.length > 0 && <small><strong>Closed: {check.outcome}</strong> ({check.settled_by || 'your office'}, {formatTime(check.settled_at)})</small>}
                            <Photos ids={check.photos} />
                            {isOffice && check.problems.length > 0 && !check.settled_at && <Settle tripId={tripId} check={check} onSaved={handleSaved} onLogout={onLogout} />}
                        </span>
                    </li>
                ))}
            </ul>
            <WaitingList items={waiting} text={(one) => `${checkNames[one.stop]}: ${countText(one)}`} />
            {data.can_add && !stop && (
                <div className="form-buttons">
                    {ordered.map((one, i) => <button key={one} className={i === 0 ? 'profile-save' : 'plain-button'} type="button" onClick={() => { setStop(one); setMessage(''); }}>{buttons[one]}</button>)}
                </div>
            )}
            {stop && <CountForm key={stop} tripId={tripId} stop={stop} data={data} onSaved={handleSaved} onCancel={() => setStop('')} onLogout={onLogout} />}
            <p role="status">{message || loading}</p>
        </section>
    );
}

export default CargoChecks;
