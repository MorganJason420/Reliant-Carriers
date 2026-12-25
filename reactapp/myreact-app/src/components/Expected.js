import { formatMinutes } from '../dutyTime';
import { formatTime } from '../tripText';

const LATE = 30; // minutes, the same as in eta.py

// Only the clock for the same day, so the date is not repeated
const onDayOf = (time, other) => (new Date(time).toDateString() === new Date(other).toDateString()
    ? new Date(time).toLocaleTimeString(undefined, { timeStyle: 'short' }) : formatTime(time));

// When the truck should arrive, in words for a client. expected comes from eta.py.
function Expected({ expected, now, planned, title: Title = 'h2' }) {
    if (!expected) return null;
    const { state, at, from, to, late_minutes: late, is_wide: isWide, counts_rests: countsRests, unknown_borders: borders } = expected;
    if (state === 'arrived') {
        return <div className="expected"><Title>ARRIVED</Title><p className="big-number">{formatTime(at)}</p><p>The truck is at the drop-off.</p></div>;
    }
    if (state === 'unknown') {
        return (
            <div className="expected">
                <Title>EXPECTED ARRIVAL</Title>
                <p><strong>We cannot say right now.</strong> The last record from the truck is too old, or does not fit the road. A time shows here again after the next one.</p>
            </div>
        );
    }
    const left = Math.max(Math.round((new Date(at) - new Date(now)) / 60000), 0);
    const early = new Date(planned) - new Date(at) > LATE * 60000;
    return (
        <div className="expected">
            <Title>EXPECTED ARRIVAL</Title>
            <p className="big-number">{isWide ? `From ${formatTime(from)}` : left <= 5 ? 'Any moment now' : `Around ${formatTime(at)}`}</p>
            {isWide && <p>It could be as late as <strong>{formatTime(to)}</strong>, because the truck may need a long stop on the way. The time gets clearer as it comes closer.</p>}
            {!isWide && left > 5 && <p>In about {formatMinutes(left)}. Most likely between {onDayOf(from, at)} and {onDayOf(to, at)}.</p>}
            {late >= LATE && <p><span className="chip late">{isWide ? 'At least' : 'About'} {formatMinutes(late)} later than planned</span></p>}
            {early && <p>That is before the planned time, so the truck may wait until then.</p>}
            {state === 'loading' && <p>The truck is still at the pickup. Time to finish loading is counted.</p>}
            <p className="trip-note">
                Worked out from the last record and the road that is left{countsRests ? ', with rest stops' : '. Rest stops are not counted'}. Traffic is not counted.
                {borders > 0 && ' Waiting at the border is not counted either, so it can be later.'}
            </p>
        </div>
    );
}

export default Expected;
