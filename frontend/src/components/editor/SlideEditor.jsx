import { BLOCK_LABELS, blankBlock, move, removeAt, replaceAt } from '../../lib/deckContent.js';
import { smallButton, smallDangerButton } from '../ui.js';
import BlockEditor from './BlockEditor.jsx';
import { Field } from './fields.jsx';
import ImagePanel from './ImagePanel.jsx';

const MAX_BLOCKS = 8;

export default function SlideEditor({ slide, onChange, images, disabled, deckTitle, config, onPickImage }) {
  const setBlocks = blocks => onChange({ ...slide, blocks });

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

      <ImagePanel
        slide={slide}
        images={images}
        deckTitle={deckTitle}
        config={config}
        disabled={disabled}
        onPick={onPickImage}
        onChange={onChange}
      />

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
