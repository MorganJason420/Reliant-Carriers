import { useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';
import '../components.css';
import { answerBill, openBill } from '../api';
import BillAnswers from './BillAnswers';
import BillProof from './BillProof';
import FormBox from './FormBox';
import { Invoice, InvoiceStatus } from './InvoicePage';

function Answer({ bill, code, onAnswered }) {
    const last = bill.answers[bill.answers.length - 1];
    const isAsking = last?.kind === 'wrong' && !last.closed_at;
    const hasAgreed = last?.kind === 'right';
    const [isWrong, setIsWrong] = useState(false);
    const [details, setDetails] = useState({ name: '', about: '', note: '' });
    const [errors, setErrors] = useState({});
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);
    const box = (name) => ({
        id: `bill-${name}`, value: details[name], error: errors[name], required: true,
        onChange: (value) => setDetails((now) => ({ ...now, [name]: value })),
    });

    const handleSubmit = async (e) => {
        e.preventDefault();
        setErrors({});
        setMessage('');
        setIsSaving(true);
        try {
            const { data } = await answerBill({ code, kind: isWrong ? 'wrong' : 'right', ...(isWrong ? details : { name: details.name }) });
            setMessage(isWrong ? `Sent. ${bill.invoice.company} will see it, and the answer will show on this page.` : `Thank you. ${bill.invoice.company} can see that you agree.`);
            setIsWrong(false);
            setDetails((now) => ({ ...now, about: '', note: '' }));
            onAnswered(data);
        } catch (error) {
            const reasons = error.response?.data;
            if (error.response?.status === 400 && !reasons?.detail) setErrors(reasons);
            else setMessage(reasons?.detail || 'That was not sent. Please check your connection and try again.');
        } finally {
            setIsSaving(false);
        }
    };

    return (
        <section className="trip-section no-print">
            <h2>IS THIS INVOICE RIGHT?</h2>
            {bill.answers.length > 0 && <BillAnswers answers={bill.answers} company={bill.invoice.company} />}
            {bill.can_answer && (!hasAgreed || isWrong) && (
                <form className="bill-answer" onSubmit={handleSubmit}>
                    {isAsking ? <p>Your question is waiting for an answer. If you agree after all, you can say so here.</p> : (
                        <div className="list-choice" role="group" aria-label="Is this invoice right?">
                            <button type="button" className="plain-button" aria-pressed={!isWrong} onClick={() => setIsWrong(false)}>It looks right</button>
                            <button type="button" className="plain-button" aria-pressed={isWrong} onClick={() => setIsWrong(true)}>Something is wrong</button>
                        </div>
                    )}
                    <div className="profile-form fuel-form">
                        <FormBox label="Your name" maxLength={100} autoComplete="name" {...box('name')} />
                        {isWrong && (
                            <>
                                <FormBox label="What is it about?" type="select" options={bill.about} {...box('about')} />
                                <FormBox label="What is wrong?" type="textarea" rows="4" maxLength={1000} isWide {...box('note')} />
                            </>
                        )}
                    </div>
                    {!isWrong && <p className="trip-note">This only tells the company that you agree. It does not pay the invoice.</p>}
                    <button className="profile-save" type="submit" disabled={isSaving}>{isSaving ? 'Sending...' : isWrong ? 'Send your question' : 'Yes, it looks right'}</button>
                </form>
            )}
            {bill.can_answer && hasAgreed && !isWrong && <button type="button" className="plain-button" onClick={() => setIsWrong(true)}>I found something wrong</button>}
            <p role="status" className="after-form">{message}</p>
        </section>
    );
}

// /bill#code, for a client without an account. The code is after the # so it never reaches a web server's log.
function BillPage() {
    const code = useLocation().hash.slice(1);
    const [bill, setBill] = useState(null);
    const [message, setMessage] = useState('Loading your invoice...');

    useEffect(() => {
        let isCurrent = true;
        setBill(null);
        openBill(code).then(({ data }) => {
            if (!isCurrent) return;
            setBill(data);
            setMessage('');
        }).catch((error) => isCurrent && setMessage(error.response?.data?.detail || 'We could not load this invoice. Please refresh the page to try again.'));
        return () => { isCurrent = false; };
    }, [code]);

    return (
        <div className="trips-page">
            {!bill && <h1 className="info-title">YOUR INVOICE</h1>}
            <p role="status" className="no-print">{message}</p>
            {bill && (
                <>
                    <div className="record-title no-print">
                        <button className="profile-save" type="button" onClick={() => window.print()}>Print or save as PDF</button>
                        <InvoiceStatus status={bill.invoice.status} />
                    </div>
                    <Invoice invoice={bill.invoice} />
                    <BillProof bill={bill} />
                    {(bill.can_answer || bill.answers.length > 0) && <Answer bill={bill} code={code} onAnswered={setBill} />}
                    <p className="trip-note no-print">You can&apos;t pay on this page. If the way to pay ever changes, call the company on a number you already know before you send money. Only share this link with people who may see this invoice.</p>
                </>
            )}
        </div>
    );
}

export default BillPage;
