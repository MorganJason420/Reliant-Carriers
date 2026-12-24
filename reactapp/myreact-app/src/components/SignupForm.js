import React, { useEffect, useState } from 'react';
import { checkInvite, getCountries, signUp } from '../api';
import { roleNames } from '../homePath';
import PasswordInput from './PasswordInput';
import '../components.css'; 
import { useLocation, useNavigate } from 'react-router-dom';

// These errors make sense without naming the box they came from
const plainErrors = ['invite', 'non_field_errors'];

function SignupForm({ switchToLogin }) {
    const navigate = useNavigate();
    const [formData, setFormData] = useState({
        firstname: '', lastname: '', username: '',
        email: '', password: '', password_confirm: '',
        company_name: '', company_country: ''
    });
    const [error, setError] = useState('');

    // An invite link looks like /signup#invite=abc. Without one, a new company is starting.
    const { hash } = useLocation();
    const inviteToken = new URLSearchParams(hash.slice(1)).get('invite');
    const [invite, setInvite] = useState(null); // { company, role } once Django has checked it
    const [countries, setCountries] = useState([]);

    useEffect(() => {
        setInvite(null);
        setError('');
        if (inviteToken) {
            checkInvite(inviteToken)
                .then((response) => setInvite(response.data))
                .catch((err) => setError(err.response?.data?.detail || 'We could not check your invite. Please refresh the page to try again.'));
        } else {
            getCountries()
                .then((response) => setCountries(response.data))
                .catch(() => setError('We could not load the list of countries. Please refresh the page to try again.'));
        }
    }, [inviteToken]);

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
            confirm_password: formData.password_confirm, // Must match Serializer field
            ...(inviteToken
                ? { invite: inviteToken }
                : { company_name: formData.company_name, company_country: formData.company_country })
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
                const reasons = [].concat(msg).join(' '); // Django can send several reasons
                setError(plainErrors.includes(firstKey) ? reasons : `${firstKey.replace('_', ' ')}: ${reasons}`);
            } else {
                setError("Registration failed. Is the server running?");
            }
        }
    };

    return (
        <div className="auth-container">
            <h1 className="login-header">CREATE AN ACCOUNT</h1>
            {inviteToken && !invite ? (
                <p className="signup-note" role="status">{error || 'Checking your invite...'}</p>
            ) : (
            <form onSubmit={handleSubmit}>
                {invite ? (
                    <p>You are joining <strong>{invite.company}</strong> as: {roleNames[invite.role]}</p>
                ) : (
                    <>
                        <p>Start here if you run a trucking company. Drivers and staff join with a link from their company.</p>
                        <label className='label-input'>Company Name<br/>
                            <input type="text" required maxLength={100} placeholder="Company name" onChange={(e) => setFormData({...formData, company_name: e.target.value})} />
                        </label>
                        <label className='label-input'>Company Country<br/>
                            <select className="signup-select" required value={formData.company_country} onChange={(e) => setFormData({...formData, company_country: e.target.value})}>
                                <option value="" disabled>Choose a country</option>
                                {countries.map(({ code, name }) => <option key={code} value={code}>{name}</option>)}
                            </select>
                        </label>
                    </>
                )}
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
                    <PasswordInput required autoComplete="new-password" placeholder="Password" onChange={(e) => setFormData({...formData, password: e.target.value})} />
                </label>
                <label className='label-input'>Confirm Password<br/>
                    <PasswordInput required autoComplete="new-password" placeholder="Confirm Password" onChange={(e) => setFormData({...formData, password_confirm: e.target.value})} />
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
            )}
        </div>
    );
}
export default SignupForm;