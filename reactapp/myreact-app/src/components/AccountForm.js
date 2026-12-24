import { useState } from 'react';
import '../components.css';
import FormBox from './FormBox';

// The form on the password, email and contact pages. send gets what was typed, and onDone gets Django's answer.
function AccountForm({ fields, buttonText, send, onDone }) {
    const [form, setForm] = useState(() => Object.fromEntries(fields.map(({ name }) => [name, ''])));
    const [errors, setErrors] = useState({});
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);

    const handleSubmit = async (e) => {
        e.preventDefault();
        setErrors({});
        setMessage('');
        setIsSaving(true);
        try {
            onDone((await send(form)).data);
        } catch (error) {
            const reasons = error.response?.data;
            if (error.response?.status === 400 && !reasons.detail) setErrors(reasons);
            else setMessage(reasons?.detail || 'That did not work. Please try again.');
        } finally {
            setIsSaving(false);
        }
    };

    return (
        <form className="profile-form" onSubmit={handleSubmit}>
            {fields.map(({ name, ...field }) => (
                <FormBox
                    key={name} id={`account-${name}`} value={form[name]} error={errors[name]} required
                    onChange={(value) => setForm({ ...form, [name]: value })} {...field}
                />
            ))}
            <button className="profile-save" type="submit" disabled={isSaving}>{isSaving ? 'Please wait...' : buttonText}</button>
            <p className="fuel-message" role="status">{message}</p>
        </form>
    );
}

export default AccountForm;
