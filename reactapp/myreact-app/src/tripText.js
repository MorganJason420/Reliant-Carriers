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
