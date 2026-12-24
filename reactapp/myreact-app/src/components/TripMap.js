import { CircleMarker, MapContainer, Polyline, TileLayer, Tooltip } from 'react-leaflet';

// Shows one trip. Each location is { lat, lng, place }, as sent by Django.
function TripMap({ trip }) {
    const stops = [
        { label: 'Pickup', position: trip.pickup_location, color: '#000000' },
        { label: 'Drop-off', position: trip.drop_off_location, color: '#c62828' },
        { label: 'Current location', position: trip.current_location, color: '#ff9800' },
    ];

    return (
        <>
            {/* Leaflet only reads bounds when the map is created, so the key makes a
                new map, zoomed to the right place, for each trip. */}
            <MapContainer
                key={trip.id}
                className="trip-map"
                bounds={stops.map((stop) => stop.position)}
                boundsOptions={{ padding: [50, 50], maxZoom: 13 }}
            >
                <TileLayer
                    attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
                    url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
                />
                <Polyline
                    positions={[trip.pickup_location, trip.drop_off_location]}
                    pathOptions={{ color: '#1a1a1a', weight: 3, dashArray: '8 8' }}
                />
                {stops.map(({ label, position, color }) => (
                    <CircleMarker
                        key={label}
                        center={position}
                        radius={9}
                        pathOptions={{ color: '#ffffff', weight: 2, fillColor: color, fillOpacity: 1 }}
                    >
                        <Tooltip>{label}</Tooltip>
                    </CircleMarker>
                ))}
            </MapContainer>
            {/* The key is under the map because labels on it cover each other when stops are close */}
            <ul className="map-key">
                {stops.map(({ label, color }) => (
                    <li key={label}><span style={{ backgroundColor: color }} />{label}</li>
                ))}
            </ul>
        </>
    );
}

export default TripMap;
