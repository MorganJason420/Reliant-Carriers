import { CircleMarker, MapContainer, TileLayer, Tooltip } from 'react-leaflet';
import { formatTime, tripTitle } from '../tripText';

// Where each trip on the road was last recorded. Orange, or red when its drop-off time has passed.
function MapDashboard({ trips }) {
    return (
        // Leaflet only reads bounds once, so the key makes a new map when the trips change
        <MapContainer
            key={trips.map((trip) => trip.id).join()}
            className="trip-map"
            bounds={trips.map((trip) => trip.last_seen)}
            boundsOptions={{ padding: [50, 50], maxZoom: 9 }}
        >
            <TileLayer
                attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
                url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
            />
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
