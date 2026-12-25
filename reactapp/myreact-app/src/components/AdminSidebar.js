import Icon from './Icon';
import Sidebar, { MenuLink } from './Sidebar';

// Pages that aren't built yet. When one is ready, replace it with a NavLink.
const comingSoon = ['Live Map'];

// Menu for owners and dispatchers. Only owners manage the team. ELD logs are on each trip's page.
function AdminSidebar({ user, unread, onLogout }) {
    return (
        <Sidebar user={user} unread={unread} badge="ADMIN PORTAL" onLogout={onLogout}>
            <div className="nav-section">
                <small className="section-title">OPERATIONS</small>
                <MenuLink to="/agent" icon="agent">Agent</MenuLink>
                <MenuLink to="/trips" icon="trips">Trips</MenuLink>
                <MenuLink to="/requests" icon="inbox">Requests</MenuLink>
                <MenuLink to="/borders" icon="border">Borders</MenuLink>
                <MenuLink to="/fleet" icon="truck">Fleet</MenuLink>
                <MenuLink to="/drivers" icon="person">Drivers</MenuLink>
                <MenuLink to="/clients" icon="building">Clients</MenuLink>
                {user.role === 'owner' && <MenuLink to="/money" icon="money">Money</MenuLink>}
                {user.role === 'owner' && <MenuLink to="/invoices" icon="bill">Invoices</MenuLink>}
                {user.role === 'owner' && <MenuLink to="/team" icon="people">Team</MenuLink>}
                {comingSoon.map((name) => (
                    <button key={name} className="nav-btn" disabled>
                        <Icon name="map" /><span>{name}</span> <span className="soon-label">Soon</span>
                    </button>
                ))}
            </div>
        </Sidebar>
    );
}

export default AdminSidebar;
