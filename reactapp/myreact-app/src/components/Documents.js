import { useCallback, useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { addDocument, getDocumentFile, getDocuments, removeDocument } from '../api';
import { keepAndSend, useOutbox } from '../outbox';
import { shrinkPhoto } from '../photo';
import { formatDate, formatTime } from '../tripText';
import { useLive } from '../useLive';
import { useWhenSent } from '../useSaved';
import Expiry from './Expiry';
import FormBox from './FormBox';
import PrivateFile from './PrivateFile';
import { Lamp } from './TruckParts';
import WaitingList from './WaitingList';

const readPdf = (file) => new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(`data:application/pdf;base64,${reader.result.split(',')[1]}`);
    reader.onerror = reject;
    reader.readAsDataURL(file);
});

// owner is what the paper belongs to: { type, id }. owners gives a choice instead: { trip: [[id, name]], truck, driver }.
export function DocumentForm({ data, owner, owners, onSaved, onCancel, onLogout }) {
    const [form, setForm] = useState({ owner: owner ? `${owner.type}-${owner.id}` : '', kind: '', name: '', expires_on: '', office_only: false });
    const [file, setFile] = useState(null); // { text, isPdf, name }
    const [errors, setErrors] = useState({});
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);
    const [type, id] = form.owner.split('-');
    const isDatedElsewhere = data.dated_elsewhere[type]?.includes(form.kind);
    const names = { trip: 'Trips', truck: 'Trucks', driver: 'Drivers' };

    const choose = async ({ target }) => {
        const [chosen] = target.files;
        target.value = ''; // so the same file can be chosen again
        if (!chosen) return;
        setMessage('');
        const isPdf = chosen.type === 'application/pdf' || /\.pdf$/i.test(chosen.name);
        if (isPdf && chosen.size > data.biggest_pdf) {
            setMessage(`This PDF is too big. It can be ${data.biggest_pdf / 1000000} MB at most.`);
            return;
        }
        try {
            setFile({ isPdf, name: chosen.name, text: await (isPdf ? readPdf(chosen) : shrinkPhoto(chosen)) });
        } catch {
            setMessage('This file could not be read. Choose a photo or a PDF.');
        }
    };

    const save = async (e) => {
        e.preventDefault();
        if (!file) {
            setMessage('Take a photo or choose a file first.');
            return;
        }
        setErrors({});
        setMessage('Sending the file...');
        setIsSaving(true);
        const details = {
            owner: type, owner_id: Number(id), kind: form.kind, name: form.name.trim(), office_only: form.office_only, file: file.text,
            ...(form.expires_on && !isDatedElsewhere && { expires_on: form.expires_on }),
        };
        try {
            // A PDF can be too big for a phone to keep, so it is only sent with a signal
            const isSent = file.isPdf ? Boolean(await addDocument(null, details)) : await keepAndSend('document', type === 'trip' ? Number(id) : null, details, Date.now());
            onSaved(isSent ? 'The document was saved.' : 'No signal. The document is kept on your phone and sent when the signal returns.', isSent);
        } catch (error) {
            const reasons = error.response?.status === 400 ? error.response.data : null;
            if (error.response?.status === 401) onLogout();
            else {
                setErrors(reasons || {});
                setMessage(reasons ? [].concat(reasons.detail || reasons.file || 'Please check the details above.').join(' ')
                    : error.response || error.request || file.isPdf ? 'That was not sent. Please try again when you have a signal.' : 'There is no room for this photo on your phone. Please try again when you have a signal.');
            }
            setIsSaving(false);
        }
    };
    const box = (name) => ({ id: `document-${name}`, value: form[name], error: errors[name], onChange: (value) => setForm({ ...form, [name]: value }) });

    return (
        <form className="profile-form fuel-form" onSubmit={save}>
            {!owner && (
                <div>
                    <label htmlFor="document-owner">What does it belong to?</label>
                    <select id="document-owner" required value={form.owner} onChange={(e) => setForm({ ...form, owner: e.target.value })}>
                        <option value="" disabled>Choose one</option>
                        {Object.entries(names).filter(([one]) => owners[one].length > 0).map(([one, label]) => (
                            <optgroup key={one} label={label}>{owners[one].map(([key, name]) => <option key={key} value={`${one}-${key}`}>{name}</option>)}</optgroup>
                        ))}
                    </select>
                    {errors.owner_id && <p className="field-error">{[].concat(errors.owner_id).join(' ')}</p>}
                </div>
            )}
            <FormBox label="What is it?" type="select" required options={data.kinds} {...box('kind')} />
            <FormBox label={form.kind === 'other' ? 'Name' : 'Name (optional)'} required={form.kind === 'other'} maxLength={100} placeholder="Like road permit" {...box('name')} />
            {isDatedElsewhere ? <p className="trip-note wide-box">Its date is kept {type === 'truck' ? 'with the truck, under Fleet' : 'on the driver\'s profile'}. The warnings come from there.</p>
                : <FormBox label="Runs out on (if it does)" type="date" {...box('expires_on')} />}
            <div className="fuel-full receipt-choice">
                {file && !file.isPdf && <img src={file.text} alt="Your document" />}
                {file?.isPdf && <span className="file-name">{file.name}</span>}
                <input id="document-file" className="photo-input" type="file" accept="image/*,application/pdf" disabled={isSaving} onChange={choose} />
                <label htmlFor="document-file" className="plain-button button-link">{file ? 'Choose another' : 'Take a photo or choose a file'}</label>
                <small>Check that every word can be read.</small>
            </div>
            {data.can_hide && <label className="fuel-full"><input type="checkbox" checked={form.office_only} onChange={(e) => setForm({ ...form, office_only: e.target.checked })} />Only for the office. Drivers can't see it.</label>}
            <div className="form-buttons">
                <button className="profile-save" type="submit" disabled={isSaving}>Save the document</button>
                <button className="plain-button" type="button" onClick={onCancel}>Cancel</button>
            </div>
            <p className="fuel-message" role="status">{message}</p>
        </form>
    );
}

const ownerLinks = { trip: (id) => `/trips/${id}`, truck: (id) => `/maintenance/${id}`, driver: () => '/drivers' };

function DocumentLine({ one, withOwner, canOpenOwner, onRemove }) {
    const [isOpen, setIsOpen] = useState(false);
    const { type, id, name } = one.owner;
    return (
        <li>
            <Lamp status={one.expiry?.status} />
            <span>
                {one.label}{one.name !== one.kind_name && one.label !== one.kind_name && <small>{one.kind_name}</small>}
                {withOwner && <small>{canOpenOwner || type === 'trip' ? <Link className="back-link" to={ownerLinks[type](id)}>{name}</Link> : name}</small>}
                {one.expiry && <small><Expiry expiry={one.expiry} /></small>}
                <small>{[one.is_pdf ? 'PDF' : 'Photo', `${one.size_kb.toLocaleString()} KB`, `added ${formatTime(one.added_at)}`, one.added_by && `by ${one.added_by}`].filter(Boolean).join(', ')}{one.office_only && '. Only for the office'}.</small>
                <span className="form-buttons">
                    <button className="plain-button" type="button" aria-expanded={isOpen} aria-label={`${isOpen ? 'Close' : 'Open'} ${one.label}, ${name}`} onClick={() => setIsOpen(!isOpen)}>{isOpen ? 'Close' : 'Open'}</button>
                    {one.can_remove && <button className="plain-button" type="button" aria-label={`Remove ${one.label}, ${name}`} onClick={() => onRemove(one)}>Remove</button>}
                </span>
                {isOpen && <span className="receipt-photos"><PrivateFile getFile={getDocumentFile} id={one.id} isPdf={one.is_pdf} name={`${one.label}, ${name}`} /></span>}
            </span>
        </li>
    );
}

export function DocumentList({ documents, withOwner = false, canOpenOwner = false, onChanged, onLogout }) {
    const [message, setMessage] = useState('');
    const remove = async (one) => {
        if (!window.confirm(`Remove "${one.label}" of ${one.owner.name}${one.expiry ? `, valid until ${formatDate(one.expiry.date)}` : ''}? It can't be brought back.`)) return;
        try {
            await removeDocument(one.id);
            setMessage('The document was removed.');
            onChanged();
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage(error.response?.data?.detail || 'We could not remove it. Please try again.');
        }
    };
    return (
        <>
            {documents.length > 0 && <ul className="lamp-list care-list wide-rows">{documents.map((one) => <DocumentLine key={one.id} one={one} withOwner={withOwner} canOpenOwner={canOpenOwner} onRemove={remove} />)}</ul>}
            <p role="status">{message}</p>
        </>
    );
}

// The papers of one trip or truck, on its own page
export function DocumentSection({ owner, id, onLogout }) {
    const getData = useCallback(() => getDocuments({ [owner]: id }), [owner, id]);
    const { data, message: loading, reload } = useLive(getData, onLogout, 'We could not load the documents. Please check your connection.', true, `documents-${owner}-${id}`);
    const waiting = useOutbox().filter((item) => item.type === 'document' && !item.problem && item.data.owner === owner && item.data.owner_id === Number(id));
    const [isAdding, setIsAdding] = useState(false);
    const [message, setMessage] = useState('');
    useWhenSent(waiting.length, false, reload);
    if (!data?.documents) return loading && loading !== 'Loading...' ? <p role="status">{loading}</p> : null;
    const names = Object.fromEntries(data.kinds);
    return (
        <section className="trip-section">
            <div className="record-title">
                <h2>Documents</h2>
                {!isAdding && <button className="plain-button" type="button" onClick={() => { setIsAdding(true); setMessage(''); }}>Add a document</button>}
            </div>
            {isAdding && <DocumentForm data={data} owner={{ type: owner, id }} onCancel={() => setIsAdding(false)} onLogout={onLogout} onSaved={(words, isSent) => { setIsAdding(false); setMessage(words); if (isSent) reload(); }} />}
            {data.documents.length === 0 && !isAdding && <p>No documents yet. Add the {owner === 'trip' ? 'delivery note, waybill or customs papers' : 'permits, insurance or registration'}, as a photo or a PDF.</p>}
            <WaitingList items={waiting} text={({ kind, name }) => name || names[kind]} />
            <DocumentList documents={data.documents} onChanged={reload} onLogout={onLogout} />
            <p role="status">{message || loading}</p>
        </section>
    );
}
