import 'leaflet/dist/leaflet.css';
import './App.css';
import './index.css';
import './components.css';
import React, { useState, useEffect, useCallback } from 'react';
import { BrowserRouter as Router, Routes, Route, Navigate, useLocation } from 'react-router-dom';

// Component Imports
import UserHomePage from './components/UserHomepage';
import AdminHomePage from './components/AdminHomePage';
import Navbar from './components/Navbar';
import AdminSidebar from './components/AdminSidebar';
import UserSidebar from './components/UserSidebar';
import LoginForm from './components/LoginForm';
import SignupForm from './components/SignupForm';
import LandingPage from './components/LandingPage';
import AboutPage from './components/AboutPage';
import ContactPage from './components/ContactPage';
import ProfilePage from './components/ProfilePage';
import TripsPage from './components/TripsPage';
import TripDetailsPage from './components/TripDetailsPage';
import Footer from './components/Footer';
import { homePathFor } from './homePath';

// ... imports ...

// React Router keeps the old scroll position when the page changes. This starts
// each page at the top, or at a section when the link has one (like /#services).
function ScrollManager() {
  const location = useLocation();

  useEffect(() => {
    const section = location.hash && document.getElementById(location.hash.slice(1));
    if (section) {
      section.scrollIntoView();
    } else {
      window.scrollTo(0, 0);
    }
  }, [location]);

  return null;
}

function App() {
  const [user, setUser] = useState(() => {
    const savedUser = localStorage.getItem('user');
    return savedUser ? JSON.parse(savedUser) : null;
  });

  const [authView, setAuthView] = useState('login'); 

  useEffect(() => {
    if (user) {
      localStorage.setItem('user', JSON.stringify(user));
    } else {
      localStorage.removeItem('user');
      localStorage.removeItem('token');
    }
  }, [user]);

  // useCallback keeps this the same function between renders, so pages that
  // depend on it don't fetch the profile again every time App re-renders.
  const handleLogout = useCallback(() => {
    setUser(null);
    localStorage.removeItem('user');
    localStorage.removeItem('token');
  }, []);

  // Where this visitor belongs: /login, /UserHomePage or /AdminHomePage
  const goHome = <Navigate to={homePathFor(user)} replace />;

  return (
    <Router>
      <ScrollManager />
      <div className="App">
        {!user && <Navbar setAuthView={setAuthView} />}

        <div className={user ? "main-layout-with-sidebar" : "main-layout"}>
          {user && (
            user?.role === 'admin' 
              ? <AdminSidebar user={user} onLogout={handleLogout} />
              : <UserSidebar user={user} onLogout={handleLogout} />
          )}

          <div className="content">
            <Routes>
              {/* Public pages: anyone already logged in goes to their own home */}
              <Route path="/" element={user ? goHome : <LandingPage user={user} authView={authView} setAuthView={setAuthView} />} />
              <Route
                path="/login"
                element={user ? goHome : (
                  <LoginForm
                    onLoginSuccess={(data) => setUser(data)}
                    switchToSignup={() => setAuthView('signup')}
                  />
                )}
              />
              <Route path="/signup" element={user ? goHome : <SignupForm switchToLogin={() => setAuthView('login')} />} />

              {/* Open to everyone, logged in or not */}
              <Route path="/about" element={<AboutPage />} />
              <Route path="/contact" element={<ContactPage />} />

              {/* Protected pages: the wrong role goes to its own home, visitors go to login */}
              <Route path="/UserHomePage" element={user && user.role !== 'admin' ? <UserHomePage user={user} onLogout={handleLogout} /> : goHome} />
              <Route path="/trips" element={user && user.role !== 'admin' ? <TripsPage onLogout={handleLogout} /> : goHome} />
              <Route path="/trips/:tripId" element={user && user.role !== 'admin' ? <TripDetailsPage onLogout={handleLogout} /> : goHome} />
              <Route path="/profile" element={user && user.role !== 'admin' ? <ProfilePage user={user} onLogout={handleLogout} /> : goHome} />
              <Route path="/AdminHomePage" element={user?.role === 'admin' ? <AdminHomePage onLogout={handleLogout} /> : goHome} />

              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </div>
        </div>
      </div>
      {!user && <Footer />}
    </Router>
  );
}

export default App;