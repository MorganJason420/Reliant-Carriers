// The office menu in groups, used by the sidebar and the search box. Drivers have a short menu of their own.
const groups = [
    ['Trips', 'trips', [['/trips', 'Trips'], ['/regular', 'Regular trips'], ['/slots', 'Dock appointments'], ['/requests', 'Requests'], ['/returns', 'Return loads'], ['/borders', 'Borders']]],
    ['Trucks', 'truck', [['/fleet', 'Fleet'], ['/maintenance', 'Maintenance'], ['/fuel', 'Fuel checks'], ['/documents', 'Documents']]],
    ['People and places', 'people', [['/drivers', 'Drivers'], ['/clients', 'Clients'], ['/warehouses', 'Warehouses'], ['/sites', 'Scorecards'], ['/team', 'Team']]],
    ['Money', 'money', [['/money', 'Profit'], ['/invoices', 'Invoices'], ['/statements', 'Client statements']]],
];
const ownersOnly = ['/team', '/money', '/invoices', '/statements'];
export const single = [['/agent', 'Agent', 'agent'], ['/map', 'Map', 'map'], ['/sos', 'SOS alerts', 'sos']];

export const officeGroups = (role) => groups
    .map(([name, icon, pages]) => [name, icon, pages.filter(([to]) => role === 'owner' || !ownersOnly.includes(to))])
    .filter(([, , pages]) => pages.length > 0);

export const officePages = (role) => [...single.map(([to, name]) => [to, name]), ...officeGroups(role).flatMap(([, , pages]) => pages)];

export const helpPages = [['/email', 'My Email'], ['/password', 'Change Password'], ['/how-it-works', 'How it works'], ['/faq', 'Questions'], ['/about', 'About'], ['/contact', 'Contact Us']];
