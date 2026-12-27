import { useEffect, useState } from 'react';
import { getStationHere } from '../api';
import { whereAmI } from '../whereAmI';

const KEY = 'fuel-stop';
const LONGEST = 12 * 60 * 60 * 1000;
const me = () => JSON.parse(localStorage.getItem('user') || 'null')?.username;

// The stop that is going on, kept on this phone so it survives a closed page: { user, tripId, at, lat, lng }
export function currentStop(tripId) {
    const stop = JSON.parse(localStorage.getItem(KEY) || 'null');
    return stop && stop.user === me() && stop.tripId === tripId && Date.now() - stop.at < LONGEST ? stop : null;
}
export const endStop = () => localStorage.removeItem(KEY);

// What goes with the fill-up: how long ago they stopped, and where
export function stopDetails(tripId, now) {
    const stop = currentStop(tripId);
    if (!stop) return {};
    return {
        stopped_seconds: Math.max(Math.round((now - stop.at) / 1000), 0),
        ...(stop.lat != null && { stopped_lat: stop.lat, stopped_lng: stop.lng }),
    };
}

// "I have stopped for fuel": starts the clock and looks which station this is
function FuelStop({ tripId, stop, onChange }) {
    const [, setTick] = useState(0);
    const [station, setStation] = useState(null); // undefined name means nothing is known here
    const [isLooking, setIsLooking] = useState(false);
    const { lat, lng } = stop || {};

    useEffect(() => {
        if (!stop) return undefined;
        const timer = setInterval(() => setTick((tick) => tick + 1), 15 * 1000);
        return () => clearInterval(timer);
    }, [stop]);
    useEffect(() => {
        setStation(null);
        if (lat == null) return undefined;
        let isOn = true;
        getStationHere({ lat, lng }).then(({ data }) => isOn && setStation(data?.station || {})).catch(() => {}); // only a help
        return () => { isOn = false; };
    }, [lat, lng]);

    const start = async () => {
        const at = Date.now();
        setIsLooking(true);
        const place = await whereAmI();
        const made = { user: me(), tripId, at, ...place };
        localStorage.setItem(KEY, JSON.stringify(made));
        setIsLooking(false);
        onChange(made);
    };
    if (!stop) {
        return (
            <div className="fuel-stop">
                <p>At the pump? Press this first. It notes your place and how long you stop, which protects you if anyone asks.</p>
                <button className="profile-save" type="button" disabled={isLooking} onClick={start}>{isLooking ? 'Finding your place...' : 'I have stopped for fuel'}</button>
            </div>
        );
    }
    const minutes = Math.floor((Date.now() - stop.at) / 60000);
    return (
        <div className="fuel-stop is-on">
            <p><strong>Stopped for {minutes < 1 ? 'less than a minute' : `${minutes} min`}.</strong>{' '}
                {lat == null && 'Your phone did not share its place.'}
                {station?.metres != null && `You are ${station.metres <= 300 ? 'at' : 'near'} ${station.name || 'a fuel station'}.`}
                {station && station.metres == null && 'We know no fuel station here. You can still add the fuel.'}
            </p>
            <button className="plain-button" type="button" onClick={() => { endStop(); onChange(null); }}>Cancel the stop</button>
        </div>
    );
}

export default FuelStop;
