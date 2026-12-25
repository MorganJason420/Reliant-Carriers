import { useEffect, useState } from 'react';
import { getCountries } from '../api';
import { formatDate } from '../tripText';

const groups = [['driver', 'DRIVER'], ['truck', 'TRUCK'], ['cargo', 'CARGO'], ['own', 'ADDED BY YOUR OFFICE']];
const answers = [['', 'Not checked'], ['ready', 'Ready'], ['missing', 'Missing'], ['not_needed', 'Not needed']];
const answerNames = Object.fromEntries(answers);

// The countries people can choose from. Empty until they are loaded.
export function useCountries() {
    const [countries, setCountries] = useState([]);
    useEffect(() => {
        let isCurrent = true;
        getCountries().then(({ data }) => isCurrent && setCountries(data)).catch(() => {});
        return () => { isCurrent = false; };
    }, []);
    return countries;
}

function Paper({ paper, isBusy, onAnswer }) {
    const { key, name, owner, why, source, url, is_official: isOfficial, is_own: isOwn, runs_out: runsOut, status } = paper;
    const label = owner ? `${name}, ${owner}` : name;
    return (
        <li className={paper.is_open === false && status !== null ? 'done' : undefined}>
            <div>
                <strong>{name}</strong> {owner && <span className="paper-owner">{owner}</span>}
                <p>{why}</p>
                {runsOut && <p className="field-error">Our records say it runs out on {formatDate(runsOut)}, before this trip ends.</p>}
                {!isOwn && (
                    <small>
                        {isOfficial ? 'Source: ' : 'General practice. Ask your clearing agent. '}
                        {url && <a href={url} target="_blank" rel="noreferrer">{source}</a>}
                    </small>
                )}
            </div>
            {onAnswer && (
                <div className="paper-answer">
                    <select aria-label={label} value={status || ''} disabled={isBusy} onChange={(e) => onAnswer(key, e.target.value)}>
                        {answers.filter(([value]) => value || !isOwn).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
                    </select>
                    {isOwn && <button className="link-button" type="button" disabled={isBusy} onClick={() => onAnswer(key, '')} aria-label={`Remove ${name}`}>Remove</button>}
                </div>
            )}
            {!onAnswer && status !== undefined && (
                <span className={`chip ${status === 'ready' && !runsOut ? 'completed' : ''} ${status === 'missing' || runsOut ? 'late' : ''}`}>{answerNames[status || '']}</span>
            )}
        </li>
    );
}

// Papers by who carries them. The ones that only some loads need are folded away until someone answers them.
export function PaperList({ papers, isBusy = false, onAnswer }) {
    return groups.map(([who, title]) => {
        const all = papers.filter((paper) => paper.who === who);
        if (all.length === 0) return null;
        const isFolded = (paper) => paper.depends && !paper.status && !paper.runs_out;
        const show = (list) => <ul className="paper-list">{list.map((paper) => <Paper key={paper.key} paper={paper} isBusy={isBusy} onAnswer={onAnswer} />)}</ul>;
        const folded = all.filter(isFolded);
        return (
            <div key={who} className="paper-group">
                <h3>{title}</h3>
                {show(all.filter((paper) => !isFolded(paper)))}
                {folded.length > 0 && <details><summary>Only for some trips ({folded.length})</summary>{show(folded)}</details>}
            </div>
        );
    });
}

export const PapersNote = ({ data }) => (
    <p className={data.is_well_known ? 'trip-note' : 'border-warning'}>
        {data.is_well_known
            ? 'We read the main rules for this route in official sources. '
            : 'We have not found one official list for this route, so parts of it are general practice. '}
        Checked on {formatDate(data.checked)}. Rules change and borders close, so confirm with your clearing agent before the truck leaves.
    </p>
);

// Changes the countries between the first and the last, which stay as they are
export function RouteEditor({ codes, isBusy, onSave, onCancel }) {
    const countries = useCountries();
    const [middle, setMiddle] = useState(codes.slice(1, -1));
    const nameOf = (code) => countries.find((country) => country.code === code)?.name || code;
    const change = (index, code) => setMiddle(middle.map((old, place) => (place === index ? code : old)));

    return (
        <form className="profile-form route-form" onSubmit={(e) => { e.preventDefault(); onSave([codes[0], ...middle, codes[codes.length - 1]]); }}>
            <p>From {nameOf(codes[0])}, through:</p>
            {middle.map((code, index) => (
                // eslint-disable-next-line react/no-array-index-key
                <div key={index} className="route-stop">
                    <select aria-label={`Country ${index + 1} on the way`} required value={code} onChange={(e) => change(index, e.target.value)}>
                        <option value="">Choose a country</option>
                        {countries.map((country) => <option key={country.code} value={country.code}>{country.name}</option>)}
                    </select>
                    <button className="plain-button" type="button" aria-label={`Remove ${nameOf(code)}`} onClick={() => setMiddle(middle.filter((_, place) => place !== index))}>Remove</button>
                </div>
            ))}
            {middle.length === 0 && <p>No other countries.</p>}
            <p>To {nameOf(codes[codes.length - 1])}.</p>
            <div className="form-buttons">
                {middle.length < 10 && <button className="plain-button" type="button" onClick={() => setMiddle([...middle, ''])}>Add a country</button>}
                <button className="profile-save" type="submit" disabled={isBusy}>Save the route</button>
                <button className="plain-button" type="button" onClick={onCancel}>Cancel</button>
            </div>
        </form>
    );
}
