import Sidebar from './Sidebar';

// Driver menu. Trips, ELD logs and profile links go in here as those pages are built.
function UserSidebar({ user, onLogout }) {
    return <Sidebar user={user} badge="DRIVER PORTAL" onLogout={onLogout} />;
}

export default UserSidebar;
