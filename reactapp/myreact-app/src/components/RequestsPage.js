import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { declineRequest, getLoadRequests, getRequestLink, switchRequestLink } from '../api';
import { formatDate, formatMoney, formatTime } from '../tripText';
import PayRecord from './PayRecord';
import PriceEstimate from './PriceEstimate';
import { LinkBox, SendButtons } from './SendButtons';

// After the # so it is never sent to a web server, where it could end up in a log
const askLink = (code) => `${window.location.origin}/request#${code}`;
const none = { open: 'No requests to answer. Send your link to clients so they can ask for a truck.', closed: 'You have not answered any requests yet.' };

function FormLink({ onLogout }) {
    const [code, setCode] = useState(); // undefined while loading, null when it is off
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);

    useEffect(() => {
        getRequestLink().then(({ data }) => setCode(data.code ?? null)).catch((error) => {
            if (error.response?.status === 401) onLogout();
            else setMessage('We could not load your link. Please refresh the page to try again.');
        });
    }, [onLogout]);

    const change = async (isOn) => {
        if (!isOn && !window.confirm('Switch off this link? Clients who have it can no longer send requests with it.')) return;
        setIsSaving(true);
        setMessage('');
        try {
            const { data } = await switchRequestLink(isOn);
            setCode(data.code);
            if (!isOn) setMessage('The link is off. A new one will be different.');
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage(error.response?.data?.detail || 'That did not work. Please try again.');
        } finally {
            setIsSaving(false);
        }
    };
    return (
        <section className="trip-section">
            <h2>YOUR LINK FOR CLIENTS</h2>
            {code && (
                <>
                    <LinkBox id="request-link" label="Put it on your website, or send it to your clients. They need no account." link={askLink(code)} />
                    <SendButtons subject="Ask us for a truck" message={`Hello,\n\nYou can now ask us for a truck here:\n${askLink(code)}`} />
                    <button className="plain-button" type="button" disabled={isSaving} onClick={() => change(false)}>Switch it off</button>
                </>
            )}
            {code === null && (
                <>
                    <p>Clients can ask you for a truck on a form of your own. You decide which requests become trips.</p>
                    <button className="profile-save" type="button" disabled={isSaving} onClick={() => change(true)}>Create the link</button>
                </>
            )}
            <p role="status" className="after-form">{message}</p>
        </section>
    );
}

function Request({ one, isOwner, onDeclined, onLogout }) {
    const [price, setPrice] = useState(one.price == null ? null : { price: one.price, currency: one.price_currency });
    const [isPricing, setIsPricing] = useState(false);
    const [problem, setProblem] = useState('');
    const [isSaving, setIsSaving] = useState(false);
    const route = `${one.pickup.name} to ${one.drop_off.name}`;

    const decline = async () => {
        if (!window.confirm(`Decline the request from ${one.company_name}? The app does not tell them, so please let them know.`)) return;
        setProblem('');
        setIsSaving(true);
        try {
            await declineRequest(one.id);
            onDeclined();
        } catch (error) {
            setIsSaving(false);
            if (error.response?.status === 401) onLogout();
            else setProblem(error.response?.data?.detail || 'That did not work. Please try again.');
        }
    };
    const facts = [
        ['Pickup day', formatDate(one.pickup_date)], ['Needed by', one.drop_off_date ? formatDate(one.drop_off_date) : 'Not given'],
        ['Cargo', `${one.quantity.toLocaleString()} x ${one.cargo}`], ['Weight', one.weight_kg == null ? 'Not given' : `${one.weight_kg.toLocaleString()} kg`],
        ['Contact', one.contact_person], ['Phone', one.phone || 'Not given'], ['Email', one.email || 'Not given'],
    ];
    return (
        <li className="trip-section suggestion">
            <h2><span>{one.company_name}: {route}</span>{one.status !== 'open' && <span className={`chip ${one.status === 'accepted' ? 'completed' : ''}`}>{one.status === 'accepted' ? 'Accepted' : 'Declined'}</span>}</h2>
            <p className="trip-note">Request {one.id}, sent {formatTime(one.created_at)}{one.decided_by && `. Answered by ${one.decided_by} on ${formatTime(one.decided_at)}`}</p>
            <dl className="trip-facts">{facts.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
            {one.notes && <p className="offer invoice-notes">{one.notes}</p>}
            {one.status === 'open' && one.same_name && <p className="offer">You already have a client called {one.company_name}, but with a different email. Please check that it is really them.</p>}
            {one.payments && <PayRecord record={one.payments} isSure={!one.same_name} />}
            {isOwner && price && <p className="request-price">Your price: <strong>{formatMoney(price.price, price.currency)}</strong> without tax. <span className="chip">Only owners see this</span></p>}
            {one.status === 'open' ? (
                <>
                    {isPricing && <PriceEstimate one={one} onSaved={setPrice} onClose={() => setIsPricing(false)} onLogout={onLogout} />}
                    <div className="form-buttons">
                        <Link className="profile-save button-link" to={`/trips/new?request=${one.id}`}>Accept and plan the trip</Link>
                        {isOwner && !isPricing && <button className="plain-button" type="button" onClick={() => setIsPricing(true)}>{price ? 'Change the price' : 'Work out a price'}</button>}
                        <button className="plain-button" type="button" disabled={isSaving} onClick={decline}>Decline</button>
                    </div>
                    <details><summary>Answer {one.contact_person || one.company_name}</summary>
                        <SendButtons contact={one} subject={`Your request: ${route}`} message={`Hello ${one.contact_person || one.company_name},\n\nThank you for your request ${one.id}, ${route}, on ${formatDate(one.pickup_date)}.${isOwner && price ? `\n\nOur price is ${formatMoney(price.price, price.currency)}, without tax.` : ''}`} />
                        {isOwner && price && <p className="trip-note">The message includes your price. Nothing is sent until you send it yourself.</p>}
                    </details>
                </>
            ) : one.trip && <Link className="back-link" to={`/trips/${one.trip}`}>Open the trip</Link>}
            <p role="alert" className="after-form">{problem}</p>
        </li>
    );
}

// Clients asking for a truck, for owners and dispatchers
function RequestsPage({ isOwner, onLogout }) {
    const [show, setShow] = useState('open');
    const [page, setPage] = useState(1);
    const [data, setData] = useState(null);
    const [failed, setFailed] = useState(false);

    const load = useCallback((isCurrent = () => true) => {
        setFailed(false);
        return getLoadRequests(show, page).then((response) => isCurrent() && setData(response.data)).catch((error) => {
            if (error.response?.status === 401) onLogout();
            else if (isCurrent()) setFailed(true);
        });
    }, [show, page, onLogout]);
    useEffect(() => {
        let isOn = true; // ignores a slow answer to a list that is no longer chosen
        setData(null);
        load(() => isOn);
        return () => { isOn = false; };
    }, [load]);

    let message = '';
    if (failed) message = 'We could not load the requests. Please refresh the page to try again.';
    else if (!data) message = 'Loading requests...';
    else if (data.requests?.length === 0) message = none[show];

    return (
        <div className="trips-page">
            <header className="page-head">
                <div>
                    <h1 className="info-title">LOAD REQUESTS</h1>
                    <p>Clients ask for a truck. Accepting a request opens the trip form with their details filled in.</p>
                </div>
            </header>
            <FormLink onLogout={onLogout} />
            <div className="list-choice" role="group" aria-label="Which requests to show">
                {[['open', 'To answer'], ['closed', 'Answered']].map(([value, label]) => (
                    <button key={value} type="button" className="plain-button" aria-pressed={show === value} onClick={() => { setShow(value); setPage(1); }}>{label}</button>
                ))}
            </div>
            <p role="status">{message}</p>
            {data?.requests?.length > 0 && <ul className="suggestions">{data.requests.map((one) => <Request key={one.id} one={one} isOwner={isOwner} onDeclined={() => load()} onLogout={onLogout} />)}</ul>}
            {data && (page > 1 || data.more) && (
                <div className="list-choice">
                    <button type="button" className="plain-button" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous page</button>
                    <button type="button" className="plain-button" disabled={!data.more} onClick={() => setPage(page + 1)}>Next page</button>
                </div>
            )}
        </div>
    );
}

export default RequestsPage;
