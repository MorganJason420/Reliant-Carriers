import { useEffect, useState } from 'react';
import '../components.css';
import { getProfile } from '../api';
import TripMap from './TripMap';

// Shown in the time zone of the driver's own phone or computer
const formatTime = (time) =>
    new Date(time).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });

// These are optional in Django, so they can be empty. 0 is a real answer.
const orNotSet = (value, unit = '') => (value == null ? 'Not set' : `${value}${unit}`);

const newestFirst = (a, b) => new Date(b.pickup_time) - new Date(a.pickup_time);

function TripsPage({ onLogout }) {
    const [trips, setTrips] = useState(null); // null until they have loaded
    const [selectedId, setSelectedId] = useState(null);
    const [failed, setFailed] = useState(false);

    useEffect(() => {
        getProfile()
            .then((response) => setTrips([...response.data.trips].sort(newestFirst)))
            .catch((error) => {
                if (error.response?.status === 401) onLogout();
                else setFailed(true);
            });
    }, [onLogout]);

    // The newest trip is shown until the driver picks another
    const selected = trips?.find((trip) => trip.id === selectedId) || trips?.[0];

    let message = '';
    if (failed) message = 'We could not load your trips. Please refresh the page to try again.';
    else if (!trips) message = 'Loading your trips...';
    else if (!selected) message = 'You have no trips yet. They will show here once you are given one.';

    return (
        <div className="trips-page">
            <h1 className="info-title">MY TRIPS</h1>
            <p role="status">{message}</p>

            {selected && (
                <div className="trips-layout">
                    <ul className="trip-list">
                        {trips.map((trip) => (
                            <li key={trip.id}>
                                <button
                                    type="button"
                                    className="trip-card"
                                    aria-pressed={trip.id === selected.id}
                                    onClick={() => setSelectedId(trip.id)}
                                >
                                    <strong>Trip {trip.id}</strong>
                                    <span>Pickup: {formatTime(trip.pickup_time)}</span>
                                    <span>Drop-off: {formatTime(trip.drop_off_time)}</span>
                                </button>
                            </li>
                        ))}
                    </ul>

                    <section className="trip-details" aria-label={`Trip ${selected.id} details`}>
                        <TripMap trip={selected} />
                        <p className="trip-note">The dashed line joins pickup and drop-off. It is not the road route.</p>
                        <dl className="trip-facts">
                            <div>
                                <dt>Distance</dt>
                                <dd>{orNotSet(selected.estimated_distance_miles, ' miles')}</dd>
                            </div>
                            <div>
                                <dt>Estimated time</dt>
                                <dd>{orNotSet(selected.estimated_duration_hours, ' hours')}</dd>
                            </div>
                            <div>
                                <dt>Fuel stops</dt>
                                <dd>{orNotSet(selected.fuel_stops_required)}</dd>
                            </div>
                        </dl>
                    </section>
                </div>
            )}
        </div>
    );
}

export default TripsPage;
