import '../components.css';
import '../index.css';
import { Link } from 'react-router-dom';


export default 
function Navbar(){

    return( 
        <>   
        <nav>
        <div className="navbar">
          <div className="logo">
            <img
              src={`${process.env.PUBLIC_URL}/logo.svg`}
              alt="Reliant Carriers logo"
              className="trucker-logo"
            />
          </div>
          <div className="nav-p">
            <p>RELIANT CARRIERS</p>
          </div>

          <div className="nav-links">
            <Link to="/">Home</Link>
            <Link to="/about">About</Link>
            <Link to="/#features">Features</Link>
            <Link to="/login">Login</Link>
            <Link to="/contact">Contact Us</Link>
          </div>
        </div>
      </nav>
    </>
    )
}
