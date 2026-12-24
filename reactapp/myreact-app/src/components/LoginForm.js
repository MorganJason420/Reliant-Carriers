import React, { useState } from 'react';
import { logIn } from '../api';
import '../components.css';
import { Link, useNavigate } from 'react-router-dom';
import { homePathFor } from '../homePath';
import PasswordInput from './PasswordInput';

function Login({ onLoginSuccess, switchToSignup }) {
    // 1. Initialize state hooks
    const [credentials, setCredentials] = useState({ username: '', password: '' });
    const [error, setError] = useState('');
    const navigate = useNavigate();

    // 2. Handle Login Function
    const handleLogin = async (e) => {
        e.preventDefault();
        setError(''); // Clear previous errors

        try {
            // Make request to Django backend
            const response = await logIn(credentials);
            
            if (!response.data) {
                throw new Error("No response from server");
            }

            // Save the Token for Authorization headers in other components
            localStorage.setItem('token', response.data.token);

            // Create a clear user object for React
            const userData = {
                token: response.data.token,
                username: response.data.username,
                role: response.data.role, // owner, dispatcher or driver
                company: response.data.company
            };

            // Save user info to localStorage to survive page refreshes
            localStorage.setItem('user', JSON.stringify(userData));

            // Notify App.js of successful login
            if (onLoginSuccess) {
                onLoginSuccess(userData);
            }

            // REDIRECT: homePathFor picks the admin or driver home page
            navigate(homePathFor(userData), { replace: true });
            
        } catch (err) {
            console.error("Login Error Detail:", err);
            
            // Extract the error message sent by Django
            if (err.response && err.response.data) {
                // Django often sends errors in 'non_field_errors' or 'detail'
                const serverMsg = err.response.data.non_field_errors || err.response.data.detail;
                setError(Array.isArray(serverMsg) ? serverMsg[0] : serverMsg || "Invalid credentials");
            } else {
                setError("Unable to connect to server. Check if backend is running.");
            }
        }
    };

    return (
        <div className="auth-container">
            <h1 className="login-header">LOGIN TO YOUR ACCOUNT</h1>
            <div className="form-groups">
                <form onSubmit={handleLogin} style={{ boxShadow: 'none', height: 'auto', border: 'none' }}>
                    <div className="form-group">
                        <label>Username:</label><br/>
                        <input 
                            type="text" 
                            required 
                            placeholder="Enter username"
                            onChange={(e) => setCredentials({...credentials, username: e.target.value})} 
                        />
                    </div>
                    <div className="form-group">
                        <label>Password:</label><br/>
                        <PasswordInput
                            autoComplete="current-password"
                            required 
                            placeholder="Enter password"
                            onChange={(e) => setCredentials({...credentials, password: e.target.value})} 
                        />
                    </div>
                    
                    {/* Error Message Display */}
                    {error && <p className="error" style={{ color: 'red', fontSize: '14px', marginTop: '10px' }}>{error}</p>}
                    
                    <button className="login-button btn" type="submit">Login</button>
                </form>           
                
                <p className="login-text"><Link to="/forgot-password">Forgot your password?</Link></p>
                <p className="login-text">
                    Don't have an account? 
                    <span 
                        onClick={() => {
                            if (switchToSignup) switchToSignup();
                            navigate('/signup');
                        }} 
                        style={{ cursor: 'pointer', textDecoration: 'underline', color: 'blue', marginLeft: '5px' }}
                    >
                        Register here
                    </span>
                </p>
            </div>
        </div>
    );
}

export default Login;