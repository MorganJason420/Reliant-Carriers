// Wording shared by the trip list and the trip details page

export const statuses = {
    planned: 'Planned',
    in_progress: 'In progress',
    completed: 'Completed',
    cancelled: 'Cancelled',
};

export const statusLabel = (trip) => statuses[trip.status] || 'Status not set';

// "Juja to Embu", or "Trip 3" when there is no town near one of the ends
export const tripTitle = ({ id, pickup_location: from, drop_off_location: to }) =>
    from.place && to.place ? `${from.place} to ${to.place}` : `Trip ${id}`;

// Shown in the time zone of the driver's own phone or computer
export const formatTime = (time) =>
    new Date(time).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });

// Expiry dates have no time, so they must be the same day in every time zone
export const formatDate = (date) =>
    new Date(date).toLocaleDateString(undefined, { dateStyle: 'medium', timeZone: 'UTC' });

// A month like 2026-11
export const formatMonth = (month) =>
    new Date(`${month}-01`).toLocaleDateString(undefined, { month: 'long', year: 'numeric', timeZone: 'UTC' });

export const formatMoney = (cost, currency) =>
    new Intl.NumberFormat(undefined, { style: 'currency', currency, currencyDisplay: 'code' }).format(cost);

export const placeName = (location) => location.place || 'Unnamed place';

export const greeting = (hour = new Date().getHours()) =>
    (hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening');

// Straight-line distance, which is enough to place a truck on a drawing of a road
const between = (a, b) => {
    const rad = Math.PI / 180;
    const h = Math.sin(((b.lat - a.lat) * rad) / 2) ** 2
        + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(((b.lng - a.lng) * rad) / 2) ** 2;
    return Math.asin(Math.min(Math.sqrt(h), 1));
};

// How far along a trip is, from 0 to 1, by where its driver last recorded something
export const roadProgress = ({ status, pickup_location: from, drop_off_location: to, last_seen: seen }) => {
    if (status !== 'in_progress' || !seen) return 0;
    const done = between(from, seen);
    const total = done + between(seen, to);
    return total ? done / total : 0;
};
