import { formatTime } from './tripText';

// What slots.py found about a booked time: [words, colour of the chip, a sentence with the time it gives]
export const slotStates = {
    booked: ['Booked', 'valid', null],
    on_time: ['On time', 'valid', 'Expected'],
    close: ['May be late', 'expires_soon', 'Expected'],
    will_miss: ['Will miss it', 'expired', 'Expected'],
    missed: ['Missed', 'expired', 'Expected'],
    in_time: ['Arrived in time', 'valid', 'Arrived'],
    late: ['Arrived late', 'expired', 'Arrived'],
    unknown: ['Arrival not recorded', '', null],
};

const day = (time) => new Date(time).toDateString();
const clock = (time) => new Date(time).toLocaleTimeString(undefined, { timeStyle: 'short' });

// "Jan 2, 2027, 9:00 AM to 10:00 AM", with the second date only when it is another day
export const slotTime = ({ starts_at: start, ends_at: end }) => `${formatTime(start)} to ${day(start) === day(end) ? clock(end) : formatTime(end)}`;
export const slotHours = ({ starts_at: start, ends_at: end }) => `${clock(start)} to ${day(start) === day(end) ? clock(end) : formatTime(end)}`;
