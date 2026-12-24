import { useState } from 'react';
import '../components.css';
import { Link, NavLink } from 'react-router-dom';

const pages = [
    ['/', 'Home'], ['/features', 'Features'], ['/how-it-works', 'How it works'], ['/who-its-for', "Who it's for"],
    ['/countries', 'Countries'], ['/free-trial', 'Free trial'], ['/about', 'About'],
];

function Navbar() {
    const [isOpen, setIsOpen] = useState(false); // only matters on small screens, where the links are hidden
    return (
        <nav className={`navbar ${isOpen ? 'open' : ''}`} aria-label="Main menu" onClick={(e) => e.target.closest('a') && setIsOpen(false)}>
            <Link className="brand" to="/" aria-label="Reliant Carriers home">
                <img src={`${process.env.PUBLIC_URL}/logo.svg`} alt="" width="40" height="40" />
                <span>RELIANT CARRIERS</span>
            </Link>
            <button className="nav-toggle" type="button" aria-expanded={isOpen} onClick={() => setIsOpen(!isOpen)}>{isOpen ? 'Close' : 'Menu'}</button>
            <div className="nav-links">
                {pages.map(([to, name]) => <NavLink key={to} to={to} end={to === '/'}>{name}</NavLink>)}
                <Link className="nav-login" to="/login">Login</Link>
                <Link className="nav-start" to="/signup">Get Started</Link>
            </div>
        </nav>
    );
}

export default Navbar;
