import '../components.css';
import { Lamp, Road } from './TruckParts';

// Login and signup: the form, beside a dark panel that only shows on wide screens
function AuthLayout({ title, children }) {
    return (
        <div className="auth">
            <aside aria-hidden="true">
                <p>Every trip starts with a good record.</p>
                <ul className="lamp-list">
                    {['Trips the office and driver share', 'Driving time left at a glance', 'Warnings before papers expire', 'Fuel and costs for each trip'].map((text) => (
                        <li key={text}><Lamp status="valid" /><span>{text}</span></li>
                    ))}
                </ul>
                <Road from="Your office" to="The road" progress={0.5} isMoving />
            </aside>
            <div className="auth-form">
                <h1>{title}</h1>
                {children}
            </div>
        </div>
    );
}

export default AuthLayout;
