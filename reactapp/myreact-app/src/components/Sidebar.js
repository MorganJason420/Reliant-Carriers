import { useState } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import '../components.css';
import logo from '../images/1.jpg';
import { homePathFor } from '../homePath';

// Same width as the phone rules in components.css
const isSmallScreen = () => window.innerWidth <= 900;

// The menu frame shared by drivers and admins: logo, general links and logout.
// Each role passes its own extra items as children.
// On computers the menu slides out when the mouse reaches the left edge (see MENU ON HOVER in
// components.css). The button and isOpen are only for screens without a mouse: phones and tablets.
function Sidebar({ user, badge, onLogout, children }) {
    const [isOpen, setIsOpen] = useState(() => !isSmallScreen());
    const navigate = useNavigate();

    // On phones the menu covers the page, so close it after choosing a link.
    // This sits on the whole menu, so links added by each role get it too.
    const handleMenuClick = (e) => {
        if (isSmallScreen() && e.target.closest('a')) setIsOpen(false);
    };

    const handleLogout = () => {
        onLogout(); // Clears the user and token in App.js
        navigate('/login');
    };

    return (
        <>
            <button
                className="hamburger-btn"
                onClick={() => setIsOpen(!isOpen)}
                aria-label={isOpen ? 'Close menu' : 'Open menu'}
                aria-expanded={isOpen}
            >
                {isOpen ? '✕' : '☰'}
            </button>

            <div className={`sidebar ${isOpen ? 'open' : 'closed'}`}>
                <div className="sidebar-header">
                    <img src={logo} alt="" className="sidebar-logo" />
                    <div>
                        <div className="brand-name">RELIANT CARRIERS</div>
                        <div className="sidebar-company">{user.company}</div>
                        <span className="user-badge">{badge}</span>
                    </div>
                </div>

                <nav className="sidebar-content" onClick={handleMenuClick}>
                    <div className="nav-section">
                        <small className="section-title">GENERAL</small>
                        <NavLink to={homePathFor(user)}>Home</NavLink>
                        <NavLink to="/about">About</NavLink>
                        <NavLink to="/contact">Contact Us</NavLink>
                        <NavLink to="/email">My Email</NavLink>
                        <NavLink to="/password">Change Password</NavLink>
                    </div>
                    {children}
                </nav>

                <div className="sidebar-footer">
                    <button className="logout-btn" onClick={handleLogout}>Logout</button>
                </div>
            </div>

            {isOpen && <div className="overlay" onClick={() => setIsOpen(false)}></div>}
        </>
    );
}

export default Sidebar;
