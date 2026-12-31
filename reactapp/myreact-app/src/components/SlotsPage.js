import { Link } from 'react-router-dom';
import '../components.css';
import { getSlots } from '../api';
import { slotHours, slotStates } from '../slotText';
import { stopNames } from '../stepText';
import { formatTime } from '../tripText';
import { useLive } from '../useLive';

const dayOf = (time) => new Date(time).toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' });
const about = (one) => [stopNames[one.stop], one.truck || 'No truck yet', one.driver, one.client].filter(Boolean).join(', ');
const route = (one) => (one.pickup && one.drop_off ? `${one.pickup} to ${one.drop_off}` : `Trip ${one.trip}`);

// /slots: every booked time ahead, day by day, and the trips that still need one
function SlotsPage({ onLogout }) {
    const { data, message } = useLive(getSlots, onLogout, 'We could not load the dock appointments. Please check your connection.');
    const slots = data?.slots || [];
    const toBook = data?.to_book || [];
    const days = [...new Set(slots.map((slot) => dayOf(slot.starts_at)))];
    return (
        <div className="trips-page">
            <header className="page-head">
                <div>
                    <h1 className="info-title">Dock appointments</h1>
                    <p>The times warehouses gave your trucks, and whether each truck will make it.</p>
                </div>
            </header>
            <p role="status">{message}</p>
            {toBook.length > 0 && (
                <section className="trip-section">
                    <h2>Still to book ({toBook.length})</h2>
                    <ul className="slim-list">
                        {toBook.map((one) => (
                            <li key={`${one.trip}${one.stop}`}>
                                <Link to={`/trips/${one.trip}`}>
                                    <span><strong>{one.place}: {route(one)}</strong><small>{about(one)}</small></span>
                                    <span className="amount">Planned {formatTime(one.planned_at)}</span>
                                </Link>
                            </li>
                        ))}
                    </ul>
                </section>
            )}
            {days.map((day) => (
                <section key={day} className="trip-section">
                    <h2>{day}</h2>
                    <ul className="slim-list slot-list">
                        {slots.filter((slot) => dayOf(slot.starts_at) === day).map((slot) => {
                            const [words, colour, when] = slotStates[slot.state];
                            return (
                                <li key={slot.id}>
                                    <Link to={`/trips/${slot.trip}`}>
                                        <span><strong>{slotHours(slot)}</strong><small>{[slot.dock, slot.reference].filter(Boolean).join(', ')}</small></span>
                                        <span><strong>{slot.place}: {route(slot)}</strong><small>{about(slot)}{when && slot.at && `. ${when} ${formatTime(slot.at)}`}</small></span>
                                        <span className={`expiry-label ${colour}`}>{words}</span>
                                    </Link>
                                </li>
                            );
                        })}
                    </ul>
                </section>
            ))}
            {data && slots.length === 0 && (
                <section className="trip-section">
                    <p>No slots are booked for the next 30 days.</p>
                    <p>{data.has_places ? 'To add one, open a trip that goes to one of your places.' : <>First save the places you load and deliver at, under <Link className="back-link" to="/warehouses">Warehouses</Link>.</>}</p>
                </section>
            )}
            <p className="trip-note">Agree each time with the warehouse, then write it on the trip. Times are in your own time zone. Whether a truck will make it is worked out from what the driver last recorded, not live tracking.</p>
        </div>
    );
}

export default SlotsPage;
