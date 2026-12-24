import { useState } from 'react';
import '../components.css';
import { sendMessage } from '../api';
import contactImage from '../images/truck-driver-using-smartphone-for-navigation-at-sunset-in-a-transport-yard-free-photo.jpg';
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
        <>
            <div className="info-page">
                <div className="info-text">
                    <h1 className="info-title">CONTACT</h1>
                    <p>
                        Reach out to RELIANT CARRIERS to discover how our trucking services
                        can meet your transportation requirements and more.
                    </p>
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
                </div>
                <img src={contactImage} alt="Truck driver using a phone for navigation" className="info-image" />
            </div>
            <section className="contact-message">
                <h2>SEND US A MESSAGE</h2>
                {sent ? <p role="status">{sent}</p> : (
                    <AccountForm fields={fields} buttonText="Send message" send={sendMessage} onDone={({ message }) => setSent(message)} />
                )}
            </section>
        </>
    );
}

export default ContactPage;
