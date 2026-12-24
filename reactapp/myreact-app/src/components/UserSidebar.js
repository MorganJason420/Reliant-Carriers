import { NavLink } from 'react-router-dom';
import Sidebar from './Sidebar';

// Driver menu. The ELD log link goes in here when that page is built.
function UserSidebar({ user, onLogout }) {
    return (
        <Sidebar user={user} badge="DRIVER PORTAL" onLogout={onLogout}>
            <div className="nav-section">
                <small className="section-title">MY WORK</small>
                <NavLink to="/trips">My Trips</NavLink>
            </div>
            <div className="nav-section">
                <small className="section-title">MY ACCOUNT</small>
                <NavLink to="/profile">Profile</NavLink>
            </div>
        </Sidebar>
    );
}

export default UserSidebar;
