import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { getProfile } from '../api';
import localImage from '../images/truck-driver-using-smartphone-for-navigation-at-sunset-in-a-transport-yard-free-photo.jpg';

function UserHomePage({ user, onLogout }) {
  const [profileData, setProfileData] = useState(null);

  useEffect(() => {
    getProfile()
    .then(response => {
      setProfileData(response.data);
    })
    .catch(error => {
      console.error("Profile Fetch Error:", error);
      // 401 = Django no longer accepts this token, so make them log in again
      if (error.response?.status === 401) onLogout();
    });
  }, [onLogout]);

  return (
    <div className='reliant-container'>
      <h1 className="main-header">RELIANT CARRIERS</h1>
      <div className="text-button">
        <h2 className="main-text">
          {/* Fallback to user prop if profileData hasn't loaded yet */}
          Welcome {profileData?.username || user?.username || 'User'}, to Reliant Carriers.
        </h2>
        <Link className="button1 button-link" to="/trips">View my trips</Link>
      </div>
      <div className="home-image">
        <img src={localImage} alt="GPS-image" className="gps-image" />
      </div>
    </div>
  );
}

export default UserHomePage;