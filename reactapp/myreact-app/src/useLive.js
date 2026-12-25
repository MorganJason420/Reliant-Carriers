import { useCallback, useEffect, useRef, useState } from 'react';
import { keepPage, lastPage } from './lastPages';

const REFRESH_EVERY = 60 * 1000;

// Loads something from Django and keeps it up to date while the page is open.
// getData must stay the same function between renders, like the ones in api.js.
// With isOn false it forgets what it had and stops asking.
// With a name, the last answer is kept on the phone and shown when there is no signal.
export function useLive(getData, onLogout, failed, isOn = true, name = '') {
    const [data, setData] = useState(null);
    const [message, setMessage] = useState('Loading...');
    // Goes up when this stops, so an answer that arrives too late (after logging out) is ignored
    const round = useRef(0);

    const reload = useCallback(() => {
        const mine = round.current;
        return getData()
            .then((response) => {
                if (mine !== round.current) return;
                setData(response.data);
                setMessage('');
                if (name) keepPage(name, response.data);
            })
            .catch((error) => {
                if (mine !== round.current) return;
                // 401 = Django no longer accepts this token, so make them log in again
                if (error.response?.status === 401) onLogout();
                else {
                    setMessage(failed); // what was already on the page stays
                    if (name && !error.response) setData((shown) => shown || lastPage(name));
                }
            });
    }, [getData, onLogout, failed, name]);

    useEffect(() => {
        if (!isOn) {
            setData(null);
            setMessage('Loading...');
            return undefined;
        }
        reload();
        const timer = setInterval(reload, REFRESH_EVERY);
        return () => {
            clearInterval(timer);
            round.current += 1;
        };
    }, [reload, isOn]);

    return { data, message, reload };
}
