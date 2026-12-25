import { useEffect, useState } from 'react';
import { CircleMarker, MapContainer, Tooltip } from 'react-leaflet';
import { getRoutes } from '../api';
import { formatTime, tripTitle } from '../tripText';
import { RoadLine, Tiles } from './RoadLine';

// The road of every trip on its way, with each truck where it was last recorded.
// The truck is orange, or red when its drop-off time has passed.
function MapDashboard({ trips }) {
    const [roads, setRoads] = useState([]);

    useEffect(() => { // again when the board changes, because the trucks may have moved
        let isCurrent = true;
        getRoutes().then(({ data }) => { if (isCurrent) setRoads(data.filter((road) => road.points.length > 0)); })
            .catch(() => {}); // the trucks still show
        return () => { isCurrent = false; };
    }, [trips]);

    return (
        // Leaflet only reads bounds once, so the key makes a new map when the trips or roads change
        <MapContainer
            key={[...trips, 'roads', ...roads].map((one) => one.id || one).join()}
            className="trip-map"
            bounds={[...trips.map((trip) => trip.last_seen), ...roads.flatMap((road) => road.points)]}
            boundsOptions={{ padding: [30, 30], maxZoom: 9 }}
        >
            <Tiles />
            {roads.map((road) => <RoadLine key={road.id} road={road} />)}
            {trips.map((trip) => (
                <CircleMarker
                    key={trip.id}
                    center={trip.last_seen}
                    radius={9}
                    pathOptions={{ color: '#ffffff', weight: 2, fillColor: trip.is_late ? '#c62828' : '#ff9800', fillOpacity: 1 }}
                >
                    <Tooltip>
                        {trip.vehicle || trip.driver}: {tripTitle(trip)}
                        {trip.last_seen.at && `, recorded ${formatTime(trip.last_seen.at)}`}
                    </Tooltip>
                </CircleMarker>
            ))}
        </MapContainer>
    );
}

export default MapDashboard;
