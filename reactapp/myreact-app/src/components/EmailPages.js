import { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import '../components.css';
import { changeEmail, confirmEmail, sendConfirmation } from '../api';
import AccountForm from './AccountForm';

// Shown above every page until the email is confirmed. account is { email, is_confirmed } from Django.
export function EmailBanner({ account }) {
    if (account?.is_confirmed !== false) return null;
    return (
        <p className="email-banner">
            {account.email ? 'Please confirm your email' : 'Please add your email'}, so you can get back in if you forget your password.{' '}
            <Link to="/email">{account.email ? 'Confirm it' : 'Add it'}</Link>
        </p>
    );
}

// For anyone logged in: see, confirm or change your email
export function EmailPage({ account, onChange, onLogout }) {
    const [message, setMessage] = useState('');
    const [isSending, setIsSending] = useState(false);
    const linkSent = (email) => `We have sent a link to ${email}. Open it to confirm this is your email.`;

    const handleSend = async () => {
        setIsSending(true);
        setMessage('');
        try {
            const { data } = await sendConfirmation();
            onChange(data);
            if (!data.is_confirmed) setMessage(linkSent(data.email));
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage(error.response?.data?.detail || 'We could not send the link. Please try again.');
        } finally {
            setIsSending(false);
        }
    };

    const handleChange = (form) => changeEmail(form).catch((error) => {
        if (error.response?.status === 401) onLogout();
        throw error;
    });

    return (
        <div className="profile-page">
            <h1 className="info-title">MY EMAIL</h1>
            {!account ? <p className="profile-message">Loading your email...</p> : (
                <>
                    <p className="profile-message">
                        {account.email || 'You have not added an email yet.'}{' '}
                        {account.email && (
                            <span className={`expiry-label ${account.is_confirmed ? 'valid' : 'expires_soon'}`}>
                                {account.is_confirmed ? 'Confirmed' : 'Not confirmed'}
                            </span>
                        )}
                    </p>
                    {account.email && !account.is_confirmed && (
                        <button className="profile-save" type="button" disabled={isSending} onClick={handleSend}>
                            {isSending ? 'Please wait...' : 'Send me a link'}
                        </button>
                    )}
                    <p className="profile-message" role="status">{message}</p>
                    <AccountForm
                        key={account.email} // empties the boxes after a change
                        fields={[
                            { name: 'email', label: account.email ? 'New email' : 'Your email', type: 'email', autoComplete: 'email', maxLength: 254 },
                            { name: 'current_password', label: 'Your password', type: 'password', autoComplete: 'current-password' },
                        ]}
                        buttonText={account.email ? 'Change email' : 'Add email'} send={handleChange}
                        onDone={(data) => {
                            onChange(data);
                            setMessage(data.is_confirmed ? 'Your email has been saved.' : linkSent(data.email));
                        }}
                    />
                </>
            )}
        </div>
    );
}

// Opened from the email: /confirm-email#token=...
// A button, because some email services open links by themselves to look for viruses.
export function ConfirmEmailPage({ onConfirmed }) {
    const [done, setDone] = useState('');
    const token = new URLSearchParams(useLocation().hash.slice(1)).get('token');
    return (
        <div className="profile-page">
            <h1 className="info-title">CONFIRM EMAIL</h1>
            {done ? <p className="profile-message" role="status">{done}</p> : (
                <AccountForm
                    fields={[]} buttonText="Yes, this is my email" send={() => confirmEmail(token)}
                    onDone={({ message }) => {
                        setDone(message);
                        onConfirmed();
                    }}
                />
            )}
            <p className="profile-message"><Link className="back-link" to="/">Go to Reliant Carriers</Link></p>
        </div>
    );
}
