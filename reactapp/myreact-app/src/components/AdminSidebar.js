import Sidebar from './Sidebar';

// Pages that aren't built yet. When one is ready, replace it with a NavLink.
const comingSoon = ['Fleet Management', 'Approve Accounts', 'ELD Logs', 'Live Map'];

function AdminSidebar({ user, onLogout }) {
    return (
        <Sidebar user={user} badge="ADMIN PORTAL" onLogout={onLogout}>
            <div className="nav-section admin-section">
                <small className="section-title">ADMIN & LOGISTICS</small>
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
