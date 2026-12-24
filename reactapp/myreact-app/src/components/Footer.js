import { Link } from 'react-router-dom';
import '../components.css';
import { contactInfo, emailLink, phoneLink } from '../contactInfo';

function Footer() {
    return(
        <footer className="footer-container">
            <div className="footer-header">
                <h2>RELIANT CARRIERS</h2>
                <p>Reliant Carriers is a trucking logistics company.</p>
                <Link to="/about" className="footer-button">About Us</Link>
            </div>
            <div className="footer-body">
                <h3>Office Info</h3>
                <p><a href={phoneLink}>{contactInfo.phone}</a></p>
                <p><a href={emailLink}>{contactInfo.email}</a></p>
                <p>{contactInfo.location}</p>
            </div>
            <div className="footer-bottom">
                <h3>Newsletter</h3>
                <p>Subscribe to our newsletter to get our latest updates and news</p>
            </div>
        </footer>
    )
}
export default Footer;
