import { formatMinutes } from '../dutyTime';
import { formatMoney } from '../tripText';
import { debt, habit } from './PayRecord';
import RecordsPage from './RecordsPage';

// Same limits as the Client model in Django
const fields = [
    { name: 'company_name', label: 'Company', maxLength: 100, required: true },
    { name: 'contact_person', label: 'Contact person', maxLength: 100 },
    { name: 'phone', label: 'Phone', type: 'tel', maxLength: 20 },
    { name: 'email', label: 'Email', type: 'email', maxLength: 254 },
    // Two hours is usual. Django allows up to a week.
    { name: 'free_waiting_minutes', label: 'Free waiting time at each stop (minutes)', type: 'number', min: 0, max: 10080, required: true, initial: 120 },
];

// What clients pay is for owners only
const moneyFields = [
    { name: 'waiting_rate', label: 'Waiting fee per hour, after the free time', type: 'number', min: 0, step: '0.01' },
    { name: 'waiting_currency', label: 'Waiting fee currency', type: 'currency' },
    { name: 'fuel_base', label: 'Fuel agreement: diesel price for one litre', type: 'number', min: 0.01, step: '0.0001' },
    { name: 'fuel_currency', label: 'Fuel agreement: currency', type: 'currency' },
    { name: 'fuel_share', label: 'Fuel agreement: fuel as a part of your price (%)', type: 'number', min: 1, max: 100, step: '0.01' },
    { name: 'fuel_limit', label: 'Fuel agreement: adjust after a change of (%)', type: 'number', min: 0, max: 50, step: '0.01', required: true, initial: 5 },
];

const signed = (number) => `${Number(number) > 0 ? '+' : ''}${Number(number)}%`;

function agreement({ fuel_base: base, fuel_currency: currency, fuel_share: share, fuel_limit: limit, diesel_now: now }) {
    if (base == null) return [];
    return [
        ['Fuel agreement', `Diesel at ${formatMoney(base, currency)}, ${Number(share)}% of the price, after ${Number(limit)}%`],
        ['Diesel now', !now ? 'No official price' : `${formatMoney(now.price, now.currency)} (${signed(now.change)}). ${Number(now.adds) ? `Invoices change by ${signed(now.adds)}` : 'Nothing is added'}`],
    ];
}

// Under the form, so an owner knows what to agree on
function FuelNote({ now }) {
    return (
        <p className="trip-note wide-box">
            <strong>Fuel agreement (leave empty for none).</strong> When diesel moves further than the limit, the whole change counts: a 10% rise with fuel at 35% of the price adds 3.5%. When diesel falls, the client pays less.
            It follows the official price on the day of the pickup{now ? `. Now that is ${formatMoney(now.price, now.currency)} (${now.about}).` : ', which we have for Kenya, the EU and the UK.'} Agree on it with your client in writing first.
        </p>
    );
}

const facts = (client) => [
    ['Contact person', client.contact_person],
    ['Phone', client.phone],
    ['Email', client.email],
    ['Free waiting time', formatMinutes(client.free_waiting_minutes)],
    ...(client.waiting_rate == null ? [] : [['Waiting fee per hour', formatMoney(client.waiting_rate, client.waiting_currency)]]),
    ...agreement(client),
    ...(client.payments ? [['How they pay', habit(client.payments)], ['Owes you now', debt(client.payments)]] : []),
];

const ownerFields = [...fields, ...moneyFields];

function ClientsPage({ isOwner, onLogout }) {
    return (
        <RecordsPage
            title="CLIENTS" kind="clients" fields={isOwner ? ownerFields : fields} nameOf={(client) => client.company_name}
            renderFormNote={isOwner ? (clients) => <FuelNote now={clients[0]?.diesel_now} /> : undefined}
            renderFacts={facts} addLabel="Add a client" onLogout={onLogout}
            emptyText="You have no clients yet. Add the companies you carry goods for."
        />
    );
}

export default ClientsPage;
