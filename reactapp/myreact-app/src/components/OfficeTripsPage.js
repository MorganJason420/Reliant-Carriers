import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { getOfficeTrips } from '../api';
import { formatTime, statusLabel, tripTitle } from '../tripText';

const lists = [['open', 'Open'], ['closed', 'Completed and cancelled']];

// Every trip in the company, for owners and dispatchers
function OfficeTripsPage({ onLogout }) {
    const [show, setShow] = useState('open');
    const [page, setPage] = useState(1);
    const [data, setData] = useState(null); // null while loading
    const [failed, setFailed] = useState(false);

    useEffect(() => {
        let isCurrent = true; // ignores a slow answer to a list that is no longer chosen
        setData(null);
        setFailed(false);
        getOfficeTrips(show, page)
            .then((response) => isCurrent && setData(response.data))
            .catch((error) => {
                if (error.response?.status === 401) onLogout();
                else if (isCurrent) setFailed(true);
            });
        return () => { isCurrent = false; };
    }, [show, page, onLogout]);

    let message = '';
    if (failed) message = 'We could not load your trips. Please refresh the page to try again.';
    else if (!data) message = 'Loading trips...';
    else if (data.trips.length === 0) message = 'There are no trips here yet.';

    return (
        <div className="trips-page">
            <h1 className="info-title">TRIPS</h1>
            <Link className="profile-save button-link" to="/trips/new">Create a trip</Link>
            <div className="list-choice" role="group" aria-label="Which trips to show">
                {lists.map(([value, label]) => (
                    <button
                        key={value} type="button" className="plain-button" aria-pressed={show === value}
                        onClick={() => { setShow(value); setPage(1); }}
                    >
                        {label}
                    </button>
                ))}
            </div>
            <p role="status">{message}</p>

            <ul className="trip-list">
                {data?.trips.map((trip) => (
                    <li key={trip.id}>
                        <Link className="trip-card" to={`/trips/${trip.id}`}>
                            <strong>{tripTitle(trip)}</strong>
                            <span>{statusLabel(trip)}</span>
                            <span>Pickup: {formatTime(trip.pickup_time)}</span>
                            <span>Drop-off: {formatTime(trip.drop_off_time)}</span>
                            <span>Driver: {trip.driver}</span>
                            <span>Truck: {trip.vehicle || 'Not set'}</span>
                            <span>Client: {trip.client || 'Not set'}</span>
                        </Link>
                    </li>
                ))}
            </ul>
            {data && (page > 1 || data.more) && (
                <div className="list-choice">
                    <button type="button" className="plain-button" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous page</button>
                    <button type="button" className="plain-button" disabled={!data.more} onClick={() => setPage(page + 1)}>Next page</button>
                </div>
            )}
        </div>
    );
}

export default OfficeTripsPage;
