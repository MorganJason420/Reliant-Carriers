import { useCallback } from 'react';
import { getCargo } from '../api';
import { countText } from '../cargoText';
import { useWaiting } from '../outbox';
import { useSaved } from '../useSaved';

// Beside the signature: what the receiver signs for
function CountShown({ tripId }) {
    const getData = useCallback(() => getCargo(tripId), [tripId]);
    const data = useSaved(getData, `cargo-${tripId}`);
    const waiting = useWaiting('cargo', tripId).map((item) => item.data);
    if (!data?.checks) return null;
    const last = [...data.checks, ...waiting].filter(({ stop }) => stop === 'drop_off').pop();
    return last ? <p className="count-shown"><strong>Show this to the receiver before they sign.</strong> {countText(last)}.{last.note && ` "${last.note}"`}</p>
        : <p className="count-shown">The goods have not been counted here yet. Count them first, under Cargo check, and the signature covers the count too.</p>;
}

export default CountShown;
