import { Link } from 'react-router-dom';
import { formatTime, statusLabel, tripTitle } from '../tripText';

// One trip in a list. The driver and client are only sent to the office.
function TripCard({ trip, lateText }) {
    return (
        <Link className="trip-card" to={`/trips/${trip.id}`}>
            <span className="trip-chips">
                <span className={`chip ${trip.status || ''}`}>{statusLabel(trip)}</span>
                {trip.is_late && <span className="chip late">{lateText}</span>}
            </span>
            <strong>{tripTitle(trip)}</strong>
            <span>Pickup: {formatTime(trip.pickup_time)}</span>
            <span>Drop-off: {formatTime(trip.drop_off_time)}</span>
            <span>Truck: {trip.vehicle || 'Not set'}</span>
            {trip.driver && <span>Driver: {trip.driver}</span>}
            {trip.client && <span>Client: {trip.client}</span>}
        </Link>
    );
}

export const TripCards = ({ trips, lateText }) => (
    <ul className="trip-list">
        {trips.map((trip) => <li key={trip.id}><TripCard trip={trip} lateText={lateText} /></li>)}
    </ul>
);
