import { Link } from 'react-router-dom';
import '../components.css';
import { features, TRIAL_DAYS } from '../siteContent';
import Icon from './Icon';
import { Columns, Gauge, Lamp, Meter, Odometer, Road, TruckIcon } from './TruckParts';

// The dark band at the top of every public page
export const PageHero = ({ eyebrow, title, children, picture }) => (
    <header className={`page-hero ${picture ? 'with-picture' : ''}`}>
        <div>
            <p className="eyebrow">{eyebrow}</p>
            <h1>{title}</h1>
            <div className="hero-words">{children}</div>
        </div>
        {picture}
        <div className="hero-road" aria-hidden="true"><TruckIcon /></div>
    </header>
);

export const Section = ({ eyebrow, title, id, children }) => (
    <section id={id}>
        <p className="eyebrow">{eyebrow}</p>
        <h2>{title}</h2>
        {children}
    </section>
);

// Hidden for people already logged in (see components.css)
export const TrialBand = ({ title = 'Ready to roll?' }) => (
    <section className="trial-band">
        <div>
            <h2>{title}</h2>
            <p>Use every feature free for {TRIAL_DAYS} days. No bank card and no devices to buy.</p>
        </div>
        <div className="hero-links">
            <Link className="orange-button" to="/signup">Start your free trial</Link>
            <Link className="ghost-button" to="/demo">Try the demo first</Link>
        </div>
    </section>
);

export const FeatureCards = ({ without }) => (
    <ul className="feature-cards">
        {features.filter(({ slug }) => slug !== without).map(({ slug, icon, name, summary }) => (
            <li key={slug}>
                <Link to={`/features/${slug}`}>
                    <span className="icon-badge"><Icon name={icon} /></span>
                    <h3>{name}</h3>
                    <p>{summary}</p>
                    <span className="card-more" aria-hidden="true">Read more</span>
                </Link>
            </li>
        ))}
    </ul>
);

export const Steps = ({ steps }) => (
    <ol className="steps">
        {steps.map(([title, text]) => <li key={title}><div><h3>{title}</h3><p>{text}</p></div></li>)}
    </ol>
);

export const Questions = ({ items }) => (
    <div className="questions">
        {items.map(([question, answer]) => (
            <details key={question}><summary>{question}</summary><p>{answer}</p></details>
        ))}
    </div>
);

// Pictures of each feature, made from the app's own parts with made-up numbers
const example = {
    trips: (
        <>
            <div className="road-sign"><strong>Mombasa</strong><span>485 km</span></div>
            <Road from="Nairobi" to="Mombasa" progress={0.6} isMoving />
            <dl className="trip-facts">
                <div><dt>Driver</dt><dd>Asha Otieno</dd></div>
                <div><dt>Truck</dt><dd>KDA 123A</dd></div>
                <div><dt>Client</dt><dd>Highland Tea</dd></div>
                <div><dt>Cargo</dt><dd>40 x Tea chests</dd></div>
            </dl>
        </>
    ),
    'driving-hours': (
        <div className="example-cab">
            <Gauge minutes={145} max={480} label="Driving time left" />
            <div>
                <Meter label="Driving this shift" left={385} max={660} />
                <Meter label="Before a break" left={145} max={480} />
                <Meter label="Work in 8 days" left={2310} max={4200} />
                <div className="example-duty"><span>Off duty</span><span>Sleeper</span><span className="on">Driving</span><span>On duty</span></div>
            </div>
        </div>
    ),
    'delivery-proof': (
        <>
            <div className="waiting over"><span>Waiting at the drop-off</span><strong>3h 40m</strong><span>1h 40m over the free time</span></div>
            <ol className="step-list">
                {[['Arrived at pickup', '6:10, near Nairobi'], ['Loaded', '7:05'], ['Left pickup', '7:20'], ['Arrived at drop-off', '15:30, near Mombasa']].map(([name, text]) => (
                    <li key={name} className="done"><strong>{name}</strong><span>{text}</span></li>
                ))}
            </ol>
        </>
    ),
    compliance: (
        <ul className="lamp-list">
            {[['valid', 'KDA 123A: registration', 'Valid'], ['expires_soon', 'KDB 456B: insurance', 'Expires soon'],
                ['expired', 'KDC 789C: inspection', 'Expired'], ['valid', 'Asha Otieno: licence', 'Valid']].map(([status, name, text]) => (
                <li key={name}><Lamp status={status} /><span>{name}</span><span><span className={`expiry-label ${status}`}>{text}</span></span></li>
            ))}
        </ul>
    ),
    fuel: (
        <>
            <p className="big-number">31.4 <small>litres per 100 km</small></p>
            <Columns items={[['Trip 1', 34.2], ['Trip 2', 33.1], ['Trip 3', 35.6], ['Trip 4', 32], ['Trip 5', 31.4]].map(([label, value]) => ({ label, value, text: String(value) }))} />
        </>
    ),
    'operations-agent': (
        <>
            <p><strong>Truck held too long at the drop-off: Mombasa to Nairobi</strong></p>
            <p>The free waiting time of 2h 0m ended 1h 30m ago, and the truck has not been released.</p>
            <p className="offer">Hello Mary, our truck KDA 123A has been waiting since 09:00. Could you please help us get it released?</p>
            <p><span className="chip completed">Approve</span> <span className="chip">Change</span> <span className="chip">Dismiss</span></p>
        </>
    ),
    'client-links': (
        <>
            <p><strong>Mombasa to Nairobi</strong> <span className="chip in_progress">On the way</span></p>
            <Road from="Mombasa" to="Nairobi" progress={0.6} isMoving />
            <ul className="money-list">
                {[['Left pickup', '08:10, near Mombasa'], ['Last recorded', '12:45, near Mtito Andei']].map(([name, text]) => <li key={name}><span><strong>{name}</strong><small>{text}</small></span></li>)}
            </ul>
        </>
    ),
    borders: (
        <>
            <p><strong>Mombasa to Kampala</strong> <span className="chip late">3 of 5 ready</span></p>
            <ul className="money-list">
                {[['Passport', 'Driver', true], ['COMESA Yellow Card', 'Truck', true], ['Customs entry in Uganda', 'Cargo', true], ['Exit note or T1', 'Cargo', false], ['Transit goods licence', 'Truck', false]].map(([name, who, isReady]) => (
                    <li key={name}><span><strong>{name}</strong><small>{who}</small></span><span className={`chip ${isReady ? 'completed' : 'late'}`}>{isReady ? 'Ready' : 'Missing'}</span></li>
                ))}
            </ul>
        </>
    ),
    profit: (
        <>
            <p className="big-number">KES 41,300 <small>profit on this trip</small></p>
            <ul className="money-list">
                {[['Price', 'KES 95,000'], ['Waiting fee, 2h 0m', 'KES 5,000'], ['Fuel', '- KES 48,200'], ['Tolls and parking', '- KES 7,500'], ['Driver allowance', '- KES 3,000']].map(([name, amount]) => (
                    <li key={name}><span>{name}</span><strong>{amount}</strong></li>
                ))}
            </ul>
        </>
    ),
    fleet: (
        <div className="yard">
            {[['ready', 'KDA 123A', 'Ready'], ['away', 'KDB 456B', 'On the road'], ['expired', 'KDC 789C', 'Papers expired'],
                ['away', 'KDD 012D', 'On the road'], ['ready', 'KDE 345E', 'Ready'], ['ready', 'KDF 678F', 'Ready']].map(([kind, number, text]) => (
                <span className={`bay ${kind}`} key={number}><TruckIcon /><strong>{number}</strong><span className="bay-state">{text}</span></span>
            ))}
        </div>
    ),
    'control-room': (
        <div className="example-board">
            <div className="example-counters">
                <Odometer value={14} label="On the road" /><Odometer value={2} label="Running late" isAlert /><Odometer value={9} label="Trucks ready" />
            </div>
            <Road from="Nairobi" to="Kampala" progress={0.35} isMoving />
            <Road from="Rotterdam" to="Berlin" progress={0.8} isMoving />
            <Road from="Dallas" to="Atlanta" progress={0.55} isMoving />
        </div>
    ),
};

export const Example = ({ of }) => (
    <figure className={`example ${of}`}>
        <figcaption>Example</figcaption>
        {example[of]}
    </figure>
);
