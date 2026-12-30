import { useState } from 'react';
import { getWarehousePhoto } from '../api';
import PrivateFile from './PrivateFile';

function Gate({ title, place }) {
    const [showsPhotos, setShowsPhotos] = useState(false);
    const known = [place.has_parking && 'Truck parking', place.has_toilet && 'Toilet'].filter(Boolean).join(', ');
    return (
        <div>
            <h3>{title}: {place.name}</h3>
            {place.directions && <p>{place.directions}</p>}
            <dl className="gate-facts">
                {[['Open', place.hours], ['Address', place.address], ['There is', known]].filter(([, value]) => value)
                    .map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
            </dl>
            <div className="form-buttons">
                <a className="plain-button button-link" href={`https://www.google.com/maps/dir/?api=1&destination=${place.lat},${place.lng}`} target="_blank" rel="noopener noreferrer">Directions to the gate</a>
                {place.phone && <a className="plain-button button-link" href={`tel:${place.phone.replace(/[^+\d]/g, '')}`}>Call {place.phone}</a>}
                {/* Photos cost a driver data, so they only load when asked for */}
                {place.photos.length > 0 && <button type="button" className="plain-button" aria-expanded={showsPhotos} onClick={() => setShowsPhotos(!showsPhotos)}>{showsPhotos ? 'Hide the photos' : `See ${place.photos.length === 1 ? 'the photo' : `${place.photos.length} photos`}`}</button>}
            </div>
            {showsPhotos && <div className="gate-photos">{place.photos.map((id, i) => <PrivateFile key={id} getFile={getWarehousePhoto} id={id} name={`${place.name}, photo ${i + 1}`} />)}</div>}
        </div>
    );
}

// The exact places of a trip: which gate, when it is open and who to call. Nothing when only the towns are known.
function GateCards({ trip }) {
    const gates = [['Pickup', trip.pickup_site], ['Drop-off', trip.drop_off_site]].filter(([, place]) => place);
    if (gates.length === 0) return null;
    return (
        <section className="trip-section">
            <h2>At the gate</h2>
            <div className="site-pair">{gates.map(([title, place]) => <Gate key={title} title={title} place={place} />)}</div>
        </section>
    );
}

export default GateCards;
