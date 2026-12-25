import { useEffect, useRef, useState } from 'react';
import { keepPage, lastPage } from './lastPages';

// Loads something once. The last answer is kept on the phone, and used when there is no signal.
export function useSaved(getData, name) {
    const [data, setData] = useState(null);
    useEffect(() => {
        let isCurrent = true;
        setData(null);
        getData()
            .then((response) => {
                keepPage(name, response.data);
                if (isCurrent) setData(response.data);
            })
            .catch(() => { if (isCurrent) setData(lastPage(name)); });
        return () => { isCurrent = false; };
    }, [getData, name]);
    return data;
}

// Calls onSent when something that waited on this phone has reached Django
export function useWhenSent(count, isBusy, onSent) {
    const before = useRef(0);
    const latest = useRef(onSent);
    latest.current = onSent;
    useEffect(() => {
        if (count < before.current && !isBusy) latest.current();
        before.current = count;
    }, [count, isBusy]);
}
