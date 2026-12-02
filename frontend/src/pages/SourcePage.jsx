import { useId, useRef } from 'react';
import { useNavigate } from 'react-router';
import PageHeader from '../components/PageHeader.jsx';
import { ThemePreview, ThemeSelect } from '../components/ThemePicker.jsx';
import { hint, input, label, panel, primaryButton, secondaryButton } from '../components/ui.js';
import { downloadText } from '../lib/api.js';
import { useDeck } from '../state/DeckContext.jsx';

const FENCE_RE = /^```(?:latex|tex)?\s*\n([\s\S]*?)\n```$/i;

export default function SourcePage() {
  const { config, latex, busy, themeId, editLatex, chooseTheme, compile, loadSample, report } = useDeck();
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
    report('Compile the project in Overleaf, download its PDF, then convert it on the Import PDF page.');
  }

  return (
    <>
      <PageHeader title="Beamer source">
        Edit the generated LaTeX, paste your own Beamer document, or start from the example. Choosing a theme
        rewrites only the theme lines at the top of the source.
      </PageHeader>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <section className={panel} aria-label="Editor">
          <div className="flex items-center justify-between gap-4">
            <label htmlFor={editorId} className={label}>main.tex</label>
            <button type="button" onClick={loadSample} disabled={busy} className={secondaryButton}>
              Load example
            </button>
          </div>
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
          <p className={hint}>Editing the source removes images that were downloaded for the generated deck.</p>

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
