// Django stores UTC. The date box shows and gives the time where this computer is.
export const toBox = (time) => {
    if (!time) return '';
    const date = new Date(time);
    return new Date(date - date.getTimezoneOffset() * 60 * 1000).toISOString().slice(0, 16);
};
export const toUtc = (boxTime) => new Date(boxTime).toISOString();
