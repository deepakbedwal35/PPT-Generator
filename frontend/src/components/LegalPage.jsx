import { site } from '../site.js';
import { textLink } from './ui.js';

export function LegalPage({ title, children }) {
  return (
    <article className="max-w-3xl">
      <h1 className="text-2xl font-semibold tracking-tight text-ink sm:text-3xl">{title}</h1>
      <p className="mt-2 text-sm text-muted">Last updated: {site.policyDate}</p>
      <div className="mt-8 space-y-8 text-[15px] leading-relaxed text-ink">{children}</div>
    </article>
  );
}

export function Section({ title, children }) {
  return (
    <section className="space-y-3">
      <h2 className="text-lg font-semibold text-ink">{title}</h2>
      {children}
    </section>
  );
}

export function List({ children }) {
  return <ul className="list-disc space-y-2 pl-5">{children}</ul>;
}

export function ContactLine() {
  if (!site.contactEmail) {
    return <p className="text-muted">Contact details for the operator of this site are not yet published.</p>;
  }
  return (
    <p>
      {site.operator ? `${site.operator}, ` : ''}
      <a href={`mailto:${site.contactEmail}`} className={textLink}>{site.contactEmail}</a>
    </p>
  );
}

export const operatorName = site.operator || `the operator of ${site.name}`;
