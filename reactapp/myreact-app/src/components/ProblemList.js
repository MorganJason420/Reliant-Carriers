import { formatTime } from '../tripText';
import { Lamp } from './TruckParts';

const lampOf = ({ closed_at: closed, is_unsafe: unsafe }) => (closed ? 'valid' : unsafe ? 'expired' : 'expires_soon');

// Problems with trucks, open or ended. nameOf gives the title of one, and children what can be done with it.
function ProblemList({ problems, nameOf = ({ part }) => part, renderActions }) {
    return (
        <ul className="lamp-list care-list">
            {problems.map((one) => (
                <li key={one.id}>
                    <Lamp status={lampOf(one)} />
                    <span>
                        {nameOf(one)}
                        <small>{one.safety_text}.{one.note && ` "${one.note}"`}</small>
                        <small>{['Reported', one.reported_by && ` by ${one.reported_by}`, ` ${formatTime(one.reported_at)}`, one.place && `, near ${one.place}`, one.sent_at && ', sent later'].filter(Boolean).join('')}.</small>
                        {one.held_by && !one.closed_at && <small>{one.held_by} in the office took it off the road.</small>}
                        {one.closed_at && <small><strong>{one.repair ? `Repaired: ${one.repair}` : `Closed without a repair: ${one.outcome}`}</strong> {one.closed_by && `(${one.closed_by}, ${formatTime(one.closed_at)})`}</small>}
                        {renderActions?.(one)}
                    </span>
                </li>
            ))}
        </ul>
    );
}

export default ProblemList;
