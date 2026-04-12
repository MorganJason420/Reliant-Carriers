import 'leaflet/dist/leaflet.css';
import L from 'leaflet';
// import icon from 'leaflet/dist/images/marker-icon.png';
// import iconShadow from 'leaflet/dist/images/marker-shadow.png';
import { MapContainer, TileLayer, Marker, Popup } from 'react-leaflet';

delete L.Icon.Default.prototype._getIconUrl;
L.Icon.Default.mergeOptions({
    iconRetinaUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-icon-2x.png',
    iconUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-icon.png',
    shadowUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-shadow.png',
});

function MapDashboard() {
    const position = [51.505, -0.09]; // Example Coordinates

  return (
    <div style={{ height: "500px", width: "100%"}}> {/* Container must have height */}
      <MapContainer
                    center={[48.8566, 2.3522]} 
                    zoom={13} 
                    style={{ height: "100%", width: "100%" , position: "relative", right: "35px"}}
                >
                    <TileLayer 
                        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
                        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                    />
                    <Marker position={position}>
                        <Popup>Default Location</Popup>
                    </Marker>
                </MapContainer>
    </div>
  );
}
export default MapDashboard;