import { useEffect, useMemo, useState } from 'react';
import { getRoutes } from '../api';
import RoadMap from './RoadMap';

// The road of every trip on its way, with each truck where it was last recorded.
// The truck is orange, or red when its drop-off time has passed.
function MapDashboard({ trips, onTruck, target, isFull }) {
    const [roads, setRoads] = useState([]);

    useEffect(() => { // again when the board changes, because the trucks may have moved
        let isCurrent = true;
        getRoutes().then(({ data }) => { if (isCurrent) setRoads(data.filter((road) => road.points.length > 0)); })
            .catch(() => {}); // the trucks still show
        return () => { isCurrent = false; };
    }, [trips]);

    const trucks = useMemo(() => trips.map((trip) => ({ id: trip.id, name: trip.vehicle || trip.driver, is_late: trip.is_late, lat: trip.last_seen.lat, lng: trip.last_seen.lng })), [trips]);
    return (
        <RoadMap
            roads={roads} trucks={trucks} onTruck={onTruck} target={target} isFull={isFull}
            boundsKey={[...trips, 'roads', ...roads].map((one) => one.id || one).join()}
            bounds={[...trucks, ...roads.flatMap((road) => road.points.map(([lat, lng]) => ({ lat, lng })))]}
        />
    );
}

export default MapDashboard;
