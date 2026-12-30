import { officeGroups, single } from '../menu';
import Sidebar, { MenuGroup, MenuLink } from './Sidebar';

// Menu for owners and dispatchers. Which pages are in which group is in menu.js.
function AdminSidebar({ user, unread, onLogout }) {
    return (
        <Sidebar user={user} unread={unread} badge="Admin portal" onLogout={onLogout}>
            <div className="nav-section">
                {single.map(([to, name, icon]) => <MenuLink key={to} to={to} icon={icon}>{name}</MenuLink>)}
            </div>
            <div className="nav-section">
                {officeGroups(user.role).map(([name, icon, pages]) => <MenuGroup key={name} name={name} icon={icon} pages={pages} />)}
            </div>
        </Sidebar>
    );
}

export default AdminSidebar;
