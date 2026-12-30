import { useEffect, useRef, useState } from 'react';
import { findMatches } from '../api';
import { formatMinutes } from '../dutyTime';
import { formatTime } from '../tripText';

const types = [['', 'Any truck'], ['tractor', 'Tractor unit'], ['rigid', 'Rigid truck'], ['tanker', 'Tanker'], ['van', 'Van']];

function arrivalText({ arrival, late_start_minutes: lateStart, late_minutes: late }) {
    if (!arrival) return 'We cannot say when they would arrive.';
    const words = `Could arrive ${formatTime(arrival)}, with every rest`;
    if (lateStart > 0) return `${words}. Reaches the pickup ${formatMinutes(lateStart)} late.`;
    return late > 0 ? `${words}. That is ${formatMinutes(late)} after the planned drop-off.` : `${words}.`;
}

function Option({ option, isBest, isChosen, label, onChoose }) {
    const { truck, driver, good, check } = option;
    const isLate = !option.arrival || option.late_start_minutes > 0 || option.late_minutes > 0;
    return (
        <li className={isChosen ? 'match chosen' : 'match'}>
            <div className="record-title">
                <h3>{truck.name} with {driver.name}</h3>
                {isBest && !isLate && <span className="chip completed">Best match</span>}
                {isLate && <span className="chip late">Too late</span>}
            </div>
            <p className="trip-note">{truck.model}</p>
            <p><strong>{arrivalText(option)}</strong></p>
            <ul className="match-good">{good.map((line) => <li key={line}>{line}</li>)}</ul>
            {check.length > 0 && <><h4>Check first</h4><ul className="match-check">{check.map((line) => <li key={line}>{line}</li>)}</ul></>}
            <button type="button" className={isChosen ? 'plain-button' : 'profile-save'} aria-pressed={isChosen} onClick={() => onChoose(option)}>
                {isChosen ? 'Chosen' : label(option)}
            </button>
        </li>
    );
}

const chooseLabel = ({ truck, driver }) => `Choose ${truck.name} and ${driver.name}`;

// Suggests a truck and driver for the trip being planned. load is null until the form has the towns and a pickup time.
// Choosing one only fills in the form: the office still saves it.
function LoadMatcher({ load, chosen = {}, startNow, label = chooseLabel, onChoose, onLogout }) {
    const [type, setType] = useState('');
    const [found, setFound] = useState(null); // { asked, data }
    const [message, setMessage] = useState('');
    const [isLooking, setIsLooking] = useState(false);
    const round = useRef(0);
    const asked = load && JSON.stringify({ ...load, ...(type && { type }) });

    const look = async () => {
        round.current += 1;
        const mine = round.current;
        setIsLooking(true);
        setMessage('Comparing your trucks and drivers...');
        try {
            const { data } = await findMatches(JSON.parse(asked));
            if (mine !== round.current) return;
            setFound({ asked, data });
            setMessage('');
        } catch (error) {
            if (mine !== round.current) return;
            const problems = error.response?.status === 400 ? Object.values(error.response.data).flat().join(' ') : '';
            if (error.response?.status === 401) onLogout();
            else setMessage(problems || 'We could not compare them. Please try again.');
        } finally {
            if (mine === round.current) setIsLooking(false);
        }
    };

    // A client's request already has everything, so the answer can be there when the page opens
    const latest = useRef(look);
    latest.current = look;
    const mayStart = startNow && Boolean(load);
    useEffect(() => { if (mayStart) latest.current(); }, [mayStart]);
    useEffect(() => () => { round.current += 1; }, []);

    const { options = [], left_out: leftOut = [], has_trucks: hasTrucks, has_drivers: hasDrivers } = found?.data || {};
    // Choosing one can fill in the drop-off time, which is not a new question
    const isOld = found && (!load || ['pickup', 'drop_off', 'start', 'weight', 'client'].some((name) => JSON.parse(found.asked)[name] !== load[name])
        || (JSON.parse(found.asked).end && JSON.parse(found.asked).end !== load.end) || (JSON.parse(found.asked).type || '') !== type);

    return (
        <div className="matcher">
            <div className="matcher-ask">
                <label htmlFor="match-type">Kind of truck
                    <select id="match-type" value={type} onChange={(e) => setType(e.target.value)}>
                        {types.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                    </select>
                </label>
                <button type="button" className="orange-button" disabled={!load || isLooking} onClick={look}>Find the best truck and driver</button>
            </div>
            {!load && <p className="trip-note">Choose both places and a pickup time first. Cargo weight and a drop-off time make the answer better.</p>}
            <p role="status">{message || (isOld ? 'You changed the trip, so look again.' : '')}</p>
            {found && !isOld && (
                <>
                    {options.length > 0 && (
                        <ul className="matches">
                            {options.map((option, index) => (
                                <Option
                                    key={option.truck.id} option={option} isBest={index === 0} label={label} onChoose={onChoose}
                                    isChosen={chosen.vehicle === option.truck.id && chosen.driver === option.driver.id}
                                />
                            ))}
                        </ul>
                    )}
                    {options.length === 0 && <p>{!hasTrucks && !hasDrivers ? 'No truck or driver' : hasTrucks ? 'No driver' : 'No truck'} can take this load then. Try another time, or see why below.</p>}
                    {leftOut.length > 0 && (
                        <details>
                            <summary>Not suggested, and why ({leftOut.length})</summary>
                            <ul>{leftOut.map(({ name, why }) => <li key={`${name}${why}`}><strong>{name}</strong> {why}.</li>)}</ul>
                        </details>
                    )}
                    <p className="trip-note">Fixed rules, not AI. Places come from trips and what drivers recorded, not live tracking. Arrival counts {found.data.loading?.is_known ? `${formatMinutes(found.data.loading.minutes)} at the pickup, which is usual for this client` : 'an hour to load'}.</p>
                </>
            )}
        </div>
    );
}

export default LoadMatcher;
