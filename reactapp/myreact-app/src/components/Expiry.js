import { formatDate } from '../tripText';

// Django decides the status, so every page (and later the AI agent) agrees on it
const expiryLabels = { valid: 'Valid', expires_soon: 'Expires soon', expired: 'Expired' };

function Expiry({ expiry }) {
    if (!expiry) return 'Not set';
    return (
        <>
            <span className={`expiry-label ${expiry.status}`}>{expiryLabels[expiry.status]}</span>{' '}
            {formatDate(expiry.date)}
        </>
    );
}

export default Expiry;
