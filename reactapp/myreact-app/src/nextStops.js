// Works out which stops are ahead of a truck. Everything here runs on the phone, so its position is not sent anywhere.
const RADIUS = { km: 6371, miles: 3958.8 };
const limits = { km: { near: 10, gap: 150, offRoad: 5 }, miles: { near: 6, gap: 100, offRoad: 3 } };
const radians = (degrees) => (degrees * Math.PI) / 180;

export function between([lat1, lng1], [lat2, lng2], unit = 'km') {
    const part = Math.sin(radians(lat2 - lat1) / 2) ** 2
        + Math.cos(radians(lat1)) * Math.cos(radians(lat2)) * Math.sin(radians(lng2 - lng1) / 2) ** 2;
    return 2 * RADIUS[unit] * Math.asin(Math.sqrt(Math.min(part, 1)));
}

// Where a position is on a road from Django: { at: how far from the start, off: how far from the road }
export function placeOn({ points, distance }, { lat, lng }) {
    const { unit } = distance;
    const east = Math.cos(radians(lat));
    let passed = 0;
    let best = { at: 0, off: Infinity };
    for (let i = 1; i < points.length; i += 1) {
        const [one, other] = [points[i - 1], points[i]];
        const length = between(one, other, unit);
        const [x1, y1, x2, y2] = [(one[1] - lng) * east, one[0] - lat, (other[1] - lng) * east, other[0] - lat];
        const [dx, dy] = [x2 - x1, y2 - y1];
        const share = Math.min(Math.max(-(x1 * dx + y1 * dy) / (dx * dx + dy * dy || 1), 0), 1);
        const off = Math.hypot(x1 + share * dx, y1 + share * dy) * radians(1) * RADIUS[unit];
        if (off < best.off) best = { at: passed + share * length, off };
        passed += length;
    }
    // The drawn line cuts some bends, so its places are stretched to the real length, like in stops.py
    return { at: best.at * (distance.value / (passed || 1)), off: best.off, isOnRoad: best.off <= limits[unit].offRoad };
}

export function whatIsAhead({ stops, unit }, at, total) {
    const ahead = stops.filter((stop) => stop.at > at).map((stop) => ({ ...stop, ahead: stop.at - at }));
    const fuel = ahead.filter(({ kind }) => kind === 'fuel');
    const [next, after] = fuel;
    const gap = next && (after ? after.at : total) - next.at;
    return {
        ahead, fuel: next, rest: ahead.find(({ kind }) => kind !== 'fuel'), left: total - at,
        isNear: Boolean(next) && next.ahead <= limits[unit].near,
        gap: gap > limits[unit].gap ? { size: gap, isToTheEnd: !after } : null,
    };
}
