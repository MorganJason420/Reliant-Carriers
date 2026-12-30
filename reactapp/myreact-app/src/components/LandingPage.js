import { Link } from 'react-router-dom';
import '../components.css';
import appImage from '../images/control-room.webp';
import sunsetImage from '../images/truck-driver-using-smartphone-for-navigation-at-sunset-in-a-transport-yard-free-photo.jpg';
import { faqs, roles, setupSteps, TRIAL_DAYS } from '../siteContent';
import { Example, FeatureCards, Questions, Section, Steps, TrialBand } from './SiteParts';

const facts = [
    [`${TRIAL_DAYS} days free`, 'Every feature, your whole team'],
    ['No devices to buy', 'Works on the phones you have'],
    ['Worldwide', 'Km or miles, litres or gallons'],
    ['Built in Nairobi', 'Made in Kenya for every road'],
];

const changes = [
    ['Trips planned over calls and messages', 'One trip record the office and driver share'],
    ['Hours counted by hand', 'A gauge that shows driving time left'],
    ['Waiting for hours with nothing to show for it', 'A waiting clock and a signed report'],
    ['Expired papers found at a roadblock', 'A warning 30 days before'],
    ['A box of fuel receipts', 'Real consumption and cost for each trip'],
    ['A busy month with nothing left over', 'Profit for each trip, truck and client'],
];

// Headings go h1, h2, h3 in order, so search engines and screen readers can follow the page
function LandingPage() {
    return (
        <div className="landing">
            <section className="hero">
                <h1>Trucking management software for the long haul</h1>
                <div>
                    <p>Trips, driving hours, fuel, trucks and papers in one place, so the office and the road always work from the same record.</p>
                    <div className="hero-links">
                        <Link className="orange-button" to="/signup">Start your free trial</Link>
                        <Link className="plain-button" to="/demo">Try the live demo</Link>
                    </div>
                    <p className="hero-small">{TRIAL_DAYS} days free. No bank card. No devices to buy. The demo needs no account.</p>
                </div>
                <figure className="hero-app">
                    <div><img src={appImage} width="1280" height="800" alt="The control room, with what needs a decision today, the counts of the day and the trucks on the road" /></div>
                    <figcaption>The control room of a made-up company. <Link className="back-link" to="/demo">Open it yourself</Link></figcaption>
                </figure>
            </section>
            <ul className="fact-strip">{facts.map(([name, text]) => <li key={name}><strong>{name}</strong><span>{text}</span></li>)}</ul>

            <Section eyebrow="Why it exists" title="Trucking is hard enough without chasing information">
                <div className="changes">
                    <div className="changes-head" aria-hidden="true"><span>Without it</span><span>With Reliant Carriers</span></div>
                    <ul>
                        {changes.map(([before, after]) => (
                            <li key={before}><span><span className="screen-reader">Without it: </span>{before}</span><strong><span className="screen-reader">With it: </span>{after}</strong></li>
                        ))}
                    </ul>
                </div>
            </Section>

            <Section eyebrow="What it does" title="Tools that work as one">
                <FeatureCards />
            </Section>

            <section className="split">
                <div>
                    <p className="eyebrow">The control room</p>
                    <h2>Know what every truck is doing before you ask</h2>
                    <p>Counters, a dispatch board and a yard show what is on the road, what is late and what is ready to leave.</p>
                    <Link className="plain-button" to="/features/control-room">Look inside the control room</Link>
                </div>
                <Example of="control-room" />
            </section>

            <Section eyebrow="Who it is for" title="One app, three ways to use it">
                <div className="reasons">
                    {roles.map(({ name, title, text }) => (
                        <div key={name}><h3>{name}: {title.toLowerCase()}</h3><p>{text}</p></div>
                    ))}
                </div>
                <p className="more-link"><Link className="back-link" to="/who-its-for">See a day with each of them</Link></p>
            </Section>

            <Section eyebrow="Getting started" title="From signing up to your first trip">
                <Steps steps={setupSteps.slice(0, 3)} />
                <p className="more-link"><Link className="back-link" to="/how-it-works">See all {setupSteps.length} steps</Link></p>
            </Section>

            <section className="photo-band" style={{ backgroundImage: `linear-gradient(90deg, #1a1a1a 25%, rgba(26, 26, 26, 0.35)), url(${sunsetImage})` }}>
                <p className="eyebrow">Worldwide</p>
                <h2>Built in Nairobi. Ready for your roads.</h2>
                <p>Companies can use it across Africa, Europe, the Americas and beyond, wherever the law allows. See what is included for your country.</p>
                <div className="hero-links">
                    <Link className="orange-button" to="/countries">Check your country</Link>
                    <Link className="ghost-button" to="/about">Our story</Link>
                </div>
            </section>

            <Section eyebrow="Good to know" title="Questions people ask first">
                <Questions items={[faqs[0].items[3], faqs[1].items[1], faqs[2].items[0], faqs[3].items[1]]} />
                <p className="more-link"><Link className="back-link" to="/faq">See all questions</Link></p>
            </Section>
            <TrialBand />
        </div>
    );
}

export default LandingPage;
