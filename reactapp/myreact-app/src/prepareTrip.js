import { getBorder, getDuty, getExpenses, getFuel, getRest, getRoute, getStops, getTrip, getTripSites } from './api';
import { keepPage } from './lastPages';

const parts = { trip: getTrip, duty: getDuty, fuel: getFuel, expenses: getExpenses, border: getBorder, route: getRoute, stops: getStops, rest: getRest, sites: getTripSites };

// Puts the driver's trip on the phone while there is a signal, so its page opens later without one
export function prepareTrip(id) {
    Object.entries(parts).forEach(([name, get]) => {
        get(id).then(({ data }) => keepPage(`${name}-${id}`, data)).catch(() => {});
    });
}
