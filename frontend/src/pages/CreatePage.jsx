import { useId, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { Field } from '../components/editor/fields.jsx';
import PageHeader from '../components/PageHeader.jsx';
import { ThemePicker } from '../components/ThemePicker.jsx';
import { hint, input, label, panel, primaryButton, textLink } from '../components/ui.js';
import { MB } from '../lib/api.js';
import { TITLE_FIELDS } from '../lib/deckContent.js';
import { useDeck } from '../state/DeckContext.jsx';

const today = () => new Date().toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' });

export default function CreatePage() {
  const { config, configError, busy, themeId, chooseTheme, generate, report } = useDeck();
  const navigate = useNavigate();
  const [brief, setBrief] = useState('');
  const [slideCount, setSlideCount] = useState(10);
  const [includeImages, setIncludeImages] = useState(false);
  const [sourceKind, setSourceKind] = useState('none');
  const [sourceFile, setSourceFile] = useState(null);
  const [sourceText, setSourceText] = useState('');
  const [fileKey, setFileKey] = useState(0);
  const [titlePage, setTitlePage] = useState(() => ({
    title: '', subtitle: '', presenters: '', course: '', guide: '', department: '', institution: '', date: today(),
  }));
  const ids = { brief: useId(), count: useId(), pdf: useId(), text: useId(), images: useId() };

  const canGenerate = Boolean(config?.generate) && !busy;
  const minSlides = config?.minSlides ?? 3;
  const maxSlides = config?.maxSlides ?? 100;
  const maxSource = config?.maxSourcePdf ?? 30 * MB;
  const maxText = config?.maxSourceText ?? 1_000_000;
  const pdfSupported = config ? config.sourcePdf !== false : true;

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
    const ok = await generate({
      brief,
      slideCount,
      includeImages,
      sourceFile: sourceKind === 'pdf' ? sourceFile : null,
      sourceText: sourceKind === 'text' ? sourceText.trim() : '',
      titlePage,
    });
    if (ok) navigate('/edit');
  }

  const sourceOptions = [
    { value: 'none', text: 'None' },
    { value: 'pdf', text: 'PDF file', disabled: !pdfSupported },
    { value: 'text', text: 'Paste text' },
  ];

  return (
    <>
      <PageHeader title="New deck">
        Describe the topic. Deck Maker plans and writes the slides, then you can edit the content and download
        the deck as PowerPoint or PDF.
      </PageHeader>

      <form onSubmit={submit} className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
        <div className="space-y-6">
          <section className={`${panel} space-y-6`} aria-label="Content">
            <div>
              <label htmlFor={ids.brief} className={label}>Topic or brief</label>
              <textarea
                id={ids.brief}
                rows={4}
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

            <fieldset disabled={busy}>
              <legend className={label}>Source material (optional)</legend>
              <div className="mt-2 inline-flex overflow-hidden rounded-md border border-line" role="radiogroup">
                {sourceOptions.map(option => (
                  <label
                    key={option.value}
                    className={
                      'cursor-pointer border-r border-line px-3 py-1.5 text-sm last:border-r-0 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-accent ' +
                      (sourceKind === option.value ? 'bg-accent text-white' : 'bg-white text-ink hover:bg-canvas') +
                      (option.disabled ? ' pointer-events-none opacity-50' : '')
                    }
                  >
                    <input
                      type="radio"
                      name="source-kind"
                      value={option.value}
                      checked={sourceKind === option.value}
                      onChange={() => setSourceKind(option.value)}
                      disabled={option.disabled}
                      className="sr-only"
                    />
                    {option.text}
                  </label>
                ))}
              </div>

              {sourceKind === 'none' && (
                <p className={hint}>Content comes from the model&apos;s general knowledge.</p>
              )}

              {sourceKind === 'pdf' && (
                <div className="mt-3">
                  <label htmlFor={ids.pdf} className="sr-only">Reference PDF</label>
                  <input
                    key={fileKey}
                    id={ids.pdf}
                    type="file"
                    accept="application/pdf,.pdf"
                    onChange={pickSource}
                    className="block w-full text-sm text-muted file:mr-3 file:rounded-md file:border file:border-line file:bg-white file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-ink hover:file:bg-canvas"
                  />
                  {sourceFile ? (
                    <p className={hint}>
                      Slides will use only <span className="font-medium text-ink">{sourceFile.name}</span> and show the
                      pages they came from.{' '}
                      <button type="button" onClick={clearSource} className={textLink}>Remove</button>
                    </p>
                  ) : (
                    <p className={hint}>Text-based PDFs up to {Math.floor(maxSource / MB)} MB. Scanned pages cannot be read.</p>
                  )}
                </div>
              )}

              {sourceKind === 'text' && (
                <div className="mt-3">
                  <label htmlFor={ids.text} className="sr-only">Source text</label>
                  <textarea
                    id={ids.text}
                    rows={8}
                    maxLength={maxText}
                    value={sourceText}
                    onChange={event => setSourceText(event.target.value)}
                    placeholder="Paste notes, an article or a chapter. Slides will be written only from this text."
                    className={`${input} mt-0`}
                  />
                  <p className={hint}>
                    {sourceText.length.toLocaleString('en')} of {maxText.toLocaleString('en')} characters. Short text is
                    used in full. Long text is searched for the parts that match your topic, so it never has to fit in
                    the model&apos;s context window.
                  </p>
                </div>
              )}
            </fieldset>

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
                <span className={label}>Pictures</span>
                <label htmlFor={ids.images} className="mt-3 flex items-start gap-2 text-sm text-ink">
                  <input
                    id={ids.images}
                    type="checkbox"
                    checked={includeImages}
                    onChange={event => setIncludeImages(event.target.checked)}
                    disabled={busy || !config?.generate}
                    className="mt-0.5 h-4 w-4 accent-accent"
                  />
                  Add pictures to suitable slides
                </label>
                <p className={hint}>Figures from your PDF are used first, then pictures from Wikimedia Commons.</p>
              </div>
            </div>
          </section>

          <details className={`${panel} group`}>
            <summary className="cursor-pointer list-none text-sm font-medium text-ink">
              <span className="flex items-center justify-between gap-3">
                Title slide details (optional)
                <span className="text-xs font-normal text-muted group-open:hidden">Show</span>
                <span className="hidden text-xs font-normal text-muted group-open:inline">Hide</span>
              </span>
              <span className="mt-1 block text-sm font-normal text-muted">
                Your name, roll number, course and guide. These go on the first slide exactly as typed and are not sent
                to the AI model. You can change them later.
              </span>
            </summary>
            <fieldset disabled={busy} className="mt-5 grid gap-4 sm:grid-cols-2">
              <Field
                label="Title"
                value={titlePage.title}
                onChange={value => setTitlePage(page => ({ ...page, title: value }))}
                hint="Leave empty to use the title the model suggests."
                className="sm:col-span-2"
              />
              <Field
                label="Subtitle"
                value={titlePage.subtitle}
                onChange={value => setTitlePage(page => ({ ...page, subtitle: value }))}
                className="sm:col-span-2"
              />
              {TITLE_FIELDS.map(field => (
                <Field
                  key={field.key}
                  label={field.label}
                  value={titlePage[field.key]}
                  onChange={value => setTitlePage(page => ({ ...page, [field.key]: value }))}
                  multiline={field.multiline}
                  hint={field.hint}
                  className={field.multiline ? 'sm:col-span-2' : ''}
                />
              ))}
            </fieldset>
          </details>

          <div>
            <button type="submit" disabled={!canGenerate} className={`${primaryButton} w-full sm:w-auto`}>
              Generate deck
            </button>
            <GenerationNote config={config} configError={configError} />
          </div>
        </div>

        <section className={`${panel} self-start`} aria-label="Theme">
          <ThemePicker value={themeId} onChange={chooseTheme} disabled={busy} />
        </section>
      </form>

      <p className="mt-8 text-sm text-muted">
        Want to see editing first? <Link to="/edit" className={textLink}>Open the editor</Link> and load the example
        deck. You can also <Link to="/import" className={textLink}>convert a PDF to PowerPoint</Link>.
      </p>
    </>
  );
}

function GenerationNote({ config, configError }) {
  let text;
  if (configError) text = `The server could not be reached: ${configError}`;
  else if (!config) text = 'Checking the server configuration...';
  else if (!config.generate) text = 'Generation is off. Set GEMINI_API_KEY or GROQ_API_KEY in the server .env file.';
  else text = `Model: ${config.model}. Content is AI-generated, so check facts before presenting.`;
  return <p className={hint}>{text}</p>;
}
