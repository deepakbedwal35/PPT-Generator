// Shared class names. Plain buttons with square-ish corners; no cards or shadows.
const base =
  'inline-flex items-center justify-center gap-2 rounded px-4 py-2 text-sm font-medium transition-colors ' +
  'disabled:cursor-not-allowed aria-disabled:pointer-events-none';

export const primaryButton =
  `${base} border border-ink bg-ink text-white hover:bg-black ` +
  'disabled:border-line disabled:bg-line disabled:text-muted aria-disabled:border-line aria-disabled:bg-line aria-disabled:text-muted';

export const secondaryButton =
  `${base} border border-line bg-white text-ink hover:bg-canvas ` +
  'disabled:text-muted disabled:hover:bg-white aria-disabled:text-muted';

export const textLink = 'text-accent underline underline-offset-2 hover:text-accent-strong';

export const panel = '';

export const label = 'block text-sm font-medium text-ink';

export const hint = 'mt-1 text-sm text-muted';

export const input =
  'mt-1.5 block w-full rounded border border-line bg-white px-3 py-2 text-sm text-ink placeholder:text-muted/70 ' +
  'focus:border-ink focus:outline-none disabled:bg-canvas disabled:text-muted';

export const smallButton =
  'inline-flex items-center justify-center rounded border border-line bg-white px-2.5 py-1 text-xs font-medium text-ink ' +
  'transition-colors hover:bg-canvas disabled:cursor-not-allowed disabled:text-muted/60 disabled:hover:bg-white';

export const smallDangerButton =
  'inline-flex items-center justify-center rounded border border-line bg-white px-2.5 py-1 text-xs font-medium text-danger ' +
  'transition-colors hover:bg-danger-soft disabled:cursor-not-allowed disabled:text-muted/60 disabled:hover:bg-white';
