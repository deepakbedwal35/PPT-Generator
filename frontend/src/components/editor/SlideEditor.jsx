import { BLOCK_LABELS, blankBlock, imageSource, move, removeAt, replaceAt } from '../../lib/deckContent.js';
import { smallButton, smallDangerButton } from '../ui.js';
import BlockEditor from './BlockEditor.jsx';
import { Field } from './fields.jsx';

const MAX_BLOCKS = 8;

export default function SlideEditor({ slide, onChange, images, disabled }) {
  const setBlocks = blocks => onChange({ ...slide, blocks });
  const picture = slide.image ? imageSource(images, slide.image.name) : '';

  return (
    <div className="space-y-5">
      <Field label="Slide title" value={slide.title} onChange={title => onChange({ ...slide, title })} disabled={disabled} />

      {slide.blocks.map((block, index) => (
        <section key={index} aria-label={`${BLOCK_LABELS[block.type]} ${index + 1}`} className="rounded-md border border-line bg-canvas/50 p-4">
          <BlockEditor block={block} onChange={next => setBlocks(replaceAt(slide.blocks, index, next))} disabled={disabled} />
          <div className="mt-4 flex flex-wrap gap-2 border-t border-line pt-3">
            <button type="button" onClick={() => setBlocks(move(slide.blocks, index, -1))} disabled={disabled || index === 0} className={smallButton}>
              Move up
            </button>
            <button
              type="button"
              onClick={() => setBlocks(move(slide.blocks, index, 1))}
              disabled={disabled || index === slide.blocks.length - 1}
              className={smallButton}
            >
              Move down
            </button>
            <button type="button" onClick={() => setBlocks(removeAt(slide.blocks, index))} disabled={disabled} className={smallDangerButton}>
              Remove {BLOCK_LABELS[block.type].toLowerCase()}
            </button>
          </div>
        </section>
      ))}

      {slide.blocks.length < MAX_BLOCKS && (
        <div>
          <p className="text-sm font-medium text-ink">Add to this slide</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {Object.entries(BLOCK_LABELS).map(([type, name]) => (
              <button key={type} type="button" onClick={() => setBlocks([...slide.blocks, blankBlock(type)])} disabled={disabled} className={smallButton}>
                {name}
              </button>
            ))}
          </div>
        </div>
      )}

      {slide.image && (
        <section aria-label="Picture" className="flex flex-wrap items-center gap-4 rounded-md border border-line p-3">
          {picture ? (
            <img src={picture} alt={`Picture on this slide: ${slide.image.query}`} className="h-20 w-32 rounded-sm border border-line object-contain" />
          ) : (
            <p className="text-sm text-muted">No picture was found for this slide.</p>
          )}
          <div className="text-sm">
            <p className="font-medium text-ink">Picture</p>
            <p className="text-muted">Shown on the right side of the slide.</p>
          </div>
          <button type="button" onClick={() => onChange({ ...slide, image: null })} disabled={disabled} className={`${smallDangerButton} ml-auto`}>
            Remove picture
          </button>
        </section>
      )}

      {slide.source !== '' && (
        <Field
          label="Source note"
          value={slide.source}
          onChange={source => onChange({ ...slide, source })}
          disabled={disabled}
          hint="Printed in small type at the bottom of the slide. Clear it to remove the note."
        />
      )}
    </div>
  );
}
