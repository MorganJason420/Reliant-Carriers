import { useCallback, useState } from 'react';
import { getDuty } from '../api';
import { addDays, duties, dutyLabel, formatMinutes, logDays } from '../dutyTime';
import { useDuty } from '../useDuty';
import { useLive } from '../useLive';
import DutyChart from './DutyChart';
import WaitingList from './WaitingList';

function HoursLeft({ hours, country }) {
    if (!hours) {
        return (
            <p>
                {country
                    ? `Hours left are not worked out for trucks registered in ${country} yet.`
                    : 'Hours left will show once this trip has a truck, because the rules depend on its country.'}
            </p>
        );
    }
    const left = hours.driving_left_minutes;
    return (
        <>
            <p className="driving-left">
                {left > 0 ? <>You can drive for <strong>{formatMinutes(left)}</strong></>
                    : <span className="expiry-label expired">No driving time left</span>}
            </p>
            <dl className="trip-facts">
                {hours.limits.map(({ label, left_minutes, limit_minutes }) => (
                    <div key={label}>
                        <dt>{label}</dt>
                        <dd>{formatMinutes(left_minutes)} left of {formatMinutes(limit_minutes)}</dd>
                    </div>
                ))}
            </dl>
            <p className="trip-note">
                Uses the standard {hours.rules} limits and only what is recorded here. Always follow your official log.
            </p>
        </>
    );
}

function DutyLog({ tripId, onLogout }) {
    const getData = useCallback(() => getDuty(tripId), [tripId]);
    const { data, message: loading, reload } = useLive(getData, onLogout, 'We could not load the latest log. Please check your connection.', true, `duty-${tripId}`);
    const log = data?.people ? data : null;
    const { current, waiting, message, isSaving, press } = useDuty(tripId, log?.my_status, reload, onLogout);
    const [chosenDay, setChosenDay] = useState(null); // null means the latest day
    const handleChange = (status) => {
        setChosenDay(null);
        press(status);
    };

    const days = log && logDays(log.people, log.now);
    const day = days && (chosenDay || days[1]);

    return (
        <section className="trip-section">
            <h2>DUTY LOG</h2>
            {log?.can_change && (
                <>
                    <HoursLeft hours={log.hours} country={log.country} />
                    <p id="duty-question">What are you doing now?</p>
                    <div className="duty-buttons" role="group" aria-labelledby="duty-question">
                        {duties.map(([status, label]) => (
                            <button
                                key={status}
                                type="button"
                                aria-pressed={current === status}
                                disabled={isSaving || current === status}
                                onClick={() => handleChange(status)}
                            >
                                {label}
                            </button>
                        ))}
                    </div>
                </>
            )}
            <WaitingList items={waiting} text={({ status }) => dutyLabel[status]} />
            <p role="status">{message || (loading === 'Loading...' ? 'Loading the log...' : loading)}</p>

            {log && !days && <p>Nothing has been recorded on this trip yet.</p>}
            {day && (
                <>
                    <div className="duty-days">
                        <button type="button" disabled={day <= days[0]} onClick={() => setChosenDay(addDays(day, -1))}>Previous day</button>
                        <strong>{day.toLocaleDateString(undefined, { dateStyle: 'medium' })}</strong>
                        <button type="button" disabled={day >= days[1]} onClick={() => setChosenDay(addDays(day, 1))}>Next day</button>
                    </div>
                    {log.people.map((person) => <DutyChart key={person.id} person={person} day={day} now={log.now} />)}
                </>
            )}
            <p className="trip-note">This is a working record, not an official ELD or tachograph log.</p>
        </section>
    );
}

export default DutyLog;
