import RecordsPage from './RecordsPage';

// Same limits as the Client model in Django
const fields = [
    { name: 'company_name', label: 'Company', maxLength: 100, required: true },
    { name: 'contact_person', label: 'Contact person', maxLength: 100 },
    { name: 'phone', label: 'Phone', type: 'tel', maxLength: 20 },
    { name: 'email', label: 'Email', type: 'email', maxLength: 254 },
];

const facts = (client) => [
    ['Contact person', client.contact_person],
    ['Phone', client.phone],
    ['Email', client.email],
];

function ClientsPage({ onLogout }) {
    return (
        <RecordsPage
            title="CLIENTS" kind="clients" fields={fields} nameOf={(client) => client.company_name}
            renderFacts={facts} addLabel="Add a client" onLogout={onLogout}
            emptyText="You have no clients yet. Add the companies you carry goods for."
        />
    );
}

export default ClientsPage;
