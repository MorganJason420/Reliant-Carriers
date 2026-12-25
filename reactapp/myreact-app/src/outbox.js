import { useMemo, useSyncExternalStore } from 'react';
import { addExpense, addFuel, answerOffer, changeDuty, rateStop, saveBorderMoment, saveRest, saveStep } from './api';

// What a driver pressed, kept on the phone until Django has it, so nothing is lost without a signal.
// Each item: { id, user, type (see senders below), tripId, at, data, problem, reasons }
// at is when the button was pressed. problem is why Django refused it, when it did,
// and reasons is its whole answer.
const BOX = 'outbox';
const FORGET_AFTER = 30 * 24 * 60 * 60 * 1000; // for people who no longer use this phone
const senders = { step: saveStep, border: saveBorderMoment, duty: changeDuty, fuel: addFuel, expense: addExpense, rest: saveRest, offer: answerOffer, rating: rateStop };
const withKey = ['fuel', 'expense', 'rest']; // two can be exactly alike, so Django needs the key to know one that is sent twice
const listeners = new Set();

const readText = () => localStorage.getItem(BOX) || '[]';
const readAll = () => JSON.parse(readText());
const username = () => JSON.parse(localStorage.getItem('user') || 'null')?.username;
const write = (items) => {
    localStorage.setItem(BOX, JSON.stringify(items));
    listeners.forEach((listener) => listener());
};
const change = (id, changes) => write(readAll().map((item) => (item.id === id ? { ...item, ...changes } : item)));
export const removeItem = (id) => write(readAll().filter((item) => item.id !== id));

const subscribe = (listener) => {
    listeners.add(listener);
    window.addEventListener('storage', listener); // another tab changed it
    return () => {
        listeners.delete(listener);
        window.removeEventListener('storage', listener);
    };
};

// Everything the person logged in still has on this phone
export function useOutbox() {
    const text = useSyncExternalStore(subscribe, readText);
    const me = username();
    return useMemo(() => JSON.parse(text).filter((item) => item.user === me), [text, me]);
}

// Only what waits for one trip, oldest first
export function useWaiting(type, tripId) {
    const items = useOutbox();
    return useMemo(() => items.filter((item) => item.type === type && item.tripId === tripId && !item.problem), [items, type, tripId]);
}

const reasonOf = (error) => {
    const reasons = error.response.data;
    return reasons?.detail || Object.values(reasons || {}).flat().find((reason) => typeof reason === 'string' && reason.length < 200)
        || 'It was not accepted.';
};

async function sendInOrder() {
    for (;;) {
        const me = username();
        const item = readAll().find((one) => one.user === me && !one.problem);
        if (!item) return;
        // How long ago, not what time, so a phone with a wrong clock still gives the right moment
        const seconds = Math.max(Math.floor((Date.now() - item.at) / 1000), 0);
        try {
            await senders[item.type](item.tripId, { ...item.data, ...(withKey.includes(item.type) && { phone_key: item.id }), ...(seconds > 0 && { seconds_ago: seconds }) });
        } catch (error) {
            const status = error.response?.status;
            if (status === 401) throw error; // kept until they log in again
            if (!status || status >= 500 || status === 408 || status === 429) return; // tried again later
            change(item.id, { problem: reasonOf(error), reasons: error.response.data });
            continue;
        }
        removeItem(item.id);
    }
}

// One at a time, so the steps arrive in the order they were pressed
let sending = null;
export function sendAll() {
    if (!sending) sending = sendInOrder().finally(() => { sending = null; });
    return sending;
}

export function tryAgain(id) {
    change(id, { problem: undefined, reasons: undefined });
    return sendAll();
}

// Keeps it first, then tries to send it. Gives true if Django has it, false if it waits for a signal,
// and an error like the ones from axios if Django refused it.
export async function keepAndSend(type, tripId, data, at) {
    const id = `${at}-${Math.random()}`.slice(0, 40);
    const user = username();
    write([
        ...readAll().filter((item) => item.user === user || Date.now() - item.at < FORGET_AFTER),
        { id, user, type, tripId, at, data },
    ]);
    await sendAll();
    const item = readAll().find((one) => one.id === id);
    if (!item?.problem) return !item;
    removeItem(id);
    throw Object.assign(new Error(item.problem), { response: { status: 400, data: item.reasons || { detail: item.problem } } });
}
