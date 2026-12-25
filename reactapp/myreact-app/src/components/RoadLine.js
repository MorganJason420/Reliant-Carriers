import { Polyline, TileLayer } from 'react-leaflet';

export const roadColours = { edge: '#1a1a1a', ahead: '#ff9800', done: '#9e9e9e' };

export const Tiles = () => (
    <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>, routes from Natural Earth'
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    />
);

// One route from Django: { points, done }. The part behind the truck is grey and the rest is orange.
export function RoadLine({ road: { points, done } }) {
    const at = done || 0;
    return (
        <>
            <Polyline positions={points} pathOptions={{ color: roadColours.edge, weight: 8 }} />
            {at < points.length - 1 && <Polyline positions={points.slice(at)} pathOptions={{ color: roadColours.ahead, weight: 5 }} />}
            {at > 0 && <Polyline positions={points.slice(0, at + 1)} pathOptions={{ color: roadColours.done, weight: 5 }} />}
        </>
    );
}
