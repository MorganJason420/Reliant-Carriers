import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import '../components.css';
import { getStatement, switchStatementLink } from '../api';
import { formatDate, formatMoney, formatMonth, formatTime } from '../tripText';
import { LinkBox, SendButtons } from './SendButtons';
import Statement from './Statement';

const statementLink = (code) => `${window.location.origin}/statement#${code}`;

function letter(statement) {
    const owed = statement.currencies.filter((one) => Number(one.owed_today)).map((one) => formatMoney(one.owed_today, one.currency)).join(' and ');
    return `Hello ${statement.contact_person || statement.client},\n\nHere is your statement for ${formatMonth(statement.month)}${statement.is_so_far ? ' so far' : ''}, with every invoice and its proof of delivery:\n${statementLink(statement.link.code)}\n\n${owed ? `Still to be paid today: ${owed}.` : 'Nothing is left to be paid. Thank you.'}\n\nIf something does not match your records, please tell us.\n\nThank you,\n${statement.company}`;
}

function StatementPage({ onLogout }) {
    const { clientId, month } = useParams();
    const [statement, setStatement] = useState(null);
    const [message, setMessage] = useState('Loading the statement...');
    const [isSaving, setIsSaving] = useState(false);

    useEffect(() => {
        let isCurrent = true;
        setStatement(null);
        getStatement(clientId, month).then(({ data }) => {
            if (!isCurrent) return;
            setStatement(data);
            setMessage('');
        }).catch((error) => {
            if (error.response?.status === 401) onLogout();
            else if (isCurrent) setMessage(error.response?.status === 404 ? 'We could not find this statement.' : 'We could not load this statement. Please refresh the page to try again.');
        });
        return () => { isCurrent = false; };
    }, [clientId, month, onLogout]);

    const switchLink = async (isOn) => {
        if (!isOn && !window.confirm('Switch this link off? Anyone who has it can no longer open the statement.')) return;
        setMessage('');
        setIsSaving(true);
        try {
            const { data } = await switchStatementLink(clientId, month, isOn);
            setStatement(data);
            setMessage(isOn ? 'The link is ready. The app has not sent it: choose how you want to send it.' : 'The link is off. The old one no longer works.');
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage(error.response?.data?.detail || 'That did not work. Please try again.');
        } finally {
            setIsSaving(false);
        }
    };

    const link = statement?.link;
    const missing = statement?.not_billed.length || 0;
    return (
        <div className="trips-page">
            <Link className="back-link no-print" to={`/statements?month=${month}`}>Back to statements</Link>
            {!statement && <h1 className="info-title">STATEMENT</h1>}
            {statement && (
                <div className="statement-bar no-print">
                    {!link && <button className="profile-save" type="button" disabled={isSaving || !statement.currencies.length} onClick={() => switchLink(true)}>Create a private link</button>}
                    <button className="plain-button" type="button" onClick={() => window.print()}>Print or save as PDF</button>
                </div>
            )}
            <p role="status" className="after-form no-print">{message}</p>
            {link && (
                <section className="trip-section no-print">
                    <h2>SEND IT TO {statement.client.toUpperCase()}</h2>
                    <LinkBox id="statement-link" label={`Private link. It works until ${formatDate(link.works_until)}.`} link={statementLink(link.code)} />
                    <SendButtons contact={statement.contact} subject={`Statement for ${formatMonth(statement.month)} from ${statement.company}`} message={letter(statement)} />
                    <p className="trip-note">{link.opened_at ? `First opened on ${formatTime(link.opened_at)}, by the client or by you.` : 'Nobody has opened it yet.'} The link always shows the invoices as they are now.</p>
                    <button className="plain-button" type="button" disabled={isSaving} onClick={() => switchLink(false)}>Switch the link off</button>
                </section>
            )}
            {missing > 0 && (
                <section className="trip-section no-print">
                    <h2>{missing === 1 ? '1 DELIVERED TRIP HAS' : `${missing} DELIVERED TRIPS HAVE`} NO INVOICE</h2>
                    <p>Only you see this. Make the invoice first if you want it on a statement. It goes on the month the invoice is made in.</p>
                    <ul className="money-list">
                        {statement.not_billed.map((trip) => (
                            <li key={trip.id}><span><Link className="back-link" to={`/trips/${trip.id}`}>{trip.pickup || 'Pickup'} to {trip.drop_off || 'drop-off'}</Link><small>Planned drop-off {formatTime(trip.drop_off_time)}</small></span></li>
                        ))}
                    </ul>
                </section>
            )}
            {statement && <Statement statement={statement} isOwner />}
        </div>
    );
}

export default StatementPage;
