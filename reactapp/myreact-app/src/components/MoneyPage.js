import { useCallback, useState } from 'react';
import { Link } from 'react-router-dom';
import '../components.css';
import { getMoney } from '../api';
import { formatDate, formatMoney } from '../tripText';
import { useLive } from '../useLive';

const periods = [[30, '30 days'], [90, '90 days'], [365, 'A year']];
const count = (number, one, many) => `${number} ${number === 1 ? one : many}`;

// Loses money: red, with the word too, so it never depends on colour alone
const Profit = ({ amount, currency }) => (
    <strong className={Number(amount) < 0 ? 'loss' : ''}>{formatMoney(amount, currency)}{Number(amount) < 0 && <span className="chip late">Loss</span>}</strong>
);

function Groups({ title, lines }) {
    return (
        <section className="trip-section">
            <h2>{title}</h2>
            <ul className="money-list">
                {lines.map((line) => (
                    <li key={`${line.name}-${line.currency}`}>
                        <span><strong>{line.name}</strong><small>{count(line.trips, 'trip', 'trips')}, earned {formatMoney(line.income, line.currency)}, cost {formatMoney(line.costs, line.currency)}</small></span>
                        <Profit amount={line.profit} currency={line.currency} />
                    </li>
                ))}
            </ul>
        </section>
    );
}

// Profit and what clients owe. Only for owners.
function MoneyPage({ onLogout }) {
    const [days, setDays] = useState(30);
    const getData = useCallback(() => getMoney(days), [days]);
    const { data, message } = useLive(getData, onLogout, 'We could not load your figures. Please check your connection.');
    const isReady = data?.totals && data.days === days;
    const missing = isReady && [
        data.no_price > 0 && `${count(data.no_price, 'trip has', 'trips have')} no price`,
        data.other_currency > 0 && `${count(data.other_currency, 'trip mixes', 'trips mix')} currencies`,
    ].filter(Boolean);

    return (
        <div className="trips-page">
            <header className="page-head">
                <div>
                    <h1 className="info-title">MONEY</h1>
                    <p>What your completed trips earned, what they cost, and what is left.</p>
                </div>
                <Link className="profile-save button-link" to="/invoices">Invoices</Link>
            </header>
            <div className="list-choice" role="group" aria-label="How far back to look">
                {periods.map(([value, label]) => <button key={value} type="button" className="plain-button" aria-pressed={days === value} onClick={() => setDays(value)}>{label}</button>)}
            </div>
            <p role="status">{message || (!isReady && 'Loading...')}</p>

            {isReady && (
                <>
                    {data.totals.map((total) => (
                        <section className="cluster money-total" key={total.currency} aria-label={`Totals in ${total.currency}`}>
                            <div><span>Earned</span><strong>{formatMoney(total.income, total.currency)}</strong></div>
                            <div><span>Costs</span><strong>{formatMoney(total.costs, total.currency)}</strong></div>
                            <div className="main"><span>{Number(total.profit) < 0 ? 'Loss' : 'Profit'}</span><strong>{formatMoney(total.profit, total.currency)}</strong></div>
                        </section>
                    ))}
                    {data.owed.length > 0 && (
                        <section className="trip-section">
                            <h2>WHAT CLIENTS OWE YOU, WITH TAX</h2>
                            <dl className="trip-facts big-facts">
                                {data.owed.map((line) => (
                                    <div key={line.currency}>
                                        <dt>Not paid yet</dt><dd>{formatMoney(line.unpaid, line.currency)}</dd>
                                        {Number(line.overdue) > 0 && <dd className="fact-note loss">Overdue: {formatMoney(line.overdue, line.currency)}</dd>}
                                    </div>
                                ))}
                            </dl>
                        </section>
                    )}
                    {missing.length > 0 && <section className="trip-section trip-warnings"><h2>NOT COUNTED</h2><p>{missing.join(', and ')}, so their profit is not known. Open a trip to add its price.</p></section>}
                    {data.counted === 0 ? <section className="trip-section"><p>No completed trips with a price in this time. Open a trip and set its price to begin.</p></section> : (
                        <>
                            <section className="trip-section">
                                <h2>TRIPS, LOSSES FIRST ({data.losing} LOST MONEY)</h2>
                                <ul className="money-list">
                                    {data.trips.map((trip) => (
                                        <li key={trip.id}>
                                            <span>
                                                <Link className="back-link" to={`/trips/${trip.id}`}>{trip.pickup || 'Unnamed place'} to {trip.drop_off || 'Unnamed place'}</Link>
                                                <small>{formatDate(trip.finished)}, {trip.truck}, {trip.client}, {trip.driver}{!trip.has_costs && ', no costs added'}</small>
                                            </span>
                                            <Profit amount={trip.profit} currency={trip.currency} />
                                        </li>
                                    ))}
                                </ul>
                                {data.counted > data.trips.length && <p className="trip-note">Showing the first {data.trips.length} of {data.counted}.</p>}
                            </section>
                            <div className="dash-pair"><Groups title="BY TRUCK" lines={data.trucks} /><Groups title="BY CLIENT" lines={data.clients} /></div>
                        </>
                    )}
                    <p className="trip-note">Profit is the price or invoice without tax, minus the fuel and expenses recorded on each trip. Wages, loans, insurance and repairs outside a trip are not included.</p>
                </>
            )}
        </div>
    );
}

export default MoneyPage;
