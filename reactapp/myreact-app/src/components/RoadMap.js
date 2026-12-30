import { useEffect, useMemo, useRef, useState } from 'react';
import 'maplibre-gl/dist/maplibre-gl.css';
import { getMapSettings, getStopsInView, getWorldWarehouses, trafficHeaders, trafficUrl } from '../api';
import { dress, STYLES, update } from './mapLayers';
import StopCard, { WarehouseCard } from './StopCard';

const WORLD_STOPS_FROM = 8.5; // the zoom from which stops away from the route show too
const TRAFFIC_EVERY = 2 * 60 * 1000;
const none = [];
const remembered = () => { try { return JSON.parse(localStorage.getItem('map')) || {}; } catch { return {}; } };

const Chip = ({ isOn, children, ...rest }) => <button type="button" className="map-chip" aria-pressed={isOn} {...rest}>{children}</button>;

// The map of every page. roads come from Django, and each of the others is a list of { lat, lng, ... }.
// It shows bounds whenever boundsKey changes, and goes to target whenever that changes.
function RoadMap({ roads = none, ends = none, trucks = none, stops = none, me = null, boundsKey, bounds = none, target, isFull = false, onTruck, warehouses = none, isAboutWarehouses = false, pin = null, onPoint, onAddWarehouse, children }) {
    const box = useRef(null);
    const map = useRef(null);
    const [library, setLibrary] = useState(null);
    const [problem, setProblem] = useState('');
    const [ready, setReady] = useState(0); // goes up each time a style has loaded and our own layers are on it
    const [view, setView] = useState(() => ({ isNight: false, isTilted: false, hasStops: true, hasTraffic: false, ...remembered() }));
    const [hasTrafficKey, setHasTrafficKey] = useState(null); // null until Django has answered
    const [nearby, setNearby] = useState(none);
    const [chosen, setChosen] = useState(null);
    const [world, setWorld] = useState(none); // warehouses from OpenStreetMap
    const [building, setBuilding] = useState(null); // the warehouse whose card is open
    const hasWarehouses = isAboutWarehouses || Boolean(view.hasWarehouses);
    const shownWarehouses = useMemo(() => [
        ...(hasWarehouses ? world.map((one) => ({ ...one, key: `world-${one.id}` })) : none), ...warehouses.map((one) => ({ ...one, key: `mine-${one.id}`, isMine: true })),
    ], [hasWarehouses, world, warehouses]);

    const shownStops = useMemo(() => {
        const known = new Set(stops.map(({ id }) => id));
        return view.hasStops ? [...stops, ...nearby.filter(({ id }) => !known.has(id))] : none;
    }, [stops, nearby, view.hasStops]);
    const data = useMemo(() => ({ roads, ends, trucks, me, stops: shownStops, warehouses: shownWarehouses, pin }), [roads, ends, trucks, me, shownStops, shownWarehouses, pin]);
    const now = useRef({});
    now.current = { data, view, onTruck, shownStops, shownWarehouses, onPoint, hasWarehouses };
    const lookAgain = useRef(() => {});

    const change = (changes) => {
        const next = { ...view, ...changes };
        setView(next);
        localStorage.setItem('map', JSON.stringify(next));
    };

    // The map library is big, so it only loads with the first map
    useEffect(() => {
        let isCurrent = true;
        import('maplibre-gl').then((loaded) => { if (isCurrent) setLibrary(loaded.default); })
            .catch(() => { if (isCurrent) setProblem('The map needs a signal.'); });
        getMapSettings().then((answer) => { if (isCurrent) setHasTrafficKey(Boolean(answer.data.has_traffic)); })
            .catch(() => { if (isCurrent) setHasTrafficKey(false); });
        return () => { isCurrent = false; };
    }, []);

    useEffect(() => {
        if (!library || hasTrafficKey === null) return undefined;
        let made;
        try {
            made = new library.Map({
                container: box.current, style: STYLES[now.current.view.isNight ? 'night' : 'day'], center: [20, 12], zoom: 1.6, maxPitch: 75,
                cooperativeGestures: !isFull, // on a page with more below it, scrolling moves the page
                pitch: now.current.view.isTilted ? 55 : 0,
                attributionControl: { compact: true, customAttribution: 'Routes: Natural Earth' },
                // Traffic comes through Django, which has to know who is asking
                transformRequest: (url) => (url.startsWith(trafficUrl.split('{')[0]) ? { url, headers: trafficHeaders() } : { url }),
            });
        } catch {
            setProblem('This device cannot draw the map.');
            return undefined;
        }
        map.current = made;
        made.addControl(new library.NavigationControl({ visualizePitch: true }), 'top-right');
        made.addControl(new library.FullscreenControl({ container: box.current.parentElement }), 'top-right');
        made.addControl(new library.ScaleControl(), 'bottom-left');
        made.on('style.load', () => {
            made.setProjection({ type: 'globe' });
            dress(made, { isNight: now.current.view.isNight, data: now.current.data, trafficUrl: hasTrafficKey ? trafficUrl : null });
            setReady((count) => count + 1);
        });
        made.on('click', 'stops', ({ features }) => { if (!now.current.onPoint) setChosen(now.current.shownStops.find(({ id }) => id === features[0].properties.number) || null); });
        made.on('click', 'trucks', ({ features }) => now.current.onTruck?.(features[0].properties.id));
        made.on('click', 'warehouses', ({ features }) => {
            if (!now.current.onPoint) setBuilding(now.current.shownWarehouses.find(({ key }) => key === features[0].properties.key) || null);
        });
        made.on('click', ({ lngLat }) => {
            const { lat, lng } = lngLat.wrap(); // the globe can be turned more than once
            now.current.onPoint?.({ lat, lng });
        });
        ['stops', 'trucks', 'warehouses'].forEach((layer) => {
            made.on('mouseenter', layer, () => { made.getCanvas().style.cursor = 'pointer'; });
            made.on('mouseleave', layer, () => { made.getCanvas().style.cursor = ''; });
        });

        let asked = 0; // only the answer for the newest view counts
        const lookAround = () => {
            asked += 1;
            const mine = asked;
            const seen = made.getBounds();
            const [west, south, east, north] = [seen.getWest(), seen.getSouth(), seen.getEast(), seen.getNorth()];
            if (made.getZoom() < WORLD_STOPS_FROM || west < -180 || east > 180) { setNearby(none); setWorld(none); return; }
            getStopsInView({ west, south, east, north }).then((answer) => { if (mine === asked) setNearby(answer.data); }).catch(() => {});
            if (now.current.hasWarehouses) getWorldWarehouses({ west, south, east, north }).then((answer) => { if (mine === asked) setWorld(answer.data); }).catch(() => {});
        };
        lookAgain.current = lookAround;
        made.on('moveend', lookAround);
        return () => { asked = -1; map.current = null; made.remove(); };
    }, [library, hasTrafficKey, isFull]);

    useEffect(() => { if (ready) update(map.current, data); }, [ready, data]);
    useEffect(() => { if (ready && hasWarehouses) lookAgain.current(); }, [ready > 0, hasWarehouses]); // eslint-disable-line react-hooks/exhaustive-deps

    const latestBounds = useRef(bounds);
    latestBounds.current = bounds;
    useEffect(() => {
        if (!ready || latestBounds.current.length === 0) return;
        const lats = latestBounds.current.map(({ lat }) => lat);
        const lngs = latestBounds.current.map(({ lng }) => lng);
        map.current.fitBounds([[Math.min(...lngs), Math.min(...lats)], [Math.max(...lngs), Math.max(...lats)]], { padding: 60, maxZoom: 13, duration: 0 });
        // Only for new places, not when the style changes, so nobody loses the part they were looking at
    }, [ready > 0, boundsKey]); // eslint-disable-line react-hooks/exhaustive-deps

    useEffect(() => {
        if (!ready || !target) return;
        map.current.flyTo({ center: [target.lng, target.lat], zoom: target.zoom || 13 });
        if (target.isWarehouse) setBuilding(target);
        else if (target.kind) setChosen(target);
    }, [ready > 0, target]); // eslint-disable-line react-hooks/exhaustive-deps

    const isFirstStyle = useRef(true);
    useEffect(() => {
        if (isFirstStyle.current) { isFirstStyle.current = false; return; }
        map.current?.setStyle(STYLES[view.isNight ? 'night' : 'day'], { diff: false });
    }, [view.isNight]);

    useEffect(() => {
        if (!ready) return;
        map.current.setTerrain(view.isTilted ? { source: 'heights', exaggeration: 1.2 } : null);
        map.current.easeTo({ pitch: view.isTilted ? 55 : 0, bearing: view.isTilted ? map.current.getBearing() : 0 });
    }, [ready, view.isTilted]);

    const showsTraffic = Boolean(ready && hasTrafficKey && view.hasTraffic);
    useEffect(() => {
        if (!ready || !hasTrafficKey) return undefined;
        map.current.setLayoutProperty('traffic', 'visibility', showsTraffic ? 'visible' : 'none');
        if (!showsTraffic) return undefined;
        const timer = setInterval(() => map.current?.getSource('traffic')?.setTiles([`${trafficUrl}?at=${Date.now()}`]), TRAFFIC_EVERY);
        return () => clearInterval(timer);
    }, [ready, hasTrafficKey, showsTraffic]);

    return (
        <div className={`road-map ${isFull ? 'full' : ''} ${view.isNight ? 'night' : ''}`}>
            <div ref={box} className="road-map-box" role="region" aria-label="Map" />
            <div className="map-chips" role="group" aria-label="What the map shows">
                <Chip isOn={view.isNight} onClick={() => change({ isNight: !view.isNight })}>Night</Chip>
                <Chip isOn={view.isTilted} onClick={() => change({ isTilted: !view.isTilted })}>3D</Chip>
                <Chip isOn={view.hasStops} onClick={() => change({ hasStops: !view.hasStops })}>Stops</Chip>
                {!isAboutWarehouses && <Chip isOn={hasWarehouses} onClick={() => change({ hasWarehouses: !hasWarehouses })}>Warehouses</Chip>}
                {hasTrafficKey && <Chip isOn={view.hasTraffic} onClick={() => change({ hasTraffic: !view.hasTraffic })}>Traffic</Chip>}
            </div>
            {showsTraffic && <p className="traffic-key"><i className="free" />Moving <i className="slow" />Slow <i className="stuck" />Queue</p>}
            {problem && <p className="map-problem" role="status">{problem}</p>}
            {chosen && <StopCard stop={chosen} onClose={() => setChosen(null)} />}
            {building && <WarehouseCard place={building} onClose={() => setBuilding(null)} onAdd={!building.isMine && onAddWarehouse ? () => { setBuilding(null); onAddWarehouse(building); } : undefined} />}
            {children}
        </div>
    );
}

export default RoadMap;
