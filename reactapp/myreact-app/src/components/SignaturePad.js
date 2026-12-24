import { useRef } from 'react';

// The box Django expects: 600 by 200 (see steps.py)
const WIDTH = 600;
const HEIGHT = 200;
const MAX_POINTS = 4500; // a little under Django's limit

const toPath = (line) => (line.length === 1 ? `M${line[0]} l0.1 0` : `M${line.map((point) => point.join(' ')).join('L')}`);

export const Signature = ({ lines, label }) => (
    <svg className="signature" viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={label}>
        {lines.map((line, i) => <path key={i} d={toPath(line)} />)}
    </svg>
);

// Drawn with a finger, a pen or a mouse. lines is [[[x, y], ...], ...], one entry for each stroke.
function SignaturePad({ lines, onChange }) {
    const isDrawing = useRef(false);

    const pointAt = (e) => {
        const box = e.currentTarget.getBoundingClientRect();
        const along = (value, size, max) => Math.min(Math.max(Math.round((value / size) * max), 0), max);
        return [along(e.clientX - box.left, box.width, WIDTH), along(e.clientY - box.top, box.height, HEIGHT)];
    };
    const handleDown = (e) => {
        e.currentTarget.setPointerCapture?.(e.pointerId); // keeps the line going if the finger slips outside
        isDrawing.current = true;
        const point = pointAt(e);
        onChange((all) => [...all, [point]]);
    };
    const handleMove = (e) => {
        if (!isDrawing.current) return;
        const point = pointAt(e);
        onChange((all) => {
            const line = all[all.length - 1];
            const [x, y] = line[line.length - 1];
            const isTiny = Math.abs(point[0] - x) + Math.abs(point[1] - y) < 3;
            if (isTiny || all.reduce((sum, one) => sum + one.length, 0) >= MAX_POINTS) return all;
            return [...all.slice(0, -1), [...line, point]];
        });
    };
    const handleUp = () => { isDrawing.current = false; };

    return (
        <div className="signature-pad">
            <div
                onPointerDown={handleDown} onPointerMove={handleMove} onPointerUp={handleUp} onPointerCancel={handleUp}
                data-testid="signature-pad"
            >
                <Signature lines={lines} label={lines.length ? 'Signature drawn' : 'Sign in this box'} />
                {lines.length === 0 && <span aria-hidden="true">Sign here</span>}
            </div>
            <button className="plain-button" type="button" disabled={lines.length === 0} onClick={() => onChange([])}>Clear</button>
        </div>
    );
}

export default SignaturePad;
