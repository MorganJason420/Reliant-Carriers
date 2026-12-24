import '../components.css';
import aboutImage from '../images/Images-Logos/Trucker_Model_030618-35_Cleared-scaled (1).jpg';

function AboutPage() {
    return (
        <div className="info-page">
            <img src={aboutImage} alt="Driver using a screen in a truck cab" className="info-image" />
            <div className="info-text">
                <h1 className="info-title">ABOUT RELIANT CARRIERS</h1>
                <h2 className="info-subtitle">Trucking software for the office and the road</h2>
                <p>
                    Reliant Carriers makes management software for trucking companies. Trips, duty logs,
                    fuel, trucks, drivers and clients are kept together, so nobody has to search through
                    papers, calls and messages to find out what is happening.
                </p>
                <h2 className="info-subtitle">What we believe</h2>
                <p>
                    Good records come first. Software should point out a problem early, explain it clearly,
                    and leave the decision to the people who know the job.
                </p>
                <h2 className="info-subtitle">Where we are going</h2>
                <p>
                    We are based in Nairobi, Kenya, and are building for trucking companies in Africa, Europe
                    and the USA. Our duty log is a working record today, not a certified ELD or tachograph.
                    Truck trackers and dashcams are planned for later.
                </p>
            </div>
        </div>
    );
}

export default AboutPage;
