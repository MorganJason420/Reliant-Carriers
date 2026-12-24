import { NavLink } from 'react-router-dom';
import Sidebar from './Sidebar';

// Driver menu. Trips and ELD log links go in here as those pages are built.
function UserSidebar({ user, onLogout }) {
    return (
        <Sidebar user={user} badge="DRIVER PORTAL" onLogout={onLogout}>
            <div className="nav-section">
                <small className="section-title">MY ACCOUNT</small>
                <NavLink to="/profile">Profile</NavLink>
            </div>
        </Sidebar>
    );
}

export default UserSidebar;
