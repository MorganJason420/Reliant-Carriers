import '../components.css';
import { Link, NavLink } from 'react-router-dom';

function Navbar() {
    return (
        <nav className="navbar">
            <Link className="brand" to="/" aria-label="Reliant Carriers home">
                <img src={`${process.env.PUBLIC_URL}/logo.svg`} alt="" width="40" height="40" />
                <span>RELIANT CARRIERS</span>
            </Link>
            <div className="nav-links">
                <NavLink to="/" end>Home</NavLink>
                <Link to="/#features">Features</Link>
                <NavLink to="/about">About</NavLink>
                <NavLink to="/contact">Contact Us</NavLink>
                <Link className="nav-login" to="/login">Login</Link>
            </div>
        </nav>
    );
}

export default Navbar;
