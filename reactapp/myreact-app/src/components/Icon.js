// Line icons for the menu, drawn on a 24 by 24 grid
const shapes = {
    search: 'M10.5 17a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13zM15.5 15.5L20 20',
    home: 'M4 11l8-7 8 7v9h-5v-6H9v6H4z',
    trips: 'M6 20a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM18 8a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM8 18h7a3.5 3.5 0 0 0 0-7H9a3 3 0 0 1 0-6h7',
    truck: 'M2 6h12v10H2zM14 10h4l3 3v3h-7zM6 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM17 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4z',
    person: 'M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0',
    people: 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2 20a7 7 0 0 1 14 0M16 4.5a3.5 3.5 0 0 1 0 6.5M18 14a7 7 0 0 1 4 6',
    building: 'M5 21V4h9v17M14 9h5v12M3 21h18M8 8h3M8 12h3M8 16h3',
    clock: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2',
    shield: 'M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6zM9 12l2 2 4-4',
    pen: 'M4 20l1-4L16 5l3 3L8 19zM4 20h16M14 7l3 3',
    agent: 'M5 8h14v11H5zM12 8V4M9 12.5v1.5M15 12.5v1.5M9 19v2M15 19v2M2 12v3M22 12v3',
    border: 'M5 21V5M5 7h15v4H5M9 7l-2 4M14 7l-2 4M19 7l-2 4M3 21h5M11 16h9M17 13l3 3-3 3',
    sos: 'M12 3l10 18H2zM12 10v5M12 18v.5',
    back: 'M20 7H8a4 4 0 0 0 0 8h12M16 3l4 4-4 4M16 11l4 4-4 4',
    repeat: 'M4 11V9a3 3 0 0 1 3-3h12M16 3l3 3-3 3M20 13v2a3 3 0 0 1-3 3H5M8 21l-3-3 3-3',
    inbox: 'M4 13l3-8h10l3 8v6H4zM4 13h5l1 3h4l1-3h5',
    wrench: 'M15 4a5 5 0 0 0-5 7l-6 6 3 3 6-6a5 5 0 0 0 7-5l-3 2-3-3z',
    paper: 'M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6',
    warehouse: 'M3 20V9l9-5 9 5v11M7 20v-8h10v8M7 16h10',
    box: 'M12 3l8 4v10l-8 4-8-4V7zM4 7l8 4 8-4M12 11v10',
    money: 'M3 6h18v12H3zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM6.5 9v.5M17.5 14.5v.5',
    bill: 'M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6',
    fuel: 'M5 21V4h9v17M3 21h13M8 8h3M14 11h2a2 2 0 0 1 2 2v3a1.5 1.5 0 0 0 3 0V9l-3-3',
    board: 'M3 4h18v12H3zM8 20h8M12 16v4M7 12V9M12 12V7M17 12v-2',
    globe: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM3 12h18M12 3c3.5 4 3.5 14 0 18M12 3c-3.5 4-3.5 14 0 18',
    bell: 'M6 17V11a6 6 0 0 1 12 0v6l2 2H4zM10 22h4',
    map: 'M9 4L3 6.5V20l6-2.5 6 2.5 6-2.5V4l-6 2.5zM9 4v13.5M15 6.5V20',
    mail: 'M3 5h18v14H3zM3 6l9 7 9-7',
    key: 'M8 19a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM11 12l9-9M16 7l3 3',
    info: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v5M12 7.5v.5',
    chat: 'M4 4h16v12H9l-5 4z',
    exit: 'M14 4h6v16h-6M10 8l-4 4 4 4M6 12h10',
};

const Icon = ({ name }) => (
    <svg className="icon" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d={shapes[name]} />
    </svg>
);

export default Icon;
