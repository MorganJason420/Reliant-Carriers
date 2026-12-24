import React, { useState } from 'react';
import { signUp } from '../api';
import '../components.css'; 
import { useNavigate } from 'react-router-dom';

function SignupForm({ switchToLogin }) {
    const navigate = useNavigate();
    const [formData, setFormData] = useState({
        firstname: '', lastname: '', username: '',
        email: '', password: '', password_confirm: ''
    });
    const [error, setError] = useState('');

    const handleSubmit = async (e) => {
        e.preventDefault();
        setError(''); 

        if (formData.password !== formData.password_confirm) {
            setError("Passwords do not match");
            return;
        }

        const payload = {
            firstname: formData.firstname,
            lastname: formData.lastname,
            username: formData.username,
            email: formData.email,
            password: formData.password,
            confirm_password: formData.password_confirm // Must match Serializer field
        };

        try {
            const response = await signUp(payload);
            if (response.status === 201) {
                alert("Signup successful! Please login.");
                if (switchToLogin) switchToLogin();
                navigate('/login'); 
            }
        } catch (err) {
            if (err.response && err.response.data) {
                // Extract specific error: e.g., "username: A user with that name exists"
                const serverErrors = err.response.data;
                const firstKey = Object.keys(serverErrors)[0];
                const msg = serverErrors[firstKey];
                setError(`${firstKey}: ${[].concat(msg).join(' ')}`); // Django can send several reasons
            } else {
                setError("Registration failed. Is the server running?");
            }
        }
    };

    return (
        <div className="auth-container">
            <h1 className="login-header">CREATE AN ACCOUNT</h1>
            <form onSubmit={handleSubmit}>
                <label className='label-input'>First Name<br/>
                    <input type="text" required placeholder="First name" onChange={(e) => setFormData({...formData, firstname: e.target.value})} />
                </label>
                <label className='label-input'>Last Name<br/>
                    <input type="text" required placeholder="Last name" onChange={(e) => setFormData({...formData, lastname: e.target.value})} />
                </label>
                <label className='label-input'>Username<br/>
                    <input type="text" required placeholder="Username" onChange={(e) => setFormData({...formData, username: e.target.value})} />
                </label>
                <label className='label-input'>Email<br/>
                    <input type="email" required placeholder="Email" onChange={(e) => setFormData({...formData, email: e.target.value})} />
                </label>
                <label className='label-input'>Password<br/>
                    <input type="password" required placeholder="Password" onChange={(e) => setFormData({...formData, password: e.target.value})} />
                </label>
                <label className='label-input'>Confirm Password<br/>
                    <input type="password" required placeholder="Confirm Password" onChange={(e) => setFormData({...formData, password_confirm: e.target.value})} />
                </label>

                {error && <p className="error" style={{ color: 'red', marginTop: '10px' }}>{error}</p>}
                <button className="login-button1" type="submit">Sign Up</button>
                <p className="login-text1">
                    Already have an account? 
                    <span onClick={() => { if(switchToLogin) switchToLogin(); navigate('/login'); }} 
                          style={{cursor:'pointer', textDecoration:'underline', color: 'blue', marginLeft: '5px'}}>
                        Login here
                    </span>
                </p>
            </form>
        </div>
    );
}
export default SignupForm;