import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import '../components.css';
import { changeInvoice, getInvoice } from '../api';
import { formatMinutes } from '../dutyTime';
import { formatDate, formatMoney } from '../tripText';
import InvoiceShare from './InvoiceShare';

const statusNames = { unpaid: ['', 'Not paid'], overdue: ['late', 'Overdue'], paid: ['completed', 'Paid'], cancelled: ['', 'Cancelled'] };

export const InvoiceStatus = ({ status }) => <span className={`chip ${statusNames[status][0]}`}>{statusNames[status][1]}</span>;

export function Invoice({ invoice }) {
    const money = (amount) => formatMoney(amount, invoice.currency);
    return (
        <article className="trip-section report invoice">
            <header>
                <p>{invoice.company}</p>
                <h1>Invoice {invoice.name}</h1>
                {invoice.status === 'cancelled' && <p><strong>This invoice was cancelled. Please do not pay it.</strong></p>}
                {invoice.paid_on && <p><strong>Paid on {formatDate(invoice.paid_on)}</strong></p>}
            </header>
            <dl className="trip-facts">
                <div><dt>Bill to</dt><dd>{invoice.client_name}</dd>{invoice.client_contact && <dd>{invoice.client_contact}</dd>}{invoice.client_email && <dd>{invoice.client_email}</dd>}</div>
                <div><dt>Date</dt><dd>{formatDate(invoice.issued_on)}</dd></div>
                <div><dt>Pay before</dt><dd>{formatDate(invoice.due_on)}</dd></div>
            </dl>
            <div className="table-scroll">
                <table>
                    <thead><tr><th scope="col">For</th><th scope="col" className="amount">Amount</th></tr></thead>
                    <tbody>
                        <tr><td>{invoice.description}</td><td className="amount">{money(invoice.price)}</td></tr>
                        {invoice.waiting_minutes > 0 && (
                            <tr><td>Waiting over the free time: {formatMinutes(invoice.waiting_minutes)} at {money(invoice.waiting_rate)} an hour</td><td className="amount">{money(invoice.waiting_fee)}</td></tr>
                        )}
                        {Number(invoice.fuel_surcharge) !== 0 && <tr><td>{invoice.fuel_note}</td><td className="amount">{money(invoice.fuel_surcharge)}</td></tr>}
                    </tbody>
                    <tfoot>
                        <tr><th scope="row">Before tax</th><td className="amount">{money(invoice.subtotal)}</td></tr>
                        <tr><th scope="row">Tax ({Number(invoice.tax_percent)}%)</th><td className="amount">{money(invoice.tax)}</td></tr>
                        <tr className="invoice-total"><th scope="row">Total to pay</th><td className="amount">{money(invoice.total)}</td></tr>
                    </tfoot>
                </table>
            </div>
            {invoice.notes && <><h2>How to pay</h2><p className="invoice-notes">{invoice.notes}</p></>}
        </article>
    );
}

const today = () => { // here, not in UTC
    const now = new Date();
    return new Date(now - now.getTimezoneOffset() * 60 * 1000).toISOString().slice(0, 10);
};

function InvoicePage({ onLogout }) {
    const { invoiceId } = useParams();
    const [invoice, setInvoice] = useState(null);
    const [message, setMessage] = useState('Loading the invoice...');
    const [isSaving, setIsSaving] = useState(false);
    const [paidOn, setPaidOn] = useState(today);

    useEffect(() => {
        getInvoice(invoiceId).then(({ data }) => {
            setInvoice(data);
            setMessage('');
        }).catch((error) => {
            if (error.response?.status === 401) onLogout();
            else setMessage(error.response?.status === 404 ? 'We could not find this invoice.' : 'We could not load this invoice. Please refresh the page to try again.');
        });
    }, [invoiceId, onLogout]);

    const change = async (action, done, details) => {
        setIsSaving(true);
        try {
            const { data } = await changeInvoice(invoiceId, action, details);
            setInvoice(data);
            setMessage(done);
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage(error.response?.data?.detail || error.response?.data?.paid_on || 'That did not work. Please try again.');
        } finally {
            setIsSaving(false);
        }
    };
    const handleCancel = () => {
        if (window.confirm(`Cancel ${invoice.name}? This can't be undone. You can then make a new invoice for the trip.`)) change('cancel', 'The invoice has been cancelled.');
    };
    const isUnpaid = invoice?.status === 'unpaid' || invoice?.status === 'overdue';

    return (
        <div className="trips-page">
            <div className="no-print">
                <div className="record-title">
                    <Link className="back-link" to="/invoices">Back to invoices</Link>
                    {invoice && <InvoiceStatus status={invoice.status} />}
                </div>
                {invoice && (
                    <div className="list-choice">
                        <button className="profile-save" type="button" onClick={() => window.print()}>Print or save as PDF</button>
                        {invoice.status === 'paid' && <button className="plain-button" type="button" disabled={isSaving} onClick={() => change('unpaid', 'Marked as not paid.')}>Mark as not paid</button>}
                        <Link className="plain-button button-link" to={`/trips/${invoice.trip}`}>Open the trip</Link>
                        {invoice.waiting_minutes > 0 && <Link className="plain-button button-link" to={`/trips/${invoice.trip}/report`}>Waiting-time report</Link>}
                        {isUnpaid && <button className="plain-button" type="button" disabled={isSaving} onClick={handleCancel}>Cancel this invoice</button>}
                    </div>
                )}
                {isUnpaid && (
                    <form className="paid-form" onSubmit={(e) => { e.preventDefault(); change('paid', 'Marked as paid.', { paid_on: paidOn }); }}>
                        <label htmlFor="paid-on">The money came on</label>
                        <input id="paid-on" type="date" required min={invoice.issued_on} max={today()} value={paidOn} onChange={(e) => setPaidOn(e.target.value)} />
                        <button className="plain-button" type="submit" disabled={isSaving}>Mark as paid</button>
                    </form>
                )}
                <p role="status" className="after-form">{message}</p>
            </div>
            {invoice && <Invoice invoice={invoice} />}
            {invoice && <InvoiceShare invoice={invoice} onLogout={onLogout} />}
            <p className="trip-note no-print">This is an ordinary invoice. It is not sent to a tax authority, so register it there too if your country asks for that.</p>
        </div>
    );
}

export default InvoicePage;
