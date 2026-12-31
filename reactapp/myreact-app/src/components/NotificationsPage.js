import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { readNotifications } from '../api';
import { formatDate, formatTime } from '../tripText';
import Expiry from './Expiry';
import Icon from './Icon';
import { Lamp } from './TruckParts';

const tripKinds = {
    new_trip: { title: 'New trip', time: 'Pickup', lamp: 'new' },
    offer: { title: 'Can you take this trip?', time: 'Pickup', lamp: 'new' },
    declined: { title: 'Said no', time: 'Pickup', lamp: 'expired' },
    no_answer: { title: 'Has not answered', time: 'Pickup', lamp: 'expires_soon' },
    accepted: { title: 'Accepted the trip', time: 'Pickup', lamp: 'valid' },
    late_start: { title: 'Not started yet', time: 'Pickup was planned for', lamp: 'expires_soon' },
    late_finish: { title: 'Past its drop-off time', time: 'Drop-off was planned for', lamp: 'expired' },
    waiting: { title: 'Truck held too long', time: 'Waiting since', lamp: 'expires_soon' },
    rest: { title: 'Time to rest soon', time: 'Driving since', lamp: 'expires_soon' },
    over_hours: { title: 'No driving time left', time: 'Driving since', lamp: 'expired' },
    border: { title: 'Border papers not ready', time: 'Pickup', lamp: 'expires_soon' },
    cargo: { title: 'Cargo does not match', time: 'Counted', lamp: 'expired' },
    slot: { title: 'Dock slot booked', time: 'Starts', lamp: 'new' },
    slot_missed: { title: 'Missed its dock slot', time: 'It was', lamp: 'expired' },
    slot_will_miss: { title: 'Will miss its dock slot', time: 'It starts', lamp: 'expired' },
    delivered: { title: 'Delivered, ready to close', time: 'Signed for on', lamp: 'valid' },
};

function Details({ item }) {
    const trip = tripKinds[item.kind];
    if (trip) {
        return (
            <>
                <strong>{trip.title}: {item.pickup || 'Unnamed place'} to {item.drop_off || 'Unnamed place'}</strong>
                <span>{item.name && `${item.name}. `}{item.text && `${item.text}${item.more ? ` And ${item.more} more.` : ''} `}{trip.time} {formatTime(item.time)}{item.missing ? `. ${item.missing} still to check` : ''}</span>
            </>
        );
    }
    if (item.kind === 'sos') return <><strong>SOS: {item.name} needs help</strong><span>{item.place && `Near ${item.place}. `}Pressed {formatTime(item.time)}</span></>;
    if (item.kind === 'truck_problem') return <><strong>{item.name}: {item.part.toLowerCase()}, {item.is_unsafe ? 'not safe to drive' : 'please check it'}</strong><span>Reported {formatTime(item.time)}{item.place && `, near ${item.place}`}</span></>;
    if (item.kind === 'truck_done') return <><strong>Your report about {item.name} is closed: {item.part.toLowerCase()}</strong><span>{item.text}</span></>;
    if (item.kind === 'service') return <><strong>{item.name}: {item.service} is overdue</strong><span>Last done {formatDate(item.date)}</span></>;
    if (item.kind === 'load_request') return <><strong>{item.name} asks for a truck: {item.pickup} to {item.drop_off}</strong><span>Sent {formatTime(item.time)}</span></>;
    if (item.kind === 'question') return <><strong>{item.client} has a question about {item.name}: {item.about.toLowerCase()}</strong><span>Sent {formatTime(item.time)}</span></>;
    if (item.kind === 'overdue') return <><strong>{item.name}, {item.client}: payment is overdue</strong><span>Was due {formatDate(item.date)}</span></>;
    return (
        <>
            <strong>{item.name ? `${item.name}: ${item.document}` : `Your ${item.document}`}</strong>
            <span><Expiry expiry={item.expiry} /></span>
        </>
    );
}

// How many are unread, on top of a bell. Shown above every page, because the menu is often hidden.
export const Bell = ({ unread }) => (
    <Link className="bell" to="/notifications" aria-label={unread > 0 ? `${unread} unread notifications` : 'No unread notifications'}>
        <Icon name="bell" />
        {unread > 0 && <span>{unread > 99 ? '99+' : unread}</span>}
    </Link>
);

// notifications comes from useLive in App.js, so the bell and this page always agree
function NotificationsPage({ notifications, onLogout }) {
    const { data, message, reload } = notifications;
    const [problem, setProblem] = useState('');
    const items = data?.items || [];
    const unread = items.filter((item) => !item.is_read).map(({ id }) => id);

    // The bell may be up to a minute old
    useEffect(() => { reload(); }, [reload]);

    const markRead = async (ids) => {
        setProblem('');
        try {
            await readNotifications(ids);
            await reload();
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setProblem('We could not mark that as read. Please try again.');
        }
    };

    return (
        <div className="trips-page">
            <header className="page-head">
                <div>
                    <h1 className="info-title">Notifications</h1>
                    <p>Each one leaves this list by itself once it is dealt with.</p>
                </div>
                {unread.length > 0 && <button className="plain-button" type="button" onClick={() => markRead(unread)}>Mark all as read</button>}
            </header>
            <p role="status">{problem || message}</p>
            {data && items.length === 0 && <section className="trip-section"><p>All clear. Nothing needs your attention.</p></section>}
            {items.length > 0 && (
                <ul className="notices">
                    {items.map((item) => (
                        <li key={item.id}>
                            <Link className={item.is_read ? 'read' : undefined} to={item.link} onClick={() => !item.is_read && markRead([item.id])}>
                                <Lamp status={item.kind === 'load_request' ? 'new' : item.kind === 'truck_done' ? 'valid' : item.kind === 'truck_problem' && !item.is_unsafe ? 'expires_soon' : tripKinds[item.kind]?.lamp || item.expiry?.status || 'expired'} />
                                <span className="notice-text"><Details item={item} /></span>
                                {!item.is_read && <span className="chip in_progress">Unread</span>}
                            </Link>
                        </li>
                    ))}
                </ul>
            )}
            {data?.total > items.length && <p className="trip-note">Showing the first {items.length} of {data.total}. Unread ones come first.</p>}
        </div>
    );
}

export default NotificationsPage;
