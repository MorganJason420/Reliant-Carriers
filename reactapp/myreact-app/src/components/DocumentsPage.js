import { useCallback, useState } from 'react';
import '../components.css';
import { getDocuments } from '../api';
import { useOutbox } from '../outbox';
import { useLive } from '../useLive';
import { useWhenSent } from '../useSaved';
import { DocumentForm, DocumentList } from './Documents';
import FormBox from './FormBox';
import WaitingList from './WaitingList';

const views = [['all', 'All'], ['soon', 'Running out'], ['truck', 'Trucks'], ['driver', 'Drivers'], ['trip', 'Trips']];

// Every paper someone may see. For drivers: their own, and those of their trips and truck, ready to show at a checkpoint.
function DocumentsPage({ isOffice, onLogout }) {
    const [show, setShow] = useState('all');
    const [typed, setTyped] = useState('');
    const [q, setQ] = useState('');
    const [page, setPage] = useState(1);
    const [isAdding, setIsAdding] = useState(false);
    const [message, setMessage] = useState('');
    const getData = useCallback(() => getDocuments({ show, q, page }), [show, q, page]);
    const { data, message: loading, reload } = useLive(getData, onLogout, 'We could not load your documents. Please check your connection.', true, isOffice ? '' : `documents-${show}`);
    const waiting = useOutbox().filter((item) => item.type === 'document' && !item.problem);
    useWhenSent(waiting.length, false, reload);
    const names = Object.fromEntries(data?.kinds || []);
    const find = (e) => { e.preventDefault(); setQ(typed.trim()); setPage(1); };

    return (
        <div className="trips-page">
            <header className="page-head">
                <div>
                    <h1 className="info-title">DOCUMENTS</h1>
                    <p>{isOffice ? 'Papers of your trips, trucks and drivers. Private, and with a warning before they run out.' : 'Your own papers, and those of your trips and truck, ready to show.'}</p>
                </div>
                {data && !isAdding && <button className="profile-save" type="button" onClick={() => { setIsAdding(true); setMessage(''); }}>Add a document</button>}
            </header>
            {isAdding && data && (
                <section className="trip-section">
                    <h2>ADD A DOCUMENT</h2>
                    <DocumentForm data={data} owners={data.owners} onCancel={() => setIsAdding(false)} onLogout={onLogout} onSaved={(words, isSent) => { setIsAdding(false); setMessage(words); if (isSent) reload(); }} />
                </section>
            )}
            {isOffice && (
                <>
                    <div className="list-choice" role="group" aria-label="Which documents to show">
                        {views.map(([value, label]) => <button key={value} type="button" className="plain-button" aria-pressed={show === value} onClick={() => { setShow(value); setPage(1); }}>{label}{data && ` (${data.counts[value]})`}</button>)}
                    </div>
                    <form className="document-search" role="search" onSubmit={find}>
                        <FormBox id="document-search" label="Find a document" type="search" maxLength={100} placeholder="Truck, driver, trip number or kind" value={typed} onChange={setTyped} />
                        <button className="plain-button" type="submit">Find</button>
                    </form>
                </>
            )}
            <p role="status">{message || loading}</p>
            {data && (
                <section className="trip-section">
                    <h2>{q ? `FOUND FOR "${q}"` : views.find(([value]) => value === show)[1].toUpperCase()}</h2>
                    <WaitingList items={waiting} text={({ kind, name }) => name || names[kind]} />
                    {data.documents.length === 0 && <p>{q ? 'Nothing was found. Try the number of a truck or a trip.' : show === 'soon' ? 'Nothing has run out or runs out in the next 30 days.' : 'No documents yet.'}</p>}
                    <DocumentList documents={data.documents} withOwner canOpenOwner={isOffice} onChanged={reload} onLogout={onLogout} />
                    {(page > 1 || data.more) && (
                        <div className="form-buttons">
                            <button className="plain-button" type="button" disabled={page === 1} onClick={() => setPage(page - 1)}>Newer</button>
                            <button className="plain-button" type="button" disabled={!data.more} onClick={() => setPage(page + 1)}>Older</button>
                        </div>
                    )}
                </section>
            )}
        </div>
    );
}

export default DocumentsPage;
