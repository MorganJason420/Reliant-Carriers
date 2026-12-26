// What a job should cost, and the price that leaves the profit the owner wants.
// The figures come from prices.py or are typed on the page, in the company's own units. Empty means not counted.
const value = (text) => (text === '' || text == null || !Number.isFinite(Number(text)) ? 0 : Math.max(Number(text), 0));

// Up to three figures that matter, so 61,843 becomes 61,900. Never down, because that would eat the profit.
export function roundUp(amount) {
    if (amount <= 0) return 0;
    const step = 10 ** Math.max(Math.floor(Math.log10(amount)) - 2, -2);
    return Number((Math.ceil(Number((amount / step).toFixed(6))) * step).toFixed(2));
}

export function workOut(form, { units, speed, working_hours: workingHours }) {
    const loaded = value(form.distance);
    const total = loaded * (1 + value(form.empty_percent) / 100);
    const use = value(form.consumption);
    const volume = units.volume_per_gallon
        ? (use > 0 ? (total / use) * Number(units.volume_per_gallon) : 0) // miles per gallon
        : (total * use) / 100;
    // Half days, because a truck that is back at noon can work again
    const usualDays = Math.max(Math.ceil(((total / speed + value(form.stop_hours)) / workingHours) * 2 - 0.0001) / 2, 0.5);
    const days = form.days === '' ? usualDays : value(form.days);
    const costs = {
        fuel: volume * value(form.fuel_price), road: total * value(form.road_rate), truck: total * value(form.truck_rate),
        days: days * value(form.day_rate), extra: value(form.extra),
    };
    const cost = Object.values(costs).reduce((sum, one) => sum + one, 0);
    const suggested = roundUp(cost / (1 - Math.min(value(form.profit_percent), 90) / 100));
    const price = form.price === '' ? suggested : value(form.price);
    const profit = price - cost;
    return { total, empty: total - loaded, volume, days, usualDays, costs, cost, suggested, price, profit, percent: price > 0 ? (profit / price) * 100 : 0 };
}
