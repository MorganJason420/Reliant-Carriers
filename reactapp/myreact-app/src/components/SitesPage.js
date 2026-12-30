import { useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { getSites } from '../api';
import { formatMinutes } from '../dutyTime';
import { levels, usualWait } from '../siteText';
import { stopNames } from '../stepText';
import { formatDate, formatMoney } from '../tripText';
import { useLive } from '../useLive';
import { SiteAnswers } from './SiteCard';

function Site({ site }) {
    const [colour, words] = levels[site.level];
    const facts = [
        ['Visits in a year', site.visits],
        ['Longest wait', site.worst_minutes === null ? 'Not known' : formatMinutes(site.worst_minutes)],
        ['Past the free time', site.known > 0 ? `${site.over_visits} of ${site.known} timed visits` : 'Not known'],
        ['Time lost', formatMinutes(site.lost_minutes)],
        ['Your truck was late', `${site.late_visits} of ${site.visits}`],
        ['Last visit', formatDate(site.last_visit)],
    ];
    return (
        <li className="trip-section site">
            <div className="record-title">
                <h2>{site.client.name}</h2>
                <span className={`chip ${colour}`}>{words}</span>
            </div>
            <p className="trip-note">{stopNames[site.stop]}{site.name && `: ${site.name},`} in {site.place || 'an unnamed place'}</p>
            <p className="site-usual">{usualWait(site)}. <small>Free time agreed: {formatMinutes(site.free_minutes)}</small></p>
            <dl className="trip-facts">{facts.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
            {site.worth && <p><strong>That time is worth {formatMoney(site.worth.amount, site.worth.currency)}</strong> at the waiting fee you agreed. Check that it was on your invoices.</p>}
            {site.has_rate === false && site.lost_minutes > 0 && <p>You have no waiting fee with this client. <Link className="back-link" to="/clients">Set one</Link></p>}
            <SiteAnswers site={site} />
        </li>
    );
}

// How long each client's sites really hold trucks, for owners and dispatchers
function SitesPage({ onLogout }) {
    const { data, message } = useLive(getSites, onLogout, 'We could not load the scorecards. Please check your connection.');
    const [typed, setTyped] = useState('');
    const [onlySlow, setOnlySlow] = useState(false);
    const sites = (data?.sites || []).filter((site) => (
        `${site.client.name} ${site.place || ''}`.toLowerCase().includes(typed.trim().toLowerCase()) && (!onlySlow || ['slow', 'mixed'].includes(site.level))
    ));
    return (
        <div className="trips-page">
            <header className="page-head">
                <div>
                    <h1 className="info-title">STOP SCORECARDS</h1>
                    <p>How long each pickup and drop-off really holds your trucks, from the times your drivers recorded in the last year.</p>
                </div>
            </header>
            <p role="status">{message}</p>
            {data?.sites?.length === 0 && <section className="trip-section"><p>Nothing to compare yet. A site shows here once a driver presses Arrived on a trip that has a client.</p></section>}
            {data?.sites?.length > 0 && (
                <>
                    <section className="trip-section">
                        <h2>TIME LOST PAST THE FREE TIME</h2>
                        <p className="big-number">{formatMinutes(data.lost_minutes)}</p>
                        <p className="trip-note">Over {data.visits.toLocaleString()} visits to {data.total.toLocaleString()} {data.total === 1 ? 'site' : 'sites'}. Only your own company sees this.</p>
                    </section>
                    <div className="site-filter">
                        <label htmlFor="site-search">Find a client or town
                            <input id="site-search" type="search" value={typed} onChange={(e) => setTyped(e.target.value)} />
                        </label>
                        <button type="button" className="plain-button" aria-pressed={onlySlow} onClick={() => setOnlySlow(!onlySlow)}>Only slow ones</button>
                    </div>
                    {sites.length === 0 && <p>No site matches.</p>}
                    <ul className="site-list">{sites.map((site) => <Site key={`${site.client.id}${site.stop}${site.place}${site.last_visit}`} site={site} />)}</ul>
                    {data.total > data.sites.length && <p className="trip-note">Showing the {data.sites.length} that cost the most time.</p>}
                    <p className="trip-note">
                        A site is called quick or slow after {data.enough} timed visits. Visits with a missed step are counted, but not timed.
                        The clock starts at the planned time if a truck came early.
                    </p>
                </>
            )}
        </div>
    );
}

export default SitesPage;
