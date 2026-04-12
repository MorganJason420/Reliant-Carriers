import 'leaflet/dist/leaflet.css';
import './App.css';
import './index.css';
import './components.css';
import React, { useState, useEffect } from 'react';
import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom';
// import axios from 'axios';

// Component Imports
import UserHomePage from './components/UserHomepage';
import AdminHomePage from './components/AdminHomePage';
import Navbar from './components/Navbar';
import AdminSidebar from './components/AdminSidebar';
import MainSidebar from './components/MainSidebar';
import LoginForm from './components/LoginForm';
import SignupForm from './components/SignupForm';
import LandingPage from './components/LandingPage';

// ... imports ...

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

  const handleLogout = () => {
    setUser(null);
    localStorage.removeItem('user');
    localStorage.removeItem('token');
  };

  return (
    <Router>
      <div className="App">
        {!user && <Navbar setAuthView={setAuthView} />}

        <div className={user ? "main-layout-with-sidebar" : "main-layout"}>
          {user && (
            user?.role === 'admin' 
              ? <AdminSidebar user={user} onLogout={handleLogout} /> // Added user={user}
              : <MainSidebar user={user} onLogout={handleLogout} />  // Added user={user}
          )}

          <div className="content">
            <Routes>
              <Route path="/" element={<LandingPage user={user} authView={authView} setAuthView={setAuthView} />} />
              
              <Route 
                path="/login" 
                element={
                  !user ? (
                    <LoginForm 
                      onLoginSuccess={(data) => setUser(data)} 
                      switchToSignup={() => setAuthView('signup')} 
                    />
                  ) : (
                    // Match the redirect to your route names below
                    <Navigate to={user?.role === 'admin' ? "/AdminHomePage" : "/UserHomePage"} />
                  )
                } 
              />
              
              <Route path="/signup" element={<SignupForm switchToLogin={() => setAuthView('login')} />} />

              {/* Protected Routes - Made sure path names match the LoginForm */}
              <Route path="/UserHomePage" element={user ? <UserHomePage user={user} /> : <Navigate to="/login" />} />
              <Route path="/AdminHomePage" element={user?.role === 'admin' ? <AdminHomePage user={user} /> : <Navigate to="/login" />} />

              <Route path="*" element={<Navigate to="/" />} />
            </Routes>
          </div>
        </div>
      </div>
    </Router>
  );
}

export default App;