import { formatMinutes } from './dutyTime';

// Wording for the steps in steps.py
export const stepNames = {
    arrived_pickup: 'Arrived at pickup',
    loaded: 'Loaded',
    left_pickup: 'Left pickup',
    arrived_drop_off: 'Arrived at drop-off',
    delivered: 'Delivered',
};
export const stopNames = { pickup: 'Pickup', drop_off: 'Drop-off' };

// The clock in words, for one stop from Django
export const waitingText = ({ waited_minutes: waited, over_minutes: over }) => {
    if (waited == null) return 'Not known, because a step was missed';
    return over > 0 ? `${formatMinutes(waited)}, ${formatMinutes(over)} over the free time` : `${formatMinutes(waited)}, within the free time`;
};
