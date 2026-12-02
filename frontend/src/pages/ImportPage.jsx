import { useId } from 'react';
import { useNavigate } from 'react-router';
import PageHeader from '../components/PageHeader.jsx';
import { hint, label, panel } from '../components/ui.js';
import { MAX_PDF, MB } from '../lib/api.js';
import { useDeck } from '../state/DeckContext.jsx';

export default function ImportPage() {
  const { config, busy, importPdf } = useDeck();
  const navigate = useNavigate();
  const id = useId();
  const maxPages = config?.maxSlides ?? 100;

  async function pick(event) {
    const file = event.target.files[0];
    event.target.value = '';
    if (file && (await importPdf(file))) navigate('/slides');
  }

  return (
    <>
      <PageHeader title="Convert a PDF to PowerPoint">
        Upload a slide PDF, for example one compiled in Overleaf. Each page becomes one PowerPoint slide.
      </PageHeader>
      <section className={`${panel} max-w-2xl`}>
        <label htmlFor={id} className={label}>PDF file</label>
        <input
          id={id}
          type="file"
          accept="application/pdf,.pdf"
          onChange={pick}
          disabled={busy || config?.render === false}
          className="mt-2 block w-full text-sm text-muted file:mr-3 file:rounded-md file:border file:border-accent file:bg-accent file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-white hover:file:bg-accent-strong"
        />
        <p className={hint}>
          {config?.render === false
            ? 'Install Poppler on the server to convert PDFs.'
            : `Up to ${MAX_PDF / MB} MB and ${maxPages} pages. Password-protected PDFs are not supported.`}
        </p>
      </section>
    </>
  );
}
