import { drawSign, signs } from './mapPictures';

// Free maps of the whole world, from OpenStreetMap (see openfreemap.org)
export const STYLES = {
    day: 'https://tiles.openfreemap.org/styles/liberty',
    night: 'https://tiles.openfreemap.org/styles/fiord',
};
const HEIGHTS = 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png';
const colours = { edge: '#1a1a1a', ahead: '#ff9800', done: '#9e9e9e' };
export const roadColours = colours;

const picture = (name) => `reliant-${name}`; // the map styles have their own picture called "fuel"
const collection = (features) => ({ type: 'FeatureCollection', features });
const point = ({ lat, lng }, properties) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [lng, lat] }, properties });
const line = (points, properties) => ({ type: 'Feature', geometry: { type: 'LineString', coordinates: points.map(([lat, lng]) => [lng, lat]) }, properties });

// One route from Django: { points, done }. The part behind the truck is grey and the rest is orange.
const linesOf = ({ points, done, isGuess }) => {
    const at = done || 0;
    return [
        ...(at < points.length - 1 ? [line(points.slice(at), { part: isGuess ? 'guess' : 'ahead' })] : []),
        ...(at > 0 ? [line(points.slice(0, at + 1), { part: 'done' })] : []),
    ];
};

const sources = {
    roads: ({ roads }) => collection(roads.filter(({ points }) => points.length > 1).flatMap(linesOf)),
    ends: ({ ends }) => collection(ends.map((end, index) => point(end, { name: index ? 'Drop-off' : 'Pickup' }))),
    stops: ({ stops }) => collection(stops.map((stop) => point(stop, { ...stop, number: stop.id, sign: picture(stop.kind) }))),
    // The world's warehouses, and the company's own in orange
    warehouses: ({ warehouses }) => collection(warehouses.map((one) => point(one, {
        key: one.key, name: one.name, isMine: Boolean(one.isMine), sign: picture(one.isMine ? 'warehouse-mine' : one.kind === 'port' ? 'port' : 'warehouse'),
    }))),
    pin: ({ pin }) => collection(pin ? [point(pin, {})] : []),
    trucks: ({ trucks }) => collection(trucks.map((truck) => point(truck, { id: truck.id, name: truck.name, sign: picture(truck.is_late ? 'truck-late' : 'truck') }))),
    me: ({ me }) => collection(me ? [point(me, {})] : []),
};

const wide = (small, big) => ['interpolate', ['linear'], ['zoom'], 4, small, 14, big];
// The road is drawn simply, so close by it does not lie exactly on the streets. It fades there.
const faded = ['interpolate', ['linear'], ['zoom'], 10, 1, 13, 0.45];
const onlyLines = (...parts) => ['in', ['get', 'part'], ['literal', parts]];
const round = { 'line-cap': 'round', 'line-join': 'round' };
const label = { 'text-font': ['Noto Sans Regular'], 'text-size': 12, 'text-optional': true, 'text-anchor': 'top', 'text-offset': [0, 1.2], 'text-max-width': 9 };
const labelPaint = (isNight) => ({ 'text-color': isNight ? '#ffffff' : '#1a1a1a', 'text-halo-color': isNight ? '#1a1a1a' : '#ffffff', 'text-halo-width': 1.6 });

const layers = (isNight) => [
    { id: 'road-edge', source: 'roads', type: 'line', filter: onlyLines('ahead', 'done'), layout: round, paint: { 'line-color': isNight ? '#ffffff' : colours.edge, 'line-width': wide(6, 13), 'line-opacity': faded } },
    { id: 'road-ahead', source: 'roads', type: 'line', filter: onlyLines('ahead'), layout: round, paint: { 'line-color': colours.ahead, 'line-width': wide(3.5, 9), 'line-opacity': faded } },
    { id: 'road-done', source: 'roads', type: 'line', filter: onlyLines('done'), layout: round, paint: { 'line-color': colours.done, 'line-width': wide(3.5, 9), 'line-opacity': faded } },
    { id: 'road-guess', source: 'roads', type: 'line', filter: onlyLines('guess'), paint: { 'line-color': isNight ? '#ffffff' : colours.edge, 'line-width': 3, 'line-dasharray': [2, 2] } },
    {
        id: 'stops', source: 'stops', type: 'symbol',
        layout: {
            ...label, 'icon-image': ['get', 'sign'], 'icon-size': ['interpolate', ['linear'], ['zoom'], 5, 0.28, 14, 0.6], 'icon-padding': 1,
            'text-field': ['step', ['zoom'], '', 10, ['get', 'name']], 'symbol-sort-key': ['case', ['get', 'trucks'], 0, ['==', ['get', 'kind'], 'fuel'], 1, 2],
        },
        paint: labelPaint(isNight),
    },
    {
        id: 'warehouses', source: 'warehouses', type: 'symbol', paint: labelPaint(isNight),
        layout: {
            ...label, 'icon-image': ['get', 'sign'], 'icon-size': ['interpolate', ['linear'], ['zoom'], 5, 0.32, 14, 0.62], 'icon-padding': 1,
            'text-field': ['step', ['zoom'], ['case', ['get', 'isMine'], ['get', 'name'], ''], 10, ['get', 'name']],
            'symbol-sort-key': ['case', ['get', 'isMine'], 0, ['==', ['get', 'name'], ''], 2, 1],
        },
    },
    { id: 'pin', source: 'pin', type: 'circle', paint: { 'circle-radius': 9, 'circle-color': colours.ahead, 'circle-stroke-width': 4, 'circle-stroke-color': '#1a1a1a' } },
    { id: 'ends', source: 'ends', type: 'circle', paint: { 'circle-radius': 6, 'circle-color': '#ffffff', 'circle-stroke-width': 4, 'circle-stroke-color': '#1a1a1a' } },
    {
        id: 'trucks', source: 'trucks', type: 'symbol', paint: labelPaint(isNight),
        layout: { ...label, 'icon-image': ['get', 'sign'], 'icon-size': 0.65, 'icon-allow-overlap': true, 'text-field': ['get', 'name'], 'text-font': ['Noto Sans Regular'], 'text-offset': [0, 1.7] },
    },
    { id: 'me-glow', source: 'me', type: 'circle', paint: { 'circle-radius': 18, 'circle-color': '#1565c0', 'circle-opacity': 0.25 } },
    { id: 'me', source: 'me', type: 'circle', paint: { 'circle-radius': 7, 'circle-color': '#1565c0', 'circle-stroke-width': 3, 'circle-stroke-color': '#ffffff' } },
];

const buildings = {
    id: 'reliant-buildings', source: 'openmaptiles', 'source-layer': 'building', type: 'fill-extrusion', minzoom: 14,
    paint: { 'fill-extrusion-color': '#5b6472', 'fill-extrusion-height': ['get', 'render_height'], 'fill-extrusion-base': ['get', 'render_min_height'], 'fill-extrusion-opacity': 0.8 },
};

// Puts everything of ours on a map style that has just loaded
export function dress(map, { isNight, data, trafficUrl }) {
    Object.keys(signs).forEach((name) => { if (!map.hasImage(picture(name))) map.addImage(picture(name), drawSign(name)); });
    const heights = {
        type: 'raster-dem', tiles: [HEIGHTS], encoding: 'terrarium', tileSize: 256, maxzoom: 13,
        attribution: '<a href="https://github.com/tilezen/joerd/blob/master/docs/attribution.md">Heights: Mapzen</a>',
    };
    map.addSource('hills', heights); // the map draws both better from two sources
    map.addSource('heights', heights);
    const all = map.getStyle().layers;
    const firstRoad = all.find(({ id }) => /^(tunnel|road|highway|bridge)/.test(id))?.id;
    map.addLayer({
        id: 'hills', type: 'hillshade', source: 'hills', maxzoom: 14,
        paint: { 'hillshade-exaggeration': isNight ? 0.25 : 0.35, 'hillshade-shadow-color': isNight ? '#000000' : '#5a5045' },
    }, firstRoad);
    if (isNight && map.getSource('openmaptiles')) map.addLayer(buildings);
    const firstWords = all.find(({ type, id }) => type === 'symbol' && !/one_?way/.test(id))?.id;
    if (trafficUrl) {
        map.addSource('traffic', { type: 'raster', tiles: [trafficUrl], tileSize: 256, minzoom: 5, maxzoom: 18, attribution: '&copy; TomTom' });
        map.addLayer({ id: 'traffic', type: 'raster', source: 'traffic', layout: { visibility: 'none' } }, firstWords);
    }
    Object.entries(sources).forEach(([name, make]) => map.addSource(name, { type: 'geojson', data: make(data) }));
    // The lines go under the names of places, and the signs over them
    layers(isNight).forEach((layer) => map.addLayer(layer, layer.type === 'line' ? firstWords : undefined));
}

export function update(map, data) {
    Object.entries(sources).forEach(([name, make]) => map.getSource(name)?.setData(make(data)));
}
