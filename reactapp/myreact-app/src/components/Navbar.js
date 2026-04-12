import '../components.css';
import '../index.css';
import localImage from '../images/1.jpg';
import { Link } from 'react-router-dom';


export default 
function Navbar(){

    return( 
        <>   
        <nav>
        <div className="navbar">
          <div className="logo">
            <img
              src={localImage}
              alt="Trucker-logo"
              className="trucker-logo"
            />
          </div>
          <div className="nav-p">
            <p>RELIANT CARRIERS</p>
          </div>

          <div className="nav-links">
            <a href="#Home">Home</a>
            <a href="#About">About</a>
            <a href="#Services">Services</a>
            <a href="#Profile">Profile</a>
            <Link to="/login">Login</Link>
            <a href="{% url 'contact' %}">Contact Us</a>
          </div>
        </div>
      </nav>
    </>
    )
}
