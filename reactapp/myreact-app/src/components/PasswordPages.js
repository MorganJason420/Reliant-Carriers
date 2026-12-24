import { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import '../components.css';
import { changePassword, forgotPassword, resetPassword } from '../api';
import AccountForm from './AccountForm';

const newPasswordFields = [
    { name: 'new_password', label: 'New password', type: 'password', autoComplete: 'new-password', maxLength: 128 },
    { name: 'confirm_password', label: 'Type it again', type: 'password', autoComplete: 'new-password' },
];

// Asks for a link by email
export function ForgotPasswordPage() {
    const [sent, setSent] = useState('');
    return (
        <div className="profile-page">
            <h1 className="info-title">FORGOT PASSWORD</h1>
            {sent ? <p className="profile-message" role="status">{sent}</p> : (
                <AccountForm
                    fields={[{ name: 'account', label: 'Your username or email', autoComplete: 'username', autoCapitalize: 'none', maxLength: 254 }]}
                    buttonText="Send me a link" send={forgotPassword} onDone={({ message }) => setSent(message)}
                />
            )}
            <p className="profile-message"><Link className="back-link" to="/login">Back to login</Link></p>
        </div>
    );
}

// Opened from the email: /reset-password#uid=...&token=...
export function ResetPasswordPage({ onLogout }) {
    const [done, setDone] = useState('');
    const link = Object.fromEntries(new URLSearchParams(useLocation().hash.slice(1)));
    return (
        <div className="profile-page">
            <h1 className="info-title">NEW PASSWORD</h1>
            {done ? <p className="profile-message" role="status">{done}</p> : (
                <AccountForm
                    fields={newPasswordFields} buttonText="Save new password"
                    send={(form) => resetPassword({ ...link, ...form })}
                    onDone={({ message }) => {
                        setDone(message);
                        onLogout(); // Django has ended every login of this account
                    }}
                />
            )}
            <p className="profile-message">
                <Link className="back-link" to={done ? '/login' : '/forgot-password'}>{done ? 'Go to login' : 'Ask for a new link'}</Link>
            </p>
        </div>
    );
}

// For anyone logged in
export function ChangePasswordPage({ onNewToken, onLogout }) {
    const [done, setDone] = useState(false);
    const send = (form) => changePassword(form).catch((error) => {
        if (error.response?.status === 401) onLogout();
        throw error;
    });
    return (
        <div className="profile-page">
            <h1 className="info-title">CHANGE PASSWORD</h1>
            {done ? <p className="profile-message" role="status">Your password has been changed. Your other devices have been logged out.</p> : (
                <AccountForm
                    fields={[
                        { name: 'current_password', label: 'Current password', type: 'password', autoComplete: 'current-password' },
                        ...newPasswordFields,
                    ]}
                    buttonText="Change password" send={send}
                    onDone={({ token }) => {
                        onNewToken(token);
                        setDone(true);
                    }}
                />
            )}
        </div>
    );
}
