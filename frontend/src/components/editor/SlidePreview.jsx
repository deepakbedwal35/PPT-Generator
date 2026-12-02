import { previewFor } from '../../lib/deckContent.js';
import { useDeck } from '../../state/DeckContext.jsx';

export default function SlidePreview({ index, total }) {
  const { config, content, deck, busy, outdated } = useDeck();
  const { image, exact } = previewFor(deck, content, index);
  let note = '';
  if (config && !config.compile) note = 'Previews need a LaTeX compiler on the server.';
  else if (busy && !image) note = 'Building the preview...';
  else if (!deck.slides.length) note = 'Select Update slides to build the preview.';
  else if (!deck.builtContent) note = 'The slides were built from hand-edited LaTeX.';
  else if (!image) note = 'Select Update slides to see this slide.';
  else if (!exact) note = 'Showing the version before your latest edits.';
  else if (outdated) note = 'Select Update slides to apply the new theme.';

  return (
    <figure>
      <div className="flex aspect-video items-center justify-center overflow-hidden rounded-sm border border-line bg-canvas">
        {image ? (
          <img src={image} alt={`Preview of slide ${index + 1}`} className="h-full w-full object-contain" />
        ) : (
          <span className="px-6 text-center text-sm text-muted">{note}</span>
        )}
      </div>
      <figcaption className="mt-2 flex flex-wrap justify-between gap-2 text-sm text-muted">
        <span>Slide {index + 1} of {total}</span>
        {image && note && <span className="text-ink">{note}</span>}
      </figcaption>
    </figure>
  );
}
