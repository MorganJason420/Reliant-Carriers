import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { getInvoices } from '../api';
import { formatDate, formatMoney } from '../tripText';
import { InvoiceStatus } from './InvoicePage';

const said = { right: 'The client says it looks right', question: 'The client has a question', answered: 'You answered their question' };
const lists = [['unpaid', 'To be paid'], ['paid', 'Paid'], ['cancelled', 'Cancelled']];
const none = {
    unpaid: 'Nobody owes you anything. Make an invoice from the page of a delivered trip.',
    paid: 'No invoices have been paid yet.', cancelled: 'No invoices were cancelled.',
};

function InvoicesPage({ onLogout }) {
    const [show, setShow] = useState('unpaid');
    const [page, setPage] = useState(1);
    const [data, setData] = useState(null);
    const [failed, setFailed] = useState(false);

    useEffect(() => {
        let isCurrent = true; // ignores a slow answer to a list that is no longer chosen
        setData(null);
        setFailed(false);
        getInvoices(show, page).then((response) => isCurrent && setData(response.data)).catch((error) => {
            if (error.response?.status === 401) onLogout();
            else if (isCurrent) setFailed(true);
        });
        return () => { isCurrent = false; };
    }, [show, page, onLogout]);

    let message = '';
    if (failed) message = 'We could not load your invoices. Please refresh the page to try again.';
    else if (!data) message = 'Loading invoices...';
    else if (data.invoices?.length === 0) message = none[show];

    return (
        <div className="trips-page">
            <header className="page-head">
                <h1 className="info-title">Invoices</h1>
                <div className="list-choice">
                    <Link className="plain-button button-link" to="/statements">Client statements</Link>
                    <Link className="plain-button button-link" to="/money">See profit</Link>
                </div>
            </header>
            <div className="list-choice" role="group" aria-label="Which invoices to show">
                {lists.map(([value, label]) => (
                    <button key={value} type="button" className="plain-button" aria-pressed={show === value} onClick={() => { setShow(value); setPage(1); }}>{label}</button>
                ))}
            </div>
            <p role="status">{message}</p>
            {data?.invoices?.length > 0 && (
                <section className="trip-section">
                    <ul className="money-list">
                        {data.invoices.map((invoice) => (
                            <li key={invoice.id}>
                                <span>
                                    <Link className="back-link" to={`/invoices/${invoice.id}`}>{invoice.name}, {invoice.client_name}</Link>
                                    <small>{invoice.paid_on ? `Paid on ${formatDate(invoice.paid_on)}` : `Due ${formatDate(invoice.due_on)}`}{said[invoice.said] && `. ${said[invoice.said]}`}</small>
                                </span>
                                <strong>{formatMoney(invoice.total, invoice.currency)}</strong>
                                <InvoiceStatus status={invoice.status} />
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
        </div>
    );
}

export default InvoicesPage;
