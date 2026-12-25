import { useEffect, useState } from 'react';
import { findTowns } from '../api';

const WAIT = 300; // milliseconds after the last key, so we don't search on every letter

// Search for a town and choose it from the list. onChoose gets { id, name },
// null while something is typed but not chosen, or undefined when the box is empty.
// current is the name of the place already saved on this trip, if there is one.
// initial is a town that is already chosen, and search asks Django for towns.
function TownPicker({ id, label, current, initial, search = findTowns, error, onChoose }) {
    const [typed, setTyped] = useState(initial?.name || '');
    const [chosen, setChosen] = useState(initial?.id ? initial : null);
    const [towns, setTowns] = useState(null);
    const [failed, setFailed] = useState(false);

    useEffect(() => {
        setTowns(null);
        setFailed(false);
        if (chosen || typed.trim().length < 2) return undefined;
        let isCurrent = true; // ignores answers to an older search
        const timer = setTimeout(() => {
            search(typed.trim())
                .then((response) => isCurrent && setTowns(response.data))
                .catch(() => isCurrent && setFailed(true));
        }, WAIT);
        return () => {
            isCurrent = false;
            clearTimeout(timer);
        };
    }, [typed, chosen, search]);

    const handleType = (e) => {
        setTyped(e.target.value);
        setChosen(null);
        onChoose(e.target.value.trim() ? null : undefined);
    };
    const handleChoose = (town) => {
        setTyped(town.name);
        setChosen(town);
        onChoose(town);
    };

    let hint = '';
    if (failed) hint = 'We could not search for towns. Please try again.';
    else if (towns?.length === 0) hint = 'No town starts with that. Please check the spelling.';
    else if (!chosen && typed) hint = 'Choose a town from the list.';
    else if (!chosen && current) hint = `Now: ${current}. Leave empty to keep it.`;

    return (
        <div className="town-picker">
            <label htmlFor={id}>{label}</label>
            <input
                id={id} type="text" autoComplete="off" placeholder="Start typing a town" value={typed} onChange={handleType}
                required={!current} aria-invalid={Boolean(error)} aria-describedby={`${id}-hint`}
            />
            {towns?.length > 0 && (
                <ul aria-label={`Towns for ${label}`}>
                    {towns.map((town) => (
                        <li key={town.id}><button type="button" onClick={() => handleChoose(town)}>{town.name}</button></li>
                    ))}
                </ul>
            )}
            <p id={`${id}-hint`} className={error ? 'field-error' : 'town-hint'} role="status">
                {error ? [].concat(error).join(' ') : hint}
            </p>
        </div>
    );
}

export default TownPicker;
