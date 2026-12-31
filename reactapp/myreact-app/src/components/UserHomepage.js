import { useEffect } from 'react';
import { Link } from 'react-router-dom';
import { getCab } from '../api';
import { addDays, duties, dutyLabel, formatMinutes, partsOfDay, startOfDay } from '../dutyTime';
import { formatTime, greeting, placeName, roadProgress } from '../tripText';
import { prepareTrip } from '../prepareTrip';
import { useDuty } from '../useDuty';
import { useLive } from '../useLive';
import Expiry from './Expiry';
import { TripCards } from './TripCard';
import BorderPapers from './BorderPapers';
import { TripStops } from './TripMap';
import { DriverOffers } from './TripOffer';
import DockSlots from './DockSlots';
import TripSites from './TripSites';
import TripSteps from './TripSteps';
import WaitingList from './WaitingList';
import { Columns, Gauge, Lamp, Meter, Road } from './TruckParts';

// Hours left and duty buttons, laid out like the instruments behind a steering wheel
function Cluster({ cab, isOld, onChanged, onLogout }) {
    const { trip, hours, duty, country } = cab;
    // The limit that will stop them first is the one the big gauge shows
    const tightest = hours?.limits.find((limit) => limit.left_minutes === hours.driving_left_minutes);

    const { current, waiting, message, isSaving, press } = useDuty(trip?.id, duty?.is_this_trip ? duty.status : null, onChanged, onLogout);

    return (
        <section className="cluster" aria-label="Your hours and duty">
            <Gauge minutes={hours?.driving_left_minutes} max={tightest?.limit_minutes || 1} label="Driving time left" />
            <div className="cluster-meters">
                <h2>Hours left</h2>
                {isOld && <p className="old-hours" role="status">Worked out {formatTime(cab.now)}, when there was last a signal. Driving since then is not counted.</p>}
                {hours ? (
                    <>
                        {hours.limits.map(({ label, left_minutes: left, limit_minutes: max }) => <Meter key={label} label={label} left={left} max={max} />)}
                        <p className="trip-note">Standard {hours.rules} limits, from what you record here. Always follow your official log.</p>
                    </>
                ) : (
                    <p>{country ? `Hours left are not worked out for trucks registered in ${country} yet.` : 'Your hours show here once your trip has a truck.'}</p>
                )}
            </div>
            <div className="cluster-duty">
                <h2 id="duty-now">What are you doing now?</h2>
                {trip ? (
                    <div className="duty-buttons" role="group" aria-labelledby="duty-now">
                        {duties.map(([status, label]) => (
                            <button
                                key={status} type="button" aria-pressed={current === status}
                                disabled={isSaving || current === status} onClick={() => press(status)}
                            >
                                {label}
                            </button>
                        ))}
                    </div>
                ) : <p>You can record your duty once you have a trip.</p>}
                {duty && <p className="trip-note">{dutyLabel[duty.status]} since {formatTime(duty.since)}</p>}
                <WaitingList items={waiting} text={({ status }) => dutyLabel[status]} />
                <p role="status">{message}</p>
            </div>
        </section>
    );
}

function CurrentTrip({ trip }) {
    const isMoving = trip.status === 'in_progress';
    return (
        <section className="trip-section trip-now">
            <div className="record-title">
                <h2>{isMoving ? 'Current trip' : 'Next trip'}</h2>
                {trip.is_late && <span className="chip late">{isMoving ? 'Past its drop-off time' : 'Not started yet'}</span>}
            </div>
            {/* Like the signs above a highway */}
            <div className="road-sign">
                <strong>{placeName(trip.drop_off_location)}</strong>
                {trip.distance && <span>{trip.distance.value.toLocaleString()} {trip.distance.unit}</span>}
            </div>
            <Road from={placeName(trip.pickup_location)} to={placeName(trip.drop_off_location)} progress={roadProgress(trip)} isMoving={isMoving} />
            <dl className="trip-facts">
                <div><dt>Pickup</dt><dd>{formatTime(trip.pickup_time)}</dd></div>
                <div><dt>Drop-off</dt><dd>{formatTime(trip.drop_off_time)}</dd></div>
                <div><dt>Truck</dt><dd>{trip.vehicle || 'Not set'}</dd></div>
                <div><dt>Client</dt><dd>{trip.client || 'Not set'}</dd></div>
            </dl>
            {isMoving && <p className="trip-note">The truck shows where you last recorded your duty or a step, as a share of the way. It is not live tracking.</p>}
            <Link className="profile-save button-link" to={`/trips/${trip.id}`}>Open this trip</Link>
        </section>
    );
}

function Week({ cab }) {
    const today = startOfDay(cab.now);
    const days = Array.from({ length: 7 }, (_, i) => addDays(today, i - 6)).map((day) => {
        const minutes = partsOfDay(cab.recent_duty, day, cab.now)
            .filter(({ status }) => status === 'driving').reduce((total, part) => total + part.minutes, 0);
        return { label: day.toLocaleDateString(undefined, { weekday: 'short' }), value: minutes, text: minutes ? formatMinutes(minutes) : '0' };
    });
    const total = days.reduce((sum, { value }) => sum + value, 0);
    return (
        <section className="trip-section">
            <h2>Driving in the last 7 days</h2>
            <p className="big-number">{formatMinutes(total)}</p>
            <Columns items={days} />
        </section>
    );
}

// The driver's home page
function UserHomePage({ user, onLogout }) {
    const { data: cab, message, reload } = useLive(getCab, onLogout, 'We could not load your latest details. Please check your connection.', true, 'cab');
    const tripId = cab?.trip?.id;
    useEffect(() => { if (tripId) prepareTrip(tripId); }, [tripId]);

    return (
        <div className="trips-page">
            <header className="page-head">
                <div>
                    <h1 className="info-title">{greeting()}, {user.username}</h1>
                    <p>Drive safe.</p>
                </div>
                <Link className="plain-button button-link" to="/trips">View my trips</Link>
            </header>
            <p role="status">{message}</p>
            {cab && !cab.has_profile && (
                <section className="trip-section trip-warnings">
                    <h2>Finish your profile</h2>
                    <p>Your office can give you trips once your profile is saved. <Link className="back-link" to="/profile">Open my profile</Link></p>
                </section>
            )}
            {cab?.has_profile && (
                <>
                    {cab.off_road && (
                        <section className="trip-section trip-warnings">
                            <h2>Do not drive this truck yet</h2>
                            <p>It was reported as not safe: {cab.off_road}. Ask your office before you go. <Link className="back-link" to="/maintenance">See the report</Link></p>
                        </section>
                    )}
                    <DriverOffers onChanged={reload} onLogout={onLogout} />
                    <Cluster cab={cab} isOld={Boolean(message)} onChanged={reload} onLogout={onLogout} />
                    {cab.trip && <TripStops key={`stops-${cab.trip.id}`} trip={cab.trip} duty={cab.duty?.status} onLogout={onLogout} />}
                    {cab.trip && <DockSlots key={`slots-${cab.trip.id}`} isShort tripId={cab.trip.id} onLogout={onLogout} />}
                    {cab.trip && <TripSteps key={cab.trip.id} tripId={cab.trip.id} onChanged={reload} onLogout={onLogout} />}
                    {cab.trip && <TripSites key={`sites-${cab.trip.id}`} tripId={cab.trip.id} isShort onLogout={onLogout} />}
                    {cab.trip && <BorderPapers key={`border-${cab.trip.id}`} isShort tripId={cab.trip.id} onChanged={reload} onLogout={onLogout} />}
                    {cab.trip ? <CurrentTrip trip={cab.trip} /> : (
                        <section className="trip-section">
                            <h2>Next trip</h2>
                            <p>No trips are waiting for you. New ones show here as soon as your office plans them.</p>
                        </section>
                    )}
                    <div className="dash-pair">
                        <section className="trip-section">
                            <h2>Your papers</h2>
                            <ul className="lamp-list">
                                {cab.lights.map(({ label, expiry }) => (
                                    <li key={label}><Lamp status={expiry?.status} /><span>{label}</span><span><Expiry expiry={expiry} /></span></li>
                                ))}
                            </ul>
                            <p className="trip-note">A wrong date? Tell your office. Something wrong with the truck itself? <Link className="back-link" to="/maintenance">Report a problem</Link></p>
                        </section>
                        <Week cab={cab} />
                    </div>
                    {cab.upcoming.length > 0 && (
                        <section className="dash-group">
                            <h2>After that</h2>
                            <TripCards trips={cab.upcoming} />
                        </section>
                    )}
                </>
            )}
        </div>
    );
}

export default UserHomePage;
