import { useId, useRef, useState } from 'react';
import { postJson } from '../../lib/api.js';
import { imageSource, readPicture } from '../../lib/deckContent.js';
import { input, label, smallButton, smallDangerButton } from '../ui.js';
import { Field } from './fields.jsx';

const MAX_UPLOAD = 10 * 1024 * 1024;
const TABS = [
  { id: 'search', name: 'Search images' },
  { id: 'diagram', name: 'Draw a diagram' },
  { id: 'upload', name: 'Upload' },
];

const dataUri = ({ image, ext }) => `data:${ext === 'png' ? 'image/png' : 'image/jpeg'};base64,${image}`;

// The picture on one slide: shows the current one and lets people search for another, have a
// diagram drawn, upload their own, edit the credit line, or remove it. The parent gives it a `key`
// per slide, so searches and drafts start fresh when another slide is opened.
export default function ImagePanel({ slide, images, deckTitle, config, disabled, onPick, onChange }) {
  const [tab, setTab] = useState('');
  const [query, setQuery] = useState(() => slide.image?.query || slide.title);
  const [results, setResults] = useState([]);
  const [page, setPage] = useState(1);
  const [description, setDescription] = useState('');
  const [drawn, setDrawn] = useState(null);
  const [working, setWorking] = useState('');
  const [error, setError] = useState('');
  const fileId = useId();
  const searchId = useId();
  const fileRef = useRef(null);

  const picture = slide.image ? imageSource(images, slide.image.name) : '';
  const off = disabled || Boolean(working);

  async function run(message, action) {
    setWorking(message);
    setError('');
    try {
      await action();
    } catch (problem) {
      setError(problem.message);
    } finally {
      setWorking('');
    }
  }

  function search(nextPage) {
    run('Searching...', async () => {
      const result = await (await postJson('/api/images/search', { query, topic: deckTitle, page: nextPage })).json();
      setResults(current => (nextPage === 1 ? result.results : [...current, ...result.results]));
      setPage(nextPage);
      if (!result.results.length) setError(nextPage === 1 ? 'No pictures found. Try other words.' : 'No more pictures.');
    });
  }

  function draw() {
    run('Drawing the diagram. This takes about 10-20 seconds...', async () => {
      const result = await (await postJson('/api/images/diagram', { description, slide, deckTitle })).json();
      setDrawn(result);
    });
  }

  function upload(file) {
    if (!file) return;
    run('Reading the picture...', async () => {
      if (file.size > MAX_UPLOAD) throw new Error('Pictures must be 10 MB or smaller.');
      const picked = await readPicture(file);
      onPick({ ...picked, credit: '', query: file.name.replace(/\.[^.]+$/, '') });
      setTab('');
    });
    if (fileRef.current) fileRef.current.value = '';
  }

  function choose(picked, extra) {
    onPick({ image: picked.image, ext: picked.ext, ...extra });
    setTab('');
    setResults([]);
    setDrawn(null);
  }

  return (
    <section aria-label="Picture" className="rounded-md border border-line p-4">
      <div className="flex flex-wrap items-center gap-4">
        {picture ? (
          <img src={picture} alt={`Picture on this slide: ${slide.image.query}`} className="h-20 w-32 rounded-sm border border-line bg-white object-contain" />
        ) : (
          <div className="flex h-20 w-32 items-center justify-center rounded-sm border border-dashed border-line text-xs text-muted">
            No picture
          </div>
        )}
        <div className="text-sm">
          <p className="font-medium text-ink">Picture</p>
          <p className="text-muted">{slide.image ? 'Shown on the right side of the slide.' : 'Add a picture or diagram to this slide.'}</p>
        </div>
        {slide.image && (
          <button type="button" onClick={() => onChange({ ...slide, image: null })} disabled={off} className={`${smallDangerButton} ml-auto`}>
            Remove picture
          </button>
        )}
      </div>

      {slide.image && (
        <Field
          className="mt-4"
          label="Credit"
          value={slide.image.credit || ''}
          onChange={credit => onChange({ ...slide, image: { ...slide.image, credit } })}
          disabled={off}
          hint="Author and license, printed in small type under the picture. Leave empty for your own pictures."
        />
      )}

      <div className="mt-4 flex flex-wrap gap-2" role="group" aria-label={slide.image ? 'Replace the picture' : 'Add a picture'}>
        {TABS.map(item => (
          <button
            key={item.id}
            type="button"
            onClick={() => { setTab(tab === item.id ? '' : item.id); setError(''); }}
            disabled={off}
            aria-pressed={tab === item.id}
            className={`${smallButton} ${tab === item.id ? 'border-accent bg-accent-soft' : ''}`}
          >
            {item.name}
          </button>
        ))}
      </div>

      {tab === 'search' && (
        <div className="mt-4">
          <label htmlFor={searchId} className={label}>What should the picture show?</label>
          <form
            className="flex gap-2"
            onSubmit={event => { event.preventDefault(); if (query.trim()) search(1); }}
          >
            <input id={searchId} value={query} onChange={e => setQuery(e.target.value)} disabled={off} className={input} />
            <button type="submit" disabled={off || !query.trim()} className={`${smallButton} mt-2`}>Search</button>
          </form>
          <p className="mt-1 text-xs text-muted">Free-to-use pictures from Wikimedia Commons and Openverse.</p>
          {results.length > 0 && (
            <>
              <ul className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3">
                {results.map((result, i) => (
                  <li key={i}>
                    <button
                      type="button"
                      onClick={() => choose(result, { credit: result.credit, query })}
                      disabled={off}
                      className="block w-full rounded-md border border-line p-1 text-left hover:border-accent focus:border-accent"
                    >
                      <img src={dataUri(result)} alt={`Result ${i + 1}: ${result.credit}`} className="h-24 w-full bg-white object-contain" />
                      <span className="mt-1 line-clamp-2 block text-[11px] text-muted">{result.credit}</span>
                    </button>
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-xs text-muted">Select a picture to put it on the slide.</p>
              <button type="button" onClick={() => search(page + 1)} disabled={off} className={`${smallButton} mt-2`}>
                More pictures
              </button>
            </>
          )}
        </div>
      )}

      {tab === 'diagram' && (
        config?.diagrams ? (
          <div className="mt-4">
            <Field
              label="Describe the diagram"
              value={description}
              onChange={setDescription}
              multiline
              disabled={off}
              placeholder="For example: Cycle of light reactions -> ATP and NADPH -> Calvin cycle -> glucose"
              hint="Leave empty to draw a diagram of this slide's content."
            />
            <button type="button" onClick={draw} disabled={off} className={`${smallButton} mt-2`}>
              {drawn ? 'Draw again' : 'Draw diagram'}
            </button>
            {drawn && (
              <div className="mt-3">
                <img src={dataUri(drawn)} alt="Drawn diagram" className="max-h-56 w-full rounded-md border border-line bg-white object-contain p-2" />
                <button
                  type="button"
                  onClick={() => choose(drawn, { credit: '', query: description || `Diagram: ${slide.title}` })}
                  disabled={off}
                  className={`${smallButton} mt-2`}
                >
                  Use this diagram
                </button>
              </div>
            )}
          </div>
        ) : (
          <p className="mt-4 text-sm text-muted">Drawing diagrams needs an AI key, a LaTeX compiler and Poppler on the server.</p>
        )
      )}

      {tab === 'upload' && (
        <div className="mt-4">
          <label htmlFor={fileId} className={label}>Choose a PNG or JPEG picture</label>
          <input
            id={fileId}
            ref={fileRef}
            type="file"
            accept="image/png,image/jpeg"
            onChange={e => upload(e.target.files?.[0])}
            disabled={off}
            className="mt-2 block text-sm"
          />
          <p className="mt-1 text-xs text-muted">Large pictures are scaled down. Up to 10 MB.</p>
        </div>
      )}

      {(working || error) && (
        <p className={`mt-3 text-sm ${error ? 'text-danger' : 'text-muted'}`} aria-live="polite">{error || working}</p>
      )}
    </section>
  );
}
