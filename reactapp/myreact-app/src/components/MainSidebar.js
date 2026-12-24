import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { homePathFor } from '../homePath';

function MainSidebar({ user, onLogout }) { // Added onLogout prop
    const [isOpen, setIsOpen] = useState(true);
    
    // The ?. prevents the "reading role of undefined" error
    const isAdmin = user?.role === 'admin'; 

    return (
        <div className={`sidebar ${isOpen ? 'open' : 'closed'}`}>
            <button className="toggle-btn" onClick={() => setIsOpen(!isOpen)}>
                {isOpen ? '✕' : '☰'}
            </button>

            <div className="sidebar-header">
                <h3>RELIANT</h3>
                <span>{isAdmin ? 'ADMIN PANEL' : 'DRIVER APP'}</span>
            </div>

            <div className="nav-links">
                <Link to={homePathFor(user)}>Home</Link>
                <a href="#Profile">Profile Settings</a>
                {isAdmin && (
                    <>
                        <small>MANAGEMENT</small>
                        <a href="#Fleet">Fleet Management</a>
                        <a href="#Accounts">Approve Accounts</a>
                    </>
                )}
                {!isAdmin && (
                    <>
                        <small>MY TRIP</small>
                        <div className="trip-controls">
                            <button className="start">Start</button>
                            <button className="rest">Rest</button>
                        </div>
                        <a href="#ELD">Fill ELD Logs</a>
                    </>
                )}
            </div>

            <div className="footer">
                {/* Use the onLogout function passed from App.js */}
                <button className="logout-btn" onClick={onLogout}>Logout</button>
            </div>
        </div>
    );
}
export default MainSidebar;