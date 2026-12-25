import { useCallback, useState } from 'react';
import { askDriver, getOffers, getTripOffer } from '../api';
import { formatMinutes } from '../dutyTime';
import { keepAndSend, useWaiting } from '../outbox';
import { stopNames } from '../stepText';
import { formatTime } from '../tripText';
import { useLive } from '../useLive';
import { useWhenSent } from '../useSaved';
import LoadMatcher from './LoadMatcher';
import { SiteExpect } from './SiteCard';

const chips = { open: ['', 'No answer yet'], accepted: ['completed', 'Accepted'], declined: ['late', 'Said no'], withdrawn: ['', 'Ended'] };

// Whether the trip fits this driver's own hours, from what they recorded
function Fit({ offer }) {
    const { clash, arrival, late_minutes: late, has_rules: hasRules, is_team: isTeam, truck } = offer;
    if (clash) return <p className="offer-fit bad"><strong>This clashes with another trip.</strong> It says that {offer.driver.name} {clash}.</p>;
    if (isTeam) return <p className="offer-fit unknown">You would share the driving with {offer.partner}, so we do not work out an arrival. Check that both of you have the hours.</p>;
    if (!arrival) return <p className="offer-fit unknown">{truck ? 'We cannot say when you would arrive.' : 'No truck is chosen yet, so we cannot check it against your hours.'}</p>;
    const rests = hasRules ? 'with every rest' : 'without rests, because we do not have the rules for this country';
    if (late > 0) {
        return (
            <p className="offer-fit bad">
                <strong>The times do not fit your hours.</strong> You would arrive {formatTime(arrival)}, {rests}. That is {formatMinutes(late)} after the planned drop-off.
                Do not make it up by skipping rest. You can say no, or ask for more time.
            </p>
        );
    }
    return <p className={`offer-fit ${hasRules ? '' : 'unknown'}`}><strong>{hasRules ? 'This fits your hours.' : 'Check your hours yourself.'}</strong> You would arrive about {formatTime(arrival)}, {rests}.</p>;
}

function Answer({ tripId, offerId, reasons, canAccept = true, declineLabel = 'Say no', onChanged, onLogout }) {
    const waiting = useWaiting('offer', tripId).filter(({ data }) => data.offer === offerId);
    const [isAsking, setIsAsking] = useState(false);
    const [note, setNote] = useState('');
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);
    useWhenSent(waiting.length, isSaving, onChanged);

    const send = async (answer) => {
        setIsSaving(true);
        setMessage('Sending...');
        try {
            await keepAndSend('offer', tripId, { offer: offerId, ...answer }, Date.now());
            setIsAsking(false);
            setMessage('');
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage(error.response?.data?.detail || 'We could not send that. Please try again.');
        } finally {
            await onChanged();
            setIsSaving(false);
        }
    };

    if (waiting.length > 0 && !isSaving) {
        const { answer } = waiting[waiting.length - 1].data;
        return <p role="status">You said {answer === 'accept' ? 'yes' : 'no'}. Your phone has no signal, so your office gets it when the signal returns.</p>;
    }
    return (
        <>
            {!isAsking ? (
                <div className="rest-choices">
                    {canAccept && <button type="button" className="profile-save" disabled={isSaving} onClick={() => send({ answer: 'accept' })}>Accept the trip</button>}
                    {declineLabel && <button type="button" className="plain-button" disabled={isSaving} onClick={() => setIsAsking(true)}>{declineLabel}</button>}
                </div>
            ) : (
                <fieldset className="rest-reasons">
                    <legend>Why not? Your office sees this.</legend>
                    <label htmlFor={`note-${offerId}`}>Anything to add? (optional)</label>
                    <input className="offer-note" id={`note-${offerId}`} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
                    <div>
                        {reasons.map(([key, words]) => (
                            <button key={key} type="button" className="plain-button" disabled={isSaving} onClick={() => send({ answer: 'decline', reason: key, ...(note.trim() && { note: note.trim() }) })}>{words}</button>
                        ))}
                        <button type="button" className="plain-button" onClick={() => setIsAsking(false)}>Back</button>
                    </div>
                    <p className="trip-note">Saying no is never scored here. What your hours showed is kept with your answer.</p>
                </fieldset>
            )}
            <p role="status">{message}</p>
        </>
    );
}

function OfferCard({ offer, reasons, onChanged, onLogout }) {
    const saidNo = offer.status === 'declined';
    const facts = [
        ['Pickup', formatTime(offer.pickup_time)], ['Drop-off', formatTime(offer.drop_off_time)],
        ['Distance', `${offer.distance.value.toLocaleString()} ${offer.distance.unit}`], ['Truck', offer.truck || 'Not chosen yet'],
        ['Cargo', offer.cargo.map(({ description, quantity, weight_kg: weight }) => `${quantity.toLocaleString()} x ${description}${weight ? `, ${weight.toLocaleString()} kg` : ''}`).join('; ') || 'Not given'],
        ...(offer.partner ? [['With', offer.partner]] : []),
    ];
    return (
        <section className={`trip-section trip-offer ${saidNo ? 'said-no' : ''}`}>
            <div className="record-title">
                <h2>{saidNo ? 'YOU SAID NO' : 'CAN YOU TAKE THIS TRIP?'}</h2>
                {!saidNo && <span className="chip planned">Answer before {formatTime(offer.answer_by)}</span>}
            </div>
            <p className="offer-route">{offer.pickup || 'Unnamed place'} to {offer.drop_off || 'Unnamed place'}</p>
            {saidNo ? <p>Your office can see it: {offer.reason_name}. If it was a mistake, you can still accept until they give the trip to someone else.</p> : (
                <>
                    {offer.is_changed && <p><strong>The times or places have changed, so you are asked again.</strong></p>}
                    <dl className="trip-facts">{facts.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
                    <Fit offer={offer} />
                    {offer.sites?.some(({ site }) => site) && (
                        <details>
                            <summary>What to expect at the stops</summary>
                            <div className="site-pair">{offer.sites.map(({ stop, site }) => <div key={stop}><h3>{stopNames[stop]}</h3><SiteExpect site={site} /></div>)}</div>
                        </details>
                    )}
                </>
            )}
            <Answer tripId={offer.trip} offerId={offer.id} reasons={reasons} declineLabel={saidNo ? '' : undefined} onChanged={onChanged} onLogout={onLogout} />
        </section>
    );
}

// On the driver's home page: every trip that waits for their answer
export function DriverOffers({ onChanged, onLogout }) {
    const { data, reload } = useLive(getOffers, onLogout, '', true, 'offers');
    const changed = useCallback(async () => { await Promise.all([reload(), onChanged()]); }, [reload, onChanged]);
    return (data?.offers || []).map((offer) => <OfferCard key={offer.id} offer={offer} reasons={data.reasons} onChanged={changed} onLogout={onLogout} />);
}

function OfficeLine({ offer }) {
    const [colour, words] = chips[offer.status];
    return (
        <li>
            <div className="record-title"><strong>{offer.driver.name}</strong><span className={`chip ${colour}`}>{words}</span></div>
            <p className="trip-note">
                Asked {formatTime(offer.asked_at)}{offer.is_changed && ', because the times or places changed'}.
                {offer.status === 'open' && ` Asked to answer before ${formatTime(offer.answer_by)}.`}
                {offer.answered_at && ` Answered ${formatTime(offer.answered_at)}${offer.sent_at ? ', sent later because there was no signal' : ''}.`}
            </p>
            {offer.status === 'declined' && <p><strong>{offer.is_safety && 'For safety: '}{offer.reason_name}.</strong> {offer.reason === 'truck' && offer.truck_then && `About ${offer.truck_then}.`} {offer.note}</p>}
            {offer.late_minutes > 0 && offer.answered_at && <p>By their hours at that moment they would arrive {formatMinutes(offer.late_minutes)} late, with every rest.</p>}
        </li>
    );
}

// On the trip's page. The office sees every answer and can ask someone else. A driver who said yes can still take it back.
function TripOffer({ tripId, isOffice, onChanged, onLogout }) {
    const getData = useCallback(() => getTripOffer(tripId), [tripId]);
    const { data, message: loading, reload } = useLive(getData, onLogout, 'We could not load the answers of the driver.', true, `offer-${tripId}`);
    const [isLooking, setIsLooking] = useState(false);
    const [isSaving, setIsSaving] = useState(false);
    const [message, setMessage] = useState('');
    const changed = useCallback(async () => { await Promise.all([reload(), onChanged()]); }, [reload, onChanged]);
    if (!data?.offers) return loading && loading !== 'Loading...' ? <p role="status">{loading}</p> : null;

    const [offer] = data.offers;
    if (!isOffice) {
        if (!offer) return null;
        return (
            <section className="trip-section">
                <h2>{offer.status === 'accepted' ? 'YOU ACCEPTED THIS TRIP' : 'CAN YOU TAKE THIS TRIP?'}</h2>
                <p>{offer.status === 'accepted' ? 'If something changes before the pickup, tell your office here as early as you can.' : 'Your home page shows whether it fits your hours.'}</p>
                <Answer
                    tripId={tripId} offerId={offer.id} reasons={data.reasons} canAccept={offer.status !== 'accepted'}
                    declineLabel={offer.status === 'accepted' ? 'I can no longer take it' : undefined} onChanged={changed} onLogout={onLogout}
                />
            </section>
        );
    }

    const ask = async (who) => {
        setIsSaving(true);
        setMessage('Asking...');
        try {
            await askDriver(tripId, who);
            setIsLooking(false);
            setMessage('');
            await changed();
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage(error.response?.data?.detail || 'We could not ask them. Please try again.');
        } finally {
            setIsSaving(false);
        }
    };
    const now = data.offers.filter((one) => one.is_current);
    const before = data.offers.filter((one) => !one.is_current);
    const isUnsafe = now.some((one) => one.status === 'declined' && one.is_safety);
    const { trip, start, end } = data.match;
    return (
        <section className="trip-section">
            <h2>DRIVER&apos;S ANSWER</h2>
            {now.length === 0 && <p>The driver was not asked. They see this trip as planned.</p>}
            {now.length > 0 && <ul className="offer-list">{now.map((one) => <OfficeLine key={one.id} offer={one} />)}</ul>}
            {isUnsafe && <p><strong>Fix the safety problem before you ask someone else.</strong> Pushing a driver to go anyway is dangerous, and against the law in many countries.</p>}
            <div className="form-buttons">
                <button type="button" className="plain-button" disabled={isSaving} onClick={() => ask()}>{isUnsafe ? 'It is fixed, ask again' : now.length > 0 ? 'Ask again' : 'Ask the driver'}</button>
                <button type="button" className="plain-button" aria-expanded={isLooking} disabled={isSaving} onClick={() => setIsLooking(!isLooking)}>Offer it to someone else</button>
            </div>
            <p role="status">{message}</p>
            {isLooking && <LoadMatcher load={{ trip, start, end, another: true }} startNow label={({ truck, driver }) => `Offer it to ${driver.name}, with ${truck.name}`} onChoose={({ driver, truck }) => ask({ driver: driver.id, vehicle: truck.id })} onLogout={onLogout} />}
            {before.length > 0 && (
                <details>
                    <summary>Earlier answers ({before.length})</summary>
                    <ul className="offer-list">{before.map((one) => <OfficeLine key={one.id} offer={one} />)}</ul>
                </details>
            )}
        </section>
    );
}

export default TripOffer;
