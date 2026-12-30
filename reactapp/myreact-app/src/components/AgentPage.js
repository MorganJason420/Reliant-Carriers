import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { decideSuggestion, getAgent, getAgentHistory, getAgentToday } from '../api';
import { formatDate, formatMoney, formatTime } from '../tripText';
import { useLive } from '../useLive';
import AskAgent from './AskAgent';
import { SendButtons } from './SendButtons';
import { Lamp } from './TruckParts';

const approveNames = {
    regular: 'Approve: create this trip',
    message: 'Approve this message', reply: 'Approve: show them this answer', close_trip: 'Approve: complete the trip', swap_truck: 'Approve: change the truck',
    invoice: 'Approve: make the invoice', offer: 'Approve: offer it to them', follow: 'Approve: follow my records', check: 'Mark as handled',
};
const statusNames = { approved: ['completed', 'Approved'], dismissed: ['', 'Dismissed'], settled: ['', 'Went away by itself'] };

// Actions with words that a person can change first
const hasWords = (action) => action === 'message' || action === 'reply';

const Send = ({ suggestion }) => (
    <SendButtons message={suggestion.message} subject={suggestion.title} contact={suggestion.offer.contact} />
);

const To = ({ contact }) => (
    <p className="trip-note">For {[contact.name, contact.phone, contact.email].filter(Boolean).join(', ')}</p>
);

function InvoiceOffer({ invoice }) {
    const money = (amount) => formatMoney(amount, invoice.currency);
    return (
        <>
            <ul className="money-list">
                <li><span>Price</span><strong>{money(invoice.price)}</strong></li>
                {Number(invoice.waiting_fee) > 0 && <li><span>Waiting fee</span><strong>{money(invoice.waiting_fee)}</strong></li>}
                {Boolean(Number(invoice.fuel_surcharge)) && <li><span>{Number(invoice.fuel_surcharge) > 0 ? 'Fuel surcharge' : 'Fuel reduction'}</span><strong>{money(invoice.fuel_surcharge)}</strong></li>}
                <li><span>Before tax</span><strong>{money(invoice.subtotal)}</strong></li>
            </ul>
            <p className="trip-note">Plus {Number(invoice.tax_percent)}% tax. {invoice.client} pays before {formatDate(invoice.due_on)}.</p>
        </>
    );
}

function Suggestion({ suggestion, onDecided, onOutdated, onLogout }) {
    const { action, offer } = suggestion;
    const [edited, setEdited] = useState(null); // null means the agent's own words
    const [problem, setProblem] = useState('');
    const [isSaving, setIsSaving] = useState(false);
    const message = edited ?? suggestion.message;
    const box = `message-${suggestion.id}`;

    const decide = async (decision) => {
        setProblem('');
        setIsSaving(true);
        try {
            const details = { decision, version: suggestion.version };
            const { data } = await decideSuggestion(suggestion.id, hasWords(action) && decision === 'approve' ? { ...details, message } : details);
            onDecided(data);
        } catch (error) {
            const reasons = error.response?.data;
            setIsSaving(false);
            if (error.response?.status === 401) onLogout();
            else if (reasons?.detail) {
                setProblem(reasons.detail);
                onOutdated();
            } else setProblem(reasons?.message ? [].concat(reasons.message).join(' ') : 'That was not saved. Please check your connection and try again.');
        }
    };

    return (
        <li className="trip-section suggestion" id={`suggestion-${suggestion.id}`} tabIndex={-1}>
            <h2><Lamp status={suggestion.urgent ? 'expired' : 'expires_soon'} /><span>{suggestion.title}{suggestion.urgent && <span className="screen-reader"> (urgent)</span>}</span></h2>
            <p>{suggestion.reason}</p>
            {offer.regular && <p className="trip-note">{[`Pickup ${offer.regular.pickup_time.slice(11, 16)}, drop-off ${formatDate(offer.regular.drop_off_time.slice(0, 10))} ${offer.regular.drop_off_time.slice(11, 16)}, local times`, offer.regular.client, offer.regular.cargo].filter(Boolean).join(' | ')}</p>}
            {offer.next && <p className="offer">{offer.regular ? 'Give it to' : 'Ask'} <strong>{offer.next.driver.name}</strong> {offer.regular ? 'with' : 'to take it with'} <strong>{offer.next.truck.name}</strong></p>}
            {offer.truck && <p className="offer"><strong>{offer.truck.from}</strong> is replaced by <strong>{offer.truck.to}</strong></p>}
            {offer.figure && <p className="offer"><strong>{offer.figure.from}</strong> is replaced by <strong>{offer.figure.to}</strong>, from your records</p>}
            {offer.invoice && <InvoiceOffer invoice={offer.invoice} />}
            {hasWords(action) && (
                <div className="profile-form fuel-form">
                    <div className="wide-box">
                        <label htmlFor={box}>{action === 'reply' ? 'Answer, which you can change' : 'Message, which you can change'}</label>
                        <textarea id={box} rows="9" maxLength={2000} value={message} onChange={(e) => setEdited(e.target.value)} />
                        <To contact={offer.contact} />
                    </div>
                </div>
            )}
            <div className="form-buttons">
                <button className={action === 'check' ? 'plain-button' : 'profile-save'} type="button" disabled={isSaving || (hasWords(action) && !message.trim())} onClick={() => decide('approve')}>{approveNames[action]}</button>
                <button className="plain-button" type="button" disabled={isSaving} onClick={() => decide('dismiss')}>{offer.regular ? 'Skip this day' : 'Dismiss'}</button>
                {suggestion.link && <Link className="back-link" to={suggestion.link}>{offer.regular ? 'Change it first' : offer.repeat ? 'Set it up' : 'Open the record'}</Link>}
            </div>
            <p role="alert" className="after-form">{problem}</p>
        </li>
    );
}

function Decided({ suggestion }) {
    const isMessage = hasWords(suggestion.action) && suggestion.status === 'approved';
    return (
        <section className="trip-section just-decided" role="status">
            <h2><Lamp status="valid" /><span>{suggestion.title}</span></h2>
            <p>{suggestion.status === 'dismissed' ? suggestion.result || 'Dismissed. It will not be suggested again.' : suggestion.result}</p>
            {isMessage && <><p>{suggestion.action === 'reply' ? 'The app does not tell them, so you can also send it:' : <><strong>It is not sent yet.</strong> Choose how you want to send it:</>}</p><To contact={suggestion.offer.contact} /><Send suggestion={suggestion} /></>}
            {!isMessage && suggestion.status === 'approved' && suggestion.link && <Link className="back-link" to={suggestion.link}>Open the record</Link>}
        </section>
    );
}

function Today({ onLogout }) {
    const { data, message, reload } = useLive(getAgentToday, onLogout, 'We could not load the agent. Please check your connection.');
    const [decided, setDecided] = useState(null);
    const suggestions = data?.suggestions.filter(({ id }) => id !== decided?.id);
    const handleDecided = (suggestion) => {
        setDecided(suggestion);
        window.scrollTo(0, 0); // where the result is
        reload();
    };
    return (
        <>
            <p role="status">{message}</p>
            {decided && <Decided key={decided.id} suggestion={decided} />}
            {data?.answers && <AskAgent data={data} openFixes={suggestions.map(({ id }) => id)} />}
            {data?.suggestions.length === 0 && <section className="trip-section"><p>Nothing to decide. Trips, papers and deliveries all look fine.</p></section>}
            {suggestions?.length > 0 && (
                <ul className="suggestions">
                    {suggestions.map((suggestion) => (
                        <Suggestion key={suggestion.id} suggestion={suggestion} onDecided={handleDecided} onOutdated={reload} onLogout={onLogout} />
                    ))}
                </ul>
            )}
            {data?.total > data?.suggestions.length && <p className="trip-note">Showing the first {data.suggestions.length} of {data.total}. The rest appear as you decide.</p>}
        </>
    );
}

function History({ onLogout }) {
    const [page, setPage] = useState(1);
    const [data, setData] = useState(null);
    const [failed, setFailed] = useState(false);

    useEffect(() => {
        let isCurrent = true; // ignores a slow answer to a page that is no longer open
        setData(null);
        setFailed(false);
        getAgentHistory(page).then((response) => isCurrent && setData(response.data)).catch((error) => {
            if (error.response?.status === 401) onLogout();
            else if (isCurrent) setFailed(true);
        });
        return () => { isCurrent = false; };
    }, [page, onLogout]);

    let message = '';
    if (failed) message = 'We could not load the history. Please refresh the page to try again.';
    else if (!data) message = 'Loading the history...';
    else if (data.suggestions?.length === 0) message = 'Nothing has been decided yet.';
    return (
        <>
            <p role="status">{message}</p>
            {data?.suggestions?.length > 0 && (
                <section className="trip-section">
                    <ul className="money-list">
                        {data.suggestions.map((one) => (
                            <li key={one.id}>
                                <span>
                                    {one.link ? <Link className="back-link" to={one.link}>{one.title}</Link> : <strong>{one.title}</strong>}
                                    <small>{one.reason}</small>
                                    <small>{[one.result, one.decided_by && `${statusNames[one.status][1]} by ${one.decided_by}`, formatTime(one.decided_at)].filter(Boolean).join(' | ')}</small>
                                    {hasWords(one.action) && one.status === 'approved' && (
                                        <details><summary>See the message</summary><p className="invoice-notes">{one.message}</p><Send suggestion={one} /></details>
                                    )}
                                </span>
                                <span className={`chip ${statusNames[one.status][0]}`}>{statusNames[one.status][1]}</span>
                            </li>
                        ))}
                    </ul>
                </section>
            )}
            {data && (page > 1 || data.more) && (
                <div className="list-choice">
                    <button type="button" className="plain-button" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous page</button>
                    <button type="button" className="plain-button" disabled={!data.more} onClick={() => setPage(page + 1)}>Next page</button>
                </div>
            )}
        </>
    );
}

// The Operations Agent (see agent.py). It prepares, and people decide.
function AgentPage({ onLogout }) {
    const [show, setShow] = useState('open');
    return (
        <div className="trips-page">
            <header className="page-head">
                <div>
                    <h1 className="info-title">Operations agent</h1>
                    <p>Ask it about your day. It also finds problems and prepares the fix, and nothing happens until you approve it.</p>
                </div>
            </header>
            <div className="list-choice" role="group" aria-label="What to show">
                {[['open', 'Today'], ['history', 'History']].map(([value, label]) => (
                    <button key={value} type="button" className="plain-button" aria-pressed={show === value} onClick={() => setShow(value)}>{label}</button>
                ))}
            </div>
            {show === 'open' ? <Today onLogout={onLogout} /> : <History onLogout={onLogout} />}
            <p className="trip-note">The agent follows fixed rules and your own records. It checks each time this page or the control room is open.</p>
        </div>
    );
}

// The most urgent ones, on the control room
export function AgentPanel({ onLogout }) {
    const { data } = useLive(getAgent, onLogout, '');
    if (!data?.suggestions?.length) return null;
    return (
        <section className="trip-section needs-you">
            <div className="record-title">
                <h2>Needs you today ({data.total})</h2>
                <Link className="back-link" to="/agent">See all, with the fix ready</Link>
            </div>
            <ul className="slim-list">
                {data.suggestions.slice(0, 4).map((one) => (
                    <li key={one.id}><Link to={`/agent#suggestion-${one.id}`}><span><strong>{one.title}</strong><small>{one.reason}</small></span><span className={`chip ${one.urgent ? 'late' : ''}`}>{one.urgent ? 'Urgent' : 'When you can'}</span></Link></li>
                ))}
            </ul>
        </section>
    );
}

export default AgentPage;
