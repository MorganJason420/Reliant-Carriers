import { useCallback, useEffect, useRef, useState } from 'react';
import { getRest } from '../api';
import { formatMinutes } from '../dutyTime';
import { placeOn } from '../nextStops';
import { keepAndSend, useWaiting } from '../outbox';
import { adviceFor, isLateNight, levelOf, minutesLeft } from '../restPlan';
import { formatTime } from '../tripText';
import { useLive } from '../useLive';
import { useWhenSent } from '../useSaved';
import { whereAmI } from '../whereAmI';
import { inUnits, StopRow } from './NextStops';
import { stopName } from './StopCard';

const optionText = ({ rest_minutes: rest, driving_minutes: driving }, isResting) => (
    `${isResting ? 'Another' : 'A rest of'} ${formatMinutes(rest)} gives ${formatMinutes(driving)} of driving.`
);

// What to say after a driver chose. Honest about the limit, without arguing.
function answerTo({ choice, reason }, left, partner) {
    if (choice === 'tired') return 'Good decision. Stop at the first safe place, then press Off duty. Your office will see it and can tell the client. No delivery is worth more than you.';
    if (choice === 'rest') return 'Saved. Press Off duty when you have stopped.';
    if (reason === 'co_driver') return `Change seats only when stopped. ${partner} presses Driving on their own phone, and you press Off duty on yours.`;
    if (left === null) return 'Saved. We do not know the limits here, so keep to your official log, and stop when you feel tired.';
    if (left > 0) return `That is fine, you are within your hours. We will speak up again at 30 minutes, and when the time is up.`;
    if (['no_place', 'delay', 'emergency'].includes(reason)) {
        return 'Saved, and your office can see it. Some countries allow a little more time to reach a safe place. We cannot tell you that yours does here, so write the reason in your official log and stop at the first safe place.';
    }
    return 'Your choice is saved, and your office can see it. Feeling fresh does not change the limit, and we cannot call this safe or legal. Please stop at the first safe place.';
}

// Advises and never blocks. The driver decides, and everyone else on the trip's page sees the same facts.
function RestPlanner({ trip, duty, road, places, position, onShow, onLogout }) {
    const getData = useCallback(() => getRest(trip.id), [trip.id]);
    const { data, message: loading, reload } = useLive(getData, onLogout, 'We could not load the rest planner. Please check your connection.', true, `rest-${trip.id}`);
    const plan = data?.reasons ? data : null;
    const waitingChoice = useWaiting('rest', trip.id);
    const waitingDuty = useWaiting('duty', trip.id);
    const [isAsking, setIsAsking] = useState(false);
    const [isSaving, setIsSaving] = useState(false);
    const [message, setMessage] = useState('');
    useWhenSent(waitingChoice.length + waitingDuty.length, isSaving, reload);
    useEffect(() => { reload(); }, [duty, reload]); // another duty is another plan
    // The minutes keep counting down when there is no signal to bring new ones
    const [, setTick] = useState(0);
    useEffect(() => {
        const timer = setInterval(() => setTick((tick) => tick + 1), 30 * 1000);
        return () => clearInterval(timer);
    }, []);

    const status = waitingDuty.length > 0 ? waitingDuty[waitingDuty.length - 1].data.status : plan?.status;
    const left = plan && minutesLeft(plan, status);
    const { distance } = road || {};
    const mine = road && position.me ? placeOn(road, position.me) : null;
    const driven = plan && status === 'driving' ? Math.max((Date.now() - new Date(plan.now)) / 3600000, 0) * plan.speed : 0;
    let at = null;
    if (mine) at = mine.isOnRoad ? mine.at : null;
    else if (road && plan && plan.at !== null) at = Math.min(plan.at + driven, distance.value);
    const advice = plan && adviceFor({ plan, status, left, stops: places.stops, at, total: distance?.value });

    const kept = waitingChoice.length > 0 ? waitingChoice[waitingChoice.length - 1] : null;
    // Between sending a choice and hearing back, the plan does not have it yet. Without this the alert would go off again.
    const justMade = useRef(null);
    if (kept && plan) justMade.current = { planFrom: plan.now, choice: { ...kept.data, driving_left_minutes: left } };
    const choice = plan && justMade.current?.planFrom === plan.now ? justMade.current.choice : plan?.choice;
    const isActive = Boolean(plan) && status === 'driving' && !['finish', 'resting', 'unknown'].includes(advice.mode);
    const level = isActive ? levelOf(left) : 0;
    const isLoud = Boolean(plan?.can_choose) && level > 0 && (!choice || levelOf(choice.driving_left_minutes) < level);

    const buzzed = useRef(0);
    useEffect(() => {
        if (isLoud && buzzed.current !== level) navigator.vibrate?.([500, 200, 500]);
        buzzed.current = isLoud ? level : 0;
    }, [isLoud, level]);

    if (!plan) return loading && loading !== 'Loading...' ? <p role="status">{loading}</p> : null;

    const choose = async (what) => {
        const time = Date.now(); // finding the place takes a moment
        setIsSaving(true);
        setMessage('Saving...');
        try {
            const isSent = await keepAndSend('rest', trip.id, { ...what, ...await whereAmI() }, time);
            setIsAsking(false);
            setMessage(isSent ? '' : 'No signal. Your choice is kept on your phone and sent when the signal returns.');
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage(error.response?.data?.detail || 'We could not save that. Please try again.');
        } finally {
            await reload();
            setIsSaving(false);
        }
    };

    const { mode, stop, sooner = [], beyond, nearby } = advice;
    const unit = distance?.unit;
    const isResting = mode === 'resting';
    const isTired = choice?.choice === 'tired';
    const isThere = at !== null && distance.value - at < 1;
    const isLateBy = !isThere && plan.arrival && new Date(plan.arrival) > new Date(plan.drop_off_time);
    const you = plan.can_choose ? 'You' : plan.driver;
    const reasons = plan.reasons.filter(([key]) => key !== 'co_driver' || plan.co_driver);
    const restAt = (one) => ({ choice: 'rest', stop_name: stopName(one).slice(0, 80) });
    const mayRest = plan.can_choose && !isResting;

    return (
        <section className="trip-section rest-planner">
            <h2>REST PLANNER</h2>
            {isLoud && (
                <p className={`rest-loud ${left === 0 ? 'over' : ''}`} role="alert">
                    {left === 0 ? 'Your driving time is over. Stop at the first safe place.' : `${formatMinutes(left)} of driving left. ${stop ? `Rest at ${stopName(stop)}, in ${inUnits(stop.ahead, unit)}.` : 'Look for a safe place to stop.'}`}
                </p>
            )}
            {left !== null && !isResting && <p className="big-number">{formatMinutes(left)} <small>of driving left. First limit: {plan.limit}</small></p>}

            {isResting && <p>{you} {plan.can_choose ? 'are' : 'is'} resting{waitingDuty.length === 0 && plan.since && ` since ${formatTime(plan.since)}`}.{plan.options.length === 0 && left !== null && ' Rested, with full driving time.'}</p>}
            {mode === 'finish' && <p>{isThere ? 'The truck is at the drop-off.' : 'The drop-off is within reach, so the rules ask for no rest before it. Stop anyway when tired.'}</p>}
            {mode === 'unknown' && <p>{plan.country ? `We do not have the driving rules for ${plan.country}.` : 'We need the trip to have a truck to know the driving rules.'} Follow the official log, and rest when tired.</p>}
            {mode === 'over' && <p>There is no driving time left under the {plan.rules} limits. Already rested without recording it? Tell the office, because we only count what is recorded.</p>}
            {mode === 'lost' && <p>We do not know where the truck is on its road, so we cannot name a place. {plan.can_choose && !position.me && 'Share your position to see one.'}</p>}
            {mode === 'nowhere' && (
                <p>
                    We know no place to stop within these hours.
                    {beyond && ` The next one, ${stopName(beyond)}, is ${inUnits(beyond.ahead, unit)} away, which is too far.`} Look for a safe place early, or ask the office.
                </p>
            )}
            {mode === 'stop' && !isTired && (
                <>
                    <h3>Last good place to rest within these hours</h3>
                    <StopRow stop={stop} unit={unit} onShow={onShow} />
                    {sooner.length > 0 && (
                        <details>
                            <summary>Places to stop sooner ({sooner.length})</summary>
                            <ul className="stop-choices">
                                {sooner.map((one) => (
                                    <li key={one.id}>
                                        <StopRow stop={one} unit={unit} onShow={onShow} />
                                        {mayRest && <button type="button" className="plain-button" disabled={isSaving} onClick={() => choose(restAt(one))}>I will rest at {stopName(one)}</button>}
                                    </li>
                                ))}
                            </ul>
                        </details>
                    )}
                </>
            )}
            {!isResting && nearby.length > 0 && (isTired || ['over', 'unknown'].includes(mode)) && (
                <><h3>Nearest places to stop</h3>{nearby.map((one) => <StopRow key={one.id} stop={one} unit={unit} onShow={onShow} />)}</>
            )}

            {plan.options.length > 0 && mode !== 'finish' && <p>{plan.options.map((option) => optionText(option, isResting)).join(' ')}</p>}
            {isLateBy && <p><strong>{mode === 'finish' ? 'Arrival' : 'With the rests, arrival'} is around {formatTime(plan.arrival)}, after the planned drop-off.</strong> {plan.can_choose ? 'Your office is the one to change that time. Do not make it up by skipping rest.' : 'Give the trip more time or tell the client, so the driver does not have to hurry.'}</p>}
            {status === 'driving' && isLateNight() && plan.can_choose && <p>At this time of night people get tired before they notice it.</p>}

            {!isResting && choice && !isAsking && (
                <div className={`rest-answer ${choice.choice === 'keep' && left === 0 ? 'over' : ''}`} role="status">
                    {plan.can_choose ? answerTo(choice, left, plan.co_driver) : (
                        <>{plan.driver} {{ rest: `will rest${choice.stop_name ? ` at ${choice.stop_name}` : ''}`, tired: 'is tired and will stop', keep: `keeps driving: ${choice.reason_name?.toLowerCase()}` }[choice.choice]}. Said {formatTime(choice.made_at)}, with {choice.driving_left_minutes === null ? 'unknown hours' : `${formatMinutes(choice.driving_left_minutes)} left`}{choice.sent_at && ', sent later'}.</>
                    )}
                </div>
            )}
            {mayRest && !isAsking && (
                <div className="rest-choices">
                    {mode === 'stop' && !isTired && <button type="button" className="profile-save" disabled={isSaving} onClick={() => choose(restAt(stop))}>I will rest there</button>}
                    <button type="button" className="orange-button" disabled={isSaving} onClick={() => choose({ choice: 'tired' })}>I am tired now</button>
                    {mode !== 'finish' && <button type="button" className="plain-button" disabled={isSaving} onClick={() => setIsAsking(true)}>I will keep driving</button>}
                </div>
            )}
            {mayRest && isAsking && (
                <fieldset className="rest-reasons">
                    <legend>Why do you keep driving?</legend>
                    <div>
                        {reasons.map(([key, words]) => <button key={key} type="button" className="plain-button" disabled={isSaving} onClick={() => choose({ choice: 'keep', reason: key })}>{words}</button>)}
                        <button type="button" className="plain-button" onClick={() => setIsAsking(false)}>Back</button>
                    </div>
                </fieldset>
            )}
            <p role="status">{message || (loading === 'Loading...' ? '' : loading)}</p>
            <p className="trip-note">
                {mayRest && 'Use these buttons only when stopped. '}{plan.can_choose ? 'You decide' : 'The driver decides'}, and nothing is blocked. This counts what is recorded here, at about {plan.speed} {unit || 'km'} an hour. Check that a place is open and safe.
            </p>
        </section>
    );
}

export default RestPlanner;
