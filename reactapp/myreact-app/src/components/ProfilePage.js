import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { getProfile, saveProfile } from '../api';

// maxLength matches the limits on the Driver model in Django
const fields = [
    { name: 'firstname', label: 'First name', maxLength: 15, required: true },
    { name: 'lastname', label: 'Last name', maxLength: 15, required: true },
    { name: 'phone', label: 'Phone', type: 'tel', maxLength: 15 },
    { name: 'city', label: 'City', maxLength: 50 },
    { name: 'state', label: 'State / County', maxLength: 50 },
];

// Keeps only the editable fields. Django sends null for empty ones, but form boxes need ''.
const toForm = (profile) =>
    Object.fromEntries(fields.map(({ name }) => [name, profile[name] || '']));

function ProfilePage({ user, onLogout }) {
    const [form, setForm] = useState(null); // null until the profile has loaded
    const [errors, setErrors] = useState({}); // e.g. { email: ['Enter a valid email address.'] }
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);

    useEffect(() => {
        getProfile()
            .then((response) => setForm(toForm(response.data)))
            .catch((error) => {
                if (error.response?.status === 401) onLogout();
                else setMessage('We could not load your profile. Please refresh the page to try again.');
            });
    }, [onLogout]);

    const handleChange = (e) => {
        setForm({ ...form, [e.target.name]: e.target.value });
        setMessage('');
    };

    const handleSubmit = async (e) => {
        e.preventDefault();
        setErrors({});
        setMessage('');
        setIsSaving(true);
        try {
            const response = await saveProfile(form);
            setForm(toForm(response.data));
            setMessage('Your profile has been saved.');
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else if (error.response?.status === 400) setErrors(error.response.data);
            else setMessage(error.response?.data?.detail || 'We could not save your profile. Please try again.');
        } finally {
            setIsSaving(false);
        }
    };

    return (
        <div className="profile-page">
            <h1 className="info-title">MY PROFILE</h1>
            <p className="profile-username">Username: {user.username}</p>
            <p className="profile-username"><Link className="back-link" to="/email">Change my email</Link></p>

            {form && (
                <form className="profile-form" onSubmit={handleSubmit}>
                    {fields.map(({ name, label, type = 'text', maxLength, required }) => (
                        <div key={name}>
                            <label htmlFor={name}>{label}</label>
                            <input
                                id={name}
                                name={name}
                                type={type}
                                maxLength={maxLength}
                                required={required}
                                value={form[name]}
                                onChange={handleChange}
                                aria-invalid={Boolean(errors[name])}
                                aria-describedby={errors[name] ? `${name}-error` : undefined}
                            />
                            {errors[name] && (
                                <p id={`${name}-error`} className="field-error">{[].concat(errors[name]).join(' ')}</p>
                            )}
                        </div>
                    ))}
                    <button className="profile-save" type="submit" disabled={isSaving}>
                        {isSaving ? 'Saving...' : 'Save changes'}
                    </button>
                </form>
            )}

            <p className="profile-message" role="status">{message}</p>
        </div>
    );
}

export default ProfilePage;
