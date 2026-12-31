import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import '../components.css';
import { addWarehousePhoto, findMapTowns, findWarehouses, getRecords, getWarehousePhoto, getWarehouses, removeWarehouse, removeWarehousePhoto, saveWarehouse } from '../api';
import { useLive } from '../useLive';
import FormBox from './FormBox';
import { PhotoButton } from './FuelProof';
import PrivateFile from './PrivateFile';
import RoadMap from './RoadMap';
import TownPicker from './TownPicker';

const none = [];
const texts = ['name', 'kind', 'address', 'phone', 'hours', 'directions', 'how_to_book'];
const yesNo = [['true', 'Yes'], ['false', 'No']];
const toChoice = (value) => (value == null ? '' : String(value));
const fromChoice = (value) => (value === '' ? null : value === 'true');
const showPoint = ({ lat, lng }) => `${lat.toFixed(6)}, ${lng.toFixed(6)}`;

// "-1.3, 36.9", the way Google Maps copies a place
export function readPoint(text) {
    const found = text.trim().match(/^\(?(-?\d+(?:\.\d+)?)\s*[,\s]\s*(-?\d+(?:\.\d+)?)\)?$/);
    if (!found) return null;
    const [lat, lng] = [Number(found[1]), Number(found[2])];
    return Math.abs(lat) <= 90 && Math.abs(lng) <= 180 ? { lat, lng } : null;
}

// place has no id while it is new. gate is the text of the position, which a press on the map also fills in.
function PlaceForm({ place, kinds, clients, gate, onGate, onSaved, onClose, onLogout }) {
    const [form, setForm] = useState(() => ({
        ...Object.fromEntries(texts.map((name) => [name, place[name] || ''])), kind: place.kind || 'warehouse', client: place.client ?? '',
        has_parking: toChoice(place.has_parking), has_toilet: toChoice(place.has_toilet), needs_booking: Boolean(place.needs_booking), is_closed: Boolean(place.is_closed),
    }));
    const [errors, setErrors] = useState({});
    const [message, setMessage] = useState('');
    const [isSaving, setIsSaving] = useState(false);
    const heading = useRef(null);
    useEffect(() => { heading.current?.focus(); }, []);
    const box = (name) => ({ id: `place-${name}`, value: form[name], error: errors[name], onChange: (value) => setForm({ ...form, [name]: value }) });

    const run = async (action, done) => {
        setIsSaving(true);
        setErrors({});
        setMessage('Saving...');
        try {
            const { data } = await action();
            setMessage('');
            onSaved(data, done);
        } catch (error) {
            const reasons = error.response?.data;
            if (error.response?.status === 401) onLogout();
            else {
                if (error.response?.status === 400 && !reasons.detail) setErrors(reasons);
                setMessage(reasons?.detail || (error.response?.status === 400 ? 'Please check the boxes marked in red.' : 'We could not save that. Please try again.'));
            }
        } finally {
            setIsSaving(false);
        }
    };
    const save = (e) => {
        e.preventDefault();
        const point = readPoint(gate);
        if (!point) {
            setErrors({ gate: ['Press the gate on the map, or type its position like -1.3032, 36.8511.'] });
            setMessage('Please mark where the gate is.');
            return;
        }
        run(() => saveWarehouse(place.id, {
            ...form, client: form.client === '' ? null : Number(form.client), has_parking: fromChoice(form.has_parking), has_toilet: fromChoice(form.has_toilet), ...point,
        }), `${form.name} is saved.`);
    };
    const remove = () => {
        if (window.confirm(`Remove ${place.name}? Its photos are removed too.`)) run(() => removeWarehouse(place.id), `${place.name} was removed.`);
    };
    const photos = place.photos || none;

    return (
        <form className="profile-form place-form" onSubmit={save}>
            <h2 ref={heading} tabIndex={-1}>{place.id ? `Change ${place.name}` : 'Add a place'}</h2>
            <FormBox label="Name" required maxLength={120} {...box('name')} />
            <FormBox id="place-gate" label="Where the trucks go in" required placeholder="Press the gate on the map" value={gate} error={errors.gate || errors.lat || errors.lng} onChange={onGate} />
            <FormBox label="Type" type="select" required options={kinds} {...box('kind')} />
            <FormBox label="Client" type="select" optionalLabel="No client" options={clients.map((client) => [client.id, client.company_name])} {...box('client')} />
            <FormBox label="Opening hours" maxLength={120} placeholder="Monday to Friday, 8:00 to 17:00" {...box('hours')} />
            <FormBox label="Gate or dock phone" type="tel" maxLength={20} {...box('phone')} />
            <FormBox label="Address" maxLength={200} {...box('address')} />
            <FormBox label="What the driver should know" type="textarea" rows="3" maxLength={500} placeholder="Which gate, what to show, where to wait" {...box('directions')} />
            <FormBox label="Truck parking" type="select" optionalLabel="Not known" options={yesNo} {...box('has_parking')} />
            <FormBox label="Toilet for drivers" type="select" optionalLabel="Not known" options={yesNo} {...box('has_toilet')} />
            <label className="tick"><input type="checkbox" checked={form.needs_booking} onChange={(e) => setForm({ ...form, needs_booking: e.target.checked })} />Trucks need a time slot here</label>
            {form.needs_booking && <FormBox label="How to book" maxLength={200} placeholder="Call the dock a day before" {...box('how_to_book')} />}
            {place.id && <label className="tick"><input type="checkbox" checked={form.is_closed} onChange={(e) => setForm({ ...form, is_closed: e.target.checked })} />Not used any more</label>}
            <div className="form-buttons">
                <button className="profile-save" type="submit" disabled={isSaving}>Save</button>
                <button className="plain-button" type="button" onClick={onClose}>Cancel</button>
                {place.id && place.trips === 0 && <button className="plain-button" type="button" disabled={isSaving} onClick={remove}>Remove</button>}
            </div>
            <p role="status">{message}</p>
            {place.id ? (
                <>
                    <h3>Photos of the gate</h3>
                    {photos.map((id, i) => (
                        <div key={id} className="gate-photos">
                            <PrivateFile getFile={getWarehousePhoto} id={id} name={`${place.name}, photo ${i + 1}`} />
                            <button className="plain-button" type="button" disabled={isSaving} onClick={() => window.confirm('Remove this photo?') && run(() => removeWarehousePhoto(id), 'The photo was removed.')}>Remove photo {i + 1}</button>
                        </div>
                    ))}
                    {photos.length < 4 && <PhotoButton id="gate-photo" label="Add a photo" disabled={isSaving} onPhoto={(photo) => run(() => addWarehousePhoto(place.id, photo), 'The photo is saved.')} onProblem={setMessage} />}
                </>
            ) : <p className="trip-note">You can add photos of the gate after saving.</p>}
        </form>
    );
}

// Searches the names of the world's warehouses. The ones closest to near come first.
function WorldSearch({ near, onShow, onLogout }) {
    const [words, setWords] = useState('');
    const [found, setFound] = useState(null);
    const [message, setMessage] = useState('');
    const search = async (e) => {
        e.preventDefault();
        setMessage('Searching...');
        try {
            const { data } = await findWarehouses(words.trim(), near);
            setFound(data);
            setMessage(data.length ? '' : 'Nothing with that name. Many places have no name on the map, so try going to the town.');
        } catch (error) {
            if (error.response?.status === 401) onLogout();
            else setMessage('We could not search. Please try again.');
        }
    };
    return (
        <>
            <form className="place-search" onSubmit={search}>
                <label htmlFor="world-search">Find a warehouse by name</label>
                <div><input id="world-search" type="search" required minLength={2} maxLength={60} value={words} onChange={(e) => setWords(e.target.value)} /><button className="plain-button" type="submit">Search</button></div>
            </form>
            <p role="status">{message}</p>
            {found?.length > 0 && <ul>{found.map((one) => <li key={one.id}><button type="button" onClick={() => onShow(one)}><strong>{one.name}</strong><small>{one.place || 'Town not known'}</small></button></li>)}</ul>}
        </>
    );
}

// /warehouses: the company's own places with their gates, on a map with the world's warehouses
function WarehousesPage({ onLogout }) {
    const { data, message, reload } = useLive(getWarehouses, onLogout, 'We could not load your places. Please check your connection.');
    const [clients, setClients] = useState(none);
    const [target, setTarget] = useState(null);
    const [open, setOpen] = useState(null); // the place in the form
    const [gate, setGate] = useState('');
    const [done, setDone] = useState('');
    useEffect(() => { getRecords('clients').then((answer) => setClients(answer.data)).catch(() => {}); }, []); // the form also works without them

    const places = data?.places || none;
    const inUse = useMemo(() => places.filter((place) => !place.is_closed), [places]);
    const pin = useMemo(() => (open ? readPoint(gate) : null), [open, gate]);
    const show = (place) => setTarget({ ...place, zoom: 15, isWarehouse: true });
    const edit = (place) => {
        setDone('');
        setGate(place.lat === undefined ? '' : showPoint(place));
        setOpen(place);
        if (place.lat !== undefined) setTarget({ lat: place.lat, lng: place.lng, zoom: 16 });
    };
    const addFromWorld = ({ name, lat, lng, kind }) => edit({ name, lat, lng, kind: kind === 'port' ? 'port' : 'warehouse' });
    const press = useCallback((point) => setGate(showPoint(point)), []);
    const saved = async (place, words) => {
        setDone(words);
        await reload();
        setOpen(place?.id && open.id ? place : null); // stays open for photos while changing one
    };

    return (
        <div className="trips-page">
            <header className="page-head">
                <div>
                    <h1 className="info-title">Warehouses</h1>
                    <p>Save the places you load and deliver at, with the exact gate, so drivers know where to go.</p>
                </div>
                {data && !open && <button className="profile-save" type="button" onClick={() => edit({})}>Add a place</button>}
            </header>
            <p role="status">{done || message}</p>
            <div className="map-page">
                <div className="map-side trip-section">
                    {open ? (
                        <PlaceForm
                            key={`${open.id || 'new'}`} place={open} kinds={data?.kinds || none} clients={clients} gate={gate} onGate={setGate}
                            onSaved={saved} onClose={() => setOpen(null)} onLogout={onLogout}
                        />
                    ) : (
                        <>
                            <h2>Your places ({inUse.length})</h2>
                            {data && places.length === 0 && <p>None yet. Press "Add a place", or press a warehouse on the map and add it.</p>}
                            <ul>
                                {places.map((place) => (
                                    <li key={place.id}>
                                        <button type="button" onClick={() => show({ ...place, isMine: true })}>
                                            <strong>{place.name}</strong>
                                            <span>{[place.kind_name, place.town, place.client_name].filter(Boolean).join(', ')}</span>
                                            <small>{place.is_closed ? 'Not used any more' : place.trips === 1 ? '1 trip' : `${place.trips} trips`}</small>
                                        </button>
                                        <button type="button" className="text-link" onClick={() => edit(place)}>Change<span className="screen-reader"> {place.name}</span></button>
                                    </li>
                                ))}
                            </ul>
                            <h2>The world's warehouses</h2>
                            <TownPicker id="warehouse-town" label="Go to a town" search={findMapTowns} onChoose={(town) => town?.lat !== undefined && setTarget({ lat: town.lat, lng: town.lng, zoom: 12 })} />
                            <WorldSearch near={target || inUse[0]} onShow={show} onLogout={onLogout} />
                        </>
                    )}
                </div>
                <RoadMap
                    isFull isAboutWarehouses warehouses={inUse} target={target} pin={pin} onPoint={open ? press : undefined} onAddWarehouse={addFromWorld}
                    boundsKey={data ? 'places' : 'world'} bounds={inUse}
                />
            </div>
            <p className="trip-note">
                Orange signs are your own places, and only your company sees them. The others come from OpenStreetMap, where volunteers add them. Zoom in to see them. Many are missing or have no name, some are closed, and the map does not know free space or prices.
            </p>
        </div>
    );
}

export default WarehousesPage;
