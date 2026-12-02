import { TITLE_FIELDS } from '../../lib/deckContent.js';
import { Field } from './fields.jsx';

export default function TitleSlideEditor({ content, onChange, disabled }) {
  const setPage = (key, value) => onChange({ ...content, titlePage: { ...content.titlePage, [key]: value } });
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label="Title" value={content.title} onChange={title => onChange({ ...content, title })} disabled={disabled} className="sm:col-span-2" />
      <Field label="Subtitle" value={content.subtitle} onChange={subtitle => onChange({ ...content, subtitle })} disabled={disabled} className="sm:col-span-2" />
      {TITLE_FIELDS.map(field => (
        <Field
          key={field.key}
          label={field.label}
          value={content.titlePage[field.key]}
          onChange={value => setPage(field.key, value)}
          multiline={field.multiline}
          hint={field.hint}
          disabled={disabled}
          className={field.multiline ? 'sm:col-span-2' : ''}
        />
      ))}
      {content.titlePage.basedOn !== '' && (
        <Field label="Based on" value={content.titlePage.basedOn} onChange={value => setPage('basedOn', value)} disabled={disabled} />
      )}
      <p className="text-xs text-muted sm:col-span-2">Empty fields are left off the title slide.</p>
    </div>
  );
}
