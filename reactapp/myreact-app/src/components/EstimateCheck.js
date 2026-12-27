import { useCallback } from 'react';
import { getComparison } from '../api';
import { workOut } from '../estimate';
import { formatMoney } from '../tripText';
import { useLive } from '../useLive';

const SAME = 5; // percent. Closer than this is as good as right.

// What a job was expected to cost beside what it really cost (see compare.py). Only for owners, inside the money of a trip.
function EstimateCheck({ tripId, onLogout }) {
    const getData = useCallback(() => getComparison(tripId), [tripId]);
    const { data } = useLive(getData, onLogout, '');
    if (!data?.expected) return null;
    const { expected, real, units, currency } = data;
    if (!data.is_finished) return <p className="trip-note">Once this trip is delivered, you can compare it with your estimate here.</p>;

    const money = (amount) => formatMoney(amount, currency);
    const perUnit = units.distance === 'km' ? 'km' : 'mile';
    const plan = workOut({ ...expected, price: data.price }, data);
    const { repairs, ...figures } = real;
    const after = workOut({ ...expected, ...figures, price: data.price }, data);
    const lines = [
        ['fuel_price', `Fuel price for one ${units.volume}`, money, 'No fuel was added in this currency'],
        ['consumption', `Fuel use (${units.consumption})`, Number, 'It needs two full tanks'],
        ['road_rate', `Road costs for each ${perUnit}`, money, 'No expenses were added in this currency'],
        ['stop_hours', 'Loading and unloading (hours)', Number, 'A step was missed'],
    ].map(([name, label, show, missing]) => {
        const [before, now] = [expected[name], real[name]];
        if (now == null) return { name, label, before: before === '' ? 'Not counted' : show(before), now: 'Not known', verdict: missing };
        if (before === '' || Number(before) === 0) return { name, label, before: before === '' ? 'Not counted' : show(before), now: show(now), verdict: 'Nothing to compare with' };
        const change = Math.round((Number(now) / Number(before) - 1) * 100);
        // Miles per gallon are the other way round: less is worse
        const isWorse = (change > 0) !== (name === 'consumption' && Boolean(units.volume_per_gallon));
        const isSame = Math.abs(change) < SAME;
        return { name, label, before: show(before), now: show(now), verdict: isSame ? 'As expected' : `${Math.abs(change)}% ${change > 0 ? 'more' : 'less'}`, tone: isSame ? 'completed' : isWorse ? 'late' : 'completed' };
    });
    const isKnown = lines.some((line) => real[line.name] != null);
    const gap = after.cost - plan.cost;
    const isClose = Math.abs(gap) < (plan.cost * SAME) / 100;

    return (
        <div className="estimate-check">
            <h3>Estimate against real cost</h3>
            {!isKnown ? <p>Nothing was recorded on this trip that can be compared. Add fuel, expenses and trip steps to learn from it.</p> : (
                <>
                    <p>
                        {isClose ? <strong>Your estimate was right.</strong> : <strong>It cost about {money(Math.abs(gap))} {gap > 0 ? 'more' : 'less'} than expected.</strong>}
                        {' '}You planned {money(plan.cost)}. The same sum with the real figures is {money(after.cost)}.
                    </p>
                    <div className="table-scroll">
                        <table>
                            <thead><tr><th scope="col">Figure</th><th scope="col">Expected</th><th scope="col">Real</th><th scope="col">Difference</th></tr></thead>
                            <tbody>
                                {lines.map((line) => (
                                    <tr key={line.name}><th scope="row">{line.label}</th><td>{line.before}</td><td>{line.now}</td><td>{line.tone ? <span className={`chip ${line.tone}`}>{line.verdict}</span> : <small>{line.verdict}</small>}</td></tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                    <p className={after.profit < 0 ? 'loss' : ''}>
                        At a price of {money(data.price)}, {after.profit < 0 ? `you lost about ${money(-after.profit)}` : `you kept about ${money(after.profit)}`}. You expected {plan.profit < 0 ? 'to lose' : 'to keep'} {money(Math.abs(plan.profit))}.
                    </p>
                </>
            )}
            {Number(repairs) > 0 && <p className="trip-note">{money(repairs)} of repairs on this trip is not in this sum, because repairs are spread over all your trips.</p>}
            <p className="trip-note">This counts the empty way back, and the truck and driver for each day, as in your estimate. The profit above only counts what was recorded on this trip, so the two differ.</p>
        </div>
    );
}

export default EstimateCheck;
