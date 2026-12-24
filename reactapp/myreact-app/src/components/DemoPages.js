import { useState } from 'react';
import { flushSync } from 'react-dom';
import { Link, useNavigate } from 'react-router-dom';
import '../components.css';
import { startDemo, switchDemo } from '../api';
import { homePathFor, roleNames } from '../homePath';
import Icon from './Icon';
import { PageHero, Section } from './SiteParts';
import { Lamp } from './TruckParts';

const keep = (data, onStart, navigate) => {
    localStorage.setItem('token', data.token);
    onStart(data);
    navigate(homePathFor(data), { replace: true });
};

const views = [
    ['owner', 'building', 'See the control room, the fleet, the costs and the whole business.'],
    ['dispatcher', 'board', 'Plan trips, find a free truck, and spot the trip that is running late.'],
    ['driver', 'truck', 'Sit in the cab: your trip, your driving hours, your fuel.'],
];
// The sample companies in demo_data.py
const places = [['KE', 'Kenya', 'Km, litres and shillings'], ['US', 'USA', 'Miles, gallons and dollars'], ['NL', 'Europe', 'Km, litres and euros']];

// /demo: try the real app without an account
export function DemoPage({ onStart }) {
    const navigate = useNavigate();
    const [country, setCountry] = useState('KE');
    const [starting, setStarting] = useState('');
    const [message, setMessage] = useState('');

    const handleStart = async (role) => {
        setStarting(role);
        setMessage('');
        try {
            const { data } = await startDemo({ role, country });
            keep(data, onStart, navigate);
        } catch (error) {
            setStarting('');
            setMessage(error.response?.data?.detail || 'We could not start the demo. Please check your connection and try again.');
        }
    };

    return (
        <div className="landing">
            <PageHero eyebrow="Live demo" title="Try the real app. No account needed.">
                <p>You get your own made-up trucking company, with trucks, trips and a few problems to solve. Press anything: it is only yours, and it is deleted after a day.</p>
            </PageHero>
            <Section eyebrow="Step 1" title="Where does your company work?">
                <fieldset className="demo-places">
                    <legend className="screen-reader">Where does your company work?</legend>
                    {places.map(([code, name, text]) => (
                        <label key={code} className={country === code ? 'on' : ''}>
                            <input type="radio" name="country" value={code} checked={country === code} onChange={() => setCountry(code)} />
                            <span><strong>{name}</strong><small>{text}</small></span>
                        </label>
                    ))}
                </fieldset>
            </Section>
            <Section eyebrow="Step 2" title="Whose seat do you want?">
                <ul className="feature-cards">
                    {views.map(([role, icon, text]) => (
                        <li key={role} className="panel demo-seat">
                            <span className="icon-badge"><Icon name={icon} /></span>
                            <h3>{roleNames[role]}</h3>
                            <p>{text}</p>
                            <button className="orange-button" type="button" disabled={Boolean(starting)} onClick={() => handleStart(role)}>
                                {starting === role ? 'Loading the trucks...' : `Start as ${role}`}
                            </button>
                        </li>
                    ))}
                </ul>
                <p role="alert" className="demo-message">{message}</p>
            </Section>
            <Section eyebrow="Things to try" title="Five minutes well spent">
                <div className="panel">
                    <ul className="lamp-list">
                        {['Find the trip that is running late, and see where the driver last was', 'Find the truck that must not leave the yard, and why',
                            'Create a trip and see what the app warns you about', 'Switch to the driver, record a break, and watch the hours change'].map((text) => (
                            <li key={text}><Lamp status="valid" /><span>{text}</span></li>
                        ))}
                    </ul>
                </div>
            </Section>
        </div>
    );
}

const daysLeft = (days) => (days === 1 ? '1 day' : `${days} days`);

// Above every page during a demo or a free trial. plan comes from /api/plan/.
export function PlanBanner({ plan, user, onStart, onLogout }) {
    const navigate = useNavigate();
    const [message, setMessage] = useState('');
    if (!plan) return null;

    const handleSwitch = async (role) => {
        setMessage('');
        try {
            const { data } = await switchDemo(role);
            keep(data, onStart, navigate);
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage(error.response?.data?.detail || 'That did not work. Please try again.');
        }
    };
    const leaveFor = (path) => {
        // Finished first, or the page being left would send them to the login page
        flushSync(onLogout);
        navigate(path);
    };

    if (plan.is_demo) {
        return (
            <div className="plan-banner demo">
                <span><strong>Demo</strong> {plan.can_change ? 'Made-up company, yours to play with.' : 'This demo has ended.'}</span>
                {plan.can_change && (
                    <span className="demo-roles" role="group" aria-label="See the demo as">
                        {views.map(([role]) => (
                            <button key={role} type="button" aria-pressed={user.role === role} disabled={user.role === role} onClick={() => handleSwitch(role)}>{roleNames[role]}</button>
                        ))}
                    </span>
                )}
                {!plan.can_change && <button type="button" onClick={() => leaveFor('/demo')}>Start a new demo</button>}
                <button type="button" className="plan-start" onClick={() => leaveFor('/signup')}>Create your account</button>
                {message && <span role="alert">{message}</span>}
            </div>
        );
    }
    if (plan.can_change === false) {
        return (
            <p className="plan-banner over">
                <span><strong>The free trial has ended.</strong> You can still see every record, but nothing can be added or changed.</span>
                {user.role === 'owner' && <Link to="/contact">Talk to us to continue</Link>}
            </p>
        );
    }
    if (plan.days_left == null || user.role !== 'owner') return null; // drivers don't need the countdown
    return (
        <p className="plan-banner">
            <span><strong>Free trial:</strong> {daysLeft(plan.days_left)} left, with every feature.</span>
            <Link to="/contact">Continue after the trial</Link>
        </p>
    );
}
