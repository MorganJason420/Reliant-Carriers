import { useCallback, useState } from 'react';
import { getExpenses, removeExpense } from '../api';
import { keepAndSend, useWaiting } from '../outbox';
import { formatMoney, formatTime } from '../tripText';
import { useLive } from '../useLive';
import { useWhenSent } from '../useSaved';
import { whereAmI } from '../whereAmI';
import FormBox from './FormBox';
import WaitingList from './WaitingList';

const empty = { kind: '', amount: '', note: '' };

// Tolls, border fees and other costs. Drivers see their own, and the office sees all of them.
function ExpenseLog({ tripId, onChanged, onLogout }) {
    const getData = useCallback(() => getExpenses(tripId), [tripId]);
    const { data, message: loading, reload } = useLive(getData, onLogout, 'We could not load the expenses for this trip. Please check your connection.', true, `expenses-${tripId}`);
    const waiting = useWaiting('expense', tripId);
    const [form, setForm] = useState(empty);
    const [currency, setCurrency] = useState(null); // null means the usual one, from Django
    const [errors, setErrors] = useState({});
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);

    useWhenSent(waiting.length, isSaving, () => { setMessage(''); reload(); onChanged?.(); });

    if (!data?.expenses) return null;

    const run = async (send, done) => {
        setErrors({});
        setMessage('Saving...');
        setIsSaving(true);
        try {
            if (await send() === false) {
                setMessage('No signal. This expense is kept on your phone and sent when the signal returns.');
                return true;
            }
            await reload();
            onChanged?.();
            setMessage(done);
            return true;
        } catch (error) {
            const reasons = error.response?.data;
            if (error.response?.status === 401) onLogout();
            else if (reasons?.detail) setMessage(reasons.detail);
            else if (error.response?.status === 400) {
                setErrors(reasons);
                setMessage('Please check the details above.');
            } else setMessage('That was not saved. Please check your connection and try again.');
            return false;
        } finally {
            setIsSaving(false);
        }
    };
    const handleSubmit = async (e) => {
        e.preventDefault();
        const at = Date.now(); // finding the place takes a moment
        const isSaved = await run(
            async () => keepAndSend('expense', tripId, { ...form, currency: currency ?? data.currency, ...await whereAmI() }, at), 'The expense has been saved.',
        );
        if (isSaved) setForm(empty);
    };
    const handleRemove = (expense) => {
        const text = `${expense.kind}, ${formatMoney(expense.amount, expense.currency)}`;
        if (window.confirm(`Remove this expense? ${text}`)) run(() => removeExpense(tripId, expense.id), 'The expense has been removed.');
    };
    const box = (name) => ({ id: `expense-${name}`, value: form[name], error: errors[name], onChange: (value) => setForm({ ...form, [name]: value }) });

    return (
        <section className="trip-section">
            <h2>EXPENSES</h2>
            {data.expenses.length === 0 ? <p>No expenses have been added yet. Fuel is counted on its own.</p> : (
                <>
                    <dl className="trip-facts"><div><dt>Total</dt><dd>{data.totals.map((total) => formatMoney(total.amount, total.currency)).join(' + ')}</dd></div></dl>
                    <ul className="money-list">
                        {data.expenses.map((expense) => (
                            <li key={expense.id}>
                                <span>
                                    <strong>{expense.kind}</strong>
                                    <small>{[formatTime(expense.spent_at), expense.place && `near ${expense.place}`, expense.added_by, expense.note, expense.sent_at && 'sent later'].filter(Boolean).join(', ')}</small>
                                </span>
                                <strong>{formatMoney(expense.amount, expense.currency)}</strong>
                                {data.can_change && (
                                    <button
                                        type="button" className="plain-button" disabled={isSaving} onClick={() => handleRemove(expense)}
                                        aria-label={`Remove ${expense.kind}, ${formatMoney(expense.amount, expense.currency)}`}
                                    >
                                        Remove
                                    </button>
                                )}
                            </li>
                        ))}
                    </ul>
                </>
            )}
            <WaitingList items={waiting} text={({ kind, amount, currency: money }) => `${Object.fromEntries(data.kinds)[kind]}, ${formatMoney(amount, money)}`} />
            {data.can_change && (
                <form className="profile-form fuel-form" onSubmit={handleSubmit}>
                    <FormBox label="What was it for?" type="select" options={data.kinds} required {...box('kind')} />
                    <FormBox label="Amount" type="number" min="0.01" step="0.01" inputMode="decimal" required {...box('amount')} />
                    <FormBox
                        id="expense-currency" label="Expense currency" type="select" options={data.currencies.map((one) => [one, one])} required
                        value={currency ?? data.currency ?? ''} error={errors.currency} onChange={setCurrency}
                    />
                    <FormBox label="Note (optional)" maxLength={200} {...box('note')} />
                    <button className="profile-save" type="submit" disabled={isSaving}>Add expense</button>
                </form>
            )}
            <p role="status" className="after-form">{message || loading}</p>
        </section>
    );
}

export default ExpenseLog;
