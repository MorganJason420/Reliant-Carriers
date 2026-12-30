// Wording for the cargo checks in cargo.py
export const checkNames = { pickup: 'Counted at the pickup', on_way: 'New seal on the way', drop_off: 'Counted at the delivery' };

const linesText = (lines) => lines.map(({ name, counted, damaged }) => `${Number(counted).toLocaleString()} x ${name}${Number(damaged) ? ` (${Number(damaged).toLocaleString()} damaged)` : ''}`).join(', ');
export const countText = ({ stop, lines, seal }) => [stop !== 'on_way' && linesText(lines), seal ? `Seal ${seal}` : stop !== 'on_way' && 'No seal'].filter(Boolean).join('. ');
