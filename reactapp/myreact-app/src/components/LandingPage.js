import { Link } from 'react-router-dom';
import '../components.css';
import sunsetImage from '../images/truck-driver-using-smartphone-for-navigation-at-sunset-in-a-transport-yard-free-photo.jpg';
import { Columns, Gauge, Lamp, Meter, Odometer, Road, TruckIcon } from './TruckParts';

// The pictures are the app's own parts with made-up numbers, so visitors see the real thing
const week = [['Mon', 380], ['Tue', 455], ['Wed', 240], ['Thu', 410], ['Fri', 300]].map(([label, value]) => ({
    label, value, text: `${Math.floor(value / 60)}h`,
}));

const features = [
    {
        title: 'Trip Management',
        text: 'Plan the towns, times, truck, driver, co-driver, client and cargo once. Everyone on the trip sees the same details.',
        picture: <Road from="Nairobi" to="Mombasa" progress={0.6} isMoving />,
        isWide: true,
    },
    {
        title: 'Driving Hours and Duty Logs',
        text: 'One tap to record driving, work or rest. Drivers see the hours they have left under standard USA, Europe or Kenya rules.',
        note: 'A working record, not a certified ELD or tachograph.',
        picture: <Columns items={week} />,
    },
    {
        title: 'Truck and Driver Compliance',
        text: 'Warning lights for registration, insurance, inspection and licences, before they expire.',
        picture: (
            <ul className="lamp-list">
                <li><Lamp status="valid" /><span>Registration</span></li>
                <li><Lamp status="expires_soon" /><span>Insurance</span></li>
                <li><Lamp status="expired" /><span>Inspection</span></li>
            </ul>
        ),
    },
    {
        title: 'Fuel Tracking',
        text: 'Drivers add each fill-up, and the app works out what the truck really burns.',
        picture: <p className="big-number">31.4 <small>litres per 100 km</small></p>,
    },
    {
        title: 'Fleet Yard',
        text: 'Every truck in its bay. See at a glance which are ready, on the road or held back by expired papers.',
        picture: (
            <div className="yard">
                {[['ready', 'Ready'], ['away', 'On the road'], ['expired', 'Papers expired']].map(([kind, text]) => (
                    <span className={`bay ${kind}`} key={kind}><TruckIcon /><span className="bay-state">{text}</span></span>
                ))}
            </div>
        ),
    },
];

const reasons = [
    ['Made for Many Countries', 'Kilometres or miles, litres or gallons, to suit where you work.'],
    ['Your Data Stays Yours', 'Each company sees only its own trucks, drivers, clients and trips. Owners choose who joins.'],
    ['People Make the Decisions', 'The app points out problems early and never blocks your work. Your team decides.'],
];

// Headings go h1, h2, h3 in order, so search engines and screen readers can follow the page
function LandingPage() {
    return (
        <div className="landing">
            <section className="hero">
                <div className="hero-text">
                    <p className="eyebrow">For trucking companies</p>
                    <h1>Trucking management software for the long haul</h1>
                    <p>Trips, drivers, trucks, fuel and papers in one place, so the office and the road always work from the same record.</p>
                    <div className="hero-links">
                        <Link className="orange-button" to="/signup">Get Started</Link>
                        <Link className="ghost-button" to="/#features">See the features</Link>
                    </div>
                </div>
                <div className="hero-cab">
                    <p className="hero-note">Example driver dashboard</p>
                    <Gauge minutes={385} max={660} label="Driving time left" />
                    <div>
                        <Meter label="Before a break" left={145} max={480} />
                        <Meter label="Work in 8 days" left={2310} max={4200} />
                    </div>
                    <Road from="Juja" to="Embu" progress={0.45} isMoving />
                </div>
            </section>

            <section className="odometer-strip" aria-label="Example company figures">
                <Odometer value={14} label="On the road" />
                <Odometer value={2} label="Running late" isAlert />
                <Odometer value={9} label="Trucks ready" />
                <p>Your whole company at a glance, the moment you log in. <small>(Example figures)</small></p>
            </section>

            <section id="features">
                <p className="eyebrow">What it does</p>
                <h2>Fleet management features drivers will actually use</h2>
                <div className="bento">
                    {features.map(({ title, text, note, picture, isWide }) => (
                        <article className={isWide ? 'wide' : undefined} key={title}>
                            <div className="bento-picture">{picture}</div>
                            <h3>{title}</h3>
                            <p>{text}</p>
                            {note && <p className="trip-note">{note}</p>}
                        </article>
                    ))}
                </div>
            </section>

            <section>
                <p className="eyebrow">Why us</p>
                <h2>Software for trucking companies, not another transport company</h2>
                <div className="reasons">
                    {reasons.map(([title, text]) => <div key={title}><h3>{title}</h3><p>{text}</p></div>)}
                </div>
            </section>

            <section className="photo-band" style={{ backgroundImage: `linear-gradient(90deg, #1a1a1a 25%, rgba(26, 26, 26, 0.35)), url(${sunsetImage})` }}>
                <h2>Ready to roll?</h2>
                <p>Set up your company, park your trucks in the yard and send your first trip.</p>
                <div className="hero-links">
                    <Link className="orange-button" to="/signup">Create your company</Link>
                    <Link className="ghost-button" to="/contact">Talk to us</Link>
                </div>
            </section>
        </div>
    );
}

export default LandingPage;
