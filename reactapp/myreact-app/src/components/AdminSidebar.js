import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom'; // 1. Import useNavigate
import '../components.css'; 
import localImage from '../images/truck-driver-using-smartphone-for-navigation-at-sunset-in-a-transport-yard-free-photo.jpg';

function AdminSidebar({ onLogout }) { // 2. Accept onLogout prop
    const [isOpen, setIsOpen] = useState(true);
    const navigate = useNavigate(); // 3. Initialize navigate

    const toggleSidebar = () => {
        setIsOpen(!isOpen);
    };

    // 4. Create the logout handler
    const handleLogoutClick = () => {
        if (onLogout) {
            onLogout(); // This clears the user state in App.js
        }
        navigate('/'); // This redirects to the Landing Page
    };

    return (
        <>
            <button className="hamburger-btn" onClick={toggleSidebar}>
                {isOpen ? '✕' : '☰'}
            </button>

            <div className={`sidebar ${isOpen ? 'open' : 'closed'}`}>
                <div className="sidebar-header">
                    <img src={localImage} alt="Logo" className="sidebar-logo" />
                    {isOpen && <h2 className="brand-name">RELIANT CARRIERS</h2>}
                </div>

                <div className="sidebar-content">
                    <div className="nav-section">
                        <small className="section-title">GENERAL</small>
                        <Link to="/AdminHomePage">Home</Link>
                        <a href="#About">About</a>
                        <a href="#Services">Services</a>
                        <a href="#Profile">Profile</a>
                        <a href="#Contact">Contact Us</a>
                    </div>

                    <div className="nav-section admin-section">
                        <small className="section-title">ADMIN & LOGISTICS</small>
                        <button className="nav-btn">Fleet Management</button>
                        <button href="#admin" className="nav-btn">Approve Accounts</button>
                        <button className="nav-btn">ELD Logs</button>
                        <button className="nav-btn">Live Map</button>
                    </div>
                </div>

                <div className="sidebar-footer">
                    {/* 5. Attach the handler to the button */}
                    <button className="logout-btn" onClick={handleLogoutClick}>
                        Logout
                    </button>
                </div>
            </div>

            {isOpen && <div className="overlay" onClick={toggleSidebar}></div>}
        </>
    );
}

export default AdminSidebar;