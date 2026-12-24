import { Link } from 'react-router-dom';
import '../components.css';
import heroImage from '../images/truck-driver-using-smartphone-for-navigation-at-sunset-in-a-transport-yard-free-photo.jpg';
import cabImage from '../images/Images-Logos/Trucker_Model_030618-35_Cleared-scaled (1).jpg';
import tripsImage from '../images/staticimages/Longhaultrucks.webp';
import dutyImage from '../images/staticimages/driver-duty-log-tablet.webp';
import fleetImage from '../images/staticimages/speciaizedtransportsolution.avif';

const features = [
    {
        title: 'Trip Management',
        image: tripsImage,
        alt: 'Long-haul truck and trailer on an open road',
        text: `Plan a trip with its pickup and drop-off towns, times, truck, driver, co-driver, client and cargo.
            Everyone on the trip sees the same details, and the office sees which trips are running late.`,
    },
    {
        title: 'Driver Duty Logs and Fuel Records',
        image: dutyImage,
        alt: 'Truck driver checking a tablet behind the wheel',
        text: `Drivers record driving, work and rest with one tap, and see how many driving hours they have left under
            the standard rules for the USA, Europe or Kenya. They add each fill-up, and the app works out fuel use.`,
        note: 'The duty log is a working record. It is not a certified ELD or tachograph.',
    },
    {
        title: 'Truck and Driver Compliance',
        image: fleetImage,
        alt: 'Truck with a loading crane at a work site',
        text: `Keep registration, insurance, inspection and licence dates in one place. The app warns the office before
            papers expire, and when a truck or driver is booked on two trips at once.`,
    },
];

const reasons = [
    {
        title: 'Made for Many Countries',
        text: 'Distances show in kilometres or miles, and fuel in litres or gallons, to suit where you work.',
    },
    {
        title: 'Your Data Stays Yours',
        text: 'Each company sees only its own trucks, drivers, clients and trips. Owners choose who joins, and can remove access at any time.',
    },
    {
        title: 'People Make the Decisions',
        text: 'The app points out problems early and never blocks your work. Your team decides what to do next.',
    },
];

// Headings go h1, h2, h3 in order, so search engines and screen readers can follow the page
function LandingPage() {
    return (
        <div className="landing">
            <section>
                <h1 className="landing-title">TRUCKING MANAGEMENT SOFTWARE</h1>
                <div className="landing-intro">
                    <p>
                        Reliant Carriers keeps your trips, drivers, trucks, fuel and papers in one place,
                        so the office and the road always work from the same record.
                    </p>
                    <Link className="landing-button" to="/signup">Get Started</Link>
                </div>
                <img src={heroImage} alt="Truck driver using a phone beside a truck at sunset" className="landing-photo" />
            </section>

            <section>
                <h2>SOFTWARE FOR TRUCKING COMPANIES</h2>
                <p className="landing-lead">
                    Reliant Carriers is not a transport company. We make the software that trucking companies
                    use to plan trips, support their drivers and look after their trucks.
                </p>
                <p className="landing-text">
                    Owners and dispatchers get a clear view of the whole company. Drivers get a simple page for
                    their own trips. It works in the browser on a phone, tablet or computer.
                </p>
                <Link className="landing-button" to="/about">About Reliant Carriers</Link>
                <img src={cabImage} alt="Driver using a screen in a truck cab" className="landing-photo" loading="lazy" />
            </section>

            <section id="features">
                <h2>FLEET MANAGEMENT FEATURES</h2>
                {features.map(({ title, image, alt, text, note }) => (
                    <article className="landing-feature" key={title}>
                        <img src={image} alt={alt} loading="lazy" />
                        <div>
                            <h3>{title}</h3>
                            <p>{text}</p>
                            {note && <p><strong>{note}</strong></p>}
                        </div>
                    </article>
                ))}
            </section>

            <section className="landing-reasons">
                <h2>WHY CHOOSE RELIANT CARRIERS</h2>
                {reasons.map(({ title, text }) => (
                    <div className="landing-reason" key={title}>
                        <h3>{title}</h3>
                        <p>{text}</p>
                    </div>
                ))}
                <Link className="landing-button" to="/contact">Talk to Us</Link>
            </section>
        </div>
    );
}

export default LandingPage;
