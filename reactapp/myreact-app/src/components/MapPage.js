import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { findMapTowns, getCab, getOverview } from '../api';
import { formatTime, tripTitle } from '../tripText';
import { useLive } from '../useLive';
import MapDashboard from './MapDashboard';
import { useMyPosition } from './NextStops';
import RoadMap from './RoadMap';
import TownPicker from './TownPicker';
import TripMap from './TripMap';

const FAILED = 'We could not load the map. Please check your connection.';
const nobody = [];

const Search = ({ onChoose }) => (
    <TownPicker id="map-town" label="Go to a town" search={findMapTowns} onChoose={(town) => town?.lat !== undefined && onChoose({ lat: town.lat, lng: town.lng, zoom: 12 })} />
);

function OfficeMap({ onLogout }) {
    const { data, message } = useLive(getOverview, onLogout, FAILED);
    const [target, setTarget] = useState(null);
    const [chosen, setChosen] = useState(null);
    const trips = data?.on_road || nobody;
    const show = (trip) => {
        setChosen(trip.id);
        setTarget({ lat: trip.last_seen.lat, lng: trip.last_seen.lng, zoom: 11 });
    };
    return (
        <>
            <p role="status">{message}</p>
            <div className="map-page">
                <div className="map-side trip-section">
                    <Search onChoose={setTarget} />
                    <h2>ON THE ROAD ({trips.length})</h2>
                    {data && trips.length === 0 && <p>No trucks are on the road right now.</p>}
                    <ul>
                        {trips.map((trip) => (
                            <li key={trip.id} className={chosen === trip.id ? 'on' : ''}>
                                <button type="button" onClick={() => show(trip)}>
                                    <strong>{trip.vehicle || trip.driver}</strong>
                                    <span>{tripTitle(trip)}</span>
                                    <small>{trip.last_seen.at ? `Recorded ${formatTime(trip.last_seen.at)}` : 'Nothing recorded yet'}{trip.is_late && ', running late'}</small>
                                </button>
                                {chosen === trip.id && <Link className="back-link" to={`/trips/${trip.id}`}>Fuel, rest and trip details</Link>}
                            </li>
                        ))}
                    </ul>
                </div>
                <MapDashboard trips={trips} target={target} isFull onTruck={(id) => show(trips.find((trip) => trip.id === id))} />
            </div>
            <p className="trip-note">Trucks show where their driver last recorded something. This is not live tracking.</p>
        </>
    );
}

function DriverMap({ onLogout }) {
    const { data: cab, message } = useLive(getCab, onLogout, FAILED, true, 'cab');
    const position = useMyPosition();
    const [target, setTarget] = useState(null);
    const bounds = useMemo(() => (position.me ? [position.me] : nobody), [position.me]);
    if (cab?.trip) return <><p role="status">{message}</p><TripMap key={cab.trip.id} trip={cab.trip} isDriver isFull onLogout={onLogout} /></>;
    return (
        <>
            <p role="status">{message}</p>
            {cab && (
                <section className="trip-section map-section">
                    <Search onChoose={setTarget} />
                    <RoadMap isFull me={position.me} target={target} boundsKey={position.me ? 'me' : 'world'} bounds={bounds} />
                    {!position.isOn && <button type="button" className="plain-button" onClick={position.start}>Use my position</button>}
                    {position.problem && <p role="status">{position.problem}</p>}
                    <p className="trip-note">You have no trip now. Zoom in to see fuel and places to rest.</p>
                </section>
            )}
        </>
    );
}

// /map, for the office and for drivers
function MapPage({ isOffice, onLogout }) {
    return (
        <div className="trips-page">
            <h1 className="info-title">MAP</h1>
            {isOffice ? <OfficeMap onLogout={onLogout} /> : <DriverMap onLogout={onLogout} />}
        </div>
    );
}

export default MapPage;
