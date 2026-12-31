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
import { FeaturePage, FeaturesPage } from './components/FeaturePages';
import { CountriesPage, FaqPage, FreeTrialPage, HowItWorksPage, SecurityPage, WhoItsForPage } from './components/GuidePages';
import ContactPage from './components/ContactPage';
import ProfilePage from './components/ProfilePage';
import { ConfirmEmailPage, EmailBanner, EmailPage } from './components/EmailPages';
import { ChangePasswordPage, ForgotPasswordPage, ResetPasswordPage } from './components/PasswordPages';
import TeamPage from './components/TeamPage';
import FleetPage from './components/FleetPage';
import DocumentsPage from './components/DocumentsPage';
import MaintenancePage from './components/MaintenancePage';
import MyTruckPage from './components/MyTruckPage';
import TruckCarePage from './components/TruckCarePage';
import ClientsPage from './components/ClientsPage';
import DriversPage from './components/DriversPage';
import OfficeTripsPage from './components/OfficeTripsPage';
import TripFormPage from './components/TripFormPage';
import TripsPage from './components/TripsPage';
import TripDetailsPage from './components/TripDetailsPage';
import AskPage from './components/AskPage';
import BillPage from './components/BillPage';
import ClientStatementPage from './components/ClientStatementPage';
import SearchBox from './components/SearchBox';
import WarehousesPage from './components/WarehousesPage';
import StatementPage from './components/StatementPage';
import StatementsPage from './components/StatementsPage';
import FollowPage from './components/FollowPage';
import BordersPage from './components/BordersPage';
import SlotsPage from './components/SlotsPage';
import ReturnsPage from './components/ReturnsPage';
import RegularFormPage from './components/RegularFormPage';
import RegularPage from './components/RegularPage';
import FuelPage from './components/FuelPage';
import SitesPage from './components/SitesPage';
import { SosAlarm, SosButton } from './components/SosAlarm';
import SosDesk from './components/SosDesk';
import SosPage from './components/SosPage';
import RequestsPage from './components/RequestsPage';
import AgentPage from './components/AgentPage';
import InvoicePage from './components/InvoicePage';
import InvoicesPage from './components/InvoicesPage';
import MapPage from './components/MapPage';
import MoneyPage from './components/MoneyPage';
import TripReportPage from './components/TripReportPage';
import NotificationsPage, { Bell } from './components/NotificationsPage';
import { DemoPage, PlanBanner } from './components/DemoPages';
import OutboxBanner from './components/OutboxBanner';
import Footer from './components/Footer';
import { getEmail, getNotifications, getOfficeSos, getPlan, getSos } from './api';
import { forgetPages } from './lastPages';
import { useLive } from './useLive';
import { showPageInfo } from './pageInfo';
import { homePathFor, isDriver, isKnownUser, isOffice } from './homePath';

// ... imports ...

// React Router keeps the old scroll position when the page changes. This starts each page at the top.
function ScrollManager() {
  const location = useLocation();

  useEffect(() => { window.scrollTo(0, 0); }, [location]);
  useEffect(() => { showPageInfo(location.pathname); }, [location.pathname]);

  return null;
}

function App() {
  const [user, setUser] = useState(() => {
    const savedUser = JSON.parse(localStorage.getItem('user'));
    return isKnownUser(savedUser) ? savedUser : null;
  });

  useEffect(() => {
    if (user) {
      localStorage.setItem('user', JSON.stringify(user));
    } else {
      forgetPages();
      localStorage.removeItem('user');
      localStorage.removeItem('token');
    }
  }, [user]);

  // Whether this person's email is confirmed. Only a reminder, so a failure is left for the pages to handle.
  const [emailAccount, setEmailAccount] = useState(null);
  const loadEmail = useCallback(() => {
    if (user) getEmail().then((response) => setEmailAccount(response.data)).catch(() => {});
    else setEmailAccount(null);
  }, [user]);
  useEffect(() => { loadEmail(); }, [loadEmail]);

  // useCallback keeps this the same function between renders, so pages that
  // depend on it don't fetch the profile again every time App re-renders.
  const handleLogout = useCallback(() => {
    setUser(null);
    localStorage.removeItem('user');
    localStorage.removeItem('token');
  }, []);

  // For the bell above every page and the page it opens
  const notifications = useLive(getNotifications, handleLogout, 'We could not load your notifications. Please check your connection.', Boolean(user));
  // Refreshed too, so the line above every page changes when a trial or demo ends
  const { data: plan } = useLive(getPlan, handleLogout, '', Boolean(user));
  // For drivers it is kept on the phone, so the emergency numbers are there without a signal
  const driverSos = useLive(getSos, handleLogout, '', isDriver(user), 'sos');
  const officeSos = useLive(getOfficeSos, handleLogout, 'We could not check for alerts. Please check your connection.', isOffice(user));
  const unread = notifications.data?.unread || 0;

  // Changing the password ends every login, so Django sends a new one for this device
  const handleNewToken = (token) => {
    localStorage.setItem('token', token);
    setUser({ ...user, token });
  };

  // A demo visitor changed role
  const [seat, setSeat] = useState(0);
  const handleNewSeat = (data) => {
    setUser(data);
    setSeat(seat + 1);
  };

  // Where this visitor belongs: /login, /UserHomePage or /AdminHomePage (see homePath.js)
  const goHome = <Navigate to={homePathFor(user)} replace />;

  return (
    <Router>
      <ScrollManager />
      <div className="App">
        {!user && <Navbar />}

        <div className={user ? "main-layout-with-sidebar" : "main-layout"}>
          {user && (
            isOffice(user)
              ? <AdminSidebar user={user} unread={unread} onLogout={handleLogout} />
              : <UserSidebar user={user} unread={unread} onLogout={handleLogout} />
          )}

          {/* The key starts pages again when a demo visitor changes role, so nothing from the last one stays */}
          <div className="content" key={seat}>
            {user && (
              <div className="top-row">
                {isOffice(user) && <SearchBox role={user.role} onLogout={handleLogout} />}
                <div className="banners">
                  {isOffice(user) && <SosAlarm sos={officeSos} />}
                  <OutboxBanner onLogout={handleLogout} />
                  <PlanBanner plan={plan} user={user} onStart={handleNewSeat} onLogout={handleLogout} />
                  {plan && !plan.is_demo && <EmailBanner account={emailAccount} />}
                </div>
                {isDriver(user) && <SosButton sos={driverSos} />}
                <Bell unread={unread} />
              </div>
            )}
            <Routes>
              {/* Public pages: anyone already logged in goes to their own home */}
              <Route path="/" element={user ? goHome : <LandingPage />} />
              <Route
                path="/login"
                element={user ? goHome : (
                  <LoginForm
                    onLoginSuccess={(data) => setUser(data)}
                  />
                )}
              />
              <Route path="/signup" element={user ? goHome : <SignupForm />} />

              {/* Open to everyone, logged in or not */}
              <Route path="/about" element={<AboutPage />} />
              <Route path="/contact" element={<ContactPage />} />
              <Route path="/features" element={<FeaturesPage />} />
              <Route path="/features/:slug" element={<FeaturePage />} />
              <Route path="/how-it-works" element={<HowItWorksPage />} />
              <Route path="/who-its-for" element={<WhoItsForPage />} />
              <Route path="/countries" element={<CountriesPage />} />
              <Route path="/free-trial" element={<FreeTrialPage />} />
              <Route path="/demo" element={user ? goHome : <DemoPage onStart={setUser} />} />
              <Route path="/security" element={<SecurityPage />} />
              <Route path="/faq" element={<FaqPage />} />
              {/* For clients of a trucking company, with a private link and no account */}
              <Route path="/request" element={<AskPage />} />
              <Route path="/follow" element={<FollowPage />} />
              <Route path="/bill" element={<BillPage />} />
              <Route path="/statement" element={<ClientStatementPage />} />
              <Route path="/forgot-password" element={user ? goHome : <ForgotPasswordPage />} />
              <Route path="/confirm-email" element={<ConfirmEmailPage onConfirmed={loadEmail} />} />
              <Route path="/reset-password" element={<ResetPasswordPage onLogout={handleLogout} />} />

              {/* Protected pages: the wrong role goes to its own home, visitors go to login */}
              <Route path="/UserHomePage" element={isDriver(user) ? <UserHomePage user={user} onLogout={handleLogout} /> : goHome} />
              <Route path="/profile" element={isDriver(user) ? <ProfilePage user={user} onLogout={handleLogout} /> : goHome} />
              <Route path="/email" element={user ? <EmailPage account={emailAccount} onChange={setEmailAccount} onLogout={handleLogout} /> : goHome} />
              <Route path="/notifications" element={user ? <NotificationsPage notifications={notifications} onLogout={handleLogout} /> : goHome} />
              <Route path="/password" element={user ? <ChangePasswordPage onNewToken={handleNewToken} onLogout={handleLogout} /> : goHome} />
              <Route path="/AdminHomePage" element={isOffice(user) ? <AdminHomePage user={user} onLogout={handleLogout} /> : goHome} />
              <Route path="/team" element={user?.role === 'owner' ? <TeamPage onLogout={handleLogout} /> : goHome} />

              <Route path="/sos" element={!user ? goHome : isOffice(user) ? <SosDesk sos={officeSos} onLogout={handleLogout} /> : <SosPage sos={driverSos} onLogout={handleLogout} />} />
              <Route path="/map" element={user ? <MapPage isOffice={isOffice(user)} onLogout={handleLogout} /> : goHome} />
              <Route path="/agent" element={isOffice(user) ? <AgentPage onLogout={handleLogout} /> : goHome} />
              <Route path="/borders" element={isOffice(user) ? <BordersPage onLogout={handleLogout} /> : goHome} />
              <Route path="/returns" element={isOffice(user) ? <ReturnsPage onLogout={handleLogout} /> : goHome} />
              <Route path="/fuel" element={isOffice(user) ? <FuelPage onLogout={handleLogout} /> : goHome} />
              <Route path="/regular" element={isOffice(user) ? <RegularPage onLogout={handleLogout} /> : goHome} />
              <Route path="/regular/new" element={isOffice(user) ? <RegularFormPage key="new" isOwner={user.role === 'owner'} onLogout={handleLogout} /> : goHome} />
              <Route path="/regular/:regularId/edit" element={isOffice(user) ? <RegularFormPage key="edit" isOwner={user.role === 'owner'} onLogout={handleLogout} /> : goHome} />
              <Route path="/sites" element={isOffice(user) ? <SitesPage onLogout={handleLogout} /> : goHome} />
              <Route path="/requests" element={isOffice(user) ? <RequestsPage isOwner={user.role === 'owner'} onLogout={handleLogout} /> : goHome} />
              <Route path="/money" element={user?.role === 'owner' ? <MoneyPage onLogout={handleLogout} /> : goHome} />
              <Route path="/statements" element={user?.role === 'owner' ? <StatementsPage onLogout={handleLogout} /> : goHome} />
              <Route path="/statements/:clientId/:month" element={user?.role === 'owner' ? <StatementPage onLogout={handleLogout} /> : goHome} />
              <Route path="/invoices" element={user?.role === 'owner' ? <InvoicesPage onLogout={handleLogout} /> : goHome} />
              <Route path="/invoices/:invoiceId" element={user?.role === 'owner' ? <InvoicePage onLogout={handleLogout} /> : goHome} />

              <Route path="/fleet" element={isOffice(user) ? <FleetPage onLogout={handleLogout} /> : goHome} />
              <Route path="/slots" element={isOffice(user) ? <SlotsPage onLogout={handleLogout} /> : goHome} />
              <Route path="/warehouses" element={isOffice(user) ? <WarehousesPage onLogout={handleLogout} /> : goHome} />
              <Route path="/documents" element={user ? <DocumentsPage isOffice={isOffice(user)} onLogout={handleLogout} /> : goHome} />
              <Route path="/maintenance" element={!user ? goHome : isOffice(user) ? <MaintenancePage onLogout={handleLogout} /> : <MyTruckPage onLogout={handleLogout} />} />
              <Route path="/maintenance/:truckId" element={isOffice(user) ? <TruckCarePage onLogout={handleLogout} /> : goHome} />
              <Route path="/clients" element={isOffice(user) ? <ClientsPage isOwner={user.role === 'owner'} onLogout={handleLogout} /> : goHome} />
              <Route path="/drivers" element={isOffice(user) ? <DriversPage onLogout={handleLogout} /> : goHome} />
              <Route path="/trips/new" element={isOffice(user) ? <TripFormPage key="new" onLogout={handleLogout} /> : goHome} />
              <Route path="/trips/:tripId/edit" element={isOffice(user) ? <TripFormPage key="edit" onLogout={handleLogout} /> : goHome} />

              {/* Everyone has trips: drivers see their own, the office sees the whole company's */}
              <Route path="/trips" element={!user ? goHome : isOffice(user) ? <OfficeTripsPage onLogout={handleLogout} /> : <TripsPage onLogout={handleLogout} />} />
              <Route path="/trips/:tripId" element={user ? <TripDetailsPage isOffice={isOffice(user)} isOwner={user.role === 'owner'} onLogout={handleLogout} /> : goHome} />

              <Route path="/trips/:tripId/report" element={isOffice(user) ? <TripReportPage onLogout={handleLogout} /> : goHome} />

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