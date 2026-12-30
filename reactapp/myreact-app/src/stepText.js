import { formatMinutes } from './dutyTime';

// Wording for the steps in steps.py
// How far the driver's phone was from the gate of an exact place, or nothing when nobody knows
export const gateText = (step) => (step?.gate ? `${step.gate.metres < 1000 ? `${step.gate.metres} m` : `${(step.gate.metres / 1000).toFixed(1)} km`} from the gate of ${step.gate.name}` : '');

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
