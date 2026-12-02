import { getTheme, previewImages, themes } from '../lib/themes.js';
import { input, label } from './ui.js';

// Full picker: one card per theme plus a larger three-slide preview of the selected theme.
export function ThemePicker({ value, onChange, disabled = false }) {
  const selected = getTheme(value);
  return (
    <fieldset disabled={disabled}>
      <legend className={label}>Theme</legend>
      <p className="mt-1 text-sm text-muted">You can switch themes later without generating the deck again.</p>
      <div className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-3">
        {themes.map(theme => {
          const active = theme.id === selected.id;
          return (
            <label
              key={theme.id}
              className={
                'cursor-pointer rounded-md border bg-white p-2 transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-accent ' +
                (active ? 'border-accent ring-1 ring-accent' : 'border-line hover:border-muted')
              }
            >
              <input
                type="radio"
                name="theme"
                value={theme.id}
                checked={active}
                onChange={() => onChange(theme.id)}
                className="sr-only"
              />
              <img
                src={previewImages(theme.id, 1)[0]}
                alt=""
                width="800"
                height="450"
                loading="lazy"
                className="aspect-video w-full rounded-sm border border-line object-cover"
              />
              <span className="mt-2 flex items-center justify-between gap-2 px-1 text-sm font-medium text-ink">
                {theme.name}
                {active && <span className="text-xs font-normal text-accent">Selected</span>}
              </span>
              <span className="block px-1 pb-1 text-xs text-muted">{theme.description}</span>
            </label>
          );
        })}
      </div>
      <ThemePreview themeId={selected.id} />
    </fieldset>
  );
}

export function ThemePreview({ themeId }) {
  const theme = getTheme(themeId);
  return (
    <figure className="mt-5">
      <figcaption className="text-sm text-muted">
        Sample slides in <span className="font-medium text-ink">{theme.name}</span>: title slide, bullets with a
        definition, and a table with an example.
      </figcaption>
      <div className="mt-2 grid gap-3 sm:grid-cols-3">
        {previewImages(theme.id).map((src, index) => (
          <img
            key={src}
            src={src}
            alt={`${theme.name} theme, sample slide ${index + 1}`}
            width="800"
            height="450"
            className="aspect-video w-full rounded-sm border border-line"
          />
        ))}
      </div>
    </figure>
  );
}

// Compact picker for pages where the deck already exists.
export function ThemeSelect({ value, onChange, disabled = false, id = 'theme-select' }) {
  return (
    <div>
      <label htmlFor={id} className={label}>Theme</label>
      <select id={id} value={value} onChange={event => onChange(event.target.value)} disabled={disabled} className={input}>
        {themes.map(theme => (
          <option key={theme.id} value={theme.id}>{theme.name}</option>
        ))}
      </select>
    </div>
  );
}
