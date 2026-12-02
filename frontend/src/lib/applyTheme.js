// Applies a deck theme to Beamer source. The theme's lines go in a marked block right after
// \documentclass; any earlier theme block and \use...theme lines in the preamble are removed,
// so switching themes repeatedly never stacks them. The document body is never touched.
// scripts/render_theme_previews.py mirrors this logic for the preview images.

export const THEME_START = '% deck-theme:start';
export const THEME_END = '% deck-theme:end';

const BLOCK_RE = /% deck-theme:start[\s\S]*?% deck-theme:end\n?/g;
const USE_THEME_RE = /^[ \t]*\\use(?:|color|font|inner|outer)theme(?:\[[^\]]*\])?\{[^}]*\}[ \t]*\n?/gm;
const DOCUMENTCLASS_RE = /\\documentclass(?:\[[^\]]*\])?\{[^}]*\}[^\n]*\n/;

export function applyTheme(latex, theme) {
  if (typeof latex !== 'string' || !theme) return latex;
  const marker = '\\begin{document}';
  const split = latex.indexOf(marker);
  let head = split === -1 ? latex : latex.slice(0, split);
  const body = split === -1 ? '' : latex.slice(split);
  if (!DOCUMENTCLASS_RE.test(head)) return latex;
  head = head.replace(BLOCK_RE, '').replace(USE_THEME_RE, '');
  const block = [THEME_START, ...theme.latex, THEME_END].join('\n') + '\n';
  head = head.replace(DOCUMENTCLASS_RE, match => match + block);
  return head + body;
}
