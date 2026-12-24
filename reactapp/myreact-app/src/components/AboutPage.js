import '../components.css';
import aboutImage from '../images/Images-Logos/Trucker_Model_030618-35_Cleared-scaled (1).jpg';

function AboutPage() {
    return (
        <div className="info-page">
            <header>
                <p className="eyebrow">Who we are</p>
                <h1 className="info-title">ABOUT RELIANT CARRIERS</h1>
                <p className="lead">
                    We make management software for trucking companies. Trips, duty logs, fuel, trucks, drivers and
                    clients are kept together, so nobody has to search through papers, calls and messages.
                </p>
            </header>
            <div className="about-cards">
                <section>
                    <h2>What we believe</h2>
                    <p>
                        Good records come first. Software should point out a problem early, explain it clearly,
                        and leave the decision to the people who know the job.
                    </p>
                </section>
                <section>
                    <h2>Where we are going</h2>
                    <p>
                        We are based in Nairobi, Kenya, and are building for trucking companies in Africa, Europe and
                        the USA. Truck trackers and dashcams are planned for later.
                    </p>
                </section>
                <section>
                    <h2>What we are honest about</h2>
                    <p>Our duty log is a working record today. It is not a certified ELD or tachograph.</p>
                </section>
                <img src={aboutImage} alt="Driver using a screen in a truck cab" loading="lazy" />
            </div>
        </div>
    );
}

export default AboutPage;
