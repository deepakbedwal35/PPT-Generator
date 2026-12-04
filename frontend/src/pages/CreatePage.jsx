import { useEffect, useId, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { Field } from '../components/editor/fields.jsx';
import PageHeader from '../components/PageHeader.jsx';
import { ThemePicker } from '../components/ThemePicker.jsx';
import { hint, input, label, primaryButton, textLink } from '../components/ui.js';
import { MB } from '../lib/api.js';
import { TITLE_FIELDS } from '../lib/deckContent.js';
import { loadDraft, saveDraft } from '../lib/storage.js';
import { useDeck } from '../state/DeckContext.jsx';

const today = () => new Date().toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' });
const emptyTitlePage = () => ({
  title: '', subtitle: '', presenters: '', course: '', guide: '', department: '', institution: '', date: today(),
});

const SOURCES = [
  { value: 'none', text: 'Nothing' },
  { value: 'pdf', text: 'A PDF' },
  { value: 'text', text: 'Pasted text' },
];

export default function CreatePage() {
  const { config, configError, busy, content, themeId, chooseTheme, generate, report } = useDeck();
  const navigate = useNavigate();
  // The form (except the PDF file itself) is kept in the browser, so a refresh does not wipe it.
  const [draft] = useState(() => loadDraft() || {});
  const [brief, setBrief] = useState(draft.brief || '');
  const [includeImages, setIncludeImages] = useState(Boolean(draft.includeImages));
  const [sourceKind, setSourceKind] = useState(draft.sourceKind === 'pdf' ? 'none' : draft.sourceKind || 'none');
  const [sourceFile, setSourceFile] = useState(null);
  const [sourceText, setSourceText] = useState(draft.sourceText || '');
  const [fileKey, setFileKey] = useState(0);
  const [titlePage, setTitlePage] = useState(() => ({ ...emptyTitlePage(), ...draft.titlePage }));
  const ids = { brief: useId(), pdf: useId(), text: useId(), images: useId() };

  useEffect(() => {
    saveDraft({ brief, includeImages, sourceKind, sourceText, titlePage });
  }, [brief, includeImages, sourceKind, sourceText, titlePage]);

  const canGenerate = Boolean(config?.generate) && !busy;
  const maxSource = config?.maxSourcePdf ?? 30 * MB;
  const maxText = config?.maxSourceText ?? 1_000_000;
  const pdfSupported = config ? config.sourcePdf !== false : true;

  function pickSource(event) {
    const file = event.target.files[0] || null;
    if (file && file.size > maxSource) {
      report(`That PDF is too big. The limit is ${Math.floor(maxSource / MB)} MB.`, true);
      setSourceFile(null);
      setFileKey(key => key + 1);
      return;
    }
    setSourceFile(file);
  }

  async function submit(event) {
    event.preventDefault();
    if (!canGenerate) return;
    const ok = await generate({
      brief,
      includeImages,
      sourceFile: sourceKind === 'pdf' ? sourceFile : null,
      sourceText: sourceKind === 'text' ? sourceText.trim() : '',
      titlePage,
    });
    if (ok) navigate('/edit');
  }

  const setField = key => value => setTitlePage(page => ({ ...page, [key]: value }));

  return (
    <>
      <PageHeader title="New deck">
        Type a topic and get a slide deck you can edit, then download as PowerPoint or PDF.
      </PageHeader>

      {content && (
        <p className="mb-8 max-w-2xl text-sm text-muted">
          You have a deck open: <Link to="/edit" className={textLink}>{content.title || 'Untitled deck'}</Link>.
          Generating a new one replaces it.
        </p>
      )}

      <form onSubmit={submit} className="max-w-2xl space-y-8">
        <div>
          <label htmlFor={ids.brief} className={label}>Topic</label>
          <textarea
            id={ids.brief}
            rows={3}
            maxLength={4000}
            required
            value={brief}
            onChange={event => setBrief(event.target.value)}
            disabled={busy}
            placeholder="e.g. Fourier series for first-year engineering students, with one worked example"
            className={input}
          />
        </div>

        <fieldset disabled={busy}>
          <legend className={label}>Use my own material</legend>
          <div className="mt-2 flex flex-wrap gap-x-6 gap-y-2 text-sm" role="radiogroup">
            {SOURCES.map(option => (
              <label key={option.value} className={'flex items-center gap-2 ' + (option.value === 'pdf' && !pdfSupported ? 'opacity-50' : '')}>
                <input
                  type="radio"
                  name="source-kind"
                  value={option.value}
                  checked={sourceKind === option.value}
                  onChange={() => setSourceKind(option.value)}
                  disabled={option.value === 'pdf' && !pdfSupported}
                  className="accent-ink"
                />
                {option.text}
              </label>
            ))}
          </div>

          {sourceKind === 'pdf' && (
            <div className="mt-3">
              <label htmlFor={ids.pdf} className="sr-only">PDF file</label>
              <input
                key={fileKey}
                id={ids.pdf}
                type="file"
                accept="application/pdf,.pdf"
                onChange={pickSource}
                className="block w-full text-sm text-muted file:mr-3 file:rounded file:border file:border-line file:bg-white file:px-3 file:py-1.5 file:text-sm file:text-ink hover:file:bg-canvas"
              />
              <p className={hint}>
                The slides will only use this PDF and show which pages they came from. Up to {Math.floor(maxSource / MB)} MB;
                scanned pages can&apos;t be read.
              </p>
            </div>
          )}

          {sourceKind === 'text' && (
            <div className="mt-3">
              <label htmlFor={ids.text} className="sr-only">Your text</label>
              <textarea
                id={ids.text}
                rows={7}
                maxLength={maxText}
                value={sourceText}
                onChange={event => setSourceText(event.target.value)}
                placeholder="Paste notes, an article or a chapter"
                className={`${input} mt-0`}
              />
              <p className={hint}>{sourceText.length.toLocaleString('en')} characters</p>
            </div>
          )}
        </fieldset>

        <label htmlFor={ids.images} className="flex items-center gap-2 text-sm text-ink">
          <input
            id={ids.images}
            type="checkbox"
            checked={includeImages}
            onChange={event => setIncludeImages(event.target.checked)}
            disabled={busy || !config?.generate}
            className="h-4 w-4 accent-ink"
          />
          Add pictures where they help
        </label>

        <ThemePicker value={themeId} onChange={chooseTheme} disabled={busy} />

        <details className="group">
          <summary className="cursor-pointer text-sm text-ink">
            Title slide: names, roll numbers, guide <span className="text-muted">(optional)</span>
          </summary>
          <p className={hint}>These go on the first slide as typed. They are not sent to the AI.</p>
          <fieldset disabled={busy} className="mt-4 grid gap-4 sm:grid-cols-2">
            <Field label="Title" value={titlePage.title} onChange={setField('title')} hint="Leave empty to use the suggested title." className="sm:col-span-2" />
            <Field label="Subtitle" value={titlePage.subtitle} onChange={setField('subtitle')} className="sm:col-span-2" />
            {TITLE_FIELDS.map(field => (
              <Field
                key={field.key}
                label={field.label}
                value={titlePage[field.key]}
                onChange={setField(field.key)}
                multiline={field.multiline}
                hint={field.hint}
                className={field.multiline ? 'sm:col-span-2' : ''}
              />
            ))}
          </fieldset>
        </details>

        <div>
          <button type="submit" disabled={!canGenerate} className={primaryButton}>
            {busy ? 'Working...' : 'Make the slides'}
          </button>
          <GenerationNote config={config} configError={configError} />
        </div>
      </form>
    </>
  );
}

function GenerationNote({ config, configError }) {
  let text = '';
  if (configError) text = `Can't reach the server: ${configError}`;
  else if (config && !config.generate) text = 'Generating is off: add GEMINI_API_KEY or GROQ_API_KEY to the server .env file.';
  else if (config) text = 'Written by AI, so check the facts before you present.';
  return text ? <p className={hint}>{text}</p> : null;
}
