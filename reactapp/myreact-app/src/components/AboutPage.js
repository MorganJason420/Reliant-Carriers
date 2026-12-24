import '../components.css';
import aboutImage from '../images/Images-Logos/Trucker_Model_030618-35_Cleared-scaled (1).jpg';

function AboutPage() {
    return (
        <div className="info-page">
            <img src={aboutImage} alt="Driver using an electronic logging device in a truck cab" className="info-image" />
            <div className="info-text">
                <h1 className="info-title">WHO WE ARE</h1>
                <h2 className="info-subtitle">Our Story</h2>
                <p>
                    RELIANT CARRIERS is a leading trucking transport company dedicated
                    to providing efficient and reliable transportation solutions. With a
                    strong focus on quality service and on-time deliveries, we are
                    committed to exceeding our clients' expectations every time. Our
                    professional team and modern fleet ensure seamless logistics
                    operations, making us the trusted choice for all transportation
                    needs.
                </p>
                <p>
                    In today's fast-paced world, reliable transportation is crucial. At
                    RELIANT CARRIERS, our commitment to excellence and customer
                    satisfaction drives us to deliver top-notch services that cater to
                    the unique requirements of each client.
                </p>
            </div>
        </div>
    );
}

export default AboutPage;
