import '../components.css';
import aboutImage from '../images/Images-Logos/Trucker_Model_030618-35_Cleared-scaled (1).jpg';
import { roadmap } from '../siteContent';
import { PageHero, Section, TrialBand } from './SiteParts';
import { Lamp, Road } from './TruckParts';

const beliefs = [
    ['Good records come first', 'Clever tools are only useful when the trips, hours and papers underneath are right.'],
    ['People decide', 'The app points out a problem early and explains it. It never blocks your work or decides for you.'],
    ['Plain words', 'A driver at a fuel stop should understand a screen the first time they see it.'],
    ['Say what is true', 'When something is not ready, or not certified, we say so.'],
];

function AboutPage() {
    return (
        <div className="landing">
            <PageHero eyebrow="Built in Nairobi, Kenya" title="ABOUT RELIANT CARRIERS">
                <p>We make management software for trucking companies. It is designed and built in Nairobi, for roads all over the world.</p>
            </PageHero>
            <section className="split">
                <div>
                    <p className="eyebrow">Why Nairobi</p>
                    <h2>We build where the trucks pass</h2>
                    <p>Nairobi sits on the main road between the port of Mombasa and Uganda, Rwanda and beyond. Trucks cross borders here every day, with different rules, units and currencies on a single trip.</p>
                    <p>Software that can handle that can travel. So we built it here, and made it work with miles and gallons as easily as kilometres and litres.</p>
                </div>
                <figure className="example">
                    <Road from="Mombasa" to="Nairobi" progress={0.9} isMoving />
                    <Road from="Nairobi" to="Kampala" progress={0.5} isMoving />
                    <Road from="Kampala" to="Kigali" progress={0.2} isMoving />
                </figure>
            </section>
            <Section eyebrow="What we believe" title="How we make decisions">
                <div className="points two">{beliefs.map(([title, text]) => <div key={title}><h3>{title}</h3><p>{text}</p></div>)}</div>
            </Section>
            <section className="split flipped">
                <div>
                    <p className="eyebrow">Who we serve</p>
                    <h2>Software, not another transport company</h2>
                    <p>We do not own trucks or compete for your clients. We make the tools that owners, dispatchers and drivers use to run their own trucking company.</p>
                </div>
                <img src={aboutImage} alt="Driver using a screen in a truck cab" loading="lazy" />
            </section>
            <Section eyebrow="Where we are going" title="What works today, and what comes next">
                <div className="reasons">
                    {roadmap.map(([name, status, items]) => (
                        <div key={name}><h3>{name}</h3><ul className="lamp-list">{items.map((item) => <li key={item}><Lamp status={status} /><span>{item}</span></li>)}</ul></div>
                    ))}
                </div>
            </Section>
            <TrialBand title="Come along for the ride" />
        </div>
    );
}

export default AboutPage;
