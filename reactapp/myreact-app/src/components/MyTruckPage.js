import '../components.css';
import { getMyTruck } from '../api';
import { useOutbox } from '../outbox';
import { useLive } from '../useLive';
import { useWhenSent } from '../useSaved';
import ProblemList from './ProblemList';
import ReportProblem from './ReportProblem';
import WaitingList from './WaitingList';

// For drivers: what is wrong with the truck, a form to report more, and how earlier reports ended
function MyTruckPage({ onLogout }) {
    const { data, message, reload } = useLive(getMyTruck, onLogout, 'We could not load your truck. Please check your connection.', true, 'my-truck');
    const waiting = useOutbox().filter((item) => item.type === 'problem' && !item.problem);
    useWhenSent(waiting.length, false, reload);
    const names = Object.fromEntries(data?.parts || []);
    return (
        <div className="trips-page">
            <header className="page-head"><div><h1 className="info-title">MY TRUCK</h1><p>Report anything that is wrong with it. Your office sees it, and you see here how it ended.</p></div></header>
            <p role="status">{message}</p>
            {data?.trucks.map((truck) => (
                <section className="trip-section" key={truck.id}>
                    <div className="record-title"><h2>{truck.name}</h2>{truck.is_current && <span className="chip in_progress">On your trip now</span>}</div>
                    <p className="trip-note">{truck.model}</p>
                    {truck.problems.some(({ is_unsafe: unsafe }) => unsafe) && <p className="care-stop"><strong>Do not drive this truck.</strong> Someone reported that it is not safe, and it has not been repaired yet.</p>}
                    {truck.problems.length ? <ProblemList problems={truck.problems} /> : <p>No open problems.</p>}
                </section>
            ))}
            {data && (
                <section className="trip-section">
                    <h2>REPORT A PROBLEM</h2>
                    <WaitingList items={waiting} text={({ part }) => names[part]} />
                    {data.trucks.length === 0 ? <p>You can report a problem once you have a trip with a truck.</p>
                        : <ReportProblem trucks={data.trucks} parts={data.parts} safeties={data.safeties} onSaved={reload} onLogout={onLogout} />}
                    <p className="trip-note">In danger, or in an accident? Use the SOS page instead. This report does not replace the daily vehicle check your country asks for.</p>
                </section>
            )}
            {data?.ended.length > 0 && (
                <section className="trip-section"><h2>YOUR EARLIER REPORTS</h2><ProblemList problems={data.ended} nameOf={({ truck, part }) => `${truck}: ${part.toLowerCase()}`} /></section>
            )}
        </div>
    );
}

export default MyTruckPage;
