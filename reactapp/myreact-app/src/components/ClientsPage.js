import { formatMinutes } from '../dutyTime';
import { formatMoney } from '../tripText';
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
];

const facts = (client) => [
    ['Contact person', client.contact_person],
    ['Phone', client.phone],
    ['Email', client.email],
    ['Free waiting time', formatMinutes(client.free_waiting_minutes)],
    ...(client.waiting_rate == null ? [] : [['Waiting fee per hour', formatMoney(client.waiting_rate, client.waiting_currency)]]),
];

const ownerFields = [...fields, ...moneyFields];

function ClientsPage({ isOwner, onLogout }) {
    return (
        <RecordsPage
            title="CLIENTS" kind="clients" fields={isOwner ? ownerFields : fields} nameOf={(client) => client.company_name}
            renderFacts={facts} addLabel="Add a client" onLogout={onLogout}
            emptyText="You have no clients yet. Add the companies you carry goods for."
        />
    );
}

export default ClientsPage;
