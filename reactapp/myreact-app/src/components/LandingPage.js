import React from 'react';
import { useNavigate } from 'react-router-dom';
import { homePathFor } from '../homePath';
import localImage from '../images/truck-driver-using-smartphone-for-navigation-at-sunset-in-a-transport-yard-free-photo.jpg';
import aboutImage from '../images/Images-Logos/Trucker_Model_030618-35_Cleared-scaled (1).jpg';
import longHaul from '../images/staticimages/Longhaultrucks.webp';
import expressDelivery from '../images/staticimages/expressdeliverytruck.avif';
import serviceDelivery from '../images/staticimages/speciaizedtransportsolution.avif'



// 1. ADD 'setAuthView' to the props here
function LandingPage({ user, setAuthView }) {
  const navigate = useNavigate();

  const handleButtonClick = () => {
    if (user) {
      // If logged in, go to the correct dashboard based on role
      navigate(homePathFor(user));
    } else {
      // 2. USE setAuthView to ensure the Signup form shows up
      setAuthView('signup'); 
      // 3. Navigate to the signup route defined in App.js
      navigate('/signup'); 
    }
  };

  return (
    <div className='reliant-container'>
      <h1 className="main-header">RELIANT CARRIERS</h1>
      <div className="text-button">
        <h2 className="main-text">
          Welcome {user ? user.username : 'Guest'}, to Reliant Carriers.
          Built to get you moving faster. We turn your trip info into turn-by-turn routes and audit-ready logs so you can stay focused on the drive.        </h2>
        
        {/* Simplified button logic */}
        <button 
          className="button1-landingpage" 
          onClick={handleButtonClick}
        >
          {user ? "Go to Dashboard" : "Get Started"}
        </button>
      </div>
      
      <div className="home-image">
        <img src={localImage} alt="GPS-image" className="gps-image" />
      </div>

      <div className="about-section">
        <h3 className="about-text">ABOUT RELIANT CARRIERS</h3>
        <div className="about-paragraph">
          <p className="about-p">
            RELIANT CARRIERS is a premier trucking transport company dedicated
            to providing efficient and secure transportation solutions for all
            types of goods. With a team of experienced professionals and a
            modern fleet, we prioritize safety, reliability, and customer
            satisfaction.
          </p>
          <p className="about-p2">
            We specialize in long-haul trucking, express delivery, and
            specialized transport solutions tailored to meet the unique
            requirements of our clients. Our commitment to excellence and our
            personalized approach set us apart in the industry.
          </p>
        </div>
        <div className="about-discover">
          <button className="button2" onClick={() => navigate('/about')}>
            Discover More
          </button>
        </div>
        <div className="about-image">
          <img
            src={aboutImage}
            alt="ELD"
            className="eld-about"
          />
        </div>
      </div>
      <div className="services-section" id="services">
        <div className="services-header">
          <h2>OUR SERVICES</h2>
          <div className="services-p">
            Our comprehensive services encompass various transportation needs,
            including long-haul trucking, express delivery, and specialized
            transport solutions tailored to the specific demands of our clients.
          </div>
          <div className="services-button">
            <button className="service-btn" onClick={() => navigate('/#services-list')}>Explore Services</button>
          </div>
        </div>
      </div>
      <div className="services-examples" id="services-list">
        <hr />
        <div className="service1">
          <div className="service1-img">
            <img
              className="service-img1"
              src={longHaul}
              alt="longhaultrucking"
            />
          </div>
          <div className="service1-txt">
            <h6>Long-Haul Trucking Efficient Transportation</h6>
            <p>
              We excel in providing safe and timely long-haul trucking services,
              ensuring the efficient delivery of goods across extensive
              distances. Our focus on reliability and efficiency aligns with the
              business needs of our clients.
            </p>
          </div>
        </div>
        <hr />
        <div className="service2">
          <div className="service2-img">
            <img
              src={expressDelivery}
              alt=""
              className="service-img2"
            />
          </div>
          <div className="service2-txt">
            <h6>Express Delivery Swift Solutions</h6>
            <p>
              For time-sensitive shipments that require immediate attention, our
              express delivery services offer swift and secure transportation
              options. We understand the significance of urgent deliveries and
              prioritize prompt solutions.
            </p>
          </div>
        </div>
        <hr />
        <div className="service3">
          <div className="service3-img">
            <img
              src={serviceDelivery}
              alt="service-delivery"
              className="service-img3"
            />
          </div>
          <div className="service3-txt">
            <h6>Specialized Transport Tailored Solutions</h6>
            <p>
              Our specialized transport solutions cater to unique cargo
              requirements, guaranteeing the secure and timely delivery of goods
              that demand special handling. Clients trust us for our expertise
              in specialized transportation.
            </p>
          </div>
        </div>
        <hr />
      </div>
      <div className="testimonials-container">
        <div className="testimonials-header">
          <h2 className="header2">TESTIMONIALS</h2>
        </div>
        <div className="testimonials-txt">
          <p className="testimonials-txtheader">Customer Feedback</p>
          <p className="testimonials-txtparagraph">
            "RELIANT CARRIERS has been instrumental in ensuring the safe and
            timely delivery of our shipments. Their commitment to excellence and
            personalized service truly set them apart."
          </p>
        </div>
        <hr />
        <div className="testimonials-txt2">
          <p className="testimonials-txtheader2">Satisfied Client</p>
          <p className="testimonials-txtparagraph2">
            "I highly recommend RELIANT CARRIERS for their reliable and
            efficient transportation services. They have consistently met and
            exceeded our expectations."
          </p>
        </div>
        <hr />
        <div className="testimonials-txt3">
          <p className="testimonials-txtheader3">Exceptional Experience</p>
          <p className="testimonials-txtparagraph3">
            "The dedication and professionalism of RELIANT CARRIERS have truly
            impressed us. Their personalized approach and attention to detail
            make them our trusted partner for transportation needs."
          </p>
        </div>
      </div>
      <div className="discover-section">
        <div className="discover-header">
          <h2>WHY CHOOSE US</h2>
          <p className="discover-p1">
            Discover the factors that distinguish RELIANT CARRIERS as the
            preferred choice for secure and efficient transportation services.
            Our unwavering commitment to safety, efficiency, and customer
            satisfaction drives our operations.
          </p>
        </div>
        <div className="discovertxt-section">
        <hr />
        <div className="discover-text">
          <p className="p-header">Safety Commitment</p>
          <p className="p-body">Priority on Safety</p>
          <p className="p-footer">
            At RELIANT CARRIERS, safety is our foremost priority. We adhere to
            stringent safety standards to safeguard your cargo and ensure the
            well-being of our team members.
          </p>
        </div>
        <hr />
        <div className="discover-text2">
          <p className="p-header">Operational Efficiency</p>
          <p className="p-body">Optimized Solutions</p>
          <p className="p-footer">
            Efficiency is at the core of our operations. We optimize routes,
            streamline processes, and leverage advanced technology to provide
            expedited and reliable transportation services to our clients.
          </p>
        </div>
        <hr />
        <div className="discover-text3">
          <p className="p-header">Customer-Centric Approach</p>
          <p className="p-body">Your Satisfaction Matters</p>
          <p className="p-footer">
            Our business revolves around our clients. We actively listen to
            their needs, respond promptly to inquiries, and consistently strive
            to surpass their expectations with our personalized and dedicated
            service.
          </p>
        </div>
      </div>
      </div>
    </div>
  );
}

export default LandingPage;