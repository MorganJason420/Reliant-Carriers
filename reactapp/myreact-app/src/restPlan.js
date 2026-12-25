// Works out on the phone where a driver could rest, from the hours Django sent (see rest.py). It works without a signal,
// and the driver's position is not sent anywhere.
const NIGHT_ENDS = 5; // o'clock
const NOT_FAR = 0.75; // hours: further than this is no help to someone who is tired
const resting = ['off_duty', 'sleeper'];

// 0 is calm, 1 is half an hour or less, 2 is nothing left. Each level speaks up once.
export const levelOf = (left) => (left === null || left > 30 ? 0 : left > 0 ? 1 : 2);

// The hours are from when Django worked them out, so the driving since then comes off
export function minutesLeft({ now, left_minutes: left }, status, time = Date.now()) {
    if (left === null) return null;
    const passed = status === 'driving' ? Math.max((time - new Date(now)) / 60000, 0) : 0;
    return Math.max(Math.floor(left - passed), 0);
}

// at is how far along the road the truck is, or null. Gives what to say and where to stop.
export function adviceFor({ plan, status, left, stops, at, total }) {
    if (resting.includes(status)) return { mode: 'resting', nearby: [] };
    const ahead = at === null ? [] : stops.filter((stop) => stop.at > at).map((stop) => ({ ...stop, ahead: stop.at - at }));
    const isPlace = ({ kind }) => kind !== 'fuel';
    // For someone who is tired: the first stop of any kind, and the first real place to rest if it is not far
    const place = ahead.find((stop) => isPlace(stop) && stop.ahead <= NOT_FAR * plan.speed);
    const nearby = [...new Set([ahead[0], place])].filter(Boolean);
    if (left === null) return { mode: 'unknown', nearby };
    if (left === 0) return { mode: 'over', nearby };
    if (at === null) return { mode: 'lost', nearby };
    const reach = (Math.max(left - plan.spare_minutes, 0) / 60) * plan.speed;
    if (total - at <= reach) return { mode: 'finish', nearby };
    const near = ahead.filter((stop) => stop.ahead <= reach);
    const good = near.filter(isPlace);
    const choices = good.length > 0 ? good : near.filter(({ trucks }) => trucks).length > 0 ? near.filter(({ trucks }) => trucks) : near;
    if (choices.length === 0) return { mode: 'nowhere', nearby, beyond: ahead.find(isPlace) };
    // The last one first, so nobody is asked to stop earlier than they need to
    return { mode: 'stop', nearby, stop: choices[choices.length - 1], sooner: choices.slice(-4, -1).reverse() };
}

export const isLateNight = (time = new Date()) => time.getHours() < NIGHT_ENDS;
