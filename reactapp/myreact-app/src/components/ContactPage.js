import { useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { sendMessage } from '../api';
import { contactInfo, emailLink, phoneLink } from '../contactInfo';
import AccountForm from './AccountForm';
import { PageHero } from './SiteParts';

const fields = [
    { name: 'name', label: 'Your name', autoComplete: 'name', maxLength: 100 },
    { name: 'company', label: 'Company (optional)', autoComplete: 'organization', maxLength: 100, required: false },
    { name: 'email', label: 'Your email', type: 'email', autoComplete: 'email', maxLength: 254 },
    { name: 'message', label: 'Message', type: 'textarea', maxLength: 5000, isWide: true },
];

function ContactPage() {
    const [sent, setSent] = useState('');
    return (
        <div className="landing">
            <PageHero eyebrow="Talk to us" title="CONTACT">
                <p>Ask us how Reliant Carriers can help your trucking company, or tell us what you need from trucking software. We answer from Nairobi, Kenya.</p>
            </PageHero>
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
                    <div>
                        <dt>Quick answers</dt>
                        <dd><Link to="/faq">Questions people ask</Link></dd>
                        <dd><Link to="/countries">What is included for your country</Link></dd>
                        <dd><Link to="/free-trial">How the free trial works</Link></dd>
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
