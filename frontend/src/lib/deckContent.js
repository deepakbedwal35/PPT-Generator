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

// A picture name (img1 ... img999) not used by any slide or stored picture.
export function nextImageName(content, images) {
  const taken = new Set(Object.keys(images).map(key => key.replace(/\.[^.]+$/, '')));
  for (const slide of content?.slides || []) if (slide.image) taken.add(slide.image.name);
  for (let n = 1; n < 1000; n += 1) if (!taken.has(`img${n}`)) return `img${n}`;
  throw new Error('This deck has too many pictures.');
}

// Only the stored pictures that some slide still shows.
export function usedImages(content, images) {
  const names = new Set((content?.slides || []).filter(slide => slide.image).map(slide => slide.image.name));
  return Object.fromEntries(Object.entries(images).filter(([key]) => names.has(key.replace(/\.[^.]+$/, ''))));
}

const MAX_SIDE = 1600;

// Read an uploaded picture, scaled down to at most 1600px on its longer side, as base64 PNG or JPEG.
export function readPicture(file) {
  return new Promise((resolve, reject) => {
    if (!['image/png', 'image/jpeg'].includes(file.type)) {
      reject(new Error('Choose a PNG or JPEG picture.'));
      return;
    }
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      const scale = Math.min(1, MAX_SIDE / Math.max(img.naturalWidth, img.naturalHeight));
      const canvas = document.createElement('canvas');
      canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
      canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
      canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
      const png = file.type === 'image/png';
      const data = canvas.toDataURL(png ? 'image/png' : 'image/jpeg', 0.9);
      resolve({ image: data.split(',', 2)[1], ext: png ? 'png' : 'jpg' });
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error(`Could not read ${file.name} as a picture.`));
    };
    img.src = url;
  });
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
