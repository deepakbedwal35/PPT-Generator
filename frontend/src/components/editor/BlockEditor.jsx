import {
  addTableColumn, addTableRow, BOX_STYLES, MAX_TABLE_COLUMNS, MAX_TABLE_ROWS, removeAt, removeTableColumn, replaceAt,
} from '../../lib/deckContent.js';
import { input, label, smallButton, smallDangerButton } from '../ui.js';
import { Field, InlineText } from './fields.jsx';

export default function BlockEditor({ block, onChange, disabled }) {
  switch (block.type) {
    case 'bullets':
    case 'numbered':
      return <ListEditor block={block} onChange={onChange} disabled={disabled} />;
    case 'box':
      return <BoxEditor block={block} onChange={onChange} disabled={disabled} />;
    case 'table':
      return <TableEditor block={block} onChange={onChange} disabled={disabled} />;
    case 'equation':
      return (
        <Field
          label="Equation"
          value={block.latex}
          onChange={latex => onChange({ ...block, latex })}
          disabled={disabled}
          mono
          hint="Written in LaTeX math, for example: a^2 + b^2 = c^2 or \frac{1}{2}mv^2"
        />
      );
    default:
      return <Field label="Paragraph" value={block.text} onChange={text => onChange({ ...block, text })} multiline disabled={disabled} />;
  }
}

function ListEditor({ block, onChange, disabled }) {
  const setItem = (index, item) => onChange({ ...block, items: replaceAt(block.items, index, item) });
  const noun = block.type === 'numbered' ? 'Step' : 'Point';
  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className={label}>{block.type === 'numbered' ? 'Numbered list' : 'Bullet list'}</span>
        <button
          type="button"
          onClick={() => onChange({ ...block, type: block.type === 'numbered' ? 'bullets' : 'numbered' })}
          disabled={disabled}
          className={smallButton}
        >
          {block.type === 'numbered' ? 'Use bullets' : 'Use numbers'}
        </button>
      </div>
      <ol className="mt-2 space-y-3">
        {block.items.map((item, index) => (
          <li key={index} className="rounded-md border border-line p-3">
            <InlineText name={`${noun} ${index + 1}`} value={item.text} onChange={text => setItem(index, { ...item, text })} disabled={disabled} />
            {item.children.length > 0 && (
              <ul className="mt-2 space-y-2 border-l-2 border-line pl-3">
                {item.children.map((child, childIndex) => (
                  <li key={childIndex} className="flex items-start gap-2">
                    <div className="flex-1">
                      <InlineText
                        name={`${noun} ${index + 1}, sub-point ${childIndex + 1}`}
                        value={child}
                        onChange={text => setItem(index, { ...item, children: replaceAt(item.children, childIndex, text) })}
                        disabled={disabled}
                      />
                    </div>
                    <button
                      type="button"
                      onClick={() => setItem(index, { ...item, children: removeAt(item.children, childIndex) })}
                      disabled={disabled}
                      className={smallDangerButton}
                      aria-label={`Remove sub-point ${childIndex + 1} of ${noun.toLowerCase()} ${index + 1}`}
                    >
                      Remove
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <div className="mt-2 flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => setItem(index, { ...item, children: [...item.children, ''] })}
                disabled={disabled || item.children.length >= 6}
                className={smallButton}
              >
                Add sub-point
              </button>
              <button
                type="button"
                onClick={() => onChange({ ...block, items: removeAt(block.items, index) })}
                disabled={disabled || block.items.length === 1}
                className={smallDangerButton}
                aria-label={`Remove ${noun.toLowerCase()} ${index + 1}`}
              >
                Remove {noun.toLowerCase()}
              </button>
            </div>
          </li>
        ))}
      </ol>
      <button
        type="button"
        onClick={() => onChange({ ...block, items: [...block.items, { text: '', children: [] }] })}
        disabled={disabled || block.items.length >= 12}
        className={`${smallButton} mt-3`}
      >
        Add {noun.toLowerCase()}
      </button>
    </div>
  );
}

function BoxEditor({ block, onChange, disabled }) {
  return (
    <div className="grid gap-3 sm:grid-cols-[10rem_minmax(0,1fr)]">
      <div>
        <label className={label}>
          Box type
          <select value={block.style} onChange={e => onChange({ ...block, style: e.target.value })} disabled={disabled} className={input}>
            {BOX_STYLES.map(style => <option key={style.value} value={style.value}>{style.label}</option>)}
          </select>
        </label>
      </div>
      <Field
        label="Box heading"
        value={block.title}
        onChange={title => onChange({ ...block, title })}
        disabled={disabled}
        placeholder={BOX_STYLES.find(s => s.value === block.style)?.label}
      />
      <Field label="Box text" value={block.text} onChange={text => onChange({ ...block, text })} multiline disabled={disabled} className="sm:col-span-2" />
    </div>
  );
}

function TableEditor({ block, onChange, disabled }) {
  const setHeader = (column, value) => onChange({ ...block, header: replaceAt(block.header, column, value) });
  const setCell = (row, column, value) =>
    onChange({ ...block, rows: replaceAt(block.rows, row, replaceAt(block.rows[row], column, value)) });
  const columns = { gridTemplateColumns: `repeat(${block.header.length}, minmax(6rem, 1fr)) auto` };
  const cell = `${input} mt-0 px-2 py-1.5`;
  return (
    <div>
      <span className={label}>Table</span>
      <div className="mt-2 overflow-x-auto">
        <div role="table" aria-label="Table" className="grid min-w-max gap-1.5 sm:min-w-0" style={columns}>
          <div role="row" className="contents">
            {block.header.map((text, column) => (
              <div key={column} role="columnheader">
                <input
                  type="text"
                  aria-label={`Column ${column + 1} heading`}
                  value={text}
                  onChange={e => setHeader(column, e.target.value)}
                  disabled={disabled}
                  className={`${cell} font-semibold`}
                />
              </div>
            ))}
            <span aria-hidden="true" />
          </div>
          {block.rows.map((row, rowIndex) => (
            <div key={rowIndex} role="row" className="contents">
              {row.map((text, column) => (
                <div key={column} role="cell">
                  <input
                    type="text"
                    aria-label={`Row ${rowIndex + 1}, column ${column + 1}`}
                    value={text}
                    onChange={e => setCell(rowIndex, column, e.target.value)}
                    disabled={disabled}
                    className={cell}
                  />
                </div>
              ))}
              <div role="cell" className="flex items-center">
                <button
                  type="button"
                  onClick={() => onChange({ ...block, rows: removeAt(block.rows, rowIndex) })}
                  disabled={disabled}
                  className={smallDangerButton}
                  aria-label={`Remove row ${rowIndex + 1}`}
                >
                  Remove
                </button>
              </div>
            </div>
          ))}
          <div role="row" className="contents">
            {block.header.map((_, column) => (
              <div key={column} role="cell">
                <button
                  type="button"
                  onClick={() => onChange(removeTableColumn(block, column))}
                  disabled={disabled || block.header.length === 1}
                  className={`${smallDangerButton} w-full`}
                  aria-label={`Remove column ${column + 1}`}
                >
                  Remove
                </button>
              </div>
            ))}
            <span aria-hidden="true" />
          </div>
        </div>
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <button type="button" onClick={() => onChange(addTableRow(block))} disabled={disabled || block.rows.length >= MAX_TABLE_ROWS} className={smallButton}>
          Add row
        </button>
        <button type="button" onClick={() => onChange(addTableColumn(block))} disabled={disabled || block.header.length >= MAX_TABLE_COLUMNS} className={smallButton}>
          Add column
        </button>
      </div>
      <p className="mt-2 text-xs text-muted">The first row is the table heading. Buttons in the last row remove a column; buttons at the end of a row remove that row.</p>
    </div>
  );
}
