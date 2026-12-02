import { useId, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import PageHeader from '../components/PageHeader.jsx';
import { ThemePicker } from '../components/ThemePicker.jsx';
import { hint, input, label, panel, primaryButton, textLink } from '../components/ui.js';
import { MB } from '../lib/api.js';
import { useDeck } from '../state/DeckContext.jsx';

export default function CreatePage() {
  const { config, configError, busy, themeId, chooseTheme, generate, report } = useDeck();
  const navigate = useNavigate();
  const [brief, setBrief] = useState('');
  const [slideCount, setSlideCount] = useState(10);
  const [includeImages, setIncludeImages] = useState(false);
  const [sourceFile, setSourceFile] = useState(null);
  const [fileKey, setFileKey] = useState(0);
  const ids = { brief: useId(), count: useId(), pdf: useId(), images: useId() };

  const canGenerate = Boolean(config?.generate) && !busy;
  const minSlides = config?.minSlides ?? 3;
  const maxSlides = config?.maxSlides ?? 100;
  const maxSource = config?.maxSourcePdf ?? 30 * MB;
  const sourceSupported = config ? config.sourcePdf !== false : true;

  function pickSource(event) {
    const file = event.target.files[0] || null;
    if (file && file.size > maxSource) {
      report(`Reference PDFs must be ${Math.floor(maxSource / MB)} MB or smaller.`, true);
      clearSource();
      return;
    }
    setSourceFile(file);
  }

  function clearSource() {
    setSourceFile(null);
    setFileKey(key => key + 1);
  }

  async function submit(event) {
    event.preventDefault();
    if (!canGenerate) return;
    const ok = await generate({ brief, slideCount, includeImages, sourceFile });
    if (ok) navigate(config.compile ? '/slides' : '/source');
  }

  return (
    <>
      <PageHeader title="New deck">
        Describe the topic. Deck Maker plans the slides, writes them in LaTeX Beamer and builds a PowerPoint file
        you can download.
      </PageHeader>

      <form onSubmit={submit} className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
        <section className={`${panel} space-y-6 self-start`} aria-label="Content">
          <div>
            <label htmlFor={ids.brief} className={label}>Topic or brief</label>
            <textarea
              id={ids.brief}
              rows={5}
              maxLength={4000}
              required
              value={brief}
              onChange={event => setBrief(event.target.value)}
              disabled={busy}
              placeholder="For example: Fourier series for first-year engineering students, with one worked example."
              className={input}
            />
            <p className={hint}>A short topic works. Mention the audience or focus for a more specific deck.</p>
          </div>

          <div>
            <label htmlFor={ids.pdf} className={label}>Reference PDF (optional)</label>
            <input
              key={fileKey}
              id={ids.pdf}
              type="file"
              accept="application/pdf,.pdf"
              onChange={pickSource}
              disabled={busy || !sourceSupported}
              className="mt-2 block w-full text-sm text-muted file:mr-3 file:rounded-md file:border file:border-line file:bg-white file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-ink hover:file:bg-canvas"
            />
            {sourceFile ? (
              <p className={hint}>
                Slides will use only <span className="font-medium text-ink">{sourceFile.name}</span> and show the
                pages they came from.{' '}
                <button type="button" onClick={clearSource} className={textLink} disabled={busy}>Remove</button>
              </p>
            ) : (
              <p className={hint}>
                {sourceSupported
                  ? `Without a PDF, content comes from the model's general knowledge. Text-based PDFs up to ${Math.floor(maxSource / MB)} MB.`
                  : 'Install Poppler on the server to build decks from a PDF.'}
              </p>
            )}
          </div>

          <div className="grid gap-6 sm:grid-cols-2">
            <div>
              <label htmlFor={ids.count} className={label}>Number of slides</label>
              <input
                id={ids.count}
                type="number"
                min={minSlides}
                max={maxSlides}
                required
                value={slideCount}
                onChange={event => setSlideCount(event.target.valueAsNumber)}
                disabled={busy}
                className={`${input} max-w-32`}
              />
              <p className={hint}>{minSlides} to {maxSlides}, including the title slide.</p>
            </div>
            <div>
              <span className={label}>Images</span>
              <label htmlFor={ids.images} className="mt-3 flex items-start gap-2 text-sm text-ink">
                <input
                  id={ids.images}
                  type="checkbox"
                  checked={includeImages}
                  onChange={event => setIncludeImages(event.target.checked)}
                  disabled={busy || !config?.generate}
                  className="mt-0.5 h-4 w-4 accent-accent"
                />
                Add images to suitable slides
              </label>
              <p className={hint}>Figures from your PDF are used first, then pictures from Wikimedia Commons.</p>
            </div>
          </div>

          <div className="border-t border-line pt-5">
            <button type="submit" disabled={!canGenerate} className={`${primaryButton} w-full sm:w-auto`}>
              {config?.compile === false ? 'Generate source' : 'Generate deck'}
            </button>
            <GenerationNote config={config} configError={configError} />
          </div>
        </section>

        <section className={panel} aria-label="Theme">
          <ThemePicker value={themeId} onChange={chooseTheme} disabled={busy} />
        </section>
      </form>

      <p className="mt-8 text-sm text-muted">
        Already have a deck?{' '}
        <Link to="/source" className={textLink}>Paste Beamer source</Link> or{' '}
        <Link to="/import" className={textLink}>convert a PDF to PowerPoint</Link>.
      </p>
    </>
  );
}

function GenerationNote({ config, configError }) {
  let text;
  if (configError) text = `The server could not be reached: ${configError}`;
  else if (!config) text = 'Checking the server configuration...';
  else if (!config.generate) text = 'Generation is off. Set GEMINI_API_KEY in the server .env file, or paste Beamer source on the Source page.';
  else text = `Model: ${config.model}. Content is AI-generated, so check facts before presenting.`;
  return <p className={hint}>{text}</p>;
}
