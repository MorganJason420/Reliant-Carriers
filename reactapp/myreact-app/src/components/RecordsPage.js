import { useCallback, useEffect, useState } from 'react';
import '../components.css';
import { addRecord, getCountries, getRecords, saveRecord } from '../api';
import FormBox from './FormBox';

// Django sends null for empty values, but form boxes need ''
const toForm = (fields, record) =>
    Object.fromEntries(fields.map(({ name, initial = '' }) => [name, (record ? record[name] : initial) ?? '']));

// An empty date, number or choice has to go back as null
const toDjango = (fields, form) =>
    Object.fromEntries(fields.map(({ name, type }) =>
        [name, form[name] === '' && ['date', 'number', 'select', 'country'].includes(type) ? null : form[name]]));

function RecordForm({ kind, fields, record, countries, currencies, note, onSaved, onCancel, onLogout }) {
    const [form, setForm] = useState(() => toForm(fields, record));
    const [errors, setErrors] = useState({});
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);

    const handleSubmit = async (e) => {
        e.preventDefault();
        setErrors({});
        setMessage('');
        setIsSaving(true);
        try {
            const details = toDjango(fields, form);
            await (record ? saveRecord(kind, record.id, details) : addRecord(kind, details));
            await onSaved();
        } catch (error) {
            setIsSaving(false);
            if (error.response?.status === 401) onLogout();
            else if (error.response?.status === 400) {
                setErrors(error.response.data);
                setMessage('Please check the details above.');
            } else setMessage(error.response?.data?.detail || 'We could not save this. Please try again.');
        }
    };

    return (
        <form className="profile-form fuel-form" onSubmit={handleSubmit}>
            {fields.map(({ name, type, options, initial, ...field }) => (
                <FormBox
                    key={name}
                    id={`${kind}-${name}`}
                    type={type === 'country' || type === 'currency' ? 'select' : type}
                    options={type === 'country' ? countries : type === 'currency' ? currencies : options}
                    value={form[name]}
                    error={errors[name]}
                    onChange={(value) => setForm({ ...form, [name]: value })}
                    {...field}
                />
            ))}
            {note}
            <div className="form-buttons">
                <button className="profile-save" type="submit" disabled={isSaving}>{isSaving ? 'Saving...' : 'Save'}</button>
                <button className="plain-button" type="button" onClick={onCancel}>Cancel</button>
            </div>
            <p className="fuel-message" role="status">{message}</p>
        </form>
    );
}

// The page behind Fleet, Clients and Drivers: a list with a search box, and a form to add or edit.
// kind is the name Django uses in the address. Without addLabel, nothing can be added.
// renderFormNote gives a text for under the boxes, from the list of records.
// renderExtra adds something under a record, and gets a function that loads the list again.
function RecordsPage({ title, kind, fields, nameOf, renderFacts, addLabel, emptyText, renderNote, renderExtra, renderFormNote, onLogout }) {
    const [data, setData] = useState(null);
    const [countries, setCountries] = useState([]);
    const [currencies, setCurrencies] = useState([]);
    const [message, setMessage] = useState('Loading...');
    const [editing, setEditing] = useState(null); // a record's id, or 'new'
    const [search, setSearch] = useState('');

    const load = useCallback(async () => {
        try {
            const [records, countryList] = await Promise.all([getRecords(kind), getCountries()]);
            setData(records.data);
            setCountries(countryList.data.map(({ code, name }) => [code, name]));
            setCurrencies([...new Set(countryList.data.map(({ currency }) => currency).filter(Boolean))].sort().map((one) => [one, one]));
            setMessage('');
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage('We could not load this page. Please refresh it to try again.');
        }
    }, [kind, onLogout]);

    useEffect(() => { load(); }, [load]);

    const records = data && (Array.isArray(data) ? data : data[kind]);
    const wanted = search.trim().toLowerCase();
    const shown = records?.filter((record) => nameOf(record).toLowerCase().includes(wanted));

    const open = (id) => {
        setEditing(id);
        setMessage('');
    };
    const handleSaved = async () => {
        await load();
        setEditing(null);
        setMessage('Saved.');
    };
    const form = (record) => (
        <RecordForm
            kind={kind} fields={fields} record={record} countries={countries} currencies={currencies} note={renderFormNote?.(records)}
            onSaved={handleSaved} onCancel={() => setEditing(null)} onLogout={onLogout}
        />
    );

    return (
        <div className="trips-page">
            <header className="page-head">
                <h1 className="info-title">{title}</h1>
                {records && addLabel && editing !== 'new' && <button className="profile-save" type="button" onClick={() => open('new')}>{addLabel}</button>}
            </header>
            <p role="status">{message}</p>
            {data && renderNote?.(data)}

            {editing === 'new' && (
                <section className="trip-section">
                    <h2>{addLabel}</h2>
                    {form(null)}
                </section>
            )}

            {records?.length === 0 && <p>{emptyText}</p>}
            {records?.length > 5 && (
                <div className="list-search">
                    <label htmlFor="record-search">Search</label>
                    <input id="record-search" type="text" value={search} onChange={(e) => setSearch(e.target.value)} />
                </div>
            )}
            {shown?.length === 0 && records.length > 0 && <p>Nothing matches your search.</p>}

            {shown?.map((record) => (
                <section className="trip-section record" key={record.id}>
                    <div className="record-title">
                        <h2>{nameOf(record)}</h2>
                        {editing !== record.id && (
                            <button
                                className="plain-button" type="button" onClick={() => open(record.id)}
                                aria-label={`Edit ${nameOf(record)}`}
                            >
                                Edit
                            </button>
                        )}
                    </div>
                    {editing === record.id ? form(record) : (
                        <dl className="trip-facts">
                            {renderFacts(record).map(([label, value]) => (
                                <div key={label}>
                                    <dt>{label}</dt>
                                    <dd>{value || 'Not set'}</dd>
                                </div>
                            ))}
                        </dl>
                    )}
                    {editing !== record.id && renderExtra?.(record, load)}
                </section>
            ))}
        </div>
    );
}

export default RecordsPage;
