import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { getOverview } from '../api';
import { formatTime, tripTitle } from '../tripText';
import Expiry from './Expiry';
import MapDashboard from './MapDashboard';

function TripCards({ trips, lateText, renderTime }) {
    return (
        <ul className="trip-list">
            {trips.map((trip) => (
                <li key={trip.id}>
                    <Link className="trip-card" to={`/trips/${trip.id}`}>
                        <strong>{tripTitle(trip)}</strong>
                        {trip.is_late && <span><span className="expiry-label expired late-label">{lateText}</span></span>}
                        <span>{renderTime(trip)}</span>
                        <span>Driver: {trip.driver}</span>
                        <span>Truck: {trip.vehicle || 'Not set'}</span>
                    </Link>
                </li>
            ))}
        </ul>
    );
}

// Says so when Django sent only the first ones
const CutShort = ({ shown, total }) => (total > shown ? <p className="trip-note">Showing the first {shown} of {total}.</p> : null);

function Overview({ overview }) {
    const { on_road: onRoad, starting_soon: startingSoon, papers, counts } = overview;
    return (
        <>
            <section className="trip-section">
                <h2>PAPERS TO RENEW ({counts.papers})</h2>
                {papers.length === 0 ? <p>Nothing has expired or expires in the next 30 days.</p> : (
                    <ul className="team-list">
                        {papers.map((paper) => (
                            <li key={`${paper.page}-${paper.name}-${paper.document}`}>
                                <div><Link className="back-link" to={`/${paper.page}`}>{paper.name}</Link>: {paper.document}</div>
                                <div><Expiry expiry={paper.expiry} /></div>
                            </li>
                        ))}
                    </ul>
                )}
                <CutShort shown={papers.length} total={counts.papers} />
            </section>

            <section className="trip-section">
                <h2>ON THE ROAD NOW ({counts.on_road})</h2>
                {onRoad.length === 0 ? <p>No trips are in progress.</p> : (
                    <>
                        <MapDashboard trips={onRoad} />
                        <p className="trip-note">Dots show where a driver last recorded their duty, or the pickup before that. This is not live tracking.</p>
                        <TripCards trips={onRoad} lateText="Past its drop-off time" renderTime={(trip) => `Drop-off: ${formatTime(trip.drop_off_time)}`} />
                    </>
                )}
                <CutShort shown={onRoad.length} total={counts.on_road} />
            </section>

            <section className="trip-section">
                <h2>STARTING IN THE NEXT 7 DAYS ({counts.starting_soon})</h2>
                {startingSoon.length === 0 ? <p>No planned trips start soon.</p> : (
                    <TripCards trips={startingSoon} lateText="Not started yet" renderTime={(trip) => `Pickup: ${formatTime(trip.pickup_time)}`} />
                )}
                <CutShort shown={startingSoon.length} total={counts.starting_soon} />
            </section>
        </>
    );
}

// Home for owners and dispatchers
function AdminHomePage({ user, onLogout }) {
    const [overview, setOverview] = useState(null);
    const [message, setMessage] = useState('Loading your overview...');

    useEffect(() => {
        getOverview()
            .then((response) => {
                setOverview(response.data);
                setMessage('');
            })
            .catch((error) => {
                // 401 = Django no longer accepts this token, so make them log in again
                if (error.response?.status === 401) onLogout();
                else setMessage('We could not load your overview. Please refresh the page to try again.');
            });
    }, [onLogout]);

    return (
        <div className="trips-page">
            <h1 className="info-title">RELIANT CARRIERS</h1>
            <p>Welcome {user.username}. This is what is happening at {user.company}.</p>
            <Link className="profile-save button-link" to="/trips/new">Create a trip</Link>
            <p role="status">{message}</p>
            {overview && <Overview overview={overview} />}
        </div>
    );
}

export default AdminHomePage;
