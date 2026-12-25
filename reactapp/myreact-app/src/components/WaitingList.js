import { formatTime } from '../tripText';

// What waits on this phone for a signal. text gives the words for one record.
function WaitingList({ items, text }) {
    if (items.length === 0) return null;
    return (
        <ul className="waiting-list" aria-label="Kept on this phone">
            {items.map((item) => <li key={item.id}>{formatTime(new Date(item.at).toISOString())}: {text(item.data)}. Kept on this phone.</li>)}
        </ul>
    );
}

export default WaitingList;
