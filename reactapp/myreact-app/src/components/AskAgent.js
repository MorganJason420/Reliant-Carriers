import { useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Lamp } from './TruckParts';

const GOOD = ['trucks', 'drivers']; // here a high number is not a warning

const showFix = (id) => {
    const fix = document.getElementById(`suggestion-${id}`);
    fix?.scrollIntoView?.({ behavior: 'smooth', block: 'start' });
    fix?.focus({ preventScroll: true });
};

// Django only sends a number for a fix that is in the list below, but someone may have just decided it
function Answer({ answer, openFixes }) {
    const { question, text, rows, more, note } = answer;
    return (
        <>
            <h3>{question}</h3>
            <p>{text}</p>
            {rows.length > 0 && (
                <ul className="lamp-list ask-rows">
                    {rows.map((row) => (
                        <li key={`${row.link} ${row.name} ${row.fix}`}>
                            <Lamp status={row.status || undefined} />
                            <span>
                                {row.link ? <Link className="back-link" to={row.link}>{row.name}</Link> : row.name}
                                <small>{row.text}</small>
                            </span>
                            {openFixes.includes(row.fix) && <span><button type="button" className="plain-button" aria-label={`See the fix for ${row.name}`} onClick={() => showFix(row.fix)}>See the fix</button></span>}
                        </li>
                    ))}
                </ul>
            )}
            {more > 0 && <p className="trip-note">And {more} more.</p>}
            {note && <p className="trip-note">{note}</p>}
        </>
    );
}

// The day in short, and the questions an office asks most (see ask.py)
function AskAgent({ data, openFixes }) {
    const { briefing, answers, checked_at: checkedAt } = data;
    const [asked, setAsked] = useState(answers[0].key);
    const box = useRef(null);
    const answer = answers.find(({ key }) => key === asked) || answers[0];
    const ask = (key) => {
        setAsked(key);
        // On a phone the answer can be below the screen
        setTimeout(() => box.current?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' }));
    };
    return (
        <section className="trip-section ask-agent">
            <h2>YOUR DAY</h2>
            <p className="ask-briefing">{briefing}</p>
            <div className="ask-questions" role="group" aria-label="Ask the agent">
                {answers.map(({ key, question, count }) => (
                    <button key={key} type="button" aria-pressed={key === answer.key} className={count > 0 && !GOOD.includes(key) ? 'alert' : ''} onClick={() => ask(key)}>
                        <strong>{count}</strong> <span>{question}</span>
                    </button>
                ))}
            </div>
            <div className="ask-answer" ref={box} aria-live="polite"><Answer answer={answer} openFixes={openFixes} /></div>
            <p className="trip-note">Answered from your own records at {new Date(checkedAt).toLocaleTimeString(undefined, { timeStyle: 'short' })}. If something was not recorded, the agent can't know it.</p>
        </section>
    );
}

export default AskAgent;
