import axios from 'axios';

// The one place that knows where Django lives. When deploying, set
// REACT_APP_API_URL before running the build.
const API_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';

// Tells Django who is asking, using the token saved at login
const withToken = () => ({
  headers: { Authorization: `Token ${localStorage.getItem('token')}` },
});

export const logIn = (credentials) => axios.post(`${API_URL}/api/Login/`, credentials);
export const signUp = (details) => axios.post(`${API_URL}/api/SignupForm/`, details);
export const sendMessage = (details) => axios.post(`${API_URL}/api/contact/`, details);
export const forgotPassword = (details) => axios.post(`${API_URL}/api/password/forgot/`, details);
export const resetPassword = (details) => axios.post(`${API_URL}/api/password/reset/`, details);
export const changePassword = (details) => axios.post(`${API_URL}/api/password/change/`, details, withToken());
export const startDemo = (choice) => axios.post(`${API_URL}/api/demo/`, choice);
export const switchDemo = (role) => axios.post(`${API_URL}/api/demo/role/`, { role }, withToken());
export const getPlan = () => axios.get(`${API_URL}/api/plan/`, withToken());
export const getEmail = () => axios.get(`${API_URL}/api/email/`, withToken());
export const changeEmail = (details) => axios.put(`${API_URL}/api/email/`, details, withToken());
export const sendConfirmation = () => axios.post(`${API_URL}/api/email/send/`, {}, withToken());
export const confirmEmail = (token) => axios.post(`${API_URL}/api/email/confirm/`, { token });
export const getNotifications = () => axios.get(`${API_URL}/api/notifications/`, withToken());
export const readNotifications = (ids) => axios.post(`${API_URL}/api/notifications/`, { ids }, withToken());
export const getProfile = () => axios.get(`${API_URL}/api/profile/`, withToken());
export const saveProfile = (details) => axios.put(`${API_URL}/api/profile/`, details, withToken());
export const getTrips = () => axios.get(`${API_URL}/api/trips/`, withToken());
export const getTrip = (id) => axios.get(`${API_URL}/api/trips/${encodeURIComponent(id)}/`, withToken());
export const getDuty = (id) => axios.get(`${API_URL}/api/trips/${encodeURIComponent(id)}/duty/`, withToken());
export const changeDuty = (id, change) => axios.post(`${API_URL}/api/trips/${encodeURIComponent(id)}/duty/`, change, withToken());
export const getSteps = (id) => axios.get(`${API_URL}/api/trips/${encodeURIComponent(id)}/steps/`, withToken());
export const saveStep = (id, step) => axios.post(`${API_URL}/api/trips/${encodeURIComponent(id)}/steps/`, step, withToken());
const trip = (id, path) => `${API_URL}/api/trips/${encodeURIComponent(id)}/${path}`;
export const getExpenses = (id) => axios.get(trip(id, 'expenses/'), withToken());
export const addExpense = (id, expense) => axios.post(trip(id, 'expenses/'), expense, withToken());
export const removeExpense = (id, expenseId) => axios.delete(trip(id, `expenses/${expenseId}/`), withToken());
export const getFuel = (id) => axios.get(`${API_URL}/api/trips/${encodeURIComponent(id)}/fuel/`, withToken());
export const addFuel = (id, fillUp) => axios.post(`${API_URL}/api/trips/${encodeURIComponent(id)}/fuel/`, fillUp, withToken());

export const getCountries = () => axios.get(`${API_URL}/api/countries/`);
export const checkInvite = (invite) => axios.post(`${API_URL}/api/invite/`, { invite });

// For owners
export const getTeam = () => axios.get(`${API_URL}/api/team/`, withToken());
export const setAccess = (id, isActive) => axios.patch(`${API_URL}/api/team/${id}/`, { is_active: isActive }, withToken());
export const getTripMoney = (id) => axios.get(trip(id, 'money/'), withToken());
export const setPrice = (id, price) => axios.patch(trip(id, 'money/'), price, withToken());
export const makeInvoice = (id, details) => axios.post(trip(id, 'invoice/'), details, withToken());
export const getAgent = () => axios.get(`${API_URL}/api/agent/`, withToken());
export const getAgentHistory = (page) => axios.get(`${API_URL}/api/agent/?show=history&page=${page}`, withToken());
export const decideSuggestion = (id, decision) => axios.post(`${API_URL}/api/agent/${encodeURIComponent(id)}/`, decision, withToken());
export const getMoney = (days) => axios.get(`${API_URL}/api/money/?days=${days}`, withToken());
export const getInvoices = (show, page) => axios.get(`${API_URL}/api/invoices/?show=${show}&page=${page}`, withToken());
export const getInvoice = (id) => axios.get(`${API_URL}/api/invoices/${encodeURIComponent(id)}/`, withToken());
export const changeInvoice = (id, action) => axios.patch(`${API_URL}/api/invoices/${encodeURIComponent(id)}/`, { action }, withToken());
export const inviteToTeam = (invite) => axios.post(`${API_URL}/api/team/invites/`, invite, withToken());
export const cancelInvite = (id) => axios.delete(`${API_URL}/api/team/invites/${id}/`, withToken());

// For owners and dispatchers. kind is vehicles, clients, drivers or trips.
const office = (path) => `${API_URL}/api/office/${path}`;
export const getCab = () => axios.get(`${API_URL}/api/cab/`, withToken());
export const getOverview = () => axios.get(office('overview/'), withToken());
export const getRecords = (kind) => axios.get(office(`${kind}/`), withToken());
export const addRecord = (kind, details) => axios.post(office(`${kind}/`), details, withToken());
export const saveRecord = (kind, id, details) => axios.patch(office(`${kind}/${encodeURIComponent(id)}/`), details, withToken());
export const checkVehicle = (id) => axios.post(office(`vehicles/${id}/check/`), {}, withToken());
export const getOfficeTrips = (show, page) => axios.get(office(`trips/?show=${show}&page=${page}`), withToken());
export const getOfficeTrip = (id) => axios.get(office(`trips/${encodeURIComponent(id)}/`), withToken());
export const getUnits = () => axios.get(office('units/'), withToken());
export const findTowns = (typed) => axios.get(office(`towns/?q=${encodeURIComponent(typed)}`), withToken());
