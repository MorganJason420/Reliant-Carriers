import '../components.css';
import contactImage from '../images/truck-driver-using-smartphone-for-navigation-at-sunset-in-a-transport-yard-free-photo.jpg';
import { contactInfo, emailLink, phoneLink } from '../contactInfo';

function ContactPage() {
    return (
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
    );
}

export default ContactPage;
