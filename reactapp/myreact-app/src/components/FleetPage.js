import { Link } from 'react-router-dom';
import Expiry from './Expiry';
import OfficialCheck from './OfficialCheck';
import RecordsPage from './RecordsPage';

// Same choices and limits as the Vehicle model in Django
const types = [
    ['tractor', 'Tractor unit'], ['rigid', 'Rigid truck'], ['tanker', 'Tanker'], ['van', 'Van'], ['other', 'Other'],
];
const typeNames = Object.fromEntries(types);

const fields = [
    { name: 'registration_number', label: 'Registration number', maxLength: 20, required: true },
    { name: 'registration_country', label: 'Registered in', type: 'country', required: true },
    { name: 'make', label: 'Make', maxLength: 50, required: true },
    { name: 'model', label: 'Model', maxLength: 50, required: true },
    { name: 'vehicle_type', label: 'Type', type: 'select', options: types, required: true },
    { name: 'year', label: 'Year', type: 'number', min: 1950 },
    { name: 'capacity_kg', label: 'Capacity (kg)', type: 'number', min: 0 },
    { name: 'registration_expiry', label: 'Registration expires', type: 'date' },
    { name: 'insurance_expiry', label: 'Insurance expires', type: 'date' },
    { name: 'inspection_expiry', label: 'Inspection expires', type: 'date' },
];

const facts = (truck) => [
    ['Truck', `${truck.make} ${truck.model}`],
    ['Type', typeNames[truck.vehicle_type]],
    ['Registered in', truck.country_name],
    ['Registration', <Expiry expiry={truck.expiries.registration_expiry} />],
    ['Insurance', <Expiry expiry={truck.expiries.insurance_expiry} />],
    ['Inspection', <Expiry expiry={truck.expiries.inspection_expiry} />],
];

function FleetPage({ onLogout }) {
    return (
        <RecordsPage
            title="Fleet" kind="vehicles" fields={fields} nameOf={(truck) => truck.registration_number}
            renderFacts={facts} addLabel="Add a truck" onLogout={onLogout}
            renderExtra={(truck, reload) => (
                <>
                    <p><Link className="back-link" to={`/maintenance/${truck.id}`}>Services and repairs of {truck.registration_number}</Link></p>
                    <OfficialCheck truck={truck} onChanged={reload} onLogout={onLogout} />
                </>
            )}
            emptyText="You have no trucks yet. Add your first one to use it on trips."
        />
    );
}

export default FleetPage;
