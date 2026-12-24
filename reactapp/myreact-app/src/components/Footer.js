import { Link } from 'react-router-dom';
import '../components.css';
import { contactInfo, emailLink, phoneLink } from '../contactInfo';
import { features } from '../siteContent';

const columns = [
    ['Features', features.map(({ slug, name }) => [`/features/${slug}`, name])],
    ['Learn', [['/how-it-works', 'How it works'], ['/who-its-for', "Who it's for"], ['/countries', 'Countries'], ['/free-trial', 'Free trial'], ['/demo', 'Live demo'], ['/faq', 'Questions']]],
    ['Company', [['/about', 'About Us'], ['/security', 'Security and privacy'], ['/contact', 'Contact Us']]],
];

function Footer() {
    return (
        <footer className="footer">
            <div className="footer-top">
                <div>
                    <strong>RELIANT CARRIERS</strong>
                    <p>Management software for trucking companies worldwide.</p>
                    <p><a href={phoneLink}>{contactInfo.phone}</a><br /><a href={emailLink}>{contactInfo.email}</a></p>
                </div>
                {columns.map(([name, links]) => (
                    <nav key={name} aria-label={name}>
                        <strong>{name}</strong>
                        <ul>{links.map(([to, text]) => <li key={to}><Link to={to}>{text}</Link></li>)}</ul>
                    </nav>
                ))}
            </div>
            <p className="footer-end">Designed and built in {contactInfo.location}. The duty log is not a certified ELD or tachograph.</p>
        </footer>
    );
}

export default Footer;
