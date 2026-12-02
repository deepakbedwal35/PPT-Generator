// Pure helpers for editing deck content (shape documented in deck_maker/content.py).
// Every function returns new objects and never mutates its input.

export const BLOCK_LABELS = {
  bullets: 'Bullet list',
  numbered: 'Numbered list',
  text: 'Paragraph',
  box: 'Box',
  table: 'Table',
  equation: 'Equation',
};

export const BOX_STYLES = [
  { value: 'definition', label: 'Definition' },
  { value: 'example', label: 'Example' },
  { value: 'alert', label: 'Key point' },
];

export const TITLE_FIELDS = [
  { key: 'presenters', label: 'Presented by', hint: 'One person per line, for example: Asha Rao (Roll No. 21CS045)', multiline: true },
  { key: 'course', label: 'Course or subject' },
  { key: 'guide', label: 'Guide or supervisor' },
  { key: 'department', label: 'Department' },
  { key: 'institution', label: 'School, college or organisation' },
  { key: 'date', label: 'Date' },
];

export const MAX_TABLE_COLUMNS = 5;
export const MAX_TABLE_ROWS = 10;

export function blankBlock(type) {
  switch (type) {
    case 'bullets':
    case 'numbered':
      return { type, items: [{ text: '', children: [] }] };
    case 'box':
      return { type, style: 'definition', title: '', text: '' };
    case 'table':
      return { type, header: ['', ''], rows: [['', '']] };
    case 'equation':
      return { type, latex: '' };
    default:
      return { type: 'text', text: '' };
  }
}

export function blankSlide() {
  return { title: 'New slide', blocks: [blankBlock('bullets')], image: null, source: '' };
}

export function move(list, index, delta) {
  const target = index + delta;
  if (target < 0 || target >= list.length) return list;
  const next = [...list];
  [next[index], next[target]] = [next[target], next[index]];
  return next;
}

export function removeAt(list, index) {
  return list.filter((_, i) => i !== index);
}

export function insertAt(list, index, item) {
  return [...list.slice(0, index), item, ...list.slice(index)];
}

export function replaceAt(list, index, item) {
  return list.map((current, i) => (i === index ? item : current));
}

export function updateSlide(content, index, change) {
  return { ...content, slides: replaceAt(content.slides, index, change(content.slides[index])) };
}

export function addTableColumn(block) {
  if (block.header.length >= MAX_TABLE_COLUMNS) return block;
  return { ...block, header: [...block.header, ''], rows: block.rows.map(row => [...row, '']) };
}

export function removeTableColumn(block, column) {
  if (block.header.length <= 1) return block;
  return { ...block, header: removeAt(block.header, column), rows: block.rows.map(row => removeAt(row, column)) };
}

export function addTableRow(block) {
  if (block.rows.length >= MAX_TABLE_ROWS) return block;
  return { ...block, rows: [...block.rows, block.header.map(() => '')] };
}

// Image file for a slide's image slot, as a data URI, or '' when none was found.
export function imageSource(images, name) {
  const file = Object.keys(images).find(key => key.replace(/\.[^.]+$/, '') === name);
  if (!file) return '';
  const ext = file.split('.').pop().toLowerCase();
  const type = ext === 'jpg' || ext === 'jpeg' ? 'image/jpeg' : `image/${ext}`;
  return `data:${type};base64,${images[file]}`;
}

export function slideLabel(content, index) {
  if (index === 0) return 'Title slide';
  return content.slides[index - 1]?.title || 'Untitled slide';
}

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const titleOf = content => ({ title: content.title, subtitle: content.subtitle, titlePage: content.titlePage });

// Picks the built image for the slide being edited (index 0 is the title slide). Slides are matched by
// their content, so a preview stays correct after slides are added, removed or reordered.
export function previewFor(deck, content, index) {
  const built = deck.builtContent;
  if (!built || !deck.slides.length) return { image: '', exact: false };
  if (index === 0) return { image: deck.slides[0] || '', exact: same(titleOf(built), titleOf(content)) };
  const slide = content.slides[index - 1];
  const match = built.slides.findIndex(old => same(old, slide));
  if (match !== -1) return { image: deck.slides[match + 1] || '', exact: true };
  // Edited in place: the same position still holds the earlier version of this slide.
  if (built.slides.length === content.slides.length) return { image: deck.slides[index] || '', exact: false };
  return { image: '', exact: false };
}
