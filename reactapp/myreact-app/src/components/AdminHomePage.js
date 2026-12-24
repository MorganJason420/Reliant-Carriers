import '../components.css';
import '../index.css';
import MapDashboard from './MapDashboard';
import 'leaflet/dist/leaflet.css';
import L from 'leaflet';
import icon from 'leaflet/dist/images/marker-icon.png';
import iconShadow from 'leaflet/dist/images/marker-shadow.png';
// import localImage from '../images/truck-driver-using-smartphone-for-navigation-at-sunset-in-a-transport-yard-free-photo.jpg';
import React, { useState, useEffect } from 'react';
import axios from 'axios';
// import { MapContainer, TileLayer, Marker, Popup } from 'react-leaflet';
// import LeafletMaps from './LeafletMaps';

delete L.Icon.Default.prototype._getIconUrl;
L.Icon.Default.mergeOptions({
    iconRetinaUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-icon-2x.png',
    iconUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-icon.png',
    shadowUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.7.1/images/marker-shadow.png',
});


function AdminHomePage({ onLogout }) { // Removed the 'user' prop as it's fetched via API now
    const [profileData, setProfileData] = useState(null); // Use profileData to store fetched user info
    const [isMounted, setIsMounted] = useState(false);

    useEffect(() => {
        setIsMounted(true); // Flag that component is ready
        const token = localStorage.getItem('token'); // Get the token saved during login
        
        axios.get('http://127.0.0.1:8000/api/profile/', {
            headers: {
                'Authorization': `Token ${token}` // IMPORTANT: Send the token to Django
            }
        })
        .then(response => {
            setProfileData(response.data); // Store the fetched data
        })
        .catch(error => {
            console.error("Admin Profile Fetch Error:", error);
            // 401 = Django no longer accepts this token, so make them log in again
            if (error.response?.status === 401) onLogout();
        });
    }, [onLogout]);
    let DefaultIcon = L.icon({
    iconUrl: icon,
    shadowUrl: iconShadow,
    iconSize: [25, 41],
    iconAnchor: [12, 41]
});

L.Marker.prototype.options.icon = DefaultIcon;

  if (!isMounted) return null;

    return(
        <>
        <div className='reliant-container'>
            <h1 className="main-header">RELIANT CARRIERS</h1>
            <div className="text-button">
                <h2 className="main-text">
                    {/* Use profileData?.username for the welcome message */}
                    Welcome { profileData?.username || 'Admin' }, to Reliant Carriers Admin.
                </h2>
                {/* Fix the href: it should point to a React route or be a button */}
                <button className="button1">Get started</button> 
            </div>
            {/* <div className="home-image">
                <img src={localImage} alt="GPS-image" className="gps-image" />
            </div> */}
            <div className="map-section">
            {/* <h2>Live Logistics Map</h2> */}
                {/* Render your component here */}
             <MapDashboard />
            </div>
                
            
        </div>
        </>
    );
}
export default AdminHomePage;