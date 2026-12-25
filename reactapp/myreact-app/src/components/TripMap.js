import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { getRoute, getStops } from '../api';
import { useLive } from '../useLive';
import { useSaved } from '../useSaved';
import { roadColours } from './mapLayers';
import NextStops, { useMyPosition } from './NextStops';
import RestPlanner from './RestPlanner';
import RoadMap from './RoadMap';

const amount = ({ value, unit }) => `${value.toLocaleString()} ${unit}`;
const toPlace = ([lat, lng]) => ({ lat, lng });
const none = { unit: 'km', stops: [] };

// The road of one trip and the stops beside it. Django finds the road with Dijkstra's algorithm (see roads.py).
export function useTripRoad(trip, onLogout) {
    const getRoad = useCallback(() => getRoute(trip.id), [trip.id]);
    const getPlaces = useCallback(() => getStops(trip.id), [trip.id]);
    const { data: road, message, reload } = useLive(getRoad, onLogout, 'We could not load the road.', true, `route-${trip.id}`);
    const places = useSaved(getPlaces, `stops-${trip.id}`);
    useEffect(() => { reload(); }, [trip, reload]); // the truck may have moved
    return { road, message, places: places?.stops ? places : none };
}

// The rest planner and the next fuel, for the driver's home page
export function TripStops({ trip, duty, onLogout }) {
    const { road, places } = useTripRoad(trip, onLogout);
    const position = useMyPosition();
    const hasRoad = road?.points?.length > 0;
    return (
        <>
            {trip.status === 'in_progress' && <RestPlanner trip={trip} duty={duty} road={hasRoad ? road : null} places={places} position={position} onLogout={onLogout} />}
            {hasRoad && (
                <section className="trip-section">
                    <div className="record-title">
                        <h2>FUEL AND REST AHEAD</h2>
                        <Link className="plain-button button-link" to="/map">Open the map</Link>
                    </div>
                    <NextStops road={road} places={places} position={position} isDriver />
                </section>
            )}
        </>
    );
}

function TripMap({ trip, isDriver = false, isFull = false, onLogout }) {
    const { road, message, places } = useTripRoad(trip, onLogout);
    const position = useMyPosition();
    const [target, setTarget] = useState(null);

    const points = road?.points || [];
    const hasRoad = points.length > 0;
    const hasFailed = !road && message !== 'Loading...';
    const isOnTheWay = hasRoad && road.done > 0 && road.done < points.length - 1;
    const ends = useMemo(() => [trip.pickup_location, trip.drop_off_location], [trip]);
    const roads = useMemo(() => {
        if (road?.points?.length) return [road];
        return road || hasFailed ? [{ points: ends.map(({ lat, lng }) => [lat, lng]), done: 0, isGuess: true }] : [];
    }, [road, hasFailed, ends]);
    const trucks = useMemo(() => (isOnTheWay ? [{ id: trip.id, name: '', ...toPlace(road.points[road.done]) }] : []), [isOnTheWay, road, trip.id]);

    return (
        <>
            <section className="trip-section map-section">
                <RoadMap
                    roads={roads} ends={ends} trucks={position.me ? [] : trucks} stops={places.stops} me={isDriver ? position.me : null} target={target} isFull={isFull}
                    boundsKey={`${trip.id}-${points.length}`} bounds={hasRoad ? points.map(toPlace) : ends}
                />
                {hasRoad && (
                    <ul className="map-key">
                        {road.done > 0 && <li><span className="line" style={{ backgroundColor: roadColours.done }} />Road behind the truck</li>}
                        {road.done !== points.length - 1 && <li><span className="line" style={{ backgroundColor: roadColours.ahead }} />{road.done > 0 ? 'Road ahead' : 'Road route'}</li>}
                        <li><strong>{amount(road.distance)}</strong>&nbsp;by road{road.has_ferry && ', with a ferry'}{isOnTheWay && `, about ${amount(road.left)} left`}</li>
                    </ul>
                )}
                {hasRoad && road.done !== points.length - 1 && <NextStops road={road} places={places} position={position} isDriver={isDriver} onShow={setTarget} />}
                <p className="trip-note">
                    {!road && !hasFailed && 'Finding the road...'}
                    {hasRoad && 'The shortest way along main roads, drawn simply, so close by it does not follow every street. It does not know closed roads, or height and weight limits.'}
                    {!hasRoad && road && 'We found no road between these places, so the dashed line only joins pickup and drop-off.'}
                    {hasFailed && 'We could not load the road, so the dashed line only joins pickup and drop-off.'}
                </p>
            </section>
            {trip.status === 'in_progress' && <RestPlanner trip={trip} road={hasRoad ? road : null} places={places} position={position} onShow={setTarget} onLogout={onLogout} />}
        </>
    );
}

export default TripMap;
