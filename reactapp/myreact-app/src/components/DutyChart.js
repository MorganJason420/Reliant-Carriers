import { formatTime } from '../tripText';
import { duties, dutyLabel, formatMinutes, partsOfDay } from '../dutyTime';

// One person's day: a row for each duty, with bars showing when they were on it
function DutyChart({ person, day, now }) {
    const parts = partsOfDay(person.changes, day, now);

    return (
        <div className="duty-chart">
            <h3>{person.name}{person.is_me && ' (you)'}</h3>
            {parts.length === 0 ? <p>Nothing recorded on this day.</p> : (
                <>
                    {/* Hidden from screen readers, which get the same facts from the list below */}
                    <div aria-hidden="true">
                        {duties.map(([status, label]) => {
                            const bars = parts.filter((part) => part.status === status);
                            return (
                                <div key={status} className="duty-row">
                                    <span>{label}</span>
                                    <span>{formatMinutes(bars.reduce((total, { minutes }) => total + minutes, 0))}</span>
                                    <div className="duty-track">
                                        {bars.map(({ id, left, width, minutes }) => (
                                            <div
                                                key={id}
                                                className="duty-bar"
                                                style={{ left: `${left}%`, width: `${width}%` }}
                                                title={`${label}: ${formatMinutes(minutes)}`}
                                            />
                                        ))}
                                    </div>
                                </div>
                            );
                        })}
                        <div className="duty-times">
                            {['00:00', '06:00', '12:00', '18:00', '24:00'].map((time) => <span key={time}>{time}</span>)}
                        </div>
                    </div>
                    <ul className="duty-list">
                        {parts.map(({ id, status, started_at, sent_at, ended_at, minutes, place }) => (
                            <li key={id}>
                                {formatTime(started_at)}: {dutyLabel[status]}{place && `, near ${place}`}
                                {' '}({formatMinutes(minutes)}{!ended_at && ' so far'}){sent_at && ', sent later'}
                            </li>
                        ))}
                    </ul>
                </>
            )}
        </div>
    );
}

export default DutyChart;
