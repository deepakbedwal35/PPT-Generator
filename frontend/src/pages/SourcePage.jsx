import { useId, useRef } from 'react';
import { Link, useNavigate } from 'react-router';
import PageHeader from '../components/PageHeader.jsx';
import { ThemePreview, ThemeSelect } from '../components/ThemePicker.jsx';
import { input, label, panel, primaryButton, secondaryButton, textLink } from '../components/ui.js';
import { downloadText } from '../lib/api.js';
import { useDeck } from '../state/DeckContext.jsx';

const FENCE_RE = /^```(?:latex|tex)?\s*\n([\s\S]*?)\n```$/i;

export default function SourcePage() {
  const { config, content, latex, latexMode, busy, themeId, editLatex, chooseTheme, compile, report } = useDeck();
  const navigate = useNavigate();
  const overleafField = useRef(null);
  const editorId = useId();
  const hasSource = Boolean(latex.trim());

  async function build() {
    if (await compile()) navigate('/slides');
  }

  function openInOverleaf(event) {
    if (!hasSource || busy) {
      event.preventDefault();
      return;
    }
    overleafField.current.value = encodeURIComponent(latex.trim().replace(FENCE_RE, '$1'));
    report('Compile the project in Overleaf, download its PDF, then convert it on the Import PDF page. Pictures are not sent to Overleaf.');
  }

  return (
    <>
      <PageHeader title="Beamer source">
        The Beamer LaTeX behind your slides, for exporting or opening in Overleaf. You can also paste a Beamer
        document of your own. To change slide content, use the <Link to="/edit" className={textLink}>Edit</Link> page
        instead.
      </PageHeader>

      {content && (
        <p className="mb-6 rounded-md border border-line bg-accent-soft px-4 py-3 text-sm">
          {latexMode === 'custom'
            ? 'You have edited this LaTeX by hand. The slides use these edits until you discard them on the Edit page.'
            : 'This LaTeX is generated from your slide content. Hand edits here replace that content until you discard them on the Edit page.'}
        </p>
      )}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <section className={panel} aria-label="Editor">
          <label htmlFor={editorId} className={label}>main.tex</label>
          <textarea
            id={editorId}
            value={latex}
            onChange={event => editLatex(event.target.value)}
            readOnly={busy}
            spellCheck={false}
            rows={24}
            placeholder="Paste a complete Beamer document here, starting with \documentclass{beamer}."
            className={`${input} min-h-96 font-mono text-[13px] leading-relaxed`}
          />

          <div className="mt-5 flex flex-wrap gap-3 border-t border-line pt-5">
            {config?.compile && (
              <button type="button" onClick={build} disabled={busy || !hasSource} className={primaryButton}>
                Build slides
              </button>
            )}
            <form method="post" action="https://www.overleaf.com/docs" target="_blank" onSubmit={openInOverleaf}>
              <input type="hidden" name="encoded_snip" ref={overleafField} />
              <input type="hidden" name="engine" value="pdflatex" />
              <button type="submit" disabled={busy || !hasSource} className={secondaryButton}>
                Open in Overleaf
              </button>
            </form>
            <button
              type="button"
              onClick={() => downloadText(latex, 'main.tex')}
              disabled={busy || !hasSource}
              className={secondaryButton}
            >
              Save .tex
            </button>
          </div>
        </section>

        <aside className="space-y-6">
          <section className={panel} aria-label="Theme">
            <ThemeSelect value={themeId} onChange={chooseTheme} disabled={busy} />
            <ThemePreview themeId={themeId} />
          </section>
          <SetupStatus config={config} />
        </aside>
      </div>
    </>
  );
}

function SetupStatus({ config }) {
  if (!config) return null;
  const mac = typeof navigator !== 'undefined' && /Mac/.test(navigator.userAgent);
  const rows = [
    {
      name: 'LaTeX compiler',
      ok: config.compile,
      fix: mac ? 'Install it with: brew install basictex' : 'Install TeX Live or MiKTeX, or set LATEX_COMMAND.',
    },
    {
      name: 'PDF renderer',
      ok: config.render,
      fix: mac ? 'Install it with: brew install poppler' : 'Install Poppler, or set PDFTOPPM_PATH.',
    },
  ];
  return (
    <section className={panel} aria-label="Server setup">
      <h2 className="text-sm font-medium text-ink">Server setup</h2>
      <ul className="mt-3 space-y-3 text-sm">
        {rows.map(row => (
          <li key={row.name}>
            <span className={row.ok ? 'text-accent' : 'text-danger'}>{row.ok ? 'Ready' : 'Missing'}</span>
            <span className="text-ink">: {row.name}</span>
            {!row.ok && <p className="text-muted">{row.fix}</p>}
          </li>
        ))}
      </ul>
    </section>
  );
}
