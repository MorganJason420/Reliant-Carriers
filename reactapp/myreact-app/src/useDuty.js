import { useState } from 'react';
import { keepAndSend, useWaiting } from './outbox';
import { useWhenSent } from './useSaved';
import { whereAmI } from './whereAmI';

// The duty buttons of a trip, on the driver's home page and in the trip's log.
// known is the duty Django has, and reload asks for it again.
export function useDuty(tripId, known, reload, onLogout) {
    const waiting = useWaiting('duty', tripId);
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);
    useWhenSent(waiting.length, isSaving, () => { setMessage(''); reload(); });

    const press = async (status) => {
        const at = Date.now(); // finding the place takes a moment
        setIsSaving(true);
        setMessage('Saving...');
        try {
            if (await keepAndSend('duty', tripId, { status, ...await whereAmI() }, at)) {
                await reload();
                setMessage('Your status has been saved.');
            } else setMessage('No signal. Your status is kept on your phone and sent when the signal returns. The hours left do not count it until then.');
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage(error.response?.data?.detail || 'We could not save your status. Please try again.');
        } finally {
            setIsSaving(false);
        }
    };
    return { current: waiting.length > 0 ? waiting[waiting.length - 1].data.status : known, waiting, message, isSaving, press };
}
