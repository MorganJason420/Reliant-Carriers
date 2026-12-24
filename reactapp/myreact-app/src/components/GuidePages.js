import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { getCountries } from '../api';
import { faqs, roles, setupSteps, TRIAL_DAYS } from '../siteContent';
import Icon from './Icon';
import { Example, PageHero, Questions, Section, Steps, TrialBand } from './SiteParts';
import { Lamp, Odometer } from './TruckParts';

const Checks = ({ items, status = 'valid' }) => (
    <ul className="lamp-list">{items.map((item) => <li key={item}><Lamp status={status} /><span>{item}</span></li>)}</ul>
);

export function HowItWorksPage() {
    return (
        <div className="landing">
            <PageHero eyebrow="How it works" title="From signing up to your first trip in six steps">
                <p>You do not need training or special equipment. The app shows a checklist until your first trip is ready.</p>
            </PageHero>
            <Section eyebrow="For the company" title="Setting up"><Steps steps={setupSteps} /></Section>
            <section className="split">
                <div>
                    <p className="eyebrow">For the driver</p>
                    <h2>What happens on the road</h2>
                    <ol className="chain">
                        <li>Open the link from your company and choose a password.</li>
                        <li>See your trip: where, when, which truck and what cargo.</li>
                        <li>Tap what you are doing: driving, working or resting.</li>
                        <li>Add fuel when you fill up.</li>
                    </ol>
                </div>
                <Example of="driving-hours" />
            </section>
            <Section eyebrow="Before you start" title="What to have ready">
                <div className="panel-pair">
                    <div className="panel"><h3>You will need</h3><Checks items={['A phone, tablet or computer', 'An internet connection', 'Your truck numbers and paper dates', 'An email address']} /></div>
                    <div className="panel"><h3>You will not need</h3><Checks status="unset" items={['A bank card', 'Trackers, cameras or sensors', 'Anything to install', 'A technician']} /></div>
                </div>
            </Section>
            <TrialBand title="Start with step one" />
        </div>
    );
}

export function WhoItsForPage() {
    return (
        <div className="landing">
            <PageHero eyebrow="Who it is for" title="Each person sees what they need, and nothing they should not">
                <p>Owners, dispatchers and drivers log in at the same place. Each one gets their own home page.</p>
            </PageHero>
            {roles.map(({ name, icon, title, text, does, day }) => (
                <Section eyebrow={name} title={title} key={name}>
                    <div className="panel-pair">
                        <div className="panel">
                            <h3><span className="icon-badge"><Icon name={icon} /></span>What {name.toLowerCase()} can do</h3>
                            <p>{text}</p>
                            <Checks items={does} />
                        </div>
                        <div className="panel dark">
                            <h3>An example day</h3>
                            <ol className="day">{day.map(([time, what]) => <li key={time}><strong>{time}</strong><span>{what}</span></li>)}</ol>
                        </div>
                    </div>
                </Section>
            ))}
            <TrialBand title="Bring the whole team" />
        </div>
    );
}

export function FreeTrialPage() {
    return (
        <div className="landing">
            <PageHero
                eyebrow="Free trial" title={`Use everything free for ${TRIAL_DAYS} days`}
                picture={<div className="trial-days"><Odometer value={TRIAL_DAYS} label="days, every feature" /></div>}
            >
                <p>Run real trips with your real trucks and drivers, then decide. No bank card and no devices to buy.</p>
            </PageHero>
            <Section eyebrow="What is included" title="The whole app, not a demo">
                <div className="panel-pair">
                    <div className="panel"><h3>In your trial</h3><Checks items={['Trips, clients and cargo', 'Delivery proof and waiting time', 'Duty log and driving hours left', 'Truck papers, licences and warnings', 'Fuel, consumption and expenses', 'Profit and invoices', 'Control room and notifications', 'Your owners, dispatchers and drivers']} /></div>
                    <div className="panel dark">
                        <h3>No hardware needed</h3>
                        <p>Everything here works on the phones and computers you already have.</p>
                        <p>Truck trackers, dashcams and fuel sensors are planned for later. They will be optional extras, never something you must buy to use the app.</p>
                    </div>
                </div>
            </Section>
            <Section eyebrow="Make the most of it" title="A plan for your two weeks">
                <Steps steps={[
                    ['Day 1: set up', 'Add your trucks, clients and paper dates, and invite one or two drivers.'],
                    ['Days 2 to 5: first trips', 'Plan real trips and let the drivers record duty and fuel.'],
                    ['Days 6 to 12: the whole fleet', 'Bring in everyone else and run the day from the control room.'],
                    ['Days 13 and 14: decide', 'Look at your figures and talk to us about continuing.'],
                ]} />
            </Section>
            <Section eyebrow="Good to know" title="About the trial"><Questions items={faqs[1].items} /></Section>
            <TrialBand title="Start today" />
        </div>
    );
}

export function CountriesPage() {
    const [countries, setCountries] = useState([]);
    const [code, setCode] = useState('');
    const [message, setMessage] = useState('');
    const country = countries.find((one) => one.code === code);

    useEffect(() => {
        getCountries().then((response) => setCountries(response.data))
            .catch(() => setMessage('We could not load the list of countries. Please refresh the page to try again.'));
    }, []);

    return (
        <div className="landing">
            <PageHero eyebrow="Countries" title="Made in Nairobi, for trucking companies worldwide">
                <p>You can use Reliant Carriers in any country where the law allows it. Some features know more about certain countries, and we say which.</p>
            </PageHero>
            <Section eyebrow="Your country" title="Check what is included for you">
                <div className="panel country-check">
                    <label>Where are your trucks registered?
                        <select value={code} onChange={(e) => setCode(e.target.value)}>
                            <option value="" disabled>Choose a country</option>
                            {countries.map((one) => <option key={one.code} value={one.code}>{one.name}</option>)}
                        </select>
                    </label>
                    {message && <p role="alert">{message}</p>}
                    <div role="status">
                        {country && (
                            <>
                                <h3>{country.name}</h3>
                                <ul className="lamp-list">
                                    <li><Lamp status="valid" /><span>Trips, duty log, papers, fuel, fleet and control room</span></li>
                                    <li><Lamp status="valid" /><span>Distances in {country.distance}, fuel in {country.volume}</span></li>
                                    <li>
                                        <Lamp status={country.hours_rules ? 'valid' : 'unset'} />
                                        <span>{country.hours_rules ? `Driving time left, using the standard limits for ${country.hours_rules}` : 'Driving time left is not available yet. The duty log still works.'}</span>
                                    </li>
                                    <li>
                                        <Lamp status={country.can_check ? 'valid' : 'unset'} />
                                        <span>{country.can_check ? 'Trucks can be checked with the official register' : 'No official register check yet. You enter the paper dates.'}</span>
                                    </li>
                                </ul>
                            </>
                        )}
                    </div>
                </div>
            </Section>
            <Section eyebrow="Driving-hour limits" title="Where we show driving time left">
                <div className="points">
                    <div><h3>USA</h3><p>11 hours driving in a 14-hour shift, a 30-minute break after 8 hours, and 70 hours of work in 8 days.</p></div>
                    <div><h3>Europe and the UK</h3><p>9 hours driving a day, a 45-minute break after 4.5 hours, 56 hours a week and 90 hours in 2 weeks.</p></div>
                    <div><h3>Kenya</h3><p>8 hours driving in 24 hours, with an hour of rest after 4 hours.</p></div>
                </div>
                <p className="honest"><strong>Please note:</strong> these are the standard limits for goods trucks, without special allowances. The duty log is not a certified ELD or tachograph, so always follow your official log.</p>
            </Section>
            <Section eyebrow="Everywhere else" title="Is your country not covered yet?">
                <p>Everything except driving time left works the same. We add rules country by country, only once we have checked the law. <Link className="back-link" to="/contact">Tell us where you drive</Link> and it helps us choose what to add next.</p>
            </Section>
            <TrialBand />
        </div>
    );
}

export function SecurityPage() {
    return (
        <div className="landing">
            <PageHero eyebrow="Security and privacy" title="Your company's records belong to your company">
                <p>Here is how we keep them apart from everyone else's, in plain words.</p>
            </PageHero>
            <Section eyebrow="How we protect it" title="What is built in">
                <div className="points">
                    {[
                        ['Companies are kept apart', 'You only ever see your own trucks, drivers, clients and trips. We test every page for this.'],
                        ['Owners choose who joins', 'People join with a personal link that works once and ends after 7 days.'],
                        ['Access can end at once', 'An owner can remove someone\'s access, and it stops working straight away.'],
                        ['Each role sees less, not more', 'Drivers see only their own trips. Business figures are only for owners.'],
                        ['Passwords are never stored', 'We keep a scrambled form that cannot be turned back into the password.'],
                        ['Guessing is stopped', 'After several wrong passwords, logging in is paused for 15 minutes.'],
                        ['Forgotten logins end', 'A device that is not used for 14 days has to log in again.'],
                        ['Location is the driver\'s choice', 'A place is saved only when a driver records something and their phone allows it.'],
                        ['Records can be trusted', 'Drivers can add to a duty log but cannot rewrite it.'],
                    ].map(([title, text]) => <div key={title}><h3>{title}</h3><p>{text}</p></div>)}
                </div>
            </Section>
            <Section eyebrow="Your questions" title="Want to know more?">
                <p>If your company has its own security questions, <Link className="back-link" to="/contact">send them to us</Link> before you sign up.</p>
            </Section>
            <TrialBand />
        </div>
    );
}

export function FaqPage() {
    return (
        <div className="landing">
            <PageHero eyebrow="Questions" title="Frequently asked questions">
                <p>Short answers about what the app does, and what it does not.</p>
            </PageHero>
            {faqs.map(({ group, items }) => <section className="faq-group" key={group}><h2>{group}</h2><Questions items={items} /></section>)}
            <section className="faq-group"><h2>Still wondering?</h2><p><Link className="back-link" to="/contact">Ask us anything</Link>. A person in Nairobi will read it.</p></section>
            <TrialBand />
        </div>
    );
}
