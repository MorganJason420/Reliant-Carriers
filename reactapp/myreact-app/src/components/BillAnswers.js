import { formatTime } from '../tripText';

// What the client said about an invoice, and the replies. The owner and the client see the same.
function BillAnswers({ answers, company, children }) {
    return (
        <ul className="money-list">
            {answers.map((one) => (
                <li key={one.id}>
                    <span>
                        <strong>{one.kind === 'right' ? `${one.name}: this looks right` : `${one.name} asked about: ${one.about_name.toLowerCase()}`}</strong>
                        <small>{formatTime(one.created_at)}</small>
                        {one.note && <span className="invoice-notes">{one.note}</span>}
                        {one.reply && <span className="bill-reply"><small>{company} answered on {formatTime(one.closed_at)}</small><span className="invoice-notes">{one.reply}</span></span>}
                        {one.kind === 'wrong' && !one.closed_at && children?.(one)}
                    </span>
                </li>
            ))}
        </ul>
    );
}

export default BillAnswers;
