import { useCallback, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { getTripMoney, makeInvoice, setPrice } from '../api';
import { formatMinutes } from '../dutyTime';
import { formatDate, formatMoney } from '../tripText';
import { useLive } from '../useLive';
import EstimateCheck from './EstimateCheck';
import FormBox from './FormBox';
import { InvoiceStatus } from './InvoicePage';

function PriceForm({ money, onSave, onCancel, isSaving, errors }) {
    const [price, setValue] = useState(money.price ?? '');
    const [currency, setCurrency] = useState(money.price_currency || money.usual_currency || '');
    const handleSubmit = (e) => {
        e.preventDefault();
        onSave({ price: price === '' ? null : price, currency });
    };
    return (
        <form className="profile-form fuel-form" onSubmit={handleSubmit}>
            <FormBox id="price" label="Price the client pays, without tax" type="number" min="0" step="0.01" inputMode="decimal" value={price} error={errors.price} onChange={setValue} />
            <FormBox id="price-currency" label="Price currency" type="select" options={money.currencies.map((one) => [one, one])} required value={currency} error={errors.currency} onChange={setCurrency} />
            <div className="form-buttons">
                <button className="profile-save" type="submit" disabled={isSaving}>Save price</button>
                <button className="plain-button" type="button" onClick={onCancel}>Cancel</button>
            </div>
        </form>
    );
}

const waitingProblem = {
    no_rate: 'Add a waiting fee per hour to this client to charge for it.',
    other_currency: 'It is not charged, because the client\'s waiting fee and this price use different currencies.',
};

const fuelProblem = {
    no_price: () => 'There is no official diesel price for the day of the pickup, so nothing is added.',
    within_limit: ({ change }) => `Diesel changed by ${change}, which is within the limit you agreed, so nothing is added.`,
};

function InvoiceForm({ money, onSave, onCancel, isSaving, errors }) {
    const { waiting, fuel, new_invoice: usual } = money;
    const [form, setForm] = useState({ due_on: usual.due_on, tax_percent: usual.tax_percent, notes: usual.notes, include_waiting: Number(waiting.fee) > 0, include_fuel: Boolean(Number(fuel?.amount)) && !fuel.was_priced });
    const box = (name) => ({ id: `invoice-${name}`, value: form[name], error: errors[name], onChange: (value) => setForm({ ...form, [name]: value }) });
    return (
        <form className="profile-form fuel-form" onSubmit={(e) => { e.preventDefault(); onSave(form); }}>
            <FormBox label="Pay before" type="date" required {...box('due_on')} />
            <FormBox label="Tax or VAT (%)" type="number" min="0" max="100" step="0.01" required {...box('tax_percent')} />
            <FormBox label="How to pay, your address and tax number" type="textarea" isWide maxLength={1000} {...box('notes')} />
            {Number(waiting.fee) > 0 && (
                <label className="tick wide-box">
                    <input type="checkbox" checked={form.include_waiting} onChange={(e) => setForm({ ...form, include_waiting: e.target.checked })} />
                    {' '}Add the waiting fee: {formatMoney(waiting.fee, waiting.currency)}
                </label>
            )}
            {Boolean(Number(fuel?.amount)) && (
                <div className="wide-box">
                    <label className="tick">
                        <input type="checkbox" checked={form.include_fuel} onChange={(e) => setForm({ ...form, include_fuel: e.target.checked })} />
                        {' '}{Number(fuel.amount) > 0 ? 'Add the fuel surcharge' : 'Take off the fuel reduction'}: {formatMoney(fuel.amount, money.price_currency)}
                    </label>
                    <p className="trip-note">{fuel.note}{fuel.was_priced && ' It is not ticked, because this price was worked out with a newer fuel price. Adding it could charge the client twice.'}</p>
                </div>
            )}
            <p className="wide-box">An invoice can&apos;t be edited later. If something is wrong, you cancel it and make a new one.</p>
            <div className="form-buttons">
                <button className="orange-button" type="submit" disabled={isSaving}>Create invoice</button>
                <button className="plain-button" type="button" onClick={onCancel}>Cancel</button>
            </div>
        </form>
    );
}

// What this trip earned and cost. Only for owners.
function TripMoney({ tripId, onLogout }) {
    const getData = useCallback(() => getTripMoney(tripId), [tripId]);
    const { data: money, message: loading, reload } = useLive(getData, onLogout, 'We could not load the money for this trip. Please check your connection.');
    const [open, setOpen] = useState(''); // price or invoice
    const [errors, setErrors] = useState({});
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);
    const navigate = useNavigate();

    if (!money?.cost_lines) return null;
    const { invoice, waiting, fuel, problem, profit, currency } = money;

    const run = async (send, after) => {
        setErrors({});
        setMessage('Saving...');
        setIsSaving(true);
        try {
            await after(await send());
        } catch (error) {
            const reasons = error.response?.data;
            if (error.response?.status === 401) onLogout();
            else if (error.response?.status === 400 && !reasons?.detail) {
                setErrors(reasons);
                setMessage('Please check the details above.');
            } else setMessage(reasons?.detail || 'That was not saved. Please try again.');
        } finally {
            setIsSaving(false);
        }
    };
    const savePrice = (details) => run(() => setPrice(tripId, details), async () => {
        await reload();
        setOpen('');
        setMessage('The price has been saved.');
    });
    const saveInvoice = (details) => run(() => makeInvoice(tripId, details), ({ data }) => navigate(`/invoices/${data.id}`));
    const show = (name) => { setOpen(name); setErrors({}); setMessage(''); };

    const nextStep = () => {
        if (invoice || money.can_invoice) return null;
        if (money.price == null) return 'Set a price to see the profit and make an invoice.';
        if (!money.has_client) return 'Choose a client for this trip to make an invoice.';
        return money.is_finished ? null : 'You can make an invoice once this trip is delivered.';
    };

    return (
        <section className="trip-section trip-money">
            <h2>MONEY <span className="chip">Only owners see this</span></h2>
            <dl className="trip-facts big-facts">
                <div>
                    <dt>{invoice ? 'Invoiced, without tax' : 'Price'}</dt>
                    <dd>{money.income == null ? 'Not set' : formatMoney(money.income, currency)}</dd>
                </div>
                <div>
                    <dt>Costs</dt>
                    <dd>{money.costs.length ? money.costs.map((cost) => formatMoney(cost.amount, cost.currency)).join(' + ') : 'None yet'}</dd>
                </div>
                <div>
                    <dt>{Number(profit) < 0 ? 'Loss' : 'Profit'}{!money.is_finished && ' so far'}</dt>
                    <dd className={Number(profit) < 0 ? 'loss' : ''}>{profit == null ? 'Not known' : formatMoney(profit, currency)}</dd>
                </div>
            </dl>
            {problem === 'other_currency' && <p className="trip-note">The costs and the price use different currencies, so the profit can&apos;t be worked out.</p>}
            {money.cost_lines.length > 0 && (
                <ul className="money-list">
                    {money.cost_lines.map((line) => <li key={`${line.name}-${line.currency}`}><span>{line.name}</span><strong>{formatMoney(line.amount, line.currency)}</strong></li>)}
                </ul>
            )}
            {!invoice && waiting.over_minutes > 0 && (
                <p className="waiting-money">
                    <strong>Waiting to charge: {formatMinutes(waiting.over_minutes)}{Number(waiting.fee) > 0 && `, ${formatMoney(waiting.fee, waiting.currency)}`}</strong>
                    {' '}{waiting.is_running && 'The clock is still running. '}{waitingProblem[waiting.problem] || 'It counts as income once it is on an invoice.'}
                </p>
            )}
            {!invoice && fuel && (
                <p className="waiting-money">
                    <strong>Fuel agreement{Number(fuel.amount) ? `: ${formatMoney(fuel.amount, money.price_currency)}` : ''}</strong>
                    {' '}{fuelProblem[fuel.problem]?.(fuel) || `Diesel is ${fuel.change} ${Number(fuel.amount) > 0 ? 'dearer' : 'cheaper'} than agreed. You choose on the invoice whether it counts.`}
                </p>
            )}
            {!invoice && waiting.is_missing && <p className="trip-note">A step was missed, so some waiting could not be measured.</p>}
            {invoice && (
                <p className="waiting-money">
                    <Link className="back-link" to={`/invoices/${invoice.id}`}>{invoice.name}</Link> <InvoiceStatus status={invoice.status} /> {formatMoney(invoice.total, invoice.currency)}, due {formatDate(invoice.due_on)}
                </p>
            )}
            {nextStep() && <p className="trip-note">{nextStep()}</p>}

            {open === 'price' && <PriceForm money={money} errors={errors} isSaving={isSaving} onSave={savePrice} onCancel={() => show('')} />}
            {open === 'invoice' && <InvoiceForm money={money} errors={errors} isSaving={isSaving} onSave={saveInvoice} onCancel={() => show('')} />}
            {!open && !invoice && (
                <div className="form-buttons money-buttons">
                    {money.can_invoice && <button className="profile-save" type="button" onClick={() => show('invoice')}>Make an invoice</button>}
                    <button className={money.price == null ? 'profile-save' : 'plain-button'} type="button" onClick={() => show('price')}>{money.price == null ? 'Set the price' : 'Change the price'}</button>
                </div>
            )}
            <p role="status" className="after-form">{message || loading}</p>
            <EstimateCheck key={money.price} tripId={tripId} onLogout={onLogout} />
        </section>
    );
}

export default TripMoney;
