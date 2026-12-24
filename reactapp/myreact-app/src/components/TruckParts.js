import { formatMinutes } from '../dutyTime';

// The truck-style pieces used by the dashboards and the public pages

export const TruckIcon = ({ className }) => (
    <svg className={className} viewBox="0 0 60 34" width="48" height="27" aria-hidden="true">
        <path fill="currentColor" d="M2 1h33a2 2 0 0 1 2 2v23H2a2 2 0 0 1-2-2V3a2 2 0 0 1 2-2zM39.5 8h9a2 2 0 0 1 1.6.8l7.4 9a2 2 0 0 1 .5 1.3V26H39.5z" />
        <path fill="#1a1a1a" d="M43 11.5h4.5l5 6.5H43z" />
        <g fill="#1a1a1a" stroke="currentColor" strokeWidth="2.5">
            <circle cx="9" cy="28" r="4.5" /><circle cx="20" cy="28" r="4.5" /><circle cx="49" cy="28" r="4.5" />
        </g>
    </svg>
);

const SWEEP = 240; // degrees from empty to full, like a speedometer
const pointAt = (angle, radius) => {
    const radians = (angle * Math.PI) / 180;
    return `${(100 + radius * Math.sin(radians)).toFixed(2)} ${(100 - radius * Math.cos(radians)).toFixed(2)}`;
};
const arc = (share) => `M${pointAt(-120, 80)} A80 80 0 ${share * SWEEP > 180 ? 1 : 0} 1 ${pointAt(-120 + share * SWEEP, 80)}`;

// A speedometer for time left. minutes is null when it isn't known.
export function Gauge({ minutes, max, label }) {
    const share = minutes == null ? 0 : Math.min(Math.max(minutes / max, 0), 1);
    const level = minutes == null ? 'unknown' : minutes === 0 ? 'empty' : minutes <= 60 ? 'low' : 'good';
    const text = minutes == null ? '--' : formatMinutes(minutes);
    const ticks = Array.from({ length: 13 }, (_, i) => -120 + (i * SWEEP) / 12);
    return (
        <svg className={`gauge ${level}`} viewBox="0 0 200 184" role="img" aria-label={`${label}: ${minutes == null ? 'not known' : text}`}>
            <path className="gauge-track" d={arc(1)} />
            {share > 0 && <path className="gauge-value" d={arc(share)} />}
            {ticks.map((angle, i) => (
                <path key={angle} className="gauge-tick" d={`M${pointAt(angle, 66)} L${pointAt(angle, i % 3 ? 61 : 56)}`} />
            ))}
            <g className="gauge-needle" style={{ '--angle': `${-120 + share * SWEEP}deg` }}>
                <path d="M97 100 L100 44 L103 100z" />
            </g>
            <circle className="gauge-hub" cx="100" cy="100" r="8" />
            <text className="gauge-text" x="100" y="156">{text}</text>
            <text className="gauge-label" x="100" y="177">{label}</text>
        </svg>
    );
}

// A thin meter for one limit, like a fuel bar
export function Meter({ label, left, max }) {
    const level = left === 0 ? 'empty' : left <= 60 ? 'low' : 'good';
    return (
        <div className={`meter ${level}`}>
            <span>{label}</span>
            <strong>{formatMinutes(left)}</strong>
            <div aria-hidden="true"><div style={{ width: `${(left / max) * 100}%` }} /></div>
        </div>
    );
}

// The trip as a road, with the truck part of the way along it. progress is from 0 to 1.
export function Road({ from, to, progress = 0, isMoving = false }) {
    const percent = Math.round(progress * 100);
    return (
        <div className={`road ${isMoving ? 'moving' : ''}`} role="img" aria-label={`Road from ${from} to ${to}, about ${percent}% done`}>
            <div className="road-lane">
                <span className="road-truck" style={{ left: `${percent}%`, transform: `translateX(-${percent}%)` }}><TruckIcon /></span>
            </div>
            <div className="road-ends"><span>{from}</span><span>{to}</span></div>
        </div>
    );
}

// A number on rolling digits, like the distance counter in a truck
export function Odometer({ value, label, isAlert }) {
    return (
        <div className={`odometer ${isAlert ? 'alert' : ''}`}>
            <span className="screen-reader">{value}</span>
            <span className="odometer-digits" aria-hidden="true">
                {String(value).padStart(2, '0').split('').map((digit, i) => <span key={i}>{digit}</span>)}
            </span>
            <span>{label}</span>
        </div>
    );
}

// A dashboard warning light. status is valid, expires_soon, expired, new, or nothing when there is no date.
export const Lamp = ({ status = 'unset' }) => (
    <span className={`lamp ${status}`} aria-hidden="true">{{ valid: '✓', expires_soon: '!', expired: '✕', new: '+' }[status] || '–'}</span>
);

// Simple upright bars, each with its number on top. items: [{ label, value, text }]. The last one is now.
export function Columns({ items }) {
    const highest = Math.max(...items.map(({ value }) => value), 1);
    return (
        <ol className="columns">
            {items.map(({ label, value, text }) => (
                <li key={label}>
                    {/* The room above the bars is the same for all of them, so their heights compare fairly */}
                    <div title={`${label}: ${text}`}>
                        <span>{text}</span>
                        <div style={{ height: `calc((100% - 22px) * ${value / highest})` }} />
                    </div>
                    <span>{label}</span>
                </li>
            ))}
        </ol>
    );
}
