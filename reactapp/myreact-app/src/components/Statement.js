import { Link } from 'react-router-dom';
import { formatMinutes } from '../dutyTime';
import { formatDate, formatMoney, formatMonth, formatTime } from '../tripText';

const moves = { invoice: 'Invoice', payment: 'Payment for', cancelled: 'Cancelled' };

function Money({ one, isSoFar }) {
    const money = (amount) => formatMoney(amount, one.currency);
    const end = isSoFar ? 'Owed now' : 'Owed at the end of the month';
    return (
        <section aria-label={`Amounts in ${one.currency}`}>
            <h2>{one.currency}</h2>
            <dl className="statement-sums">
                <div><dt>Owed before</dt><dd>{money(one.opening)}</dd></div>
                <div><dt>New invoices</dt><dd>+ {money(one.invoiced)}</dd></div>
                <div><dt>Payments</dt><dd>- {money(one.paid)}</dd></div>
                {Number(one.cancelled) !== 0 && <div><dt>Cancelled</dt><dd>- {money(one.cancelled)}</dd></div>}
                <div className="main"><dt>{end}</dt><dd>{money(one.closing)}</dd></div>
            </dl>
            {Number(one.overdue) > 0 && <p className="statement-late">{money(one.overdue)} of this {isSoFar ? 'is' : 'was'} overdue.</p>}
            {!isSoFar && one.owed_today !== one.closing && (
                <p className="statement-since">{Number(one.owed_today) === 0 ? 'All of it has been settled since then.' : <>Of these invoices, <strong>{money(one.owed_today)}</strong> is still to be paid today.</>}</p>
            )}

            <h3>What happened</h3>
            {one.lines.length === 0 ? <p>No new invoices and no payments.</p> : (
                <div className="table-scroll" tabIndex={0} role="region" aria-label={`What happened, in ${one.currency}`}>
                    <table>
                        <thead><tr><th scope="col">Date</th><th scope="col">What</th><th scope="col" className="amount">Amount</th><th scope="col" className="amount balance">Owed after</th></tr></thead>
                        <tbody>
                            {one.lines.map((line) => (
                                <tr key={`${line.kind}-${line.id}`}>
                                    <td>{formatDate(line.date)}</td>
                                    <td>{moves[line.kind]} {line.invoice}</td>
                                    <td className="amount">{money(line.amount)}</td>
                                    <td className="amount balance">{money(line.balance)}</td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            )}

            {one.open.length > 0 && (
                <>
                    <h3>{isSoFar ? 'Still to be paid' : 'Not paid at the end of the month'}</h3>
                    <div className="table-scroll" tabIndex={0} role="region" aria-label={`Not paid, in ${one.currency}`}>
                        <table>
                            <thead><tr><th scope="col">Invoice</th><th scope="col">Pay before</th><th scope="col">State</th><th scope="col" className="amount">Amount</th></tr></thead>
                            <tbody>
                                {one.open.map((line) => (
                                    <tr key={line.id}>
                                        <td>{line.invoice}</td>
                                        <td>{formatDate(line.due_on)}</td>
                                        <td>
                                            {line.paid_since ? `Paid on ${formatDate(line.paid_since)}` : line.cancelled_since ? `Cancelled on ${formatDate(line.cancelled_since)}`
                                                : line.days_late > 0 ? <strong className="loss">{line.days_late} {line.days_late === 1 ? 'day' : 'days'} late</strong> : 'Not due yet'}
                                        </td>
                                        <td className="amount">{money(line.amount)}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </>
            )}
        </section>
    );
}

function Proof({ proof, isOwner }) {
    const { delivered_at: delivered, waited_minutes: waited } = proof;
    const name = proof.is_cancelled ? `${proof.invoice} (cancelled)` : proof.invoice;
    return (
        <li>
            <div>
                <strong>{isOwner ? <Link className="back-link" to={`/invoices/${proof.id}`}>{name}</Link> : proof.code ? <a className="back-link" href={`/bill#${proof.code}`} target="_blank" rel="noopener noreferrer">{name}</a> : name}</strong>
                <span>{formatMoney(proof.total, proof.currency)}</span>
            </div>
            <div>
                {proof.pickup || 'Pickup'} to {proof.drop_off || 'drop-off'}
                <small>{[proof.truck && `Truck ${proof.truck}`, ...proof.cargo.map((item) => `${item.quantity.toLocaleString()} x ${item.description}`)].filter(Boolean).join(', ')}</small>
            </div>
            <div>
                {delivered ? <>Received{proof.receiver_name && ` by ${proof.receiver_name}`}{proof.is_signed ? ', signed' : ', not signed'}<small>{formatTime(delivered)}</small></> : 'No delivery was recorded in the app'}
            </div>
            <div>
                {waited == null ? 'Waiting time not fully recorded' : `Truck waited ${formatMinutes(waited)}`}
                <small>{proof.charged_minutes > 0 ? `${formatMinutes(proof.charged_minutes)} charged: ${formatMoney(proof.waiting_fee, proof.currency)} before tax` : 'No waiting charged'}</small>
            </div>
        </li>
    );
}

// One client and one month, the same for the owner and the client (see statements.py)
function Statement({ statement, isOwner = false }) {
    const { is_so_far: isSoFar, currencies, proofs } = statement;
    return (
        <article className="trip-section report statement">
            <header>
                <p>{statement.company}</p>
                <h1>Statement for {statement.client}</h1>
                <p>{formatMonth(statement.month)}{isSoFar && ', so far'}</p>
            </header>
            {currencies.length === 0 && <p>There were no invoices or payments, and nothing was owed.</p>}
            {currencies.map((one) => <Money key={one.currency} one={one} isSoFar={isSoFar} />)}
            {proofs.length > 0 && (
                <section>
                    <h2>The proof for each new invoice</h2>
                    <ul className="proof-list">{proofs.map((proof) => <Proof key={proof.id} proof={proof} isOwner={isOwner} />)}</ul>
                </section>
            )}
            <p className="trip-note">Made on {formatDate(statement.made_on)} from the invoices and what drivers recorded.{currencies.length > 1 && ' Amounts in different currencies are never added together.'} Waiting is both stops together, from when the truck arrived, or from the planned time if it was early.</p>
        </article>
    );
}

export default Statement;
