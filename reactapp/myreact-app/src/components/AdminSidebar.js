import { NavLink } from 'react-router-dom';
import Sidebar from './Sidebar';

// Pages that aren't built yet. When one is ready, replace it with a NavLink.
const comingSoon = ['Live Map'];

// Menu for owners and dispatchers. Only owners manage the team. ELD logs are on each trip's page.
function AdminSidebar({ user, onLogout }) {
    return (
        <Sidebar user={user} badge="ADMIN PORTAL" onLogout={onLogout}>
            <div className="nav-section admin-section">
                <small className="section-title">ADMIN & LOGISTICS</small>
                <NavLink to="/trips">Trips</NavLink>
                <NavLink to="/fleet">Fleet</NavLink>
                <NavLink to="/drivers">Drivers</NavLink>
                <NavLink to="/clients">Clients</NavLink>
                {user.role === 'owner' && <NavLink to="/team">Team</NavLink>}
                {comingSoon.map((name) => (
                    <button key={name} className="nav-btn" disabled>
                        {name} <span className="soon-label">Soon</span>
                    </button>
                ))}
            </div>
        </Sidebar>
    );
}

export default AdminSidebar;
