import { useCallback, useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';
import '../components.css';
import { askForTruck, checkAskLink, findAskTowns } from '../api';
import FormBox from './FormBox';
import TownPicker from './TownPicker';

const empty = {
    company_name: '', contact_person: '', phone: '', email: '', pickup_date: '', drop_off_date: '', cargo: '', quantity: 1, weight_kg: '', notes: '',
};
// Today where this person is, as a date box wants it
const today = () => {
    const now = new Date();
    return new Date(now - now.getTimezoneOffset() * 60 * 1000).toISOString().slice(0, 10);
};

function AskForm({ code, onSent }) {
    const [form, setForm] = useState(empty);
    const [towns, setTowns] = useState({});
    const [errors, setErrors] = useState({});
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);
    const search = useCallback((typed) => findAskTowns(code, typed), [code]);

    const handleSubmit = async (e) => {
        e.preventDefault();
        const missing = Object.fromEntries(
            ['pickup_town', 'drop_off_town'].filter((name) => !towns[name]).map((name) => [name, 'Choose a town from the list.']),
        );
        if (!form.phone.trim() && !form.email.trim()) missing.phone = 'Give a phone number or an email, so the company can answer.';
        setErrors(missing);
        setMessage('');
        if (Object.keys(missing).length > 0) {
            setMessage('Please check the details above.');
            return;
        }
        setIsSaving(true);
        try {
            const { data } = await askForTruck({
                code, ...form, drop_off_date: form.drop_off_date || null, weight_kg: form.weight_kg === '' ? null : form.weight_kg,
                pickup_town: towns.pickup_town.id, drop_off_town: towns.drop_off_town.id,
            });
            onSent(data);
        } catch (error) {
            setIsSaving(false);
            const reasons = error.response?.data;
            if (reasons?.detail) setMessage(reasons.detail);
            else if (error.response?.status === 400) {
                setErrors(reasons);
                setMessage('Please check the details above.');
            } else setMessage('Your request was not sent. Please check your connection and try again.');
        }
    };
    const box = (name) => ({ id: `ask-${name}`, value: form[name], error: errors[name], onChange: (value) => setForm({ ...form, [name]: value }) });
    const town = (name) => ({
        id: `ask-${name}`, error: errors[name], search, onChoose: (chosen) => setTowns((old) => ({ ...old, [name]: chosen })),
    });

    return (
        <form className="trip-form" onSubmit={handleSubmit}>
            <section className="trip-section">
                <h2>THE LOAD</h2>
                <div className="profile-form fuel-form">
                    <TownPicker label="Pickup town" {...town('pickup_town')} />
                    <TownPicker label="Drop-off town" {...town('drop_off_town')} />
                    <FormBox label="Pickup day" type="date" min={today()} required {...box('pickup_date')} />
                    <FormBox label="Needed by (optional)" type="date" min={form.pickup_date || today()} {...box('drop_off_date')} />
                    <FormBox label="What is the cargo?" maxLength={200} required {...box('cargo')} />
                    <FormBox label="Quantity" type="number" min="1" step="1" required {...box('quantity')} />
                    <FormBox label="Total weight in kg (optional)" type="number" min="0" step="any" {...box('weight_kg')} />
                    <FormBox label="Anything else? (optional)" type="textarea" maxLength={1000} isWide {...box('notes')} />
                </div>
            </section>
            <section className="trip-section">
                <h2>ABOUT YOU</h2>
                <div className="profile-form fuel-form">
                    <FormBox label="Your company" maxLength={100} autoComplete="organization" required {...box('company_name')} />
                    <FormBox label="Your name" maxLength={100} autoComplete="name" required {...box('contact_person')} />
                    <FormBox label="Phone, with the country code" type="tel" maxLength={20} autoComplete="tel" {...box('phone')} />
                    <FormBox label="Email" type="email" maxLength={254} autoComplete="email" {...box('email')} />
                </div>
                <p className="trip-note">Give a phone number, an email or both.</p>
            </section>
            <p role="status">{message}</p>
            <button className="orange-button" type="submit" disabled={isSaving}>{isSaving ? 'Sending...' : 'Send request'}</button>
        </form>
    );
}

// /request#code: a trucking company's own form, for its clients
function AskPage() {
    const code = useLocation().hash.slice(1);
    const [company, setCompany] = useState('');
    const [sent, setSent] = useState(null);
    const [message, setMessage] = useState('Loading the form...');

    useEffect(() => {
        let isCurrent = true;
        setCompany('');
        setSent(null);
        checkAskLink(code).then(({ data }) => {
            if (!isCurrent) return;
            setCompany(data.company);
            setMessage('');
        }).catch((error) => isCurrent && setMessage(error.response?.data?.detail || 'We could not load this form. Please refresh the page to try again.'));
        return () => { isCurrent = false; };
    }, [code]);

    return (
        <div className="trips-page">
            <header className="page-head">
                <div>
                    <h1 className="info-title">ASK FOR A TRUCK</h1>
                    {company && !sent && <p>Your request goes to {company}. They will contact you to agree the price and time.</p>}
                </div>
            </header>
            <p role="status">{message}</p>
            {company && !sent && <AskForm code={code} onSent={setSent} />}
            {sent && (
                <section className="trip-section just-decided" role="status">
                    <h2>Your request was sent</h2>
                    <p>{sent.company} has it as request {sent.reference}. They will contact you. Nothing is booked until they do.</p>
                    <button className="plain-button" type="button" onClick={() => setSent(null)}>Send another request</button>
                </section>
            )}
        </div>
    );
}

export default AskPage;
