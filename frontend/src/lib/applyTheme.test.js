import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { applyTheme, THEME_END, THEME_START } from './applyTheme.js';
import { getTheme, themes } from './themes.js';

const generated = `\\documentclass[aspectratio=169,11pt]{beamer}
\\usetheme{Madrid}
\\usepackage{booktabs}
\\setbeamertemplate{navigation symbols}{}
\\title{Deck}
\\begin{document}
\\begin{frame}{Slide}
% \\usetheme{InBody} must stay
\\usetheme{InBody}
\\end{frame}
\\end{document}
`;

const count = (text, part) => text.split(part).length - 1;

describe('applyTheme', () => {
  it('replaces the generator theme with the chosen theme after documentclass', () => {
    const result = applyTheme(generated, getTheme('teal'));
    const head = result.slice(0, result.indexOf('\\begin{document}'));
    expect(count(head, '\\usetheme{Madrid}')).toBe(1);
    expect(head.startsWith(`\\documentclass[aspectratio=169,11pt]{beamer}\n${THEME_START}\n\\usetheme{Madrid}\n\\usecolortheme[RGB={0,102,94}]{structure}\n${THEME_END}\n`)).toBe(true);
    expect(head).toContain('\\usepackage{booktabs}');
  });

  it('never stacks themes when switched repeatedly', () => {
    let latex = generated;
    for (const theme of [...themes, ...themes]) latex = applyTheme(latex, theme);
    expect(count(latex, THEME_START)).toBe(1);
    expect(latex).toBe(applyTheme(generated, themes[themes.length - 1]));
  });

  it('leaves the document body untouched', () => {
    const body = generated.slice(generated.indexOf('\\begin{document}'));
    expect(applyTheme(generated, getTheme('dark')).endsWith(body)).toBe(true);
  });

  it('removes every kind of theme line from the preamble', () => {
    const source = '\\documentclass{beamer}\n  \\usecolortheme{beaver}\n\\usefonttheme[onlymath]{serif}\n\\useinnertheme{circles}\n\\useoutertheme{infolines}\n\\begin{document}\\end{document}';
    const result = applyTheme(source, getTheme('classic'));
    expect(result).toBe(`\\documentclass{beamer}\n${THEME_START}\n\\usetheme{Madrid}\n${THEME_END}\n\\begin{document}\\end{document}`);
  });

  it('keeps commented theme lines and works without a theme line', () => {
    const source = '\\documentclass{beamer}\n% \\usetheme{Warsaw}\n\\begin{document}x\\end{document}';
    const result = applyTheme(source, getTheme('minimal'));
    expect(result).toContain('% \\usetheme{Warsaw}');
    expect(count(result, '\\usetheme{default}')).toBe(1);
  });

  it('returns non-Beamer input unchanged', () => {
    expect(applyTheme('', getTheme('classic'))).toBe('');
    expect(applyTheme('plain text', getTheme('classic'))).toBe('plain text');
    expect(applyTheme(null, getTheme('classic'))).toBe(null);
    expect(applyTheme(generated, null)).toBe(generated);
  });

  it('applies to the bundled sample deck', () => {
    const sample = readFileSync(new URL('../../public/sample.tex', import.meta.url), 'utf8');
    const result = applyTheme(sample, getTheme('crimson'));
    expect(count(result, THEME_START)).toBe(1);
    expect(result).toContain('\\usetheme{CambridgeUS}');
  });
});

describe('themes', () => {
  it('have unique ids, names, descriptions and preview images', () => {
    expect(new Set(themes.map(t => t.id)).size).toBe(themes.length);
    for (const theme of themes) {
      expect(theme.name && theme.description && theme.latex.length).toBeTruthy();
      for (let n = 1; n <= 3; n += 1) {
        expect(() => readFileSync(new URL(`../../public/theme-previews/${theme.id}-${n}.png`, import.meta.url))).not.toThrow();
      }
    }
  });

  it('falls back to the default theme for unknown ids', () => {
    expect(getTheme('nope').id).toBe('classic');
  });
});
