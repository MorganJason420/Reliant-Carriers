import { useCallback, useEffect, useState } from 'react';

const REFRESH_EVERY = 60 * 1000;

// Loads a dashboard and keeps it up to date while the page is open.
// getData must stay the same function between renders, like the ones in api.js.
export function useLive(getData, onLogout, failed) {
    const [data, setData] = useState(null);
    const [message, setMessage] = useState('Loading...');

    const reload = useCallback(() => getData()
        .then((response) => {
            setData(response.data);
            setMessage('');
        })
        .catch((error) => {
            // 401 = Django no longer accepts this token, so make them log in again
            if (error.response?.status === 401) onLogout();
            else setMessage(failed); // what was already on the page stays
        }), [getData, onLogout, failed]);

    useEffect(() => {
        reload();
        const timer = setInterval(reload, REFRESH_EVERY);
        return () => clearInterval(timer);
    }, [reload]);

    return { data, message, reload };
}
