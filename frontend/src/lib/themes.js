import themes from './themes.json';

export { themes };

export const defaultThemeId = 'classic';

export function getTheme(id) {
  return themes.find(theme => theme.id === id) || themes.find(theme => theme.id === defaultThemeId);
}

export function previewImages(id, count = 3) {
  return Array.from({ length: count }, (_, i) => `/theme-previews/${id}-${i + 1}.png`);
}
