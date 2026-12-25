import { useEffect } from 'react';
import { removeItem, sendAll, tryAgain, useOutbox } from '../outbox';
import { stepNames } from '../stepText';
import { formatTime } from '../tripText';

const TRY_EVERY = 30 * 1000;

const nameOf = ({ type, data }) => (type === 'step' ? stepNames[data.kind] : data.moment === 'arrived' ? 'Arrived at the border' : 'Left the border');

// Above every page: what waits on this phone, and what Django did not accept. It also does the sending.
function OutboxBanner({ onLogout }) {
    const items = useOutbox();
    const waiting = items.filter((item) => !item.problem);
    const hasWaiting = waiting.length > 0;

    useEffect(() => {
        if (!hasWaiting) return undefined;
        const send = () => sendAll().catch(onLogout); // it only fails when the login has ended
        send();
        const timer = setInterval(send, TRY_EVERY);
        window.addEventListener('online', send);
        return () => {
            clearInterval(timer);
            window.removeEventListener('online', send);
        };
    }, [hasWaiting, onLogout]);

    return (
        <>
            {hasWaiting && (
                <p className="plan-banner" role="status">
                    {waiting.length === 1 ? '1 record is' : `${waiting.length} records are`} kept on this phone, and will be sent when the signal returns.
                </p>
            )}
            {items.filter((item) => item.problem).map((item) => (
                <div className="plan-banner over" role="alert" key={item.id}>
                    <span><strong>{nameOf(item)}</strong> on trip {item.tripId}, {formatTime(new Date(item.at).toISOString())}, was not accepted: {item.problem} Please tell your office.</span>
                    <button type="button" onClick={() => tryAgain(item.id).catch(onLogout)}>Try again</button>
                    <button type="button" onClick={() => removeItem(item.id)}>Remove</button>
                </div>
            ))}
        </>
    );
}

export default OutboxBanner;
