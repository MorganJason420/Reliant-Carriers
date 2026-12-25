import { useEffect, useState } from 'react';
import { CircleMarker, MapContainer, Polyline, Tooltip } from 'react-leaflet';
import { getRoute } from '../api';
import { RoadLine, roadColours, Tiles } from './RoadLine';

const amount = ({ value, unit }) => `${value.toLocaleString()} ${unit}`;

// Shows the way of one trip by road. Django finds it with Dijkstra's algorithm (see roads.py).
function TripMap({ trip }) {
    const [road, setRoad] = useState(null); // null while loading. No points means no road was found.
    const [hasFailed, setHasFailed] = useState(false);

    useEffect(() => { // again when the trip changes, because the truck may have moved
        let isCurrent = true;
        getRoute(trip.id)
            .then(({ data }) => { if (isCurrent) { setRoad(data); setHasFailed(false); } })
            .catch(() => { if (isCurrent) setHasFailed(true); }); // a route that is already shown stays
        return () => { isCurrent = false; };
    }, [trip]);

    const points = road?.points || [];
    const hasRoad = points.length > 0;
    const isOnTheWay = hasRoad && road.done > 0 && road.done < points.length - 1;
    const ends = [trip.pickup_location, trip.drop_off_location];

    return (
        <>
            {/* Leaflet only reads bounds when the map is created, so the key makes a new map,
                zoomed to the right place, for each trip and when its road arrives. */}
            <MapContainer
                key={`${trip.id}-${points.length}`} className="trip-map"
                bounds={hasRoad ? points : ends} boundsOptions={{ padding: [40, 40], maxZoom: 13 }}
            >
                <Tiles />
                {hasRoad && <RoadLine road={road} />}
                {!hasRoad && (road || hasFailed) && <Polyline positions={ends} pathOptions={{ color: '#1a1a1a', weight: 3, dashArray: '8 8' }} />}
                {ends.map((position, index) => (
                    <CircleMarker
                        key={index ? 'end' : 'start'} center={position} radius={5}
                        pathOptions={{ color: '#1a1a1a', weight: 3, fillColor: '#ffffff', fillOpacity: 1 }}
                    >
                        <Tooltip>{index ? 'Drop-off' : 'Pickup'}</Tooltip>
                    </CircleMarker>
                ))}
            </MapContainer>
            {hasRoad && (
                <ul className="map-key">
                    {road.done > 0 && <li><span className="line" style={{ backgroundColor: roadColours.done }} />Road behind the truck</li>}
                    {road.done !== points.length - 1 && <li><span className="line" style={{ backgroundColor: roadColours.ahead }} />{road.done > 0 ? 'Road ahead' : 'Road route'}</li>}
                    <li><strong>{amount(road.distance)}</strong>&nbsp;by road{road.has_ferry && ', with a ferry'}{isOnTheWay && `, about ${amount(road.left)} left`}</li>
                </ul>
            )}
            <p className="trip-note">
                {!road && !hasFailed && 'Finding the road...'}
                {hasRoad && `The shortest way along main roads.${isOnTheWay ? ' The colour changes where the driver last recorded something, not live.' : ''} It does not know traffic, closed roads, or height and weight limits.`}
                {!hasRoad && road && 'We found no road between these places, so the dashed line only joins pickup and drop-off.'}
                {!road && hasFailed && 'We could not load the road, so the dashed line only joins pickup and drop-off.'}
            </p>
        </>
    );
}

export default TripMap;
