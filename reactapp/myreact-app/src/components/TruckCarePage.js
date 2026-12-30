import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import '../components.css';
import { addRepair, changeTruckProblem, deletePlan, getMaintenance, getTruckCare, removeRepair, saveServicePlan } from '../api';
import { formatDate, formatMoney } from '../tripText';
import { DocumentSection } from './Documents';
import FormBox from './FormBox';
import ProblemList from './ProblemList';
import ReportProblem from './ReportProblem';
import { Lamp } from './TruckParts';

const orNull = (value) => (value === '' ? null : value);

// A form that shows Django's reasons beside its boxes. run sends it, and returns false when it was not saved.
function useForm(initial, run) {
    const [form, setForm] = useState(initial);
    const [errors, setErrors] = useState({});
    const submit = async (e, details) => {
        e.preventDefault();
        setErrors({});
        await run(details, setErrors);
    };
    const box = (name, prefix) => ({ id: `${prefix}-${name}`, value: form[name], error: errors[name], onChange: (value) => setForm({ ...form, [name]: value }) });
    return { form, setForm, errors, submit, box };
}

function PlanForm({ plan, truck, isBusy, run, onCancel }) {
    const { form, submit, box } = useForm({
        name: plan?.name ?? '', every: plan?.every ?? '', every_months: plan?.every_months ?? '',
        starts_on: plan?.starts_on ?? '', start_odometer: plan?.start_odometer ?? '',
    }, (details, setErrors) => run(() => saveServicePlan(truck.id, plan?.id, details), 'The service plan was saved.', setErrors));
    const details = { ...form, every: orNull(form.every), every_months: orNull(form.every_months), start_odometer: orNull(form.start_odometer) };
    return (
        <form className="profile-form fuel-form" onSubmit={(e) => submit(e, details)}>
            <FormBox label="What needs to be done?" maxLength={60} required placeholder="Like oil and filters" {...box('name', 'plan')} />
            <FormBox label={`Every how many ${truck.unit}?`} type="number" min="100" step="1" inputMode="numeric" {...box('every', 'plan')} />
            <FormBox label="Every how many months?" type="number" min="1" max="120" step="1" inputMode="numeric" {...box('every_months', 'plan')} />
            <FormBox label="Last done on" type="date" required max={truck.today} {...box('starts_on', 'plan')} />
            <FormBox label={`Odometer then (${truck.unit})`} type="number" min="0" step="1" inputMode="numeric" required={form.every !== ''} {...box('start_odometer', 'plan')} />
            <p className="wide-box trip-note">Fill in a distance, a number of months, or both. With both, whichever comes first counts. Follow the book of the truck.{plan && plan.last_on !== plan.starts_on && ' This plan now counts from its latest repair, below.'}</p>
            <div className="form-buttons">
                <button className="profile-save" type="submit" disabled={isBusy}>Save the plan</button>
                <button className="plain-button" type="button" onClick={onCancel}>Cancel</button>
            </div>
        </form>
    );
}

function RepairForm({ truck, isBusy, run, onCancel }) {
    const [done, setDone] = useState({ plans: [], problems: [] });
    const { form, errors, submit, box } = useForm({ done_on: truck.today, work: '', workshop: '', odometer: '', cost: '', currency: truck.currency ?? '' },
        (details, setErrors) => run(() => addRepair(truck.id, details), 'The repair was saved.', setErrors));
    const toggle = (kind, id) => setDone({ ...done, [kind]: done[kind].includes(id) ? done[kind].filter((one) => one !== id) : [...done[kind], id] });
    const needsOdometer = truck.services.some(({ id, every }) => every && done.plans.includes(id));
    const lines = [...truck.problems.map(({ id, part }) => ['problems', id, `Repaired: ${part.toLowerCase()}`]), ...truck.services.map(({ id, name }) => ['plans', id, `Service done: ${name}`])];
    return (
        <form className="profile-form fuel-form" onSubmit={(e) => submit(e, { ...form, ...done, odometer: orNull(form.odometer), cost: orNull(form.cost) })}>
            <FormBox label="What was done?" maxLength={300} required {...box('work', 'repair')} />
            <FormBox label="Date" type="date" required max={truck.today} {...box('done_on', 'repair')} />
            <FormBox label={`Odometer (${truck.unit})${needsOdometer ? '' : ', optional'}`} type="number" min="0" step="1" inputMode="numeric" required={needsOdometer} {...box('odometer', 'repair')} />
            <FormBox label="Workshop (optional)" maxLength={100} {...box('workshop', 'repair')} />
            <FormBox label="Cost (optional)" type="number" min="0" step="0.01" inputMode="decimal" {...box('cost', 'repair')} />
            <FormBox label="Currency" type="select" options={truck.currencies.map((one) => [one, one])} {...box('currency', 'repair')} />
            {lines.length > 0 && (
                <fieldset className="choices wide-box">
                    <legend>What did this finish?</legend>
                    {lines.map(([kind, id, label]) => <label key={`${kind}-${id}`}><input type="checkbox" checked={done[kind].includes(id)} onChange={() => toggle(kind, id)} /><span>{label}</span></label>)}
                </fieldset>
            )}
            {errors.problems && <p className="field-error wide-box">{[].concat(errors.problems).join(' ')}</p>}
            <p className="wide-box trip-note">If a driver already added this as an expense on a trip, leave the cost empty, so it is not counted twice.</p>
            <div className="form-buttons">
                <button className="profile-save" type="submit" disabled={isBusy}>Save the repair</button>
                <button className="plain-button" type="button" onClick={onCancel}>Cancel</button>
            </div>
        </form>
    );
}

function ProblemActions({ problem, truck, isBusy, run }) {
    const [isClosing, setIsClosing] = useState(false);
    const { form, submit, box } = useForm({ outcome: '' }, (details, setErrors) => run(() => changeTruckProblem(truck.id, problem.id, details), 'The problem was closed.', setErrors));
    if (isClosing) {
        return (
            <form className="care-close" onSubmit={(e) => submit(e, { action: 'close', outcome: form.outcome.trim() })}>
                <FormBox label="What was found, and who checked it? The driver sees this." maxLength={300} required {...box('outcome', `close-${problem.id}`)} />
                <div className="form-buttons">
                    <button type="submit" className="profile-save" disabled={isBusy || !form.outcome.trim()}>Close the problem</button>
                    <button type="button" className="plain-button" onClick={() => setIsClosing(false)}>Cancel</button>
                </div>
            </form>
        );
    }
    return (
        <span className="form-buttons">
            {!problem.is_unsafe && <button type="button" className="plain-button" disabled={isBusy} onClick={() => run(() => changeTruckProblem(truck.id, problem.id, { action: 'hold' }), `${truck.name} is off the road until this is closed.`)}>Take it off the road</button>}
            <button type="button" className="plain-button" onClick={() => setIsClosing(true)}>No repair needed</button>
        </span>
    );
}

function History({ truck, isBusy, run }) {
    const remove = (one) => {
        if (window.confirm(`Remove this repair? ${one.work}. Problems it closed will be open again.`)) run(() => removeRepair(truck.id, one.id), 'The repair was removed.');
    };
    return (
        <section className="trip-section">
            <h2>Repair history</h2>
            {truck.totals.length > 0 && <dl className="trip-facts"><div><dt>Cost in the last 12 months</dt><dd>{truck.totals.map(({ amount, currency }) => formatMoney(amount, currency)).join(' + ')}</dd></div></dl>}
            {truck.history.length === 0 ? <p>No repairs have been saved yet.</p> : (
                <ul className="money-list">
                    {truck.history.map((one, i) => (
                        <li key={one.id ?? `trip-${i}`}>
                            <span>
                                <strong>{one.work}</strong>
                                <small>{[formatDate(one.done_on), one.workshop, one.odometer != null && `${one.odometer.toLocaleString()} ${truck.unit}`, one.added_by && `saved by ${one.added_by}`].filter(Boolean).join(', ')}</small>
                                {one.finished.length > 0 && <small>Finished: {one.finished.join(', ')}</small>}
                                {one.trip && <small>Paid on the road, on <Link className="back-link" to={`/trips/${one.trip}`}>trip {one.trip}</Link></small>}
                            </span>
                            {one.cost != null && <strong>{formatMoney(one.cost, one.currency)}</strong>}
                            {one.id && <button type="button" className="plain-button" disabled={isBusy} onClick={() => remove(one)} aria-label={`Remove ${one.work}`}>Remove</button>}
                        </li>
                    ))}
                </ul>
            )}
            {truck.history_total > truck.history.length && <p className="trip-note">Showing the latest {truck.history.length} of {truck.history_total}.</p>}
        </section>
    );
}

// One truck: its problems, service plans and repairs, for owners and dispatchers
function TruckCarePage({ onLogout }) {
    const { truckId } = useParams();
    const [truck, setTruck] = useState(null);
    const [lists, setLists] = useState(null); // the parts and answers of the report form
    const [open, setOpen] = useState(null); // 'repair', 'report', 'plan', or the id of a plan being changed
    const [message, setMessage] = useState('Loading this truck...');
    const [isBusy, setIsBusy] = useState(false);

    const load = useCallback(() => getTruckCare(truckId).then(({ data }) => { setTruck(data); setMessage(''); }).catch((error) => {
        if (error.response?.status === 401) onLogout();
        else setMessage(error.response?.status === 404 ? 'We could not find this truck.' : 'We could not load this truck. Please check your connection.');
    }), [truckId, onLogout]);
    useEffect(() => { load(); }, [load]);

    // Every change answers with the whole truck, so the page is right at once
    const run = async (send, done, setErrors) => {
        setIsBusy(true);
        setMessage('');
        try {
            const { data } = await send();
            setTruck(data);
            setOpen(null);
            setMessage(done);
        } catch (error) {
            const reasons = error.response?.data;
            if (error.response?.status === 401) onLogout();
            else if (error.response?.status === 400 && !reasons?.detail && setErrors) {
                setErrors(reasons);
                setMessage('That was not saved. Please check the details.');
            } else setMessage(reasons?.detail || 'That was not saved. Please check your connection and try again.');
        } finally {
            setIsBusy(false);
        }
    };
    const openReport = async () => {
        setOpen('report');
        if (lists) return;
        try {
            setLists((await getMaintenance()).data);
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else { setOpen(null); setMessage('We could not open the form. Please check your connection.'); }
        }
    };
    const removePlan = (plan) => {
        if (window.confirm(`Remove the plan "${plan.name}"? Its repairs stay in the history.`)) run(() => deletePlan(truck.id, plan.id), 'The plan was removed.');
    };
    const close = () => setOpen(null);

    return (
        <div className="trips-page">
            <Link className="back-link" to="/maintenance">Back to maintenance</Link>
            {truck && (
                <header className="page-head">
                    <div><h1 className="info-title">{truck.name}</h1><p>{truck.model}{truck.trip && <> | <Link className="back-link" to={`/trips/${truck.trip}`}>On trip {truck.trip}</Link></>}</p></div>
                    <span className="head-buttons">
                        <button type="button" className="plain-button" onClick={openReport}>Report a problem</button>
                        <button type="button" className="profile-save" onClick={() => setOpen('repair')}>Add a repair</button>
                    </span>
                </header>
            )}
            <p role="status">{message}</p>
            {truck && (
                <>
                    {truck.off_road && <p className="care-stop"><strong>Off the road: {truck.off_road}.</strong> It is left out of new trips until you save the repair, or what was found instead.</p>}
                    {open === 'repair' && <section className="trip-section"><h2>Add a repair</h2><RepairForm truck={truck} isBusy={isBusy} run={run} onCancel={close} /></section>}
                    {open === 'report' && lists && (
                        <section className="trip-section"><h2>Report a problem</h2>
                            <ReportProblem trucks={[truck]} parts={lists.parts} safeties={lists.safeties} onSaved={() => { close(); load(); }} onLogout={onLogout} />
                        </section>
                    )}
                    <div className="dash-pair">
                        <section className="trip-section">
                            <h2>Open problems ({truck.problems.length})</h2>
                            {truck.problems.length === 0 ? <p>Nobody has reported a problem that is still open.</p>
                                : <ProblemList problems={truck.problems} renderActions={(problem) => <ProblemActions problem={problem} truck={truck} isBusy={isBusy} run={run} />} />}
                        </section>
                        <section className="trip-section">
                            <h2>Odometer</h2>
                            <p className="big-number">{truck.odometer == null ? 'Not known' : `${truck.odometer.toLocaleString()} ${truck.unit}`}</p>
                            <p className="trip-note">{truck.read_on ? `The highest reading, from ${formatDate(truck.read_on)}. ${truck.per_week ? `Lately about ${truck.per_week.toLocaleString()} ${truck.unit} a week.` : 'It takes two weeks of readings to see how much it drives.'}` : 'It comes from the readings drivers add with fuel, and from repairs.'}</p>
                        </section>
                    </div>
                    <section className="trip-section">
                        <div className="record-title"><h2>Service plans</h2>{open !== 'plan' && <button type="button" className="plain-button" onClick={() => setOpen('plan')}>Add a plan</button>}</div>
                        {open === 'plan' && <PlanForm truck={truck} isBusy={isBusy} run={run} onCancel={close} />}
                        {truck.services.length === 0 && open !== 'plan' && <p>No plans yet. Add one, and the agent warns you before a service is due.</p>}
                        {truck.services.length > 0 && (
                            <ul className="lamp-list care-list wide-rows">
                                {truck.services.map((plan) => (
                                    <li key={plan.id}>
                                        <Lamp status={plan.status} />
                                        {open === plan.id ? <div><PlanForm plan={plan} truck={truck} isBusy={isBusy} run={run} onCancel={close} /></div> : (
                                            <span>
                                                {plan.name}
                                                <small><strong>{plan.due[0].toUpperCase() + plan.due.slice(1)}</strong></small>
                                                <small>Every {[plan.every && `${plan.every.toLocaleString()} ${truck.unit}`, plan.every_months && (plan.every_months === 1 ? 'month' : `${plan.every_months} months`)].filter(Boolean).join(' or ')}. Last done {formatDate(plan.last_on)}.</small>
                                                <span className="form-buttons">
                                                    <button type="button" className="plain-button" onClick={() => setOpen(plan.id)} aria-label={`Change ${plan.name}`}>Change</button>
                                                    <button type="button" className="plain-button" disabled={isBusy} onClick={() => removePlan(plan)} aria-label={`Remove ${plan.name}`}>Remove</button>
                                                </span>
                                            </span>
                                        )}
                                    </li>
                                ))}
                            </ul>
                        )}
                        <p className="trip-note">Dates marked "around" are a guess from how much the truck drove lately.</p>
                    </section>
                    <DocumentSection owner="truck" id={truck.id} onLogout={onLogout} />
                    <History truck={truck} isBusy={isBusy} run={run} />
                    {truck.ended.length > 0 && <section className="trip-section"><h2>Closed problems</h2><ProblemList problems={truck.ended} /></section>}
                </>
            )}
        </div>
    );
}

export default TruckCarePage;
