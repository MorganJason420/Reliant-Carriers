import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { forgetUsualCosts, getEstimate, removePrice, savePrice, saveUsualCosts } from '../api';
import { workOut } from '../estimate';
import { formatDate, formatMoney } from '../tripText';
import FormBox from './FormBox';

const usual = ['consumption', 'fuel_price', 'road_rate', 'truck_rate', 'day_rate', 'empty_percent', 'profit_percent'];
const forJob = ['distance', 'stop_hours', 'days', 'extra', 'price'];
const howMany = (number) => number.toLocaleString(undefined, { maximumFractionDigits: 1 });

const startForm = (data, useSaved = true) => {
    if (useSaved && data.saved) return Object.fromEntries([...usual, ...forJob].map((name) => [name, data.saved[name] ?? '']));
    return {
        ...Object.fromEntries([...usual, 'stop_hours'].map((name) => [name, data.figures[name].value])),
        distance: data.distance ?? '', days: '', extra: '', price: '',
    };
};

function whereFrom({ source, value, note }, typed) {
    if (String(typed) !== String(value)) return value === '' ? 'Changed for this job' : `Changed for this job. Usually ${value}`;
    if (source === 'yours') return note ? `Your usual figure. ${note}` : 'Your usual figure';
    if (source === 'official') return `Official price: ${note}`;
    if (source === 'records') return `From your records: ${note}`;
    return source === 'start' ? 'Our starting figure. Please check it.' : 'Not in your records, so not counted yet';
}

// A price for one client request. Every figure can be changed, and nothing is saved until a button is pressed. Only for owners.
function PriceEstimate({ one, onSaved, onClose, onLogout }) {
    const [data, setData] = useState(null);
    const [form, setForm] = useState(null);
    const [errors, setErrors] = useState({});
    const [message, setMessage] = useState('Working it out...');
    const [isSaving, setIsSaving] = useState(false);

    const failed = useCallback((error, otherwise) => {
        const reasons = error.response?.data;
        if (error.response?.status === 401) onLogout();
        else if (error.response?.status === 400 && !reasons?.detail) {
            setErrors(reasons);
            setMessage('Please check the figures above.');
        } else setMessage(reasons?.detail || otherwise);
    }, [onLogout]);

    useEffect(() => {
        let isOn = true;
        getEstimate(one.id).then((response) => {
            if (!isOn) return;
            setData(response.data);
            setForm(startForm(response.data));
            setMessage('');
        }).catch((error) => isOn && failed(error, 'We could not work out a price. Please try again.'));
        return () => { isOn = false; };
    }, [one.id, failed]);

    if (!form) return <p role="status" className="price-estimate">{message}</p>;
    const { units, figures, currency } = data;
    const sum = workOut(form, data);
    const money = (amount) => formatMoney(amount, currency);
    const hasDistance = Number(form.distance) > 0;

    const run = async (send, after) => {
        setErrors({});
        setMessage('Saving...');
        setIsSaving(true);
        try {
            await after(await send());
        } catch (error) {
            failed(error, 'That was not saved. Please try again.');
        } finally {
            setIsSaving(false);
        }
    };
    const orNull = (names) => Object.fromEntries(names.map((name) => [name, form[name] === '' ? null : form[name]]));

    const save = () => run(
        () => savePrice(one.id, { currency, ...orNull([...usual, ...forJob]), price: sum.price.toFixed(2) }),
        () => {
            setForm({ ...form, price: sum.price.toFixed(2) });
            setData({ ...data, saved: { ...form, price: sum.price.toFixed(2) } });
            onSaved({ price: sum.price, currency });
            setMessage('Saved. It goes onto the trip when the request is accepted. The client has not been told.');
        },
    );
    const remove = () => run(() => removePrice(one.id), ({ data: fresh }) => {
        setData(fresh);
        setForm(startForm(fresh));
        onSaved(null);
        setMessage('The price has been removed.');
    });
    // Only what they typed themselves. The rest keeps following the records as those grow.
    const typed = usual.filter((name) => form[name] !== '' && (figures[name].source === 'yours' || String(form[name]) !== String(figures[name].value)));
    // Their figures and records may have changed, but what is typed for this job stays
    const refresh = async (text) => {
        setData({ ...(await getEstimate(one.id, currency)).data });
        setMessage(text);
    };
    const saveUsual = () => run(
        () => saveUsualCosts({ currency, ...Object.fromEntries(typed.map((name) => [name, form[name]])) }),
        () => refresh('Saved as your usual figures. The next request starts with them.'),
    );
    const forget = () => run(forgetUsualCosts, () => refresh('Forgotten. The next request starts with your records again.'));
    const change = (name) => (text) => setForm((old) => ({ ...old, [name]: text }));
    const changeCurrency = (chosen) => run(() => getEstimate(one.id, chosen), ({ data: fresh }) => {
        setData(fresh);
        const start = startForm(fresh);
        // Amounts in other money can't be converted, so only what isn't money is kept
        setForm(fresh.saved ? start : {
            ...form, fuel_price: start.fuel_price, road_rate: start.road_rate, truck_rate: start.truck_rate, day_rate: start.day_rate, extra: '', price: '',
        });
        setMessage(`Amounts are now in ${chosen}. Nothing was converted, so please check them.`);
    });

    const box = (name, label, hint, more) => (
        <div key={name}>
            <FormBox id={`price-${one.id}-${name}`} label={label} type="number" min="0" step="any" inputMode="decimal" value={form[name]} error={errors[name]} onChange={change(name)} {...more} />
            <small className="figure-note">{hint}</small>
        </div>
    );
    const known = (name, label, more) => box(name, label, whereFrom(figures[name], form[name]), more);
    const lines = [
        ['fuel', 'Fuel', `${howMany(sum.volume)} ${units.volume}s`], ['road', 'Road costs', `${howMany(sum.total)} ${units.distance}`],
        ['truck', 'Repairs, tyres and service', `${howMany(sum.total)} ${units.distance}`],
        ['days', 'Truck and driver', `${howMany(sum.days)} ${sum.days === 1 ? 'day' : 'days'}`], ['extra', 'Anything else', ''],
    ];
    const notCounted = [
        [!(Number(form.consumption) > 0 && Number(form.fuel_price) > 0), 'fuel'], [form.road_rate === '', 'road costs'],
        [form.truck_rate === '', 'repairs, tyres and service'], [form.day_rate === '', 'truck and driver for each day'],
    ].filter(([isMissing]) => isMissing).map(([, name]) => name);

    return (
        <form className="price-estimate" aria-label={`Price for ${one.company_name}`} onSubmit={(e) => { e.preventDefault(); save(); }}>
            <div className="price-figures">
                <h3>This job</h3>
                <div className="profile-form fuel-form">
                    {box('distance', `Distance with cargo (${units.distance})`, data.distance == null ? 'We found no road, so please type it' : `By road: ${data.distance.toLocaleString()} ${units.distance}${data.has_ferry ? ', with a ferry' : ''}`)}
                    {known('empty_percent', 'Driving back empty (%)', { max: 200 })}
                    {known('stop_hours', 'Loading and unloading (hours)')}
                    {box('days', 'Days the truck is busy', form.days === '' ? `Worked out: ${howMany(sum.usualDays)}` : `Changed. We worked out ${howMany(sum.usualDays)}`, { placeholder: String(sum.usualDays), max: 365 })}
                    {box('extra', `Anything else (${currency})`, 'Such as a border fee, a ferry or a guard')}
                </div>
                <h3>Your costs</h3>
                <div className="profile-form fuel-form">
                    <FormBox id={`price-${one.id}-currency`} label="Currency" type="select" options={data.currencies.map((code) => [code, code])} required value={currency} disabled={isSaving} error={errors.currency} onChange={changeCurrency} />
                    {known('fuel_price', `Fuel price for one ${units.volume}`)}
                    {known('consumption', `Fuel use (${units.consumption})`)}
                    {known('road_rate', `Tolls, parking and allowances for each ${units.distance === 'km' ? 'km' : 'mile'}`)}
                    {known('truck_rate', `Repairs, tyres and service for each ${units.distance === 'km' ? 'km' : 'mile'}`)}
                    {known('day_rate', 'Truck and driver for each day')}
                </div>
                <p className="trip-note">For each day, count wages, insurance and truck payments. Leave out allowances if they are in the road costs.</p>
                <div className="form-buttons">
                    <button className="plain-button" type="button" disabled={isSaving || typed.length === 0} onClick={saveUsual}>Save as my usual figures</button>
                    {data.has_usual && <button className="plain-button" type="button" disabled={isSaving} onClick={forget}>Forget my usual figures</button>}
                    <button className="plain-button" type="button" disabled={isSaving} onClick={() => { setForm(startForm(data, false)); setErrors({}); setMessage('Back to your usual figures. Nothing was saved.'); }}>Start again</button>
                </div>
            </div>

            <div className="price-answer">
                <h3>The price</h3>
                {!hasDistance ? <p>Type the distance to see a price.</p> : (
                    <>
                        <ul className="cost-bars">
                            {lines.filter(([name]) => sum.costs[name] > 0).map(([name, label, note]) => (
                                <li key={name}>
                                    <span>{label}{note && <small>{note}</small>}</span><strong>{money(sum.costs[name])}</strong>
                                    <i aria-hidden="true" style={{ width: `${(sum.costs[name] / sum.cost) * 100}%` }} />
                                </li>
                            ))}
                            <li className="cost-total"><span>It should cost you</span><strong>{money(sum.cost)}</strong></li>
                        </ul>
                        {sum.empty > 0 && <p className="trip-note">{howMany(sum.empty)} of {howMany(sum.total)} {units.distance} are empty. A load for the way back lets you ask less, or keep more.</p>}
                        {notCounted.length > 0 && <p className="not-counted"><strong>Not counted: {notCounted.join(', ')}.</strong> The real cost is higher.</p>}
                    </>
                )}
                <div className="profile-form fuel-form">
                    {known('profit_percent', 'Profit you want (% of the price)', { max: 90 })}
                    {box('price', `Price without tax (${currency})`, form.price === '' ? 'Our suggestion. Type your own if you like.' : `We suggest ${money(sum.suggested)}`, { placeholder: hasDistance ? String(sum.suggested) : '' })}
                </div>
                {hasDistance && sum.price > 0 && (
                    <p className={`price-result ${sum.profit < 0 ? 'is-loss' : ''}`} role="status">
                        <strong>{money(sum.price)}</strong>
                        {sum.profit < 0 ? `You would lose ${money(-sum.profit)}` : `You would keep ${money(sum.profit)}, ${howMany(sum.percent)}%`}
                    </p>
                )}
                {form.price !== '' && <button className="plain-button" type="button" onClick={() => change('price')('')}>Use the suggested price</button>}
                {data.before.length > 0 && (
                    <>
                        <h3>This route before</h3>
                        <ul className="money-list">
                            {data.before.map((trip) => <li key={trip.trip}><span><Link className="back-link" to={`/trips/${trip.trip}`}>{trip.client}</Link><small>{formatDate(trip.day.slice(0, 10))}</small></span><strong>{formatMoney(trip.price, trip.currency)}</strong></li>)}
                        </ul>
                    </>
                )}
            </div>

            <div className="form-buttons">
                <button className="orange-button" type="submit" disabled={isSaving || !hasDistance || !(sum.price > 0)}>Save this price</button>
                {data.saved && <button className="plain-button" type="button" disabled={isSaving} onClick={remove}>Remove the price</button>}
                <button className="plain-button" type="button" onClick={onClose}>Close</button>
            </div>
            <p role="status" className="after-form">{message}</p>
            <p className="trip-note">Only owners see this. It is an estimate from the figures above, not a promise of what the trip will cost.</p>
        </form>
    );
}

export default PriceEstimate;
