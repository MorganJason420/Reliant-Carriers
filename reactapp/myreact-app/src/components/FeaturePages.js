import { Link, Navigate, useParams } from 'react-router-dom';
import { features, findFeature } from '../siteContent';
import { Example, FeatureCards, PageHero, Section, TrialBand } from './SiteParts';

export function FeaturesPage() {
    return (
        <div className="landing">
            <PageHero eyebrow="Features" title="Everything a trucking company needs to stay on top of the day">
                <p>Eleven tools share the same records. Add something once, and it shows up wherever it is needed.</p>
            </PageHero>
            {features.map(({ slug, name, title, summary }, i) => (
                <section className={`split ${i % 2 ? 'flipped' : ''}`} key={slug}>
                    <div>
                        <p className="eyebrow">{name}</p>
                        <h2>{title}</h2>
                        <p>{summary}</p>
                        <Link className="plain-button" to={`/features/${slug}`} aria-label={`More about ${name.toLowerCase()}`}>Read more</Link>
                    </div>
                    <Example of={slug} />
                </section>
            ))}
            <TrialBand title="Try all eleven" />
        </div>
    );
}

export function FeaturePage() {
    const feature = findFeature(useParams().slug);
    if (!feature) return <Navigate to="/features" replace />;
    const { slug, name, title, summary, problem, points, steps, note } = feature;
    return (
        <div className="landing">
            <PageHero eyebrow={name} title={title} picture={<Example of={slug} />}>
                <p>{summary}</p>
            </PageHero>
            <section className="problem">
                <h2>The problem</h2>
                <p>{problem}</p>
            </section>
            <Section eyebrow="What you get" title={name}>
                <div className="points">{points.map(([point, text]) => <div key={point}><h3>{point}</h3><p>{text}</p></div>)}</div>
                {note && <p className="honest"><strong>Please note:</strong> {note}</p>}
            </Section>
            <Section eyebrow="How it works" title="Step by step">
                <ol className="chain">{steps.map((step) => <li key={step}>{step}</li>)}</ol>
            </Section>
            <Section eyebrow="Works with" title="The other features">
                <FeatureCards without={slug} />
            </Section>
            <TrialBand />
        </div>
    );
}
