import { formatMinutes } from './dutyTime';

// Wording for the scorecards in sites.py
export const levels = {
    quick: ['completed', 'Usually quick'], mixed: ['planned', 'Sometimes slow'], slow: ['late', 'Often slow'], new: ['', 'Too few visits to say'],
};
export const questions = [
    ['is_safe', 'Did you feel safe?', 'Drivers felt safe'],
    ['has_parking', 'Was there room to park a truck?', 'Room to park'],
    ['has_toilet', 'Was there a toilet you could use?', 'Toilet for drivers'],
    ['is_respectful', 'Were you treated with respect?', 'Treated with respect'],
];

// One sentence about the waiting, honest about how little may be known
export function usualWait({ known, usual_minutes: usual, level }) {
    if (known === 0) return 'No timed visits yet';
    if (level === 'new') return `Waited ${formatMinutes(usual)} on ${known === 1 ? 'the only timed visit' : `${known} timed visits`}`;
    return `Trucks usually wait ${formatMinutes(usual)}`;
}
