import { useId } from 'react';
import { input, label } from '../ui.js';

// Text input or textarea with a visible label. Textareas grow with their content.
export function Field({ label: text, value, onChange, multiline = false, hint, disabled, className = '', mono = false, placeholder }) {
  const id = useId();
  const rows = multiline ? Math.min(12, Math.max(2, String(value).split('\n').length, Math.ceil(String(value).length / 70))) : undefined;
  const classes = `${input} ${mono ? 'font-mono text-[13px]' : ''}`;
  return (
    <div className={className}>
      <label htmlFor={id} className={label}>{text}</label>
      {multiline ? (
        <textarea id={id} rows={rows} value={value} onChange={e => onChange(e.target.value)} disabled={disabled} placeholder={placeholder} className={classes} />
      ) : (
        <input id={id} type="text" value={value} onChange={e => onChange(e.target.value)} disabled={disabled} placeholder={placeholder} className={classes} />
      )}
      {hint && <p className="mt-1 text-xs text-muted">{hint}</p>}
    </div>
  );
}

// Unlabelled textarea for list items and table cells; `name` is read by screen readers.
export function InlineText({ name, value, onChange, disabled, rows }) {
  const height = rows ?? Math.min(6, Math.max(1, Math.ceil(String(value).length / 60)));
  return (
    <textarea
      aria-label={name}
      rows={height}
      value={value}
      onChange={e => onChange(e.target.value)}
      disabled={disabled}
      className={`${input} mt-0 resize-y`}
    />
  );
}
