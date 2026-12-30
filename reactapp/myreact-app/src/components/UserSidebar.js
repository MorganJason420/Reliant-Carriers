import Sidebar, { MenuLink } from './Sidebar';

// Driver menu. Duty logs are on each trip's own page.
function UserSidebar({ user, unread, onLogout }) {
    return (
        <Sidebar user={user} unread={unread} badge="DRIVER PORTAL" onLogout={onLogout}>
            <div className="nav-section">
                <small className="section-title">MY WORK</small>
                <MenuLink to="/trips" icon="trips">My Trips</MenuLink>
                <MenuLink to="/map" icon="map">Map</MenuLink>
                <MenuLink to="/maintenance" icon="wrench">My Truck</MenuLink>
                <MenuLink to="/documents" icon="paper">Documents</MenuLink>
                <MenuLink to="/sos" icon="sos">SOS</MenuLink>
                <MenuLink to="/profile" icon="person">Profile</MenuLink>
            </div>
        </Sidebar>
    );
}

export default UserSidebar;
