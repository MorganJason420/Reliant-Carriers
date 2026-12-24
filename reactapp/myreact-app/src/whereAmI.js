// Asks the phone or computer where it is. Gives {} if the driver says no, or if it
// takes too long, because the duty change matters more than its location.
export const whereAmI = () => new Promise((resolve) => {
    if (!navigator.geolocation) {
        resolve({});
        return;
    }
    navigator.geolocation.getCurrentPosition(
        ({ coords }) => resolve({ lat: coords.latitude, lng: coords.longitude }),
        () => resolve({}),
        { timeout: 8000, maximumAge: 60000 },
    );
});
