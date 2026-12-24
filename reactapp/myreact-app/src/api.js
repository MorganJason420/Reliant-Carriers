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
export const getProfile = () => axios.get(`${API_URL}/api/profile/`, withToken());
export const saveProfile = (details) => axios.put(`${API_URL}/api/profile/`, details, withToken());
export const getTrips = () => axios.get(`${API_URL}/api/trips/`, withToken());
export const getTrip = (id) => axios.get(`${API_URL}/api/trips/${encodeURIComponent(id)}/`, withToken());
export const getDuty = (id) => axios.get(`${API_URL}/api/trips/${encodeURIComponent(id)}/duty/`, withToken());
export const changeDuty = (id, change) => axios.post(`${API_URL}/api/trips/${encodeURIComponent(id)}/duty/`, change, withToken());
