import { useEffect, useState } from 'react';
import { addReceipt, getReceipt } from '../api';
import { shrinkPhoto } from '../photo';
import { formatTime } from '../tripText';

const lamps = { ok: ['valid', '✓', 'Fits'], check: ['expired', '!', 'To check'], missing: ['expires_soon', '!', 'Missing'], unknown: ['unknown', '?', 'Not known'] };

// What the app compared for one fill-up (see pumps.py). Drivers and the office see the same.
export function FuelChecks({ fillUp }) {
    const { checks, checked } = fillUp;
    return (
        <>
            <ul className="fuel-checks">
                {checks.map(({ about, level, text }) => (
                    <li key={about}><span className={`check-mark ${lamps[level][0]}`} aria-hidden="true">{lamps[level][1]}</span><span className="screen-reader">{lamps[level][2]}: </span>{text}</li>
                ))}
            </ul>
            {checked && <p className="trip-note">Checked by {checked.by || 'your office'}, {formatTime(checked.at)}{checked.note && `: ${checked.note}`}</p>}
        </>
    );
}

function Photo({ id, number }) {
    const [address, setAddress] = useState('');
    const [failed, setFailed] = useState(false);
    useEffect(() => {
        let isOn = true;
        let made = '';
        getReceipt(id).then(({ data }) => {
            if (!isOn) return;
            made = URL.createObjectURL(data);
            setAddress(made);
        }).catch(() => isOn && setFailed(true));
        return () => { isOn = false; if (made) URL.revokeObjectURL(made); };
    }, [id]);
    if (failed) return <p>We could not load this photo. Please check your connection.</p>;
    return address ? <a href={address} target="_blank" rel="noopener noreferrer"><img src={address} alt={`Receipt ${number}, opens in full size`} /></a> : <p>Loading the photo...</p>;
}

// Photos are only loaded when someone asks, to save a driver's data
export function Receipts({ ids }) {
    const [isOpen, setIsOpen] = useState(false);
    if (ids.length === 0) return null;
    return (
        <>
            <button className="plain-button" type="button" aria-expanded={isOpen} onClick={() => setIsOpen(!isOpen)}>{isOpen ? 'Hide the receipt' : `See the receipt${ids.length > 1 ? `s (${ids.length})` : ''}`}</button>
            {isOpen && <div className="receipt-photos">{ids.map((id, index) => <Photo key={id} id={id} number={index + 1} />)}</div>}
        </>
    );
}

// A button that opens the camera or the photos on the phone. onPhoto gets the small photo as text.
export function PhotoButton({ id, label, disabled, onPhoto, onProblem }) {
    const choose = async ({ target }) => {
        const [file] = target.files;
        target.value = ''; // so the same photo can be chosen again
        if (!file) return;
        try {
            onPhoto(await shrinkPhoto(file));
        } catch {
            onProblem('This photo could not be read. Please take it again.');
        }
    };
    return (
        <>
            <input id={id} className="photo-input" type="file" accept="image/*" disabled={disabled} onChange={choose} />
            <label htmlFor={id} className="plain-button button-link">{label}</label>
        </>
    );
}

// For a receipt that turns up after the fill-up was saved
export function AddReceipt({ fillUp, onAdded, onLogout }) {
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);
    const send = async (photo) => {
        setMessage('Sending the photo...');
        setIsSaving(true);
        try {
            await addReceipt(fillUp.id, photo);
            setMessage('The receipt has been added.');
            await onAdded();
        } catch (error) {
            const reasons = error.response?.data;
            if (error.response?.status === 401) onLogout();
            else setMessage(reasons?.detail || [].concat(reasons?.receipt || 'That was not sent. Please try again when you have a signal.').join(' '));
        } finally {
            setIsSaving(false);
        }
    };
    return (
        <>
            <PhotoButton id={`receipt-${fillUp.id}`} label={fillUp.receipts.length ? 'Add another photo' : 'Add the receipt'} disabled={isSaving} onPhoto={send} onProblem={setMessage} />
            <span role="status">{message}</span>
        </>
    );
}
