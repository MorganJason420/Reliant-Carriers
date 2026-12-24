import { useState } from 'react';
import { checkVehicle, saveRecord } from '../api';
import { formatTime } from '../tripText';
import Expiry from './Expiry';

const yesNo = (value) => (value == null ? 'Not stated' : value ? 'Yes' : 'No');

// What the official register says about a truck, beside what the company typed. Nothing changes
// on the truck unless someone presses "Use this date".
function OfficialCheck({ truck, onChanged, onLogout }) {
    const [isBusy, setIsBusy] = useState(false);
    const [message, setMessage] = useState('');
    const check = truck.last_check;

    const run = async (action) => {
        setIsBusy(true);
        setMessage('');
        try {
            await action();
            await onChanged();
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage(error.response?.data?.detail || 'That did not work. Please try again.');
        } finally {
            setIsBusy(false);
        }
    };

    if (!truck.can_check) return null;
    const isDifferent = check?.inspection_expiry && check.inspection_expiry !== truck.inspection_expiry;

    return (
        <div className="official-check">
            {check && (
                <>
                    <h3>OFFICIAL RECORD</h3>
                    <p className="trip-note">{check.register}, checked {formatTime(check.checked_at)}</p>
                    {!check.found ? <p>This registration number is not in the register. Please check it for mistakes.</p> : (
                        <dl className="trip-facts">
                            <div><dt>Truck in the register</dt><dd>{check.truck || 'Not stated'}</dd></div>
                            <div>
                                <dt>Official inspection date</dt>
                                <dd>{check.inspection_expiry ? <Expiry expiry={check.expiries.inspection_expiry} /> : 'Not stated'}</dd>
                            </div>
                            <div>
                                <dt>Tachograph check</dt>
                                <dd>{check.tachograph_expiry ? <Expiry expiry={check.expiries.tachograph_expiry} /> : 'Not stated'}</dd>
                            </div>
                            <div><dt>Insured</dt><dd>{yesNo(check.insured)}</dd></div>
                            <div><dt>Marked as exported</dt><dd>{yesNo(check.exported)}</dd></div>
                        </dl>
                    )}
                    {isDifferent && (
                        <p className="check-difference">
                            The official inspection date is different from yours.{' '}
                            <button
                                type="button" className="plain-button" disabled={isBusy}
                                onClick={() => run(() => saveRecord('vehicles', truck.id, { inspection_expiry: check.inspection_expiry }))}
                            >
                                Use this date
                            </button>
                        </p>
                    )}
                </>
            )}
            <button
                type="button" className="plain-button" disabled={isBusy} onClick={() => run(() => checkVehicle(truck.id))}
                aria-label={`Check official record for ${truck.registration_number}`}
            >
                {isBusy ? 'Please wait...' : check ? 'Check again' : 'Check official record'}
            </button>
            <p role="status">{message}</p>
        </div>
    );
}

export default OfficialCheck;
