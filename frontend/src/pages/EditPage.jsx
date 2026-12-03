import { useEffect, useId, useState } from 'react';
import { Link } from 'react-router';
import SlideEditor from '../components/editor/SlideEditor.jsx';
import SlidePreview from '../components/editor/SlidePreview.jsx';
import TitleSlideEditor from '../components/editor/TitleSlideEditor.jsx';
import PageHeader from '../components/PageHeader.jsx';
import { ThemeSelect } from '../components/ThemePicker.jsx';
import { input, label, panel, primaryButton, secondaryButton, smallButton, smallDangerButton, textLink } from '../components/ui.js';
import { blankSlide, insertAt, move, removeAt, slideLabel, updateSlide } from '../lib/deckContent.js';
import { useDeck } from '../state/DeckContext.jsx';

export default function EditPage() {
  const {
    config, content, setContent, dirty, busy, images, deck, themeId, chooseTheme, applyContent, loadExample,
    latexMode, discardLatexEdits, outdated, setSlideImage,
  } = useDeck();
  const [index, setIndex] = useState(0); // 0 is the title slide; n is content.slides[n - 1]
  const pickerId = useId();
  const total = content ? content.slides.length + 1 : 0;

  useEffect(() => {
    if (total && index > total - 1) setIndex(total - 1);
  }, [index, total]);

  if (!content) {
    return (
      <>
        <PageHeader title="Edit slides" />
        <div className={`${panel} max-w-2xl`}>
          <h2 className="font-medium text-ink">No deck to edit yet</h2>
          <p className="mt-1 text-sm text-muted">
            <Link to="/" className={textLink}>Create a deck</Link> from a topic or your own material, or open the
            example deck to see how editing works.
          </p>
          <button type="button" onClick={loadExample} disabled={busy} className={`${secondaryButton} mt-4`}>
            Open the example deck
          </button>
        </div>
      </>
    );
  }

  const current = Math.min(index, total - 1);
  const slideIndex = current - 1;

  function addSlide() {
    setContent({ ...content, slides: insertAt(content.slides, current, blankSlide()) });
    setIndex(current + 1);
  }

  function deleteSlide() {
    if (content.slides.length <= 1) return;
    setContent({ ...content, slides: removeAt(content.slides, slideIndex) });
    setIndex(Math.max(0, Math.min(current, total - 2)));
  }

  function moveSlide(delta) {
    setContent({ ...content, slides: move(content.slides, slideIndex, delta) });
    setIndex(current + delta);
  }

  const themeChanged = outdated && !dirty && latexMode === 'content';
  const canUpdate = !busy && (dirty || themeChanged || !deck.slides.length || latexMode === 'custom');

  return (
    <>
      <PageHeader title="Edit slides">
        Change the words and pictures on any slide. Layout, fonts and spacing are handled for you, and the theme
        applies to every slide.
      </PageHeader>

      {latexMode === 'custom' && (
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-md border border-line bg-accent-soft px-4 py-3 text-sm">
          <p>The LaTeX was edited by hand, so the slides no longer follow the content below.</p>
          <button type="button" onClick={discardLatexEdits} disabled={busy} className={secondaryButton}>
            Discard LaTeX edits
          </button>
        </div>
      )}

      <div className="mb-6 flex flex-wrap items-end gap-4">
        <button type="button" onClick={applyContent} disabled={!canUpdate} className={primaryButton}>
          Update slides
        </button>
        <p className="pb-2 text-sm text-muted" aria-live="polite">
          {dirty
            ? 'You have changes that are not in the slides yet.'
            : themeChanged
              ? 'Select Update slides to apply the new theme.'
              : 'The slides match your content.'}
        </p>
        <div className="ml-auto w-48">
          <ThemeSelect value={themeId} onChange={chooseTheme} disabled={busy} />
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)] xl:grid-cols-[12rem_minmax(0,1.3fr)_minmax(0,1fr)]">
        <nav aria-label="Slides" className="hidden xl:block">
          <ol className="space-y-1">
            {Array.from({ length: total }, (_, i) => (
              <li key={i}>
                <button
                  type="button"
                  onClick={() => setIndex(i)}
                  aria-current={i === current ? 'true' : undefined}
                  className={
                    'flex w-full gap-2 rounded-md px-2.5 py-2 text-left text-sm transition-colors ' +
                    (i === current ? 'bg-accent-soft font-medium text-ink' : 'text-muted hover:bg-white hover:text-ink')
                  }
                >
                  <span className="w-5 shrink-0 text-right tabular-nums">{i + 1}</span>
                  <span className="line-clamp-2">{slideLabel(content, i)}</span>
                </button>
              </li>
            ))}
          </ol>
          <button type="button" onClick={addSlide} disabled={busy} className={`${smallButton} mt-3 w-full`}>
            Add slide after this one
          </button>
        </nav>

        <section className={panel} aria-label="Slide content">
          <div className="xl:hidden">
            <label htmlFor={pickerId} className={label}>Slide</label>
            <select id={pickerId} value={current} onChange={e => setIndex(Number(e.target.value))} className={input}>
              {Array.from({ length: total }, (_, i) => (
                <option key={i} value={i}>{i + 1}. {slideLabel(content, i)}</option>
              ))}
            </select>
          </div>

          <div className="mb-5 flex flex-wrap items-center gap-2 border-b border-line pb-4 max-xl:mt-4">
            <h2 className="mr-auto text-base font-semibold text-ink">
              {current === 0 ? 'Title slide' : `Slide ${current + 1}`}
            </h2>
            {current > 0 && (
              <>
                <button type="button" onClick={() => moveSlide(-1)} disabled={busy || current === 1} className={smallButton}>
                  Move up
                </button>
                <button type="button" onClick={() => moveSlide(1)} disabled={busy || current === total - 1} className={smallButton}>
                  Move down
                </button>
                <button type="button" onClick={deleteSlide} disabled={busy || content.slides.length <= 1} className={smallDangerButton}>
                  Delete slide
                </button>
              </>
            )}
            <button type="button" onClick={addSlide} disabled={busy} className={`${smallButton} xl:hidden`}>
              Add slide after
            </button>
          </div>

          {current === 0 ? (
            <TitleSlideEditor content={content} onChange={setContent} disabled={busy} />
          ) : (
            <>
              <p className="mb-4 text-xs text-muted">
                Formatting: <code className="font-mono">**bold**</code> for emphasis,{' '}
                <code className="font-mono">$x^2$</code> for math, <code className="font-mono">\$</code> for a dollar sign.
              </p>
              <SlideEditor
                key={current}
                slide={content.slides[slideIndex]}
                onChange={slide => setContent(updateSlide(content, slideIndex, () => slide))}
                images={images}
                disabled={busy}
                deckTitle={content.title}
                config={config}
                onPickImage={picked => setSlideImage(slideIndex, picked)}
              />
            </>
          )}
        </section>

        <section aria-label="Preview" className="lg:sticky lg:top-6 lg:self-start">
          <div className={panel}>
            <SlidePreview index={current} total={total} />
            <div className="mt-4 flex flex-wrap gap-3 border-t border-line pt-4 text-sm">
              <Link to="/slides" className={textLink}>Download the deck</Link>
              <Link to="/source" className={textLink}>Beamer source</Link>
            </div>
          </div>
          {config && !config.compile && (
            <p className="mt-3 text-sm text-muted">Install a LaTeX compiler on the server to build previews.</p>
          )}
        </section>
      </div>
    </>
  );
}
