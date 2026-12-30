import { Link } from 'react-router-dom';
import '../components.css';
import { getOverview } from '../api';
import { dutyLabel, formatMinutes } from '../dutyTime';
import { formatMoney, formatTime, greeting, placeName, roadProgress, tripTitle } from '../tripText';
import { stepNames, stopNames } from '../stepText';
import { useLive } from '../useLive';
import { AgentPanel } from './AgentPage';
import Expiry from './Expiry';
import MapDashboard from './MapDashboard';
import { TripCards } from './TripCard';
import { Columns, Lamp, Odometer, Road, TruckIcon } from './TruckParts';

// Says so when Django sent only the first ones
const CutShort = ({ shown, total }) => (total > shown ? <p className="trip-note">Showing the first {shown} of {total}.</p> : null);

// What a new company still has to do, like the checks a driver makes before leaving
function PreTripCheck({ setup, isOwner }) {
    const steps = [
        ['truck', 'Add your first truck', '/fleet'],
        ['client', 'Add a client', '/clients'],
        ['driver', 'Invite a driver', isOwner ? '/team' : '/drivers'],
        ['trip', 'Plan your first trip', '/trips/new'],
    ];
    const done = steps.filter(([name]) => setup[name]).length;
    if (done === steps.length) return null;
    return (
        <section className="trip-section pre-trip">
            <h2>PRE-TRIP CHECK ({done} OF {steps.length} DONE)</h2>
            <ul>
                {steps.map(([name, label, page]) => (
                    <li key={name}>
                        <Lamp status={setup[name] ? 'valid' : 'expires_soon'} />
                        {setup[name] ? <span>{label}<span className="screen-reader"> (done)</span></span> : <Link to={page}>{label}</Link>}
                    </li>
                ))}
            </ul>
        </section>
    );
}

function dutyText(duty) {
    if (!duty) return 'No duty recorded yet';
    const left = duty.driving_left_minutes;
    return `${dutyLabel[duty.status]} since ${formatTime(duty.since)}${left == null ? '' : ` | ${formatMinutes(left)} of driving left`}`;
}

// What the driver last pressed, or the clock if the truck is being held
function Stage({ stage }) {
    const { step, waiting } = stage || {};
    if (waiting) {
        const over = waiting.over_minutes > 0;
        return <span className={`chip ${over ? 'in_progress' : ''}`}>{stopNames[waiting.stop]}: waiting {formatMinutes(waiting.waited_minutes)}{over && `, ${formatMinutes(waiting.over_minutes)} over`}</span>;
    }
    return step ? <span className="chip">{stepNames[step]}</span> : null;
}

function DispatchBoard({ trips, total }) {
    return (
        <section className="board">
            <h2>DISPATCH BOARD</h2>
            {trips.length === 0 ? <p>No trips are in progress.</p> : (
                <ul>
                    {trips.map((trip) => (
                        <li key={trip.id}>
                            <Link to={`/trips/${trip.id}`} aria-label={`${tripTitle(trip)}, ${trip.vehicle || 'no truck'}, ${trip.driver}${trip.is_late ? ', past its drop-off time' : ''}`}>
                                <span><strong>{trip.vehicle || 'No truck'}</strong>{trip.driver}</span>
                                <Road from={placeName(trip.pickup_location)} to={placeName(trip.drop_off_location)} progress={roadProgress(trip)} isMoving={trip.duty?.status === 'driving'} />
                                <span>
                                    <span className={`chip ${trip.is_late ? 'late' : 'in_progress'}`}>{trip.is_late ? 'Past its drop-off time' : 'In progress'}</span>
                                    Drop-off: {formatTime(trip.drop_off_time)}
                                </span>
                                <span className="board-duty">{dutyText(trip.duty)} <Stage stage={trip.stage} /></span>
                            </Link>
                        </li>
                    ))}
                </ul>
            )}
            <CutShort shown={trips.length} total={total} />
        </section>
    );
}

function Yard({ bays, total }) {
    const state = (bay) => {
        if (bay.off_road) return ['expired', `Off the road: ${bay.off_road}`];
        if (bay.expired.length) return ['expired', `Expired: ${bay.expired.join(', ')}`];
        return bay.trip_id ? ['away', 'On the road'] : ['ready', 'Ready'];
    };
    return (
        <section className="trip-section">
            <h2>THE YARD ({total})</h2>
            {bays.length === 0 ? <p>Your yard is empty. <Link className="back-link" to="/fleet">Park your first truck</Link></p> : (
                <ul className="yard">
                    {bays.map((bay) => {
                        const [kind, text] = state(bay);
                        return (
                            <li key={bay.id}>
                                <Link className={`bay ${kind}`} to={bay.off_road ? `/maintenance/${bay.id}` : bay.trip_id ? `/trips/${bay.trip_id}` : '/fleet'}>
                                    <TruckIcon />
                                    <strong>{bay.registration_number}</strong>
                                    <span>{bay.name}</span>
                                    <span className="bay-state">{text}</span>
                                </Link>
                            </li>
                        );
                    })}
                </ul>
            )}
            <CutShort shown={bays.length} total={total} />
        </section>
    );
}

function Business({ business }) {
    const { weeks, distance, fuel, fuel_costs: costs } = business;
    // Dates without a time, so they must be the same day in every time zone
    const label = (start) => new Date(start).toLocaleDateString(undefined, { day: 'numeric', month: 'short', timeZone: 'UTC' });
    return (
        <div className="dash-pair">
            <section className="trip-section">
                <h2>COMPLETED TRIPS BY WEEK</h2>
                <Columns items={weeks.map(({ start, trips }) => ({ label: label(start), value: trips, text: String(trips) }))} />
                <p className="trip-note">Weeks start on the Monday shown, and use each trip's planned drop-off.</p>
            </section>
            <section className="trip-section">
                <h2>LAST 30 DAYS</h2>
                <dl className="trip-facts big-facts">
                    <div><dt>Distance on completed trips</dt><dd>{distance.value.toLocaleString()} {distance.unit}</dd></div>
                    <div><dt>Fuel added</dt><dd>{fuel.value.toLocaleString()} {fuel.unit}</dd></div>
                    {costs.map(({ currency, this_month: cost, before }) => (
                        <div key={currency}>
                            <dt>Fuel cost</dt>
                            <dd>{formatMoney(cost, currency)}</dd>
                            <dd className="fact-note">30 days before: {formatMoney(before, currency)}</dd>
                        </div>
                    ))}
                </dl>
            </section>
        </div>
    );
}

function Overview({ overview, isOwner, onLogout }) {
    const { on_road: onRoad, starting_soon: startingSoon, papers, yard, counts, setup, business } = overview;
    return (
        <>
            <section className="cluster counters" aria-label="Your company right now">
                <Odometer value={counts.on_road} label="On the road" />
                <Odometer value={counts.late} label="Running late" isAlert={counts.late > 0} />
                <Odometer value={counts.starting_soon} label="Leaving in 7 days" />
                <Odometer value={counts.ready} label="Trucks ready" />
                <Odometer value={counts.papers} label="Papers to renew" isAlert={counts.papers > 0} />
            </section>
            <AgentPanel onLogout={onLogout} />
            <PreTripCheck setup={setup} isOwner={isOwner} />
            <DispatchBoard trips={onRoad} total={counts.on_road} />

            <div className={onRoad.length > 0 ? 'dash-pair wide-left' : ''}>
                {onRoad.length > 0 && (
                    <section className="trip-section">
                        <h2>MAP</h2>
                        <MapDashboard trips={onRoad} />
                        <p className="trip-note">Each line is the shortest way along main roads. Dots show where a driver last recorded their duty or a step, or the pickup before that. This is not live tracking.</p>
                    </section>
                )}
                <section className="trip-section">
                    <h2>WARNING LIGHTS ({counts.papers})</h2>
                    {papers.length === 0 ? <p>All clear. Nothing has expired or expires in the next 30 days.</p> : (
                        <ul className="lamp-list">
                            {papers.map((paper) => (
                                <li key={`${paper.page}-${paper.name}-${paper.document}`}>
                                    <Lamp status={paper.expiry.status} />
                                    <span><Link className="back-link" to={`/${paper.page}`}>{paper.name}</Link>: {paper.document}</span>
                                    <span><Expiry expiry={paper.expiry} /></span>
                                </li>
                            ))}
                        </ul>
                    )}
                    <CutShort shown={papers.length} total={counts.papers} />
                </section>
            </div>

            <Yard bays={yard} total={counts.trucks} />

            <section className="dash-group">
                <h2>NEXT DEPARTURES ({counts.starting_soon})</h2>
                {startingSoon.length === 0 ? <p>No planned trips start in the next 7 days.</p> : <TripCards trips={startingSoon} lateText="Not started yet" />}
                <CutShort shown={startingSoon.length} total={counts.starting_soon} />
            </section>
            {business && <Business business={business} />}
        </>
    );
}

// Home for owners and dispatchers
function AdminHomePage({ user, onLogout }) {
    const { data: overview, message } = useLive(getOverview, onLogout, 'We could not load the latest overview. Please check your connection.');

    return (
        <div className="trips-page">
            <header className="page-head">
                <div>
                    <h1 className="info-title">CONTROL ROOM</h1>
                    <p>{greeting()}, {user.username}. Here is {user.company} right now.</p>
                </div>
                <Link className="profile-save button-link" to="/trips/new">Create a trip</Link>
            </header>
            <p role="status">{message}</p>
            {overview && <Overview overview={overview} isOwner={user.role === 'owner'} onLogout={onLogout} />}
        </div>
    );
}

export default AdminHomePage;
