import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { searchOffice } from '../api';
import { officePages } from '../menu';
import Icon from './Icon';

const WAIT = 250; // milliseconds after the last letter

// One box above every office page. It finds pages by name at once, and records through Django.
function SearchBox({ role, onLogout }) {
    const [words, setWords] = useState('');
    const [found, setFound] = useState(null); // null while waiting for an answer
    const [failed, setFailed] = useState(false);
    const [isOpen, setIsOpen] = useState(false);
    const box = useRef(null);
    const navigate = useNavigate();
    const wanted = words.trim().toLowerCase();

    useEffect(() => {
        setFound(null);
        setFailed(false);
        if (wanted.length < 2) return undefined;
        let isCurrent = true;
        const timer = setTimeout(() => {
            searchOffice(wanted).then(({ data }) => { if (isCurrent) setFound(data); }).catch((error) => {
                if (error.response?.status === 401) onLogout();
                else if (isCurrent) setFailed(true);
            });
        }, WAIT);
        return () => { isCurrent = false; clearTimeout(timer); };
    }, [wanted, onLogout]);

    const pages = wanted.length < 2 ? [] : officePages(role).filter(([, name]) => name.toLowerCase().includes(wanted)).slice(0, 4);
    const results = [...pages.map(([link, name]) => ({ kind: 'Page', name, text: '', link })), ...(found || [])];
    const close = () => { setIsOpen(false); setWords(''); };
    const go = (e) => {
        e.preventDefault();
        if (!results.length) return;
        navigate(results[0].link);
        close();
    };
    return (
        <form
            ref={box} className="search-box" role="search" onSubmit={go} onFocus={() => setIsOpen(true)}
            onBlur={({ relatedTarget }) => { if (!box.current.contains(relatedTarget)) setIsOpen(false); }}
            onKeyDown={({ key }) => { if (key === 'Escape') close(); }}
        >
            <Icon name="search" />
            <input type="search" aria-label="Search trips, trucks, people and pages" placeholder="Search trips, trucks, people" maxLength={60} autoComplete="off" value={words} onChange={(e) => { setWords(e.target.value); setIsOpen(true); }} />
            {isOpen && wanted.length >= 2 && (
                <div className="search-results">
                    {results.length > 0 && (
                        <ul>
                            {results.map((one) => (
                                <li key={`${one.kind}${one.link}${one.name}`}>
                                    <Link to={one.link} onClick={close}><span><strong>{one.name}</strong>{one.text && <small>{one.text}</small>}</span><small>{one.kind}</small></Link>
                                </li>
                            ))}
                        </ul>
                    )}
                    <p role="status">{failed ? 'We could not search your records. Please check your connection.' : !found ? 'Searching...' : results.length === 0 ? 'Nothing found.' : ''}</p>
                </div>
            )}
        </form>
    );
}

export default SearchBox;
