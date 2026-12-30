import { Link } from 'react-router-dom';
import { formatTime, statusLabel, tripTitle } from '../tripText';

// One trip in a list. The driver and client are only sent to the office.
function TripCard({ trip, lateText }) {
    const facts = [
        ['Pickup', formatTime(trip.pickup_time)], ['Drop-off', formatTime(trip.drop_off_time)], ['Truck', trip.vehicle || 'Not set'], ['Driver', trip.driver],
    ];
    return (
        <Link className="trip-card" to={`/trips/${trip.id}`}>
            <span>
                <strong>{tripTitle(trip)}</strong>
                {trip.client && <small>{trip.client}</small>}
                <span className="trip-chips">
                    <span className={`chip ${trip.status || ''}`}>{statusLabel(trip)}</span>
                    {trip.is_late && <span className="chip late">{lateText}</span>}
                </span>
            </span>
            {facts.filter(([, value]) => value).map(([name, value]) => <span key={name}><small>{name}</small> {value}</span>)}
        </Link>
    );
}

export const TripCards = ({ trips, lateText }) => (
    <ul className="trip-list">
        {trips.map((trip) => <li key={trip.id}><TripCard trip={trip} lateText={lateText} /></li>)}
    </ul>
);
