// The four duties, in the order used on ELD charts
export const duties = [
    ['off_duty', 'Off duty'],
    ['sleeper', 'Sleeper berth'],
    ['driving', 'Driving'],
    ['on_duty', 'On duty, not driving'],
];
export const dutyLabel = Object.fromEntries(duties);

const isResting = (change) => change.status === 'off_duty' || change.status === 'sleeper';

// 135 becomes "2h 15m"
export const formatMinutes = (minutes) => `${Math.floor(minutes / 60)}h ${Math.floor(minutes % 60)}m`;

export const startOfDay = (time) => {
    const day = new Date(time);
    day.setHours(0, 0, 0, 0);
    return day;
};

// Using the calendar, not 24 hours, because days are 23 or 25 hours when clocks change
export const addDays = (day, count) => new Date(day.getFullYear(), day.getMonth(), day.getDate() + count);

const endOf = (change, now) => new Date(change.ended_at || now);

// The first and last day worth showing. Resting after the last trip could go on for
// weeks, so when someone's last change is a rest, their log stops on the day it began.
export const logDays = (people, now) => {
    const days = people.filter(({ changes }) => changes.length).flatMap(({ changes }) => {
        const last = changes[changes.length - 1];
        return [startOfDay(changes[0].started_at), startOfDay(isResting(last) ? last.started_at : endOf(last, now))];
    });
    return days.length ? [new Date(Math.min(...days)), new Date(Math.max(...days))] : null;
};

// The parts of a log that fall inside one day, with where to draw each (as % of the day)
export const partsOfDay = (changes, day, now) => {
    const dayEnd = addDays(day, 1);
    return changes
        .map((change) => {
            const from = Math.max(new Date(change.started_at), day);
            const to = Math.min(endOf(change, now), dayEnd);
            return {
                ...change,
                minutes: (to - from) / 60000,
                left: ((from - day) / (dayEnd - day)) * 100,
                width: ((to - from) / (dayEnd - day)) * 100,
            };
        })
        // Keep a change made this very second, but not ones from other days
        .filter(({ started_at, minutes }) => minutes > 0 || (minutes === 0 && startOfDay(started_at).getTime() === day.getTime()));
};
