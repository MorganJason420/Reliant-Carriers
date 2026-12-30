import Sidebar, { MenuLink } from './Sidebar';

// Menu for owners and dispatchers. Only owners manage the team. ELD logs are on each trip's page.
function AdminSidebar({ user, unread, onLogout }) {
    return (
        <Sidebar user={user} unread={unread} badge="ADMIN PORTAL" onLogout={onLogout}>
            <div className="nav-section">
                <small className="section-title">OPERATIONS</small>
                <MenuLink to="/agent" icon="agent">Agent</MenuLink>
                <MenuLink to="/sos" icon="sos">SOS alerts</MenuLink>
                <MenuLink to="/map" icon="map">Map</MenuLink>
                <MenuLink to="/warehouses" icon="warehouse">Warehouses</MenuLink>
                <MenuLink to="/trips" icon="trips">Trips</MenuLink>
                <MenuLink to="/regular" icon="repeat">Regular trips</MenuLink>
                <MenuLink to="/requests" icon="inbox">Requests</MenuLink>
                <MenuLink to="/returns" icon="back">Return loads</MenuLink>
                <MenuLink to="/borders" icon="border">Borders</MenuLink>
                <MenuLink to="/fleet" icon="truck">Fleet</MenuLink>
                <MenuLink to="/maintenance" icon="wrench">Maintenance</MenuLink>
                <MenuLink to="/documents" icon="paper">Documents</MenuLink>
                <MenuLink to="/fuel" icon="fuel">Fuel checks</MenuLink>
                <MenuLink to="/drivers" icon="person">Drivers</MenuLink>
                <MenuLink to="/clients" icon="building">Clients</MenuLink>
                <MenuLink to="/sites" icon="clock">Scorecards</MenuLink>
                {user.role === 'owner' && <MenuLink to="/money" icon="money">Money</MenuLink>}
                {user.role === 'owner' && <MenuLink to="/invoices" icon="bill">Invoices</MenuLink>}
                {user.role === 'owner' && <MenuLink to="/team" icon="people">Team</MenuLink>}
            </div>
        </Sidebar>
    );
}

export default AdminSidebar;
