import { useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { getMaintenance } from '../api';
import { useLive } from '../useLive';
import { Lamp, Odometer } from './TruckParts';

const choices = [['needs', 'Needs the workshop'], ['all', 'All trucks']];
const words = (status, truck) => {
    if (truck.off_road) return `Off the road: ${truck.off_road}`;
    if (!status) return 'No service plan yet';
    return { expired: 'Service overdue', expires_soon: truck.problems.length ? 'Has an open problem' : 'Service due soon', valid: 'Fit for the road' }[status];
};

// Every truck and what it needs, for owners and dispatchers
function MaintenancePage({ onLogout }) {
    const { data, message } = useLive(getMaintenance, onLogout, 'We could not load the maintenance of your trucks. Please check your connection.');
    const [show, setShow] = useState('needs');
    const [search, setSearch] = useState('');
    const needs = data?.trucks.filter(({ status }) => ['expired', 'expires_soon'].includes(status)) || [];
    const without = data?.trucks.filter(({ services }) => services.length === 0).length;
    const found = (show === 'needs' ? needs : data?.trucks || []).filter(({ name }) => name.toLowerCase().includes(search.trim().toLowerCase()));
    return (
        <div className="trips-page">
            <header className="page-head"><div><h1 className="info-title">MAINTENANCE</h1><p>What drivers reported, which services are coming, and what was repaired.</p></div></header>
            <p role="status">{message}</p>
            {data && (
                <>
                    <section className="cluster counters" aria-label="Your trucks right now">
                        <Odometer value={data.counts.off_road} label="Off the road" isAlert={data.counts.off_road > 0} />
                        <Odometer value={data.counts.problems} label="Open problems" />
                        <Odometer value={data.counts.overdue} label="Services overdue" isAlert={data.counts.overdue > 0} />
                        <Odometer value={data.counts.soon} label="Services due soon" />
                    </section>
                    {data.trucks.length === 0 && <p>You have no trucks yet. <Link className="back-link" to="/fleet">Add your first truck</Link></p>}
                    {data.trucks.length > 0 && (
                        <>
                            <div className="list-choice" role="group" aria-label="Which trucks to show">
                                {choices.map(([value, label]) => <button key={value} type="button" className="plain-button" aria-pressed={show === value} onClick={() => setShow(value)}>{label} ({value === 'needs' ? needs.length : data.trucks.length})</button>)}
                            </div>
                            {data.trucks.length > 5 && <div className="list-search"><label htmlFor="truck-search">Search</label><input id="truck-search" type="text" value={search} onChange={(e) => setSearch(e.target.value)} /></div>}
                            {found.length === 0 && <p>{search.trim() ? 'Nothing matches your search.' : 'No truck needs the workshop right now.'}</p>}
                            <ul className="care-trucks">
                                {found.map((truck) => (
                                    <li key={truck.id} className={`trip-section ${truck.off_road ? 'off' : ''}`}>
                                        <h2><Lamp status={truck.status || undefined} /><Link to={`/maintenance/${truck.id}`}>{truck.name}</Link></h2>
                                        <p><strong>{words(truck.status, truck)}</strong></p>
                                        <p className="trip-note">{[truck.model, truck.odometer != null && `${truck.odometer.toLocaleString()} ${truck.unit}`, truck.trip && `on trip ${truck.trip}`].filter(Boolean).join(' | ')}</p>
                                        <ul className="care-short">
                                            {truck.problems.map((one) => <li key={`problem-${one.id}`}>{one.part}: {one.safety_text.toLowerCase()}</li>)}
                                            {truck.services.slice(0, 2).map((one) => <li key={`plan-${one.id}`}>{one.name}: {one.due}</li>)}
                                        </ul>
                                    </li>
                                ))}
                            </ul>
                        </>
                    )}
                    {without > 0 && <p className="trip-note">{without === 1 ? '1 truck has' : `${without} trucks have`} no service plan, so the agent can't warn you in time. Open a truck to add one.</p>}
                </>
            )}
        </div>
    );
}

export default MaintenancePage;
