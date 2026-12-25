// The last answers from Django for the driver's own pages, so they still open without a signal.
// Kept for one person, and removed when they log out.
const START = 'last:';
const keyFor = (name) => `${START}${JSON.parse(localStorage.getItem('user') || 'null')?.username}:${name}`;

export function forgetPages() {
    Object.keys(localStorage).filter((key) => key.startsWith(START)).forEach((key) => localStorage.removeItem(key));
}

export function keepPage(name, data) {
    try {
        localStorage.setItem(keyFor(name), JSON.stringify(data));
    } catch {
        forgetPages(); // the phone's space is full, and what a driver pressed needs it more
    }
}

export const lastPage = (name) => JSON.parse(localStorage.getItem(keyFor(name)) || 'null');
