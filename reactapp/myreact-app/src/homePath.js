// The roles Django gives people (see Membership in models.py), and where each belongs.
const homes = {
  owner: '/AdminHomePage',
  dispatcher: '/AdminHomePage',
  driver: '/UserHomePage',
};

export const roleNames = { owner: 'Owner', dispatcher: 'Dispatcher', driver: 'Driver' };

export const homePathFor = (user) => homes[user?.role] || '/login';

export const isDriver = (user) => user?.role === 'driver';
export const isOffice = (user) => user?.role === 'owner' || user?.role === 'dispatcher';

// Someone who logged in before companies existed has an old role, and must log in again
export const isKnownUser = (user) => Boolean(homes[user?.role]);
