import { useState } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import '../components.css';
import { homePathFor } from '../homePath';
import Icon from './Icon';

// Same width as the phone rules in components.css
const isSmallScreen = () => window.innerWidth <= 900;

export const MenuLink = ({ to, icon, count = 0, children }) => (
    <NavLink to={to}>
        <Icon name={icon} /><span>{children}</span>
        {/* Screen readers hear this number on the bell above the page instead */}
        {count > 0 && <span className="menu-count" aria-hidden="true">{count > 99 ? '99+' : count}</span>}
    </NavLink>
);

// The menu frame shared by drivers and admins: logo, general links and logout.
// Each role passes its own extra items as children.
// On computers the menu slides out when the mouse reaches the left edge (see MENU ON HOVER in
// components.css). The button and isOpen are only for screens without a mouse: phones and tablets.
function Sidebar({ user, unread, badge, onLogout, children }) {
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
                    <img src={`${process.env.PUBLIC_URL}/logo.svg`} alt="" className="sidebar-logo" />
                    <div className="menu-text">
                        <div className="brand-name">RELIANT CARRIERS</div>
                        <div className="sidebar-company">{user.company}</div>
                        <span className="user-badge">{badge}</span>
                    </div>
                </div>

                <nav className="sidebar-content" onClick={handleMenuClick}>
                    <div className="nav-section">
                        <MenuLink to={homePathFor(user)} icon="home">Home</MenuLink>
                        <MenuLink to="/notifications" icon="bell" count={unread}>Notifications</MenuLink>
                    </div>
                    {children}
                    <div className="nav-section">
                        <small className="section-title">ACCOUNT AND HELP</small>
                        <MenuLink to="/email" icon="mail">My Email</MenuLink>
                        <MenuLink to="/password" icon="key">Change Password</MenuLink>
                        <MenuLink to="/how-it-works" icon="map">How it works</MenuLink>
                        <MenuLink to="/faq" icon="info">Questions</MenuLink>
                        <MenuLink to="/about" icon="globe">About</MenuLink>
                        <MenuLink to="/contact" icon="chat">Contact Us</MenuLink>
                    </div>
                </nav>

                <div className="sidebar-footer">
                    <button className="logout-btn" onClick={handleLogout}><Icon name="exit" /><span>Logout</span></button>
                </div>
            </div>

            {isOpen && <div className="overlay" onClick={() => setIsOpen(false)}></div>}
        </>
    );
}

export default Sidebar;
