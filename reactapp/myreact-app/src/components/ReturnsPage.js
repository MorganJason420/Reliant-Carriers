import { Link } from 'react-router-dom';
import '../components.css';
import { getReturns } from '../api';
import { formatTime } from '../tripText';
import { useLive } from '../useLive';
import { SendButtons } from './SendButtons';

const far = ({ value, unit }) => `${value.toLocaleString()} ${unit}`;

function Option({ option }) {
    return (
        <li className="match">
            <p className="saved"><strong>Saves {far(option.saved)} of empty driving</strong></p>
            <p><strong>{option.name}</strong>{option.kind === 'trip' && ', a trip of yours without a truck'}</p>
            <p>{option.pickup || 'Unnamed place'} to {option.drop_off || 'Unnamed place'}, {far(option.loaded)} loaded{option.weight_kg > 0 && `, ${option.weight_kg.toLocaleString()} kg`}</p>
            <ul className="match-good">
                <li>Could load {formatTime(option.start)}</li>
                <li>Could deliver {formatTime(option.arrival)}, with every rest</li>
                <li>{option.empty.value > 0 ? `Only ${far(option.empty)} left to drive empty` : 'Loaded the whole way'}</li>
            </ul>
            {option.check.length > 0 && <><h4>Check first</h4><ul className="match-check">{option.check.map((line) => <li key={line}>{line}</li>)}</ul></>}
            <Link className="profile-save button-link" to={option.link}>Plan this trip</Link>
        </li>
    );
}

function Leg({ leg }) {
    const { options, clients, missed } = leg;
    return (
        <li className="trip-section leg">
            <div className="record-title">
                <h2>{leg.truck} with {leg.driver}</h2>
                <span className={`chip ${options.length > 0 ? 'completed' : 'late'}`}>{options.length > 0 ? 'Load found' : 'Comes back empty'}</span>
            </div>
            <p className="offer-route">{leg.place || 'Unnamed place'} to {leg.goal || 'Unnamed place'} <small>{far(leg.empty)} empty</small></p>
            <p className="trip-note">
                {leg.is_there ? 'Free now' : `Free from ${formatTime(leg.free_at)}`}, after <Link className="back-link" to={`/trips/${leg.trip}`}>trip {leg.trip}</Link>.
                {leg.next_trip ? ` It has to reach the pickup of trip ${leg.next_trip}.` : ' It has no next trip, so we count the way back to where it started.'}
            </p>
            {options.length > 0 && <ul className="matches">{options.map((option) => <Option key={`${option.kind}${option.id}`} option={option} />)}</ul>}
            {options.length === 0 && clients.length === 0 && <p>No open load fits, and no client of yours has had cargo collected near there.</p>}
            {clients.length > 0 && (
                <>
                    <h3>Ask a client who has cargo near there</h3>
                    {clients.map(({ name, loads, contact, message }) => (
                        <details key={name}>
                            <summary>{name}, {loads} {loads === 1 ? 'load' : 'loads'} from there in a year</summary>
                            <p className="offer invoice-notes">{message}</p>
                            <SendButtons contact={contact} subject={`Empty truck in ${leg.place || 'your area'}`} message={message} />
                        </details>
                    ))}
                </>
            )}
            {missed.length > 0 && (
                <details>
                    <summary>On the way, but not possible ({missed.length})</summary>
                    <ul>{missed.map(({ name, why }) => <li key={`${name}${why}`}><strong>{name}:</strong> {why}.</li>)}</ul>
                </details>
            )}
        </li>
    );
}

// Trucks that would drive back empty, and what they could carry instead
function ReturnsPage({ onLogout }) {
    const { data, message } = useLive(getReturns, onLogout, 'We could not look for return loads. Please check your connection.');
    const found = data?.legs?.filter(({ options }) => options.length > 0).length;
    return (
        <div className="trips-page">
            <header className="page-head">
                <div>
                    <h1 className="info-title">RETURN LOADS</h1>
                    <p>Trucks that would drive back empty in the next two weeks, and loads they could take on the way.</p>
                </div>
            </header>
            <p role="status">{message}</p>
            {data?.legs?.length === 0 && <section className="trip-section"><p>No truck has a long empty drive coming up. Trips need a truck to show here.</p></section>}
            {data?.legs?.length > 0 && (
                <>
                    <section className="trip-section">
                        <h2>EMPTY DRIVING COMING UP</h2>
                        <p className="big-number">{far(data.empty)}</p>
                        <p className="trip-note">{data.legs.length} {data.legs.length === 1 ? 'truck drive' : 'truck drives'}, {found} with a load found.</p>
                    </section>
                    <ul className="suggestions">{data.legs.map((leg) => <Leg key={leg.trip} leg={leg} />)}</ul>
                    <p className="trip-note">
                        Loads come from your clients&apos; open requests and your own planned trips without a truck. Late trips are left out, because nobody knows when they end.
                        A request is taken to load between 8:00 and 18:00 on its day, so agree on the time with the client.
                    </p>
                </>
            )}
        </div>
    );
}

export default ReturnsPage;
