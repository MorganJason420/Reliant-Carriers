import React, { useState } from 'react';
import '../components.css'; // Reusing the same CSS file
import localImage from '../images/truck-driver-using-smartphone-for-navigation-at-sunset-in-a-transport-yard-free-photo.jpg';

export default function UserSidebar() {
    const [isOpen, setIsOpen] = useState(true);
    const [tripStatus, setTripStatus] = useState('Off-Duty'); // Example state for the toggle

    const toggleSidebar = () => setIsOpen(!isOpen);

    return (
        <>
            {/* Hamburger Button */}
            <button className="hamburger-btn" onClick={toggleSidebar}>
                {isOpen ? '✕' : '☰'}
            </button>

            <div className={`sidebar ${isOpen ? 'open' : 'closed'}`}>
                {/* Header */}
                <div className="sidebar-header">
                    <img src={localImage} alt="Logo" className="sidebar-logo" />
                    {isOpen && (
                        <div className="brand-info">
                            <h2 className="brand-name">RELIANT CARRIERS</h2>
                            <span className="user-badge">DRIVER PORTAL</span>
                        </div>
                    )}
                </div>

                <div className="sidebar-content">
                    {/* ACTIVE TRIP INTERACTION - High Priority */}
                    <div className="nav-section status-card">
                        <small className="section-title">CURRENT STATUS: {tripStatus}</small>
                        <div className="trip-actions">
                            <button className="action-btn start" onClick={() => setTripStatus('Driving')}>Start Trip</button>
                            <button className="action-btn rest" onClick={() => setTripStatus('On Break')}>Rest</button>
                            <button className="action-btn complete" onClick={() => setTripStatus('Off-Duty')}>Complete</button>
                        </div>
                    </div>

                    {/* LOGISTICS SECTION */}
                    <div className="nav-section">
                        <small className="section-title">LOGISTICS & COMPLIANCE</small>
                        <a href="#FillELD" className="nav-link highlighted">📝 Fill ELD Logs</a>
                        <a href="#PastTrips" className="nav-link">History: Past Trips</a>
                    </div>

                    {/* NAVIGATION SECTION */}
                    <div className="nav-section">
                        <small className="section-title">MAPS & TOOLS</small>
                        <a href="#LiveMap" className="nav-link">📍 Driver Live Map</a>
                        <a href="#FuelStops" className="nav-link">⛽ Fuel & Rest Stops</a>
                        <a href="#OtherTruckers" className="nav-link">🚛 Nearby Truckers</a>
                    </div>

                    {/* SETTINGS SECTION */}
                    <div className="nav-section">
                        <small className="section-title">PREFERENCES</small>
                        <a href="#Settings" className="nav-link">Profile & Password</a>
                    </div>
                </div>

                {/* Footer */}
                <div className="sidebar-footer">
                    <button className="logout-btn">Logout</button>
                </div>
            </div>

            {isOpen && <div className="overlay" onClick={toggleSidebar}></div>}
        </>
    );
}