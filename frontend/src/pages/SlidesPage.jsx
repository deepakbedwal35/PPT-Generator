import { useEffect, useState } from 'react';
import { Link } from 'react-router';
import PageHeader from '../components/PageHeader.jsx';
import { ThemeSelect } from '../components/ThemePicker.jsx';
import { hint, panel, primaryButton, secondaryButton, textLink } from '../components/ui.js';
import { useDeck } from '../state/DeckContext.jsx';

export default function SlidesPage() {
  const { config, deck, busy, outdated, themeId, chooseTheme, compile } = useDeck();
  const [page, setPage] = useState(0);
  const count = deck.slides.length;

  useEffect(() => setPage(0), [deck]);

  if (!count) {
    return (
      <>
        <PageHeader title="Slides" />
        <div className={`${panel} max-w-2xl`}>
          <h2 className="font-medium text-ink">No slides yet</h2>
          <p className="mt-1 text-sm text-muted">
            <Link to="/" className={textLink}>Generate a deck</Link>, open the{' '}
            <Link to="/edit" className={textLink}>editor</Link>, or{' '}
            <Link to="/import" className={textLink}>import a PDF</Link>. The slides appear here.
          </p>
        </div>
      </>
    );
  }

  const fromSource = deck.builtFrom !== null;
  const go = next => setPage(Math.min(count - 1, Math.max(0, next)));

  function onKeyDown(event) {
    if (event.key === 'ArrowRight') go(page + 1);
    if (event.key === 'ArrowLeft') go(page - 1);
  }

  return (
    <>
      <PageHeader title="Slides">
        Check each slide, then download the deck. Use the arrow keys to move between slides.
      </PageHeader>

      {outdated && (
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-md border border-line bg-accent-soft px-4 py-3 text-sm">
          <p>The source has changed since these slides were built, for example after a theme change.</p>
          {config?.compile && (
            <button type="button" onClick={compile} disabled={busy} className={primaryButton}>Rebuild slides</button>
          )}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <section className={panel} aria-label="Slide viewer">
          <div tabIndex={0} onKeyDown={onKeyDown} aria-label="Slide viewer, use arrow keys" className="rounded-sm">
            <img
              src={deck.slides[page]}
              alt={`Slide ${page + 1} of ${count}`}
              className="aspect-video w-full rounded-sm border border-line bg-white object-contain"
            />
          </div>
          <div className="mt-4 flex items-center justify-between gap-3">
            <button type="button" onClick={() => go(page - 1)} disabled={page === 0} className={secondaryButton}>
              Previous
            </button>
            <span className="text-sm text-muted" aria-live="polite">Slide {page + 1} of {count}</span>
            <button type="button" onClick={() => go(page + 1)} disabled={page === count - 1} className={secondaryButton}>
              Next
            </button>
          </div>
          <ol className="mt-5 flex gap-2 overflow-x-auto pb-2" aria-label="All slides">
            {deck.slides.map((src, index) => (
              <li key={index} className="shrink-0">
                <button
                  type="button"
                  onClick={() => setPage(index)}
                  aria-label={`Show slide ${index + 1}`}
                  aria-current={index === page ? 'true' : undefined}
                  className={'block w-28 rounded-sm border-2 ' + (index === page ? 'border-accent' : 'border-transparent hover:border-line')}
                >
                  <img src={src} alt="" className="aspect-video w-full rounded-sm object-contain" />
                </button>
              </li>
            ))}
          </ol>
        </section>

        <aside className="space-y-6">
          <section className={panel} aria-label="Download">
            <h2 className="text-sm font-medium text-ink">Download</h2>
            <div className="mt-3 flex flex-col gap-3">
              <a href={deck.pptxUrl} download="deck.pptx" className={primaryButton}>PowerPoint (.pptx)</a>
              <a href={deck.pdfUrl} download="deck.pdf" className={secondaryButton}>PDF</a>
            </div>
            <p className={hint}>
              Each PowerPoint slide is an image of the PDF page, so the text cannot be edited in PowerPoint. Change
              the text on the <Link to="/edit" className={textLink}>Edit</Link> page instead.
            </p>
          </section>

          {fromSource && (
            <section className={panel} aria-label="Theme">
              <ThemeSelect value={themeId} onChange={chooseTheme} disabled={busy} />
              <p className={hint}>
                {config?.compile ? 'After choosing a theme, rebuild the slides to see it.' : 'Install a LaTeX compiler to rebuild here.'}
              </p>
              {config?.compile && (
                <button type="button" onClick={compile} disabled={busy || !outdated} className={`${secondaryButton} mt-3 w-full`}>
                  Rebuild slides
                </button>
              )}
            </section>
          )}
        </aside>
      </div>
    </>
  );
}
