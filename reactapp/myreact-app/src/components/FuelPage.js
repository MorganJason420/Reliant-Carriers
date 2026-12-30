import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { getFuelChecks, markFuelChecked } from '../api';
import { formatMoney, formatTime } from '../tripText';
import { FuelChecks, Receipts } from './FuelProof';

const choices = [['check', 'To check'], ['missing', 'No receipt'], ['all', 'All']];
const none = { check: 'Nothing to check. Every fill-up fits what we know.', missing: 'Every fill-up has a receipt.', all: 'No fuel has been added lately.' };

function FillUp({ one, onChecked, onLogout }) {
    const [note, setNote] = useState('');
    const [problem, setProblem] = useState('');
    const [isSaving, setIsSaving] = useState(false);
    const needsLook = !one.checked && one.checks.some(({ level }) => level === 'check');
    const save = async (e) => {
        e.preventDefault();
        setIsSaving(true);
        setProblem('');
        try {
            await markFuelChecked(one.id, note.trim());
            onChecked();
        } catch (error) {
            setIsSaving(false);
            if (error.response?.status === 401) onLogout();
            else setProblem(error.response?.data?.detail || 'That was not saved. Please try again.');
        }
    };
    const facts = [
        ['Fuel', `${one.volume.toLocaleString()} ${one.unit}`], ['Cost', formatMoney(one.cost, one.currency)],
        ['Odometer', `${one.odometer.toLocaleString()} ${one.distance_unit}`], ['Receipt number', one.receipt_number || 'Not given'],
    ];
    return (
        <li className="trip-section suggestion">
            <h2><span>{one.truck}{one.place && `, near ${one.place}`}</span>{needsLook && <span className="chip late">To check</span>}</h2>
            <p className="trip-note">{[one.driver, formatTime(one.filled_at), one.sent_at && 'sent later'].filter(Boolean).join(', ')}</p>
            <dl className="trip-facts">{facts.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
            <FuelChecks fillUp={one} />
            <div className="fuel-buttons">
                <Receipts ids={one.receipts} />
                {one.location && <a className="plain-button button-link" href={`https://www.openstreetmap.org/?mlat=${one.location.lat}&mlon=${one.location.lng}#map=17/${one.location.lat}/${one.location.lng}`} target="_blank" rel="noopener noreferrer">See the place on a map</a>}
                {one.trip && <Link className="back-link" to={`/trips/${one.trip}`}>Open the trip</Link>}
            </div>
            {needsLook && (
                <form className="fuel-verdict" onSubmit={save}>
                    <label htmlFor={`note-${one.id}`}>What did you find out? The driver sees this too.</label>
                    <input id={`note-${one.id}`} type="text" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
                    <button className="profile-save" type="submit" disabled={isSaving}>Mark as checked</button>
                </form>
            )}
            <p role="alert" className="after-form">{problem}</p>
        </li>
    );
}

// Every fill-up beside its receipt, its place and what the truck usually burns. For owners and dispatchers.
function FuelPage({ onLogout }) {
    const [show, setShow] = useState('check');
    const [page, setPage] = useState(1);
    const [data, setData] = useState(null);
    const [failed, setFailed] = useState(false);
    const load = useCallback((isCurrent = () => true) => getFuelChecks(show, page).then((response) => {
        if (isCurrent()) { setData(response.data); setFailed(false); }
    }).catch((error) => {
        if (error.response?.status === 401) onLogout();
        else if (isCurrent()) setFailed(true);
    }), [show, page, onLogout]);
    useEffect(() => {
        let isOn = true; // ignores a slow answer to a list that is no longer chosen
        setData(null);
        load(() => isOn);
        return () => { isOn = false; };
    }, [load]);

    let message = '';
    if (failed) message = 'We could not load the fuel. Please refresh the page to try again.';
    else if (!data) message = 'Checking the fuel...';
    else if (data.fill_ups?.length === 0) message = none[show];
    return (
        <div className="trips-page">
            <header className="page-head"><div><h1 className="info-title">Fuel checks</h1><p>Each fill-up beside its receipt, its place, the time at the pump and what the truck usually burns.</p></div></header>
            <div className="list-choice" role="group" aria-label="Which fuel to show">
                {choices.map(([value, label]) => (
                    <button key={value} type="button" className="plain-button" aria-pressed={show === value} onClick={() => { setShow(value); setPage(1); }}>{label}{data?.counts && ` (${data.counts[value]})`}</button>
                ))}
            </div>
            <p role="status">{message}</p>
            {data?.fill_ups?.length > 0 && <ul className="suggestions">{data.fill_ups.map((one) => <FillUp key={one.id} one={one} onChecked={() => load()} onLogout={onLogout} />)}</ul>}
            {data && (page > 1 || data.more) && (
                <div className="list-choice">
                    <button type="button" className="plain-button" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous page</button>
                    <button type="button" className="plain-button" disabled={!data.more} onClick={() => setPage(page + 1)}>Next page</button>
                </div>
            )}
            <p className="trip-note">{data?.days && `This shows the last ${data.days} days. `}A mark to check is not proof of anything. Maps miss some stations, and people forget to press buttons, so ask the driver first.</p>
        </div>
    );
}

export default FuelPage;
