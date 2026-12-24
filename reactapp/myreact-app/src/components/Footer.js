import { Link } from 'react-router-dom';
import '../components.css';
import { contactInfo, emailLink, phoneLink } from '../contactInfo';

function Footer() {
    return (
        <footer className="footer">
            <div>
                <strong>RELIANT CARRIERS</strong>
                <p>Management software for trucking companies.</p>
            </div>
            <div className="footer-links">
                <Link to="/about">About Us</Link>
                <a href={phoneLink}>{contactInfo.phone}</a>
                <a href={emailLink}>{contactInfo.email}</a>
                <span>{contactInfo.location}</span>
            </div>
        </footer>
    );
}

export default Footer;
