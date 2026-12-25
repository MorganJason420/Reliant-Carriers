import { useEffect, useState } from 'react';
import { getShareLink, switchShareLink } from '../api';
import { tripTitle } from '../tripText';
import Expected from './Expected';
import { LinkBox, SendButtons } from './SendButtons';

// After the # so it is never sent to a web server, where it could end up in a log
const followLink = (code) => `${window.location.origin}/follow#${code}`;

// Lets a client follow this trip without an account. Only for owners and dispatchers.
function ShareTrip({ trip, onLogout }) {
    const [code, setCode] = useState(); // undefined while loading, null when it is off
    const [arrival, setArrival] = useState(null); // what the client sees about it
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);

    useEffect(() => {
        getShareLink(trip.id).then(({ data }) => {
            setCode(data.code ?? null);
            setArrival(data);
        }).catch((error) => {
            if (error.response?.status === 401) onLogout();
            else setMessage('We could not load the share link. Please refresh the page to try again.');
        });
    }, [trip.id, onLogout]);

    const change = async (isOn) => {
        if (!isOn && !window.confirm('Stop sharing? Anyone who has the link can no longer open it.')) return;
        setMessage('');
        setIsSaving(true);
        try {
            const { data } = await switchShareLink(trip.id, isOn);
            setCode(data.code);
            setArrival(data);
            if (!isOn) setMessage('Sharing has stopped. The old link no longer works.');
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage(error.response?.data?.detail || 'That did not work. Please try again.');
        } finally {
            setIsSaving(false);
        }
    };
    const { client } = trip;
    const title = tripTitle(trip);

    return (
        <section className="trip-section">
            <h2>SHARE WITH THE CLIENT</h2>
            <p>Anyone with the link can see the steps, the last town, the expected arrival, the cargo and the signature. They never see prices, phone numbers or the driver&apos;s name.</p>
            {code && (
                <>
                    <LinkBox id="share-link" label="Private link for this trip. It works until 30 days after the trip." link={followLink(code)} />
                    <SendButtons
                        contact={client || {}} subject={`Follow your delivery: ${title}`}
                        message={`Hello${client ? ` ${client.contact_person || client.company_name}` : ''},\n\nYou can follow your delivery, ${title}, here:\n${followLink(code)}`}
                    />
                    <button className="plain-button" type="button" disabled={isSaving} onClick={() => change(false)}>Stop sharing</button>
                </>
            )}
            {arrival?.expected && <Expected expected={arrival.expected} now={arrival.now} planned={trip.drop_off_time} title="h3" />}
            {code === null && <button className="profile-save" type="button" disabled={isSaving} onClick={() => change(true)}>Create a share link</button>}
            <p role="status" className="after-form">{message}</p>
        </section>
    );
}

export default ShareTrip;
