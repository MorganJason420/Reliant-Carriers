import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import '../components.css';
import { getCargo, getSteps, getTrip } from '../api';
import { checkNames, countText } from '../cargoText';
import { formatMinutes } from '../dutyTime';
import { slotTime } from '../slotText';
import { gateText, stepNames, stopNames, waitingText } from '../stepText';
import { formatTime, placeName, tripTitle } from '../tripText';
import { Signature } from './SignaturePad';

const timeZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;

function Report({ trip, data, cargo }) {
    const { steps, stops, company } = data;
    const counts = (cargo.checks || []).filter((check) => !check.is_old);
    const delivery = steps.find(({ kind }) => kind === 'delivered');
    const over = stops.reduce((total, stop) => total + (stop.over_minutes || 0), 0);
    const isUnfinished = stops.some((stop) => stop.is_running);
    const facts = [
        ['Trip', `${trip.id}`], ['Client', trip.client?.company_name], ['Truck', trip.vehicle?.registration_number], ['Driver', trip.driver.name],
        ['Pickup', placeName(trip.pickup_location)], ['Drop-off', placeName(trip.drop_off_location)],
        ['Cargo', trip.cargo.map((item) => `${item.quantity.toLocaleString()} x ${item.description}`).join(', ')],
    ];
    return (
        <article className="trip-section report">
            <header>
                <p>{company}</p>
                <h1>Delivery and waiting-time report</h1>
                <p>{tripTitle(trip)}. All times are in {timeZone()}.</p>
            </header>
            <dl className="trip-facts">{facts.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value || 'Not set'}</dd></div>)}</dl>

            <h2>Waiting time</h2>
            {stops.length === 0 ? <p>No arrival was recorded, so there is no waiting time to show.</p> : (
                <>
                    <p className="big-number">{formatMinutes(over)} <small>over the free time{isUnfinished ? ' so far' : ''}</small></p>
                    {stops.map((stop) => (
                        <section key={stop.stop}>
                            <h3>{stopNames[stop.stop]}</h3>
                            <dl className="trip-facts">
                                <div><dt>{stop.booked_until ? 'Booked slot' : 'Planned time'}</dt><dd>{stop.booked_until ? slotTime({ starts_at: stop.planned_at, ends_at: stop.booked_until }) : formatTime(stop.planned_at)}</dd></div>
                                <div><dt>Truck arrived</dt><dd>{formatTime(stop.arrived_at)}{stop.late_minutes > 0 && ` (${formatMinutes(stop.late_minutes)} after the ${stop.booked_until ? 'slot ended' : 'planned time'})`}</dd></div>
                                <div><dt>Clock started</dt><dd>{stop.ended_at && new Date(stop.ended_at) < new Date(stop.counts_from) ? `Never, finished before the ${stop.booked_until ? 'slot' : 'planned time'}` : formatTime(stop.counts_from)}</dd></div>
                                <div><dt>{stop.stop === 'pickup' ? 'Truck left' : 'Delivered'}</dt><dd>{stop.ended_at ? formatTime(stop.ended_at) : stop.is_running ? 'Still waiting' : 'Not recorded'}</dd></div>
                                <div><dt>Free time agreed</dt><dd>{formatMinutes(stop.free_minutes)}</dd></div>
                                <div><dt>Waited</dt><dd>{waitingText(stop)}</dd></div>
                            </dl>
                        </section>
                    ))}
                    <p className="trip-note">The clock starts when the truck arrives, or at the booked slot or planned time if it is early.</p>
                </>
            )}

            <h2>Every step</h2>
            <div className="table-scroll">
                <table>
                    <thead><tr><th scope="col">Step</th><th scope="col">Time</th><th scope="col">Place</th><th scope="col">Saved by</th></tr></thead>
                    <tbody>
                        {steps.map((step) => (
                            <tr key={step.kind}>
                                <th scope="row">{stepNames[step.kind]}</th>
                                <td>{formatTime(step.happened_at)}{step.sent_at && ` (sent later, ${formatTime(step.sent_at)})`}</td>
                                <td>{step.lat == null ? 'Location not shared' : `${step.place ? `Near ${step.place} ` : ''}(${step.lat.toFixed(4)}, ${step.lng.toFixed(4)})`}{gateText(step) && `, ${gateText(step)}`}</td>
                                <td>{step.by || 'Not known'}</td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            </div>

            {counts.length > 0 && (
                <>
                    <h2>Cargo checks</h2>
                    {counts.map((check) => (
                        <section key={check.id}>
                            <h3>{checkNames[check.stop]}</h3>
                            {/* Notes and how it ended are for the company. This page may go to the client. */}
                            <p>{countText(check)}.{check.stop === 'on_way' && ` "${check.note}"`}</p>
                            {check.problems.map((text) => <p key={text}><strong>{text}</strong></p>)}
                            <p className="trip-note">{[check.by, formatTime(check.checked_at), check.place && `near ${check.place}`, check.sent_at && 'sent later', check.photos.length > 0 && `${check.photos.length} ${check.photos.length === 1 ? 'photo' : 'photos'} in the app`].filter(Boolean).join(', ')}.{check.is_signed && ' The receiver signed after this count.'}</p>
                        </section>
                    ))}
                </>
            )}

            <h2>Proof of delivery</h2>
            {!delivery ? <p>Not delivered yet.</p> : (
                <>
                    <p>Received by <strong>{delivery.receiver_name}</strong> on {formatTime(delivery.happened_at)}.</p>
                    {delivery.signature.length > 0 ? <Signature lines={delivery.signature} label={`Signature of ${delivery.receiver_name}`} /> : <p>They could not sign.</p>}
                </>
            )}
            <p className="trip-note">Times were set by the server when the driver pressed each button. For a step marked "sent later" the phone had no signal, and counted how long ago the button was pressed. Places come from the driver's phone.</p>
        </article>
    );
}

// Printed, or saved as a PDF from the print window, to send with an invoice
function TripReportPage({ onLogout }) {
    const { tripId } = useParams();
    const [found, setFound] = useState(null);
    const [message, setMessage] = useState('Loading the report...');

    useEffect(() => {
        Promise.all([getTrip(tripId), getSteps(tripId), getCargo(tripId)]).then(([trip, steps, cargo]) => {
            setFound({ trip: trip.data, data: steps.data, cargo: cargo.data });
            setMessage('');
        }).catch((error) => {
            if (error.response?.status === 401) onLogout();
            else setMessage(error.response?.status === 404 ? 'We could not find this trip.' : 'We could not load this report. Please refresh the page to try again.');
        });
    }, [tripId, onLogout]);

    return (
        <div className="trips-page">
            <div className="record-title no-print">
                <Link className="back-link" to={`/trips/${tripId}`}>Back to this trip</Link>
                {found && <button className="profile-save" type="button" onClick={() => window.print()}>Print or save as PDF</button>}
            </div>
            <p role="status" className="no-print">{message}</p>
            {found && <Report {...found} />}
        </div>
    );
}

export default TripReportPage;
