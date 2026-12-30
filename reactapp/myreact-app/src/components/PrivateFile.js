import { useEffect, useState } from 'react';

// A private photo or PDF. Only loaded when this is on the page, to save a driver's data.
// getFile must stay the same function between renders, like the ones in api.js.
function PrivateFile({ getFile, id, name, isPdf = false }) {
    const [address, setAddress] = useState('');
    const [failed, setFailed] = useState(false);
    useEffect(() => {
        let isOn = true;
        let made = '';
        getFile(id).then(({ data }) => {
            if (!isOn) return;
            made = URL.createObjectURL(data);
            setAddress(made);
        }).catch(() => isOn && setFailed(true));
        return () => { isOn = false; if (made) URL.revokeObjectURL(made); };
    }, [getFile, id]);
    if (failed) return <p>We could not load this file. Please check your connection.</p>;
    if (!address) return <p>Loading the file...</p>;
    if (isPdf) return <a className="plain-button button-link" href={address} download={`${name}.pdf`}>Save the PDF</a>;
    return <a href={address} target="_blank" rel="noopener noreferrer"><img src={address} alt={`${name}, opens in full size`} /></a>;
}

export default PrivateFile;
