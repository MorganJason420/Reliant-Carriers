import { formatMoney } from '../tripText';

const days = (number) => `${number} ${number === 1 ? 'day' : 'days'}`;

// How a client pays, from payments.py. Only owners get it.
export function habit({ usual_days: usual, counted, enough }) {
    if (usual == null) return `Too few invoices to say (${counted} of ${enough})`;
    return usual > 0 ? `Usually ${days(usual)} late` : 'Usually on time';
}

export function debt({ owed, overdue, oldest_days: oldest }) {
    if (!owed.length) return 'Nothing';
    const total = owed.map((line) => formatMoney(line.amount, line.currency)).join(' + ');
    return overdue.length ? `${total}. ${overdue.length} overdue, the oldest by ${days(oldest)}` : `${total}, not due yet`;
}

function PayRecord({ record, isSure }) {
    return (
        <div className="offer">
            <strong>How they pay: {habit(record).toLowerCase()}</strong>{' '}
            {record.level === 'owes' && <span className="chip late">Owes you</span>}{' '}<span className="chip">Only owners see this</span>
            <p>They owe you now: {debt(record)}.{!isSure && ' This is your client with the same name, so check that it is really them.'}</p>
        </div>
    );
}

export default PayRecord;
