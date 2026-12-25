import { levels, questions, usualWait } from '../siteText';
import { formatDate } from '../tripText';

// What drivers said, as "4 of 5", because two answers are not a percentage
export function SiteAnswers({ site }) {
    const given = questions.filter(([name]) => site.answers[name].total > 0);
    return (
        <>
            {given.length > 0 && (
                <ul className="site-answers">
                    {given.map(([name, , words]) => {
                        const { yes, total } = site.answers[name];
                        return <li key={name} className={yes * 2 < total ? 'bad' : ''}><span>{words}</span><strong>{yes} of {total}</strong></li>;
                    })}
                </ul>
            )}
            {site.notes.map(({ note, rated_at: ratedAt }) => <blockquote key={`${ratedAt}${note}`} className="site-note">{note}<small>A driver, {formatDate(ratedAt)}</small></blockquote>)}
        </>
    );
}

// For drivers: what to expect at one stop, in a few lines
export function SiteExpect({ site }) {
    if (!site) return <p className="trip-note">No truck of your company has recorded a visit here yet.</p>;
    const [colour, words] = levels[site.level];
    return (
        <>
            <p>{usualWait(site)}. <span className={`chip ${colour}`}>{words}</span></p>
            <SiteAnswers site={site} />
        </>
    );
}
