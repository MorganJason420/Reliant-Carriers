import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import '../components.css';
import { getStatements } from '../api';
import { formatMoney, formatMonth } from '../tripText';

const add = (currencies, name) => currencies.filter((one) => Number(one[name])).map((one) => formatMoney(one[name], one.currency)).join(' + ');

function Row({ line, month }) {
    const { currencies, link } = line;
    const late = add(currencies, 'overdue');
    const facts = [add(currencies, 'invoiced') && `New: ${add(currencies, 'invoiced')}`, add(currencies, 'paid') && `Paid: ${add(currencies, 'paid')}`, link && (link.opened_at ? 'Link opened' : 'Link made, not opened yet')];
    return (
        <li>
            <Link to={`/statements/${line.id}/${month}`}>
                <span><strong>{line.client}</strong><small>{facts.filter(Boolean).join(' | ') || 'No new invoices and no payments'}</small></span>
                <span className="amount"><strong>{add(currencies, 'closing') || 'Nothing owed'}</strong>{late && <small className="loss">{late} overdue</small>}</span>
            </Link>
        </li>
    );
}

// Every client with something to show in one month (see statements.py). Only for owners.
function StatementsPage({ onLogout }) {
    const [params, setParams] = useSearchParams();
    const wanted = params.get('month') || '';
    const [data, setData] = useState(null);
    const [failed, setFailed] = useState(false);

    useEffect(() => {
        let isCurrent = true; // ignores a slow answer to a month that is no longer chosen
        setFailed(false);
        getStatements(wanted).then((response) => isCurrent && setData(response.data)).catch((error) => {
            if (error.response?.status === 401) onLogout();
            else if (isCurrent) {
                setData(null);
                setFailed(true);
            }
        });
        return () => { isCurrent = false; };
    }, [wanted, onLogout]);

    let message = '';
    if (failed) message = 'We could not load the statements. Please refresh the page to try again.';
    else if (!data) message = 'Loading statements...';
    else if (data.clients.length === 0) message = 'No client had invoices or payments in this month, and nobody owed you anything.';
    const months = data && (data.months.includes(data.month) ? data.months : [data.month, ...data.months]);

    return (
        <div className="trips-page">
            <Link className="back-link" to="/invoices">Back to invoices</Link>
            <header className="page-head">
                <div>
                    <h1 className="info-title">Client statements</h1>
                    <p>One page for each client and month: what they owed, what is new, what they paid, and the proof.</p>
                </div>
                {data && (
                    <div className="month-choice">
                        <label htmlFor="statement-month">Month</label>
                        <select id="statement-month" value={data.month} onChange={(e) => setParams({ month: e.target.value })}>
                            {months.map((month) => <option key={month} value={month}>{formatMonth(month)}</option>)}
                        </select>
                    </div>
                )}
            </header>
            <p role="status">{message}</p>
            {data?.clients.length > 0 && (
                <section className="trip-section slim">
                    <h2>{data.is_so_far ? 'Owed now' : 'Owed at the end of the month'}</h2>
                    <ul className="slim-list">{data.clients.map((line) => <Row key={line.id} line={line} month={data.month} />)}</ul>
                </section>
            )}
            {data?.without_client > 0 && <p className="trip-note">{data.without_client} {data.without_client === 1 ? 'invoice is' : 'invoices are'} for a client you removed, so {data.without_client === 1 ? 'it is' : 'they are'} not on any statement.</p>}
            {data && <p className="trip-note">In the first days of a new month, the agent prepares a message for each client with last month&apos;s statement. You approve it and send it yourself.</p>}
        </div>
    );
}

export default StatementsPage;
