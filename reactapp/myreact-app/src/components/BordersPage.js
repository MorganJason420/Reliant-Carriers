import { useState } from 'react';
import '../components.css';
import { lookUpBorders } from '../api';
import { formatMinutes } from '../dutyTime';
import { PaperList, PapersNote, RouteEditor, useCountries } from './BorderParts';

const fields = [['from', 'From'], ['to', 'To'], ['truck', 'Truck registered in']];

// The papers between any two countries, before there is a trip
function BordersPage({ onLogout }) {
    const countries = useCountries();
    const [choice, setChoice] = useState({ from: '', to: '', truck: '' });
    const [data, setData] = useState(null);
    const [message, setMessage] = useState('');
    const [isBusy, setIsBusy] = useState(false);
    const [isRouting, setIsRouting] = useState(false);

    const ask = async (question) => {
        setIsBusy(true);
        setMessage('Looking up the papers...');
        try {
            const response = await lookUpBorders(question);
            setData(response.data);
            setIsRouting(false);
            setMessage('');
        } catch (error) {
            const reasons = error.response?.data;
            if (error.response?.status === 401) onLogout();
            else setMessage(reasons?.detail || reasons?.countries?.[0] || 'We could not look that up. Please try again.');
        } finally {
            setIsBusy(false);
        }
    };
    const handleSubmit = (e) => {
        e.preventDefault();
        setData(null);
        const { from, to, truck } = choice;
        ask({ from, to, truck: truck || from });
    };

    return (
        <div className="trips-page">
            <header className="page-head">
                <div>
                    <h1 className="info-title">BORDER PAPERS</h1>
                    <p>Which papers a truck needs between any two countries. Trips abroad get their own list to tick off.</p>
                </div>
            </header>
            <form className="profile-form" onSubmit={handleSubmit}>
                {fields.map(([name, label]) => (
                    <div key={name}>
                        <label htmlFor={`border-${name}`}>{label}</label>
                        <select id={`border-${name}`} required={name !== 'truck'} value={choice[name]} onChange={(e) => setChoice({ ...choice, [name]: e.target.value })}>
                            <option value="">{name === 'truck' ? 'Same as From' : 'Choose a country'}</option>
                            {countries.map(({ code, name: country }) => <option key={code} value={code}>{country}</option>)}
                        </select>
                    </div>
                ))}
                <button className="orange-button" type="submit" disabled={isBusy}>Show the papers</button>
            </form>
            <p role="status">{message}</p>
            {data && (
                <section className="trip-section border-pack">
                    <div className="record-title">
                        <h2>{data.countries[0].name} to {data.countries[data.countries.length - 1].name}</h2>
                        {!isRouting && <button className="plain-button" type="button" onClick={() => setIsRouting(true)}>Change the route</button>}
                    </div>
                    {data.countries.length > 2 && <p className="border-route">{data.countries.map(({ code, name }, index) => <span key={`${code}-${index}`}>{name}</span>)}</p>}
                    {isRouting && (
                        <RouteEditor
                            codes={data.countries.map(({ code }) => code)} isBusy={isBusy} onCancel={() => setIsRouting(false)}
                            onSave={(codes) => ask({ route: codes.join(','), truck: data.truck })}
                        />
                    )}
                    <ul className="crossing-list">
                        {data.crossings.map((crossing) => (
                            <li key={`${crossing.leaves}-${crossing.enters}`}>
                                <strong>{crossing.leaves} to {crossing.enters}</strong>
                                <span>
                                    {!crossing.is_neighbour && 'We know of no land border or truck ferry here. '}
                                    {crossing.times > 0
                                        ? `Your trucks took ${formatMinutes(crossing.minutes)} on average, over ${crossing.times} ${crossing.times === 1 ? 'crossing' : 'crossings'}.`
                                        : 'Your trucks have no recorded times here yet.'}
                                </span>
                            </li>
                        ))}
                    </ul>
                    <PapersNote data={data} />
                    <PaperList papers={data.papers} />
                </section>
            )}
        </div>
    );
}

export default BordersPage;
