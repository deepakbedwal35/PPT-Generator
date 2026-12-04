import { useId, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import PageHeader from '../components/PageHeader.jsx';
import { ThemePreview, ThemeSelect } from '../components/ThemePicker.jsx';
import { input, label, panel, primaryButton, secondaryButton, textLink } from '../components/ui.js';
import { downloadText } from '../lib/api.js';
import { openOverleafTab, overleafProject, projectFiles, submitToOverleaf } from '../lib/overleaf.js';
import { makeZip } from '../lib/zip.js';
import { useDeck } from '../state/DeckContext.jsx';

const FENCE_RE = /^```(?:latex|tex)?\s*\n([\s\S]*?)\n```$/i;

export default function SourcePage() {
  const { config, content, latex, latexMode, images, busy, themeId, editLatex, chooseTheme, compile, report } = useDeck();
  const navigate = useNavigate();
  const [sending, setSending] = useState(false);
  const editorId = useId();
  const hasSource = Boolean(latex.trim());

  async function build() {
    if (await compile()) navigate('/slides');
  }

  const source = () => latex.trim().replace(FENCE_RE, '$1');

  // Send main.tex and every picture as one zip project, so \includegraphics finds its files in Overleaf.
  async function openInOverleaf() {
    if (!hasSource || busy || sending) return;
    const tab = openOverleafTab(); // opened during the click, or popup blockers stop it
    if (!tab) {
      report('Your browser blocked the Overleaf tab. Allow pop-ups for this site, or use Download project (.zip).', true);
      return;
    }
    setSending(true);
    try {
      const project = await overleafProject(source(), images);
      submitToOverleaf(project.uri);
      const pictures = project.pictures ? ` with ${project.pictures} picture${project.pictures === 1 ? '' : 's'}` : '';
      if (project.dropped) {
        report(`The pictures are too large for Overleaf's link, so only main.tex was sent. Use Download project (.zip) and upload it in Overleaf (New project > Upload project) to get the ${project.dropped} picture${project.dropped === 1 ? '' : 's'} too.`, true);
      } else {
        report(`Opening the project in Overleaf${pictures}${project.shrunk ? ' (pictures made smaller to fit)' : ''}. Compile it there, download its PDF, then convert it on the Import PDF page.`);
      }
    } catch (error) {
      tab.close();
      report(`Could not prepare the Overleaf project: ${error.message}`, true);
    } finally {
      setSending(false);
    }
  }

  function downloadProject() {
    const url = URL.createObjectURL(new Blob([makeZip(projectFiles(source(), images))], { type: 'application/zip' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'beamer-project.zip';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return (
    <>
      <PageHeader title="LaTeX">
        The Beamer source behind the slides. Open it in Overleaf, save it, or paste your own. For normal
        changes use <Link to="/edit" className={textLink}>Edit</Link>.
      </PageHeader>

      {content && (
        <p className="mb-6 rounded-md border border-line bg-accent-soft px-4 py-3 text-sm">
          {latexMode === 'custom'
            ? 'Edited by hand. The slides use this until you discard it on the Edit page.'
            : 'Made from your slide content. Editing it here takes over from the Edit page.'}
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
            <button type="button" onClick={openInOverleaf} disabled={busy || sending || !hasSource} className={secondaryButton}>
              {sending ? 'Preparing...' : 'Open in Overleaf'}
            </button>
            <button
              type="button"
              onClick={() => downloadText(latex, 'main.tex')}
              disabled={busy || !hasSource}
              className={secondaryButton}
            >
              Save .tex
            </button>
            {Object.keys(images || {}).length > 0 && (
              <button type="button" onClick={downloadProject} disabled={busy || !hasSource} className={secondaryButton}>
                Download project (.zip)
              </button>
            )}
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
