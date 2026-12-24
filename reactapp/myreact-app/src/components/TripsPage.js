import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { getTrips } from '../api';
import { formatTime, statusLabel, tripTitle } from '../tripText';

function TripsPage({ onLogout }) {
    const [trips, setTrips] = useState(null); // null until they have loaded
    const [failed, setFailed] = useState(false);

    useEffect(() => {
        getTrips()
            .then((response) => setTrips(response.data))
            .catch((error) => {
                if (error.response?.status === 401) onLogout();
                else setFailed(true);
            });
    }, [onLogout]);

    let message = '';
    if (failed) message = 'We could not load your trips. Please refresh the page to try again.';
    else if (!trips) message = 'Loading your trips...';
    else if (trips.length === 0) message = 'You have no trips yet. They will show here once you are given one.';

    return (
        <div className="trips-page">
            <h1 className="info-title">MY TRIPS</h1>
            <p role="status">{message}</p>

            <ul className="trip-list">
                {trips?.map((trip) => (
                    <li key={trip.id}>
                        <Link className="trip-card" to={`/trips/${trip.id}`}>
                            <strong>{tripTitle(trip)}</strong>
                            <span>{statusLabel(trip)}</span>
                            <span>Pickup: {formatTime(trip.pickup_time)}</span>
                            <span>Drop-off: {formatTime(trip.drop_off_time)}</span>
                            <span>Truck: {trip.vehicle || 'Not set'}</span>
                        </Link>
                    </li>
                ))}
            </ul>
        </div>
    );
}

export default TripsPage;
