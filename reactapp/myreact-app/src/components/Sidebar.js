import { useEffect, useId, useState } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import '../components.css';
import { homePathFor } from '../homePath';
import { helpPages } from '../menu';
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

// Links under one name. The group with the open page is open, and the others open with a press.
export function MenuGroup({ name, icon, pages }) {
    const { pathname } = useLocation();
    const isHere = pages.some(([to]) => pathname === to || pathname.startsWith(`${to}/`));
    const [isOpen, setIsOpen] = useState(isHere);
    const id = useId();
    useEffect(() => { setIsOpen(isHere); }, [isHere]);
    return (
        <div className={`menu-group ${isHere ? 'here' : ''}`}>
            <button type="button" aria-expanded={isOpen} aria-controls={id} onClick={() => setIsOpen(!isOpen)}><Icon name={icon} /><span>{name}</span></button>
            <div id={id} hidden={!isOpen}>{pages.map(([to, page]) => <NavLink key={to} to={to}>{page}</NavLink>)}</div>
        </div>
    );
}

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
                        <div className="brand-name">Reliant Carriers</div>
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
                        <MenuGroup name="Account and help" icon="info" pages={helpPages} />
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
