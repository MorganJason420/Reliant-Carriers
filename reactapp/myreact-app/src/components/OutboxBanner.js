import { useEffect } from 'react';
import { removeItem, sendAll, tryAgain, useOutbox } from '../outbox';
import { dutyLabel } from '../dutyTime';
import { stepNames } from '../stepText';
import { formatTime } from '../tripText';

const TRY_EVERY = 30 * 1000;
const SOS_EVERY = 5 * 1000;

const names = {
    step: ({ kind }) => stepNames[kind],
    border: ({ moment }) => (moment === 'arrived' ? 'Arrived at the border' : 'Left the border'),
    duty: ({ status }) => dutyLabel[status],
    fuel: ({ volume, odometer }) => `Fuel, ${volume} at ${odometer}`,
    sos: () => 'Your SOS',
    rating: ({ stop }) => (stop === 'pickup' ? 'Your answers about the pickup' : 'Your answers about the drop-off'),
    offer: ({ answer }) => (answer === 'accept' ? 'Yes to the trip' : 'No to the trip'),
    problem: () => 'Your report about the truck',
    cargo: ({ stop }) => (stop === 'on_way' ? 'The new seal' : 'Your cargo count'),
    document: () => 'Your document',
    rest: ({ choice }) => ({ rest: 'Will rest', tired: 'Tired, will stop', keep: 'Keeps driving' }[choice]),
    expense: ({ amount, currency }) => `Expense, ${currency} ${amount}`,
};
const nameOf = ({ type, data }) => names[type](data);

// Above every page: what waits on this phone, and what Django did not accept. It also does the sending.
function OutboxBanner({ onLogout }) {
    const items = useOutbox();
    const hasWaiting = items.some((item) => !item.problem);
    const waiting = items.filter((item) => !item.problem && item.type !== 'sos');
    const hasSos = items.some((item) => !item.problem && item.type === 'sos');

    useEffect(() => {
        if (!hasWaiting) return undefined;
        const send = () => sendAll().catch(onLogout); // it only fails when the login has ended
        send();
        const timer = setInterval(send, hasSos ? SOS_EVERY : TRY_EVERY);
        window.addEventListener('online', send);
        return () => {
            clearInterval(timer);
            window.removeEventListener('online', send);
        };
    }, [hasWaiting, hasSos, onLogout]);

    return (
        <>
            {hasSos && <p className="plan-banner over" role="alert"><strong>Your SOS has not been sent.</strong> Call for help yourself if you can.</p>}
            {waiting.length > 0 && (
                <p className="plan-banner" role="status">
                    {waiting.length === 1 ? '1 record is' : `${waiting.length} records are`} kept on this phone, and will be sent when the signal returns.
                </p>
            )}
            {items.filter((item) => item.problem).map((item) => (
                <div className="plan-banner over" role="alert" key={item.id}>
                    <span><strong>{nameOf(item)}</strong>{item.tripId && ` on trip ${item.tripId}`}, {formatTime(new Date(item.at).toISOString())}, was not accepted: {item.problem} Please tell your office.</span>
                    <button type="button" onClick={() => tryAgain(item.id).catch(onLogout)}>Try again</button>
                    <button type="button" onClick={() => removeItem(item.id)}>Remove</button>
                </div>
            ))}
        </>
    );
}

export default OutboxBanner;
