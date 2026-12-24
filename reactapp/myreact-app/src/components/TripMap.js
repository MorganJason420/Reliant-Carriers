import { CircleMarker, MapContainer, Polyline, TileLayer, Tooltip } from 'react-leaflet';

// Shows one trip. Each location is { lat, lng }, as sent by TripSerializer in Django.
function TripMap({ trip }) {
    // Labels sit on different sides so they don't cover each other's dots
    const stops = [
        { label: 'Pickup', position: trip.pickup_location, color: '#000000', side: 'bottom' },
        { label: 'Drop-off', position: trip.drop_off_location, color: '#c62828', side: 'bottom' },
        { label: 'Current location', position: trip.current_location, color: '#ff9800', side: 'top' },
    ];

    return (
        // Leaflet only reads bounds when the map is created, so the key makes a
        // new map, zoomed to the right place, whenever another trip is chosen.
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
            {stops.map(({ label, position, color, side }) => (
                <CircleMarker
                    key={label}
                    center={position}
                    radius={9}
                    pathOptions={{ color: '#ffffff', weight: 2, fillColor: color, fillOpacity: 1 }}
                >
                    <Tooltip permanent direction={side} offset={[0, side === 'top' ? -8 : 8]}>{label}</Tooltip>
                </CircleMarker>
            ))}
        </MapContainer>
    );
}

export default TripMap;
