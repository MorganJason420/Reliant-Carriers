// The signs on the map, drawn here so they match the brand on every style of map
const SIZE = 64;
const glyphs = {
    fuel: 'M6 20V5h8v15M4 20h12M8.5 8.5h3M14 11h1.5a2 2 0 0 1 2 2v2.5a1.3 1.3 0 0 0 2.5 0V9.5l-2.5-2.5',
    rest: 'M4 19V8M4 15h16v4M20 15a4 4 0 0 0-4-4H9v4M6.5 12.5h.1',
    services: 'M7 4v6a2 2 0 0 0 4 0V4M9 4v16M16 4c-2 2-2 6 0 8zM16 12v8',
    parking: 'M9 20V5h4.5a4 4 0 0 1 0 8H9',
    warehouse: 'M3 20V9l9-5 9 5v11M7 20v-8h10v8M7 16h10',
    port: 'M12 7v14M12 7a2.2 2.2 0 1 0 0-4.4A2.2 2.2 0 0 0 12 7zM8 11h8M4 14c.5 4 4 7 8 7s7.500-3 8-7',
    truck: 'M2.5 7h11v9h-11zM13.5 10h4l3 3v3h-7M6.5 18.5a1.7 1.7 0 1 0 0-3.4 1.7 1.7 0 0 0 0 3.4zM16.5 18.5a1.7 1.7 0 1 0 0-3.4 1.7 1.7 0 0 0 0 3.4z',
};
export const signs = {
    fuel: { back: '#1a1a1a', front: '#ff9800' },
    rest: { back: '#2e7d32', front: '#ffffff' },
    services: { back: '#2e7d32', front: '#ffffff' },
    parking: { back: '#1565c0', front: '#ffffff' },
    warehouse: { back: '#4a5568', front: '#ffffff' },
    port: { back: '#0f4c5c', front: '#ffffff' },
    'warehouse-mine': { back: '#ff9800', front: '#000000' },
    truck: { back: '#ff9800', front: '#000000' },
    'truck-late': { back: '#c62828', front: '#ffffff' },
};

export function drawSign(name) {
    const canvas = document.createElement('canvas');
    canvas.width = SIZE;
    canvas.height = SIZE;
    const pen = canvas.getContext('2d');
    const { back, front } = signs[name];
    pen.fillStyle = '#ffffff';
    pen.beginPath();
    pen.arc(SIZE / 2, SIZE / 2, 31, 0, 2 * Math.PI);
    pen.fill();
    pen.fillStyle = back;
    pen.beginPath();
    pen.arc(SIZE / 2, SIZE / 2, 27, 0, 2 * Math.PI);
    pen.fill();
    pen.translate(12.5, 12.5);
    pen.scale(1.65, 1.65);
    pen.strokeStyle = front;
    pen.lineWidth = 2;
    pen.lineCap = 'round';
    pen.lineJoin = 'round';
    pen.stroke(new Path2D(glyphs[name.split('-')[0]]));
    return pen.getImageData(0, 0, SIZE, SIZE);
}
