import { getTheme, previewImages, themes } from '../lib/themes.js';
import { input, label } from './ui.js';

// Small thumbnails, one per theme. The theme can be changed later without generating again.
export function ThemePicker({ value, onChange, disabled = false }) {
  const selected = getTheme(value);
  return (
    <fieldset disabled={disabled}>
      <legend className={label}>Theme</legend>
      <div className="mt-2 grid grid-cols-3 gap-3 sm:grid-cols-6">
        {themes.map(theme => {
          const active = theme.id === selected.id;
          return (
            <label key={theme.id} title={theme.description} className="cursor-pointer text-center text-xs has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-accent">
              <input type="radio" name="theme" value={theme.id} checked={active} onChange={() => onChange(theme.id)} className="sr-only" />
              <img
                src={previewImages(theme.id, 1)[0]}
                alt=""
                width="800"
                height="450"
                loading="lazy"
                className={'aspect-video w-full rounded-sm border-2 object-cover ' + (active ? 'border-ink' : 'border-transparent hover:border-line')}
              />
              <span className={'mt-1 block ' + (active ? 'text-ink' : 'text-muted')}>{theme.name}</span>
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}

export function ThemePreview({ themeId }) {
  const theme = getTheme(themeId);
  return (
    <figure className="mt-5">
      <figcaption className="text-sm text-muted">{theme.name}: sample slides</figcaption>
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
