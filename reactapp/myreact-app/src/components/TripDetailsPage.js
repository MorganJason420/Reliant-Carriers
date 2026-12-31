import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import '../components.css';
import { getTrip } from '../api';
import { keepPage, lastPage } from '../lastPages';
import { formatTime, statusLabel, tripTitle } from '../tripText';
import BorderPapers from './BorderPapers';
import CargoChecks from './CargoChecks';
import { DocumentSection } from './Documents';
import DockSlots from './DockSlots';
import DutyLog from './DutyLog';
import ExpenseLog from './ExpenseLog';
import Expiry from './Expiry';
import GateCards from './GateCards';
import FuelLog from './FuelLog';
import ShareTrip from './ShareTrip';
import TripMap from './TripMap';
import TripMoney from './TripMoney';
import TripOffer from './TripOffer';
import TripSites from './TripSites';
import TripSteps from './TripSteps';

const withUnit = (value, unit) => (value == null ? null : `${value.toLocaleString()} ${unit}`);

// A titled group of facts. rows is a list of [label, value]; empty values say "Not set".
function Section({ title, rows, empty }) {
    return (
        <section className="trip-section">
            <h2>{title}</h2>
            {empty ? <p>{empty}</p> : (
                <dl className="trip-facts">
                    {rows.map(([label, value]) => (
                        <div key={label}>
                            <dt>{label}</dt>
                            <dd>{value == null || value === '' ? 'Not set' : value}</dd>
                        </div>
                    ))}
                </dl>
            )}
        </section>
    );
}

const driverRows = (driver) => [
    ['Name', driver.name],
    ['Phone', driver.phone],
    ['Licence number', driver.licence_number],
    ['Licence country', driver.licence_country],
    ['Licence', <Expiry expiry={driver.licence_expiry} />],
];

function TripDetails({ trip, isOffice, isOwner, onChanged, onLogout }) {
    const [changes, setChanges] = useState(0); // works out the money again after an expense
    const { vehicle, driver, co_driver: coDriver, client, cargo } = trip;

    return (
        <>
            <header className="page-head">
                <div>
                    <h1 className="info-title">{tripTitle(trip)}</h1>
                    <p>Trip {trip.id} <span className={`chip ${trip.status || ''}`}>{statusLabel(trip)}</span></p>
                </div>
                {isOffice && <span className="head-buttons"><Link className="plain-button button-link" to={`/regular/new?trip=${trip.id}`}>Repeat this trip</Link><Link className="profile-save button-link" to={`/trips/${trip.id}/edit`}>Edit this trip</Link></span>}
            </header>
            {trip.warnings?.length > 0 && (
                <section className="trip-section trip-warnings">
                    <h2>Please check</h2>
                    <ul>{trip.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>
                </section>
            )}

            {trip.status === 'planned' && <TripOffer key={`offer-${trip.id}`} tripId={trip.id} isOffice={isOffice} onChanged={onChanged} onLogout={onLogout} />}

            <TripMap trip={trip} isDriver={!isOffice} onLogout={onLogout} />

            <GateCards key={`gates-${trip.id}`} trip={trip} />
            <DockSlots key={`slots-${trip.id}`} tripId={trip.id} onLogout={onLogout} />
            <TripSteps
                key={`steps-${trip.id}`} tripId={trip.id} isOffice={isOffice} isClosed={['completed', 'cancelled'].includes(trip.status)}
                isOnTripPage onChanged={onChanged} onLogout={onLogout}
            />
            <CargoChecks key={`cargo-${trip.id}-${trip.status}`} tripId={trip.id} isOffice={isOffice} onLogout={onLogout} />
            <TripSites key={`sites-${trip.id}`} tripId={trip.id} onLogout={onLogout} />
            <BorderPapers key={`border-${trip.id}-${trip.status}`} tripId={trip.id} onChanged={onChanged} onLogout={onLogout} />
            <DocumentSection key={`documents-${trip.id}`} owner="trip" id={trip.id} onLogout={onLogout} />
            {isOffice && <ShareTrip key={`share-${trip.id}`} trip={trip} onLogout={onLogout} />}
            <DutyLog key={`duty-${trip.id}`} tripId={trip.id} onLogout={onLogout} />
            <FuelLog key={`fuel-${trip.id}`} tripId={trip.id} onLogout={onLogout} />
            <ExpenseLog key={`expenses-${trip.id}`} tripId={trip.id} onChanged={() => setChanges((number) => number + 1)} onLogout={onLogout} />
            {isOwner && <TripMoney key={`money-${trip.id}-${trip.status}-${changes}`} tripId={trip.id} onLogout={onLogout} />}

            <Section title="Journey" rows={[
                ['From', trip.pickup_location.place],
                ['To', trip.drop_off_location.place],
                ['Current location', trip.current_location.place],
                ['Pickup', formatTime(trip.pickup_time)],
                ['Drop-off', formatTime(trip.drop_off_time)],
                ['Distance', trip.distance && withUnit(trip.distance.value, trip.distance.unit)],
                ['Estimated time', withUnit(trip.estimated_duration_hours, 'hours')],
                ['Fuel stops', trip.fuel_stops_required],
            ]} />

            <Section title="Truck" empty={!vehicle && 'No truck has been set for this trip.'} rows={vehicle && [
                ['Registration number', vehicle.registration_number],
                ['Registered in', vehicle.registration_country],
                ['Truck', `${vehicle.make} ${vehicle.model}`],
                ['Year', vehicle.year],
                ['Type', vehicle.vehicle_type],
                ['Capacity', withUnit(vehicle.capacity_kg, 'kg')],
                ['Registration', <Expiry expiry={vehicle.registration_expiry} />],
                ['Insurance', <Expiry expiry={vehicle.insurance_expiry} />],
                ['Inspection', <Expiry expiry={vehicle.inspection_expiry} />],
            ]} />

            <Section title="Driver" rows={driverRows(driver)} />
            <Section title="Co-driver" empty={!coDriver && 'There was no co-driver on this trip.'} rows={coDriver && driverRows(coDriver)} />

            <Section title="Client" empty={!client && 'No client has been set for this trip.'} rows={client && [
                ['Company', client.company_name],
                ['Contact person', client.contact_person],
                ['Phone', client.phone],
                ['Email', client.email],
            ]} />

            <section className="trip-section">
                <h2>Cargo</h2>
                {cargo.length === 0 ? <p>No cargo has been added to this trip.</p> : (
                    <ul className="cargo-list">
                        {cargo.map((item) => (
                            <li key={item.id}>
                                <strong>{item.quantity.toLocaleString()} x {item.description}</strong>
                                <span>Weight: {withUnit(item.weight_kg, 'kg') || 'Not set'}</span>
                                {item.notes && <span>{item.notes}</span>}
                            </li>
                        ))}
                    </ul>
                )}
            </section>
        </>
    );
}

function TripDetailsPage({ isOffice, isOwner, onLogout }) {
    const { tripId } = useParams(); // the 3 in /trips/3
    const [trip, setTrip] = useState(null);
    const [message, setMessage] = useState('Loading this trip...');

    const load = useCallback(() => (
        getTrip(tripId)
            .then((response) => {
                setTrip(response.data);
                setMessage('');
                keepPage(`trip-${tripId}`, response.data);
            })
            .catch((error) => {
                if (error.response?.status === 401) onLogout();
                else if (error.response?.status === 404) setMessage('We could not find this trip in your trips.');
                else {
                    setMessage('We could not load this trip. Please check your connection.');
                    if (!error.response) setTrip((shown) => shown || lastPage(`trip-${tripId}`));
                }
            })
    ), [tripId, onLogout]);
    useEffect(() => { load(); }, [load]);

    return (
        <div className="trips-page">
            <Link className="back-link" to="/trips">{isOffice ? 'Back to trips' : 'Back to my trips'}</Link>
            <p role="status">{message}</p>
            {trip && <TripDetails trip={trip} isOffice={isOffice} isOwner={isOwner} onChanged={load} onLogout={onLogout} />}
        </div>
    );
}

export default TripDetailsPage;
