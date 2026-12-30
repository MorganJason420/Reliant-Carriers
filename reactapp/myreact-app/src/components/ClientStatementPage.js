import { useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';
import '../components.css';
import { openStatement } from '../api';
import Statement from './Statement';

// /statement#code, for a client without an account. The code is after the # so it never reaches a web server's log.
function ClientStatementPage() {
    const code = useLocation().hash.slice(1);
    const [statement, setStatement] = useState(null);
    const [message, setMessage] = useState('Loading your statement...');

    useEffect(() => {
        let isCurrent = true;
        setStatement(null);
        openStatement(code).then(({ data }) => {
            if (!isCurrent) return;
            setStatement(data);
            setMessage('');
        }).catch((error) => isCurrent && setMessage(error.response?.data?.detail || 'We could not load this statement. Please refresh the page to try again.'));
        return () => { isCurrent = false; };
    }, [code]);

    return (
        <div className="trips-page">
            {!statement && <h1 className="info-title">YOUR STATEMENT</h1>}
            <p role="status" className="no-print">{message}</p>
            {statement && (
                <>
                    <button className="profile-save no-print" type="button" onClick={() => window.print()}>Print or save as PDF</button>
                    <Statement statement={statement} />
                    <p className="trip-note no-print">If something does not match your records, contact {statement.company}. You can&apos;t pay on this page. If the way to pay ever changes, call the company on a number you already know before you send money. Only share this link with people who may see these invoices.</p>
                </>
            )}
        </div>
    );
}

export default ClientStatementPage;
