import { useEffect, useMemo, useRef, useState } from 'react';
import { placeOn, whatIsAhead } from '../nextStops';
import { kindNames, stopName } from './StopCard';

export const inUnits = (value, unit) => `${value < 10 ? value.toFixed(1) : Math.round(value).toLocaleString()} ${unit}`;

// The phone's own position while a page is open. It stays on the phone.
export function useMyPosition() {
    const [me, setMe] = useState(null);
    const [isOn, setIsOn] = useState(false);
    const [problem, setProblem] = useState('');

    useEffect(() => { // no question is asked if they already said yes before
        navigator.permissions?.query({ name: 'geolocation' }).then(({ state }) => { if (state === 'granted') setIsOn(true); }).catch(() => {});
    }, []);
    useEffect(() => {
        if (!isOn || !navigator.geolocation?.watchPosition) {
            if (isOn) setProblem('This device does not share its position.');
            return undefined;
        }
        const watch = navigator.geolocation.watchPosition(
            ({ coords }) => { setMe({ lat: coords.latitude, lng: coords.longitude }); setProblem(''); },
            () => setProblem('We could not find your position. Please allow it for this website.'),
            { enableHighAccuracy: true, maximumAge: 15000, timeout: 30000 },
        );
        const { geolocation } = navigator;
        return () => geolocation.clearWatch(watch);
    }, [isOn]);
    return { me, isOn, problem, start: () => setIsOn(true) };
}

export function StopRow({ stop, unit, onShow }) {
    return (
        <button type="button" className="stop-row" onClick={() => onShow?.(stop)} disabled={!onShow}>
            <strong>{inUnits(stop.ahead, unit)}</strong>
            <span>{stopName(stop)}<small>{[stop.name && kindNames[stop.kind], stop.trucks && 'for trucks', stop.always_open && '24 hours'].filter(Boolean).join(', ')}</small></span>
        </button>
    );
}

// How far it is to the next fuel and rest, from the phone's position or the last record of the trip
function NextStops({ road, places, position, isDriver = false, onShow }) {
    const { me, isOn, problem, start } = position;
    const { value: total, unit } = road.distance;
    const mine = useMemo(() => (me ? placeOn(road, me) : null), [road, me]);
    const at = mine ? mine.at : road.left ? total - road.left.value : null;
    const next = useMemo(() => (at === null || (mine && !mine.isOnRoad) ? null : whatIsAhead(places, at, total)), [places, at, total, mine]);

    // Only from the phone's own position, because the last record can be hours old. One buzz for each stop.
    const buzzed = useRef(null);
    const nearId = mine && next?.isNear ? next.fuel.id : null;
    useEffect(() => {
        if (nearId === null || buzzed.current === nearId) return;
        buzzed.current = nearId;
        navigator.vibrate?.([300, 100, 300]);
    }, [nearId]);

    const row = (stop) => <StopRow stop={stop} unit={unit} onShow={onShow} />;

    return (
        <div className="next-stops">
            {nearId !== null && <p className="fuel-near" role="alert">Fuel in {inUnits(next.fuel.ahead, unit)}: {stopName(next.fuel)}</p>}
            {next?.gap && (
                <p className="fuel-gap" role="status">
                    Fill up at {stopName(next.fuel)}. {next.gap.isToTheEnd ? `We know no other fuel for the last ${inUnits(next.gap.size, unit)}.` : `After it we know no fuel for ${inUnits(next.gap.size, unit)}.`}
                </p>
            )}
            {next && !next.fuel && next.left > 1 && <p className="fuel-gap" role="status">We know no more fuel on the {inUnits(next.left, unit)} left.</p>}
            {next && next.ahead.length > 0 && (
                <div className="next-pair">
                    {next.fuel && <div><h3>Next fuel</h3>{row(next.fuel)}</div>}
                    {next.rest && <div><h3>Next place to rest</h3>{row(next.rest)}</div>}
                </div>
            )}
            {next && next.ahead.length > 2 && (
                <details>
                    <summary>All stops ahead ({next.ahead.length})</summary>
                    <ul>{next.ahead.slice(0, 60).map((stop) => <li key={stop.id}>{row(stop)}</li>)}</ul>
                </details>
            )}
            {mine && !mine.isOnRoad && <p>You are about {inUnits(mine.off, unit)} from this road, so the next stops are not shown.</p>}
            {at === null && <p>{isDriver ? 'Share your position to see the next fuel.' : 'The next stops show once the driver has recorded something.'}</p>}
            {isDriver && !isOn && <button type="button" className="plain-button" onClick={start}>Use my position</button>}
            {problem && <p role="status">{problem}</p>}
            <p className="trip-note">
                {mine ? 'From where your phone is now. Your position stays on your phone.' : at !== null && 'From the last place that was recorded on this trip.'}
                {' '}Stops are from OpenStreetMap. Some are missing or closed, so never let the tank run low.
            </p>
        </div>
    );
}

export default NextStops;
