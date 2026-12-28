import { useEffect, useState } from 'react';
import { getInvoiceLink, replyToClient, switchInvoiceLink } from '../api';
import { formatDate, formatMoney, formatTime } from '../tripText';
import BillAnswers from './BillAnswers';
import { LinkBox, SendButtons } from './SendButtons';

const billLink = (code) => `${window.location.origin}/bill#${code}`;

function Reply({ onReply, isSaving }) {
    const [reply, setReply] = useState('');
    return (
        <form className="bill-answer" onSubmit={(e) => { e.preventDefault(); onReply(reply); }}>
            <label htmlFor="bill-reply">Your answer</label>
            <textarea id="bill-reply" rows="4" maxLength={2000} required value={reply} onChange={(e) => setReply(e.target.value)} />
            <button className="profile-save" type="submit" disabled={isSaving || !reply.trim()}>Send this answer</button>
        </form>
    );
}

// The private link for one invoice, and what the client said about it (see bills.py). Only for owners.
function InvoiceShare({ invoice, onLogout }) {
    const [data, setData] = useState(null);
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);

    useEffect(() => {
        getInvoiceLink(invoice.id).then((response) => setData(response.data)).catch((error) => {
            if (error.response?.status === 401) onLogout();
            else setMessage('We could not load the client link. Please refresh the page to try again.');
        });
    }, [invoice.id, onLogout]);

    const change = async (send, done) => {
        setMessage('');
        setIsSaving(true);
        try {
            const response = await send();
            setData(response.data);
            setMessage(done);
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage(error.response?.data?.detail || 'That did not work. Please try again.');
        } finally {
            setIsSaving(false);
        }
    };
    const stop = () => {
        if (window.confirm('Switch this link off? Anyone who has it can no longer open the invoice.')) change(() => switchInvoiceLink(invoice.id, false), 'The link is off. The old one no longer works.');
    };
    if (!data) return <p role="status" className="no-print">{message}</p>;

    const { code, answers } = data;
    const isOpen = invoice.status === 'unpaid' || invoice.status === 'overdue';
    return (
        <section className="trip-section no-print">
            <h2>SEND IT TO THE CLIENT</h2>
            <p>With a private link, your client sees this invoice, who signed for the goods and how long the truck waited. They can say it is right, or what is wrong, without an account.</p>
            {!data.has_signature && <p className="trip-note">{data.has_delivery ? 'This delivery has no signature, and the client will see that.' : 'No delivery was recorded for this trip, so the client will see no proof of it.'}</p>}
            {code && (
                <>
                    <LinkBox id="bill-link" label="Private link. It works until 30 days after the invoice is paid or cancelled." link={billLink(code)} />
                    <SendButtons
                        contact={data.contact} subject={`Invoice ${invoice.name} from ${invoice.company}`}
                        message={`Hello ${invoice.client_contact || invoice.client_name},\n\nHere is invoice ${invoice.name} for ${formatMoney(invoice.total, invoice.currency)}, to be paid before ${formatDate(invoice.due_on)}, with the proof of delivery:\n${billLink(code)}\n\nIf something is not right, you can tell us on that page.\n\nThank you,\n${invoice.company}`}
                    />
                    <p className="trip-note">{data.opened_at ? `First opened on ${formatTime(data.opened_at)}, by the client or by you.` : 'Nobody has opened it yet.'}</p>
                    <button className="plain-button" type="button" disabled={isSaving} onClick={stop}>Switch the link off</button>
                </>
            )}
            {!code && isOpen && <button className="profile-save" type="button" disabled={isSaving} onClick={() => change(() => switchInvoiceLink(invoice.id, true), '')}>Create a private link</button>}
            {answers.length > 0 && (
                <>
                    <h3 className="bill-said">What the client said</h3>
                    <BillAnswers answers={answers} company={invoice.company}>
                        {(one) => isOpen && <Reply isSaving={isSaving} onReply={(reply) => change(() => replyToClient(invoice.id, one.id, reply), 'Your answer is on the client\'s page. Let them know, because the app does not send messages.')} />}
                    </BillAnswers>
                    <p className="trip-note">Names are typed by whoever has the link. If the client is right, cancel this invoice and make a new one.</p>
                </>
            )}
            <p role="status" className="after-form">{message}</p>
        </section>
    );
}

export default InvoiceShare;
