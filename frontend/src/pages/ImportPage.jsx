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
      <PageHeader title="PDF to PowerPoint">Each page of the PDF becomes one slide.</PageHeader>
      <section className={`${panel} max-w-2xl`}>
        <label htmlFor={id} className={label}>PDF file</label>
        <input
          id={id}
          type="file"
          accept="application/pdf,.pdf"
          onChange={pick}
          disabled={busy || config?.render === false}
          className="mt-2 block w-full text-sm text-muted file:mr-3 file:rounded file:border file:border-ink file:bg-ink file:px-3 file:py-1.5 file:text-sm file:text-white hover:file:bg-black"
        />
        <p className={hint}>
          {config?.render === false
            ? 'Poppler is not installed on the server.'
            : `Up to ${MAX_PDF / MB} MB and ${maxPages} pages.`}
        </p>
      </section>
    </>
  );
}
