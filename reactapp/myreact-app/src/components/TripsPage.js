import { useEffect, useState } from 'react';
import '../components.css';
import { getTrips } from '../api';
import { TripCards } from './TripCard';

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

            {trips && <TripCards trips={trips} />}
        </div>
    );
}

export default TripsPage;
