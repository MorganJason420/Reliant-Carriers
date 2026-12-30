import { useState } from 'react';
import { keepAndSend } from '../outbox';
import { whereAmI } from '../whereAmI';
import FormBox from './FormBox';

const empty = { part: '', safety: '', note: '' };

// What is wrong with a truck. trucks is a list to choose from, the one being driven first. Kept on the phone without a signal.
function ReportProblem({ trucks, parts, safeties, onSaved, onLogout }) {
    const [truck, setTruck] = useState(trucks[0].id);
    const [form, setForm] = useState(empty);
    const [errors, setErrors] = useState({});
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);

    const send = async (e) => {
        e.preventDefault();
        const at = Date.now(); // finding the place takes a moment
        setErrors({});
        if (!form.safety) {
            setMessage('Choose if the truck is safe to drive.');
            return;
        }
        setMessage('Saving...');
        setIsSaving(true);
        try {
            const isSent = await keepAndSend('problem', null, { ...form, note: form.note.trim(), truck, ...await whereAmI() }, at);
            const isUnsafe = form.safety === 'unsafe';
            setForm(empty);
            setMessage(isSent ? `Your report was saved. ${isUnsafe ? 'Do not drive this truck until it is repaired or checked.' : 'You will see here how it ends.'}`
                : `No signal. Your report is kept on your phone and sent when the signal returns.${isUnsafe ? ' Do not drive this truck, and call your office if you can.' : ''}`);
            if (isSent) onSaved();
        } catch (error) {
            const reasons = error.response?.data;
            if (error.response?.status === 401) onLogout();
            else {
                setErrors(reasons || {});
                setMessage(reasons?.detail || 'Please check the details above.');
            }
        } finally {
            setIsSaving(false);
        }
    };
    const box = (name) => ({ id: `problem-${name}`, value: form[name], error: errors[name], onChange: (value) => setForm({ ...form, [name]: value }) });

    return (
        <form className="profile-form fuel-form" onSubmit={send}>
            {trucks.length > 1 && (
                <FormBox id="problem-truck" label="Truck" type="select" required options={trucks.map(({ id, name }) => [id, name])} value={truck} error={errors.truck} onChange={(value) => setTruck(Number(value))} />
            )}
            <FormBox label="What is wrong?" type="select" options={parts} required {...box('part')} />
            <FormBox label={form.part === 'other' ? 'Describe it' : 'Describe it (optional)'} maxLength={300} required={form.part === 'other'} {...box('note')} />
            <fieldset className="choices wide-box">
                <legend>Can it be driven?</legend>
                {safeties.map(([value, label]) => (
                    <label key={value} className={value}>
                        <input type="radio" name="safety" value={value} checked={form.safety === value} onChange={() => setForm({ ...form, safety: value })} />
                        <span>{label}</span>
                    </label>
                ))}
            </fieldset>
            <div className="form-buttons"><button className="profile-save" type="submit" disabled={isSaving}>Report the problem</button></div>
            <p className="fuel-message" role="status">{message}</p>
        </form>
    );
}

export default ReportProblem;
