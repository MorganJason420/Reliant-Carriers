export const kindNames = { fuel: 'Fuel', rest: 'Rest area', services: 'Service area', parking: 'Truck parking' };
const facts = [['trucks', 'Marked for trucks'], ['always_open', 'Open 24 hours'], ['toilets', 'Toilets'], ['shower', 'Showers']];

export const stopName = (stop) => stop.name || kindNames[stop.kind];

// What is known about one stop on the map
function StopCard({ stop, onClose }) {
    const known = facts.filter(([key]) => stop[key]).map(([, words]) => words);
    return (
        <section className="stop-card" aria-label={stopName(stop)}>
            <button type="button" className="stop-close" aria-label="Close" onClick={onClose}>&times;</button>
            <strong>{stopName(stop)}</strong>
            <span>{[stop.name && kindNames[stop.kind], ...known].filter(Boolean).join(', ')}</span>
            <a href={`https://www.google.com/maps/dir/?api=1&destination=${stop.lat},${stop.lng}`} target="_blank" rel="noopener noreferrer">Directions in Google Maps</a>
        </section>
    );
}

const warehouseKinds = { warehouse: 'Warehouse', logistics: 'Logistics site', port: 'Port or container yard' };

// One of the world's warehouses, or one of the company's own
export function WarehouseCard({ place, onClose, onAdd }) {
    const name = place.name || 'Warehouse without a name';
    return (
        <section className="stop-card" aria-label={name}>
            <button type="button" className="stop-close" aria-label="Close" onClick={onClose}>&times;</button>
            <strong>{name}</strong>
            <span>{place.isMine ? [place.kind_name, place.hours, place.phone].filter(Boolean).join(', ') : `${warehouseKinds[place.kind]}, from OpenStreetMap`}</span>
            <a href={`https://www.google.com/maps/dir/?api=1&destination=${place.lat},${place.lng}`} target="_blank" rel="noopener noreferrer">Directions in Google Maps</a>
            {onAdd && <button type="button" className="plain-button" onClick={onAdd}>Add to our places</button>}
        </section>
    );
}

export default StopCard;
