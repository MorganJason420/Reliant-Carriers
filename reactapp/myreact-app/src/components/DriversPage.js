import Expiry from './Expiry';
import RecordsPage from './RecordsPage';

// Drivers change their own name and email, because the email protects their login
const fields = [
    { name: 'phone', label: 'Phone', type: 'tel', maxLength: 15 },
    { name: 'city', label: 'City', maxLength: 50 },
    { name: 'state', label: 'State / County', maxLength: 50 },
    { name: 'licence_number', label: 'Licence number', maxLength: 30 },
    { name: 'licence_country', label: 'Licence country', type: 'country' },
    { name: 'licence_expiry', label: 'Licence expires', type: 'date' },
];

const facts = (driver) => [
    ['Phone', driver.phone],
    ['Email', driver.email],
    ['Licence number', driver.licence_number],
    ['Licence', <Expiry expiry={driver.expiries.licence_expiry} />],
    ['Can be given trips', driver.can_drive ? 'Yes' : 'No, access removed'],
];

const note = ({ without_profile: names }) => (
    <>
        <p>New drivers join with an invite link from the owner.</p>
        {names.length > 0 && (
            <p>These accounts can be given trips once they log in and save their profile: {names.join(', ')}.</p>
        )}
    </>
);

function DriversPage({ onLogout }) {
    return (
        <RecordsPage
            title="DRIVERS" kind="drivers" fields={fields} nameOf={(driver) => driver.name}
            renderFacts={facts} renderNote={note} onLogout={onLogout} emptyText="You have no drivers yet."
        />
    );
}

export default DriversPage;
