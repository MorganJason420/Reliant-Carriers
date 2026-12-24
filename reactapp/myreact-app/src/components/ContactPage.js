import { useState } from 'react';
import '../components.css';
import { sendMessage } from '../api';
import { contactInfo, emailLink, phoneLink } from '../contactInfo';
import AccountForm from './AccountForm';

const fields = [
    { name: 'name', label: 'Your name', autoComplete: 'name', maxLength: 100 },
    { name: 'company', label: 'Company (optional)', autoComplete: 'organization', maxLength: 100, required: false },
    { name: 'email', label: 'Your email', type: 'email', autoComplete: 'email', maxLength: 254 },
    { name: 'message', label: 'Message', type: 'textarea', maxLength: 5000, isWide: true },
];

function ContactPage() {
    const [sent, setSent] = useState('');
    return (
        <div className="info-page">
            <header>
                <p className="eyebrow">Talk to us</p>
                <h1 className="info-title">CONTACT</h1>
                <p className="lead">Ask us how Reliant Carriers can help your trucking company, or tell us what you need from trucking software.</p>
            </header>
            <div className="contact-grid">
                <dl className="contact-list">
                    <div>
                        <dt>Phone</dt>
                        <dd><a href={phoneLink}>{contactInfo.phone}</a></dd>
                    </div>
                    <div>
                        <dt>Email</dt>
                        <dd><a href={emailLink}>{contactInfo.email}</a></dd>
                    </div>
                    <div>
                        <dt>Office</dt>
                        <dd>{contactInfo.location}</dd>
                    </div>
                </dl>
                <section>
                    <h2>SEND US A MESSAGE</h2>
                    {sent ? <p role="status">{sent}</p> : (
                        <AccountForm fields={fields} buttonText="Send message" send={sendMessage} onDone={({ message }) => setSent(message)} />
                    )}
                </section>
            </div>
        </div>
    );
}

export default ContactPage;
