import { useState } from 'react';

// The app sends nothing itself. These open the person's own WhatsApp or email with the words filled in.
// contact is { phone, email }, and either may be missing.
export function SendButtons({ message, subject, contact = {} }) {
    const [copied, setCopied] = useState('');
    const text = encodeURIComponent(message);
    // WhatsApp needs the country code. Without one it asks who to send to.
    const phone = contact.phone?.trim().startsWith('+') ? contact.phone.replace(/\D/g, '') : '';
    const copy = async () => {
        try {
            await navigator.clipboard.writeText(message);
            setCopied('Copied.');
        } catch {
            setCopied('We could not copy it. Please select the message and copy it yourself.');
        }
    };
    return (
        <>
            <div className="form-buttons">
                <a className="plain-button button-link" href={`https://wa.me/${phone}?text=${text}`} target="_blank" rel="noopener noreferrer">Open in WhatsApp</a>
                {contact.email && <a className="plain-button button-link" href={`mailto:${encodeURIComponent(contact.email)}?subject=${encodeURIComponent(subject)}&body=${text}`}>Open in email</a>}
                <button className="plain-button" type="button" onClick={copy}>Copy message</button>
            </div>
            <p role="status" className="after-form">{copied}</p>
        </>
    );
}

export function LinkBox({ id, label, link }) {
    const [copied, setCopied] = useState(false);
    const copy = async () => {
        try {
            await navigator.clipboard.writeText(link);
            setCopied(true);
        } catch {
            setCopied(false); // some browsers refuse, but the link can still be selected
        }
    };
    return (
        <div className="new-invite">
            <label htmlFor={id}>{label}</label>
            <input id={id} type="text" readOnly value={link} onFocus={(e) => e.target.select()} />
            <button type="button" className="profile-save" onClick={copy}>{copied ? 'Copied' : 'Copy link'}</button>
        </div>
    );
}
