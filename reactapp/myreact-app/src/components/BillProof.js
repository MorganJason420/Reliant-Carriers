import { formatMinutes } from '../dutyTime';
import { slotTime } from '../slotText';
import { stopNames, waitingText } from '../stepText';
import { formatTime } from '../tripText';
import { Signature } from './SignaturePad';

// What the driver recorded, beside the invoice it belongs to
function BillProof({ bill }) {
    const { delivery, stops } = bill;
    return (
        <section className="trip-section report" aria-labelledby="proof">
            <h2 id="proof">Proof for this invoice</h2>
            <dl className="trip-facts">
                <div><dt>From</dt><dd>{bill.pickup || 'Not known'}</dd></div>
                <div><dt>To</dt><dd>{bill.drop_off || 'Not known'}</dd></div>
                <div><dt>Truck</dt><dd>{bill.truck || 'Not set'}</dd></div>
                <div><dt>Cargo</dt><dd>{bill.cargo.map((item) => `${item.quantity.toLocaleString()} x ${item.description}`).join(', ') || 'Not set'}</dd></div>
            </dl>
            <h3>Delivery</h3>
            {!delivery ? <p>No delivery was recorded in the app for this trip. Ask the company if you need proof.</p> : (
                <>
                    <p>Received{delivery.receiver_name && <> by <strong>{delivery.receiver_name}</strong></>} on {formatTime(delivery.happened_at)}.</p>
                    {delivery.signature.length > 0 ? <Signature lines={delivery.signature} label={`Signature of ${delivery.receiver_name}`} /> : <p>They could not sign.</p>}
                </>
            )}
            {stops.map((stop) => (
                <section key={stop.stop}>
                    <h3>Waiting at the {stopNames[stop.stop].toLowerCase()}</h3>
                    <dl className="trip-facts">
                        <div><dt>{stop.booked_until ? 'Booked slot' : 'Planned time'}</dt><dd>{stop.booked_until ? slotTime({ starts_at: stop.planned_at, ends_at: stop.booked_until }) : formatTime(stop.planned_at)}</dd></div>
                        <div><dt>Truck arrived</dt><dd>{formatTime(stop.arrived_at)}</dd></div>
                        <div><dt>{stop.stop === 'pickup' ? 'Truck left' : 'Delivered'}</dt><dd>{stop.ended_at ? formatTime(stop.ended_at) : 'Not recorded'}</dd></div>
                        <div><dt>Free time agreed</dt><dd>{formatMinutes(stop.free_minutes)}</dd></div>
                        <div><dt>Waited</dt><dd>{waitingText(stop)}</dd></div>
                    </dl>
                </section>
            ))}
            <p className="trip-note">Times are in your own time zone. They were saved when the driver pressed each button.{stops.length > 0 && ' Waiting counts from when the truck arrives, or from the booked slot or planned time if it is early.'}</p>
        </section>
    );
}

export default BillProof;
