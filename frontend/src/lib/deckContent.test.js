import { describe, expect, it } from 'vitest';
import {
  addTableColumn, addTableRow, blankBlock, blankSlide, imageSource, insertAt, move, previewFor, removeAt,
  removeTableColumn, slideLabel, updateSlide, MAX_TABLE_COLUMNS, nextImageName, usedImages,
} from './deckContent.js';

const content = { title: 'T', slides: [{ title: 'A' }, { title: 'B' }, { title: 'C' }] };

describe('list helpers', () => {
  it('move swaps neighbours and ignores moves past the ends', () => {
    expect(move([1, 2, 3], 0, 1)).toEqual([2, 1, 3]);
    expect(move([1, 2, 3], 2, -1)).toEqual([1, 3, 2]);
    const list = [1, 2];
    expect(move(list, 0, -1)).toBe(list);
    expect(move(list, 1, 1)).toBe(list);
  });

  it('insert and remove return new lists', () => {
    const list = [1, 2];
    expect(insertAt(list, 1, 9)).toEqual([1, 9, 2]);
    expect(removeAt(list, 0)).toEqual([2]);
    expect(list).toEqual([1, 2]);
  });

  it('updateSlide changes one slide without mutating', () => {
    const next = updateSlide(content, 1, slide => ({ ...slide, title: 'X' }));
    expect(next.slides.map(s => s.title)).toEqual(['A', 'X', 'C']);
    expect(content.slides[1].title).toBe('B');
  });
});

describe('blocks', () => {
  it('blank blocks match the server shape', () => {
    expect(blankBlock('numbered')).toEqual({ type: 'numbered', items: [{ text: '', children: [] }] });
    expect(blankBlock('box')).toEqual({ type: 'box', style: 'definition', title: '', text: '' });
    expect(blankBlock('unknown')).toEqual({ type: 'text', text: '' });
    expect(blankSlide().blocks[0].type).toBe('bullets');
  });

  it('table columns and rows stay rectangular and within limits', () => {
    let table = blankBlock('table');
    table = addTableRow(addTableColumn(table));
    expect(table.header).toHaveLength(3);
    expect(table.rows.every(row => row.length === 3)).toBe(true);
    table = removeTableColumn(table, 0);
    expect(table.rows.every(row => row.length === 2)).toBe(true);
    for (let i = 0; i < 10; i += 1) table = addTableColumn(table);
    expect(table.header).toHaveLength(MAX_TABLE_COLUMNS);
    let single = { type: 'table', header: ['a'], rows: [['1']] };
    expect(removeTableColumn(single, 0)).toBe(single);
  });
});

describe('labels and images', () => {
  it('labels slides with the title slide first', () => {
    expect(slideLabel(content, 0)).toBe('Title slide');
    expect(slideLabel(content, 2)).toBe('B');
    expect(slideLabel({ slides: [{ title: '' }] }, 1)).toBe('Untitled slide');
  });

  it('finds image files by slot name', () => {
    const images = { 'img2.jpg': 'AAA', 'img12.png': 'BBB' };
    expect(imageSource(images, 'img2')).toBe('data:image/jpeg;base64,AAA');
    expect(imageSource(images, 'img12')).toBe('data:image/png;base64,BBB');
    expect(imageSource(images, 'img1')).toBe('');
  });
});

describe('previewFor', () => {
  const slide = title => ({ title, blocks: [], image: null, source: '' });
  const built = { title: 'T', subtitle: '', titlePage: {}, slides: [slide('A'), slide('B'), slide('C')] };
  const deck = { slides: ['t.png', 'a.png', 'b.png', 'c.png'], builtContent: built };

  it('matches slides by content after reordering, adding and deleting', () => {
    const content = { ...built, slides: [slide('C'), slide('New'), slide('A'), slide('B')] };
    expect(previewFor(deck, content, 1)).toEqual({ image: 'c.png', exact: true });
    expect(previewFor(deck, content, 2)).toEqual({ image: '', exact: false });
    expect(previewFor(deck, content, 3)).toEqual({ image: 'a.png', exact: true });
  });

  it('shows the earlier version of a slide edited in place', () => {
    const content = { ...built, slides: [slide('A'), slide('B edited'), slide('C')] };
    expect(previewFor(deck, content, 2)).toEqual({ image: 'b.png', exact: false });
    expect(previewFor(deck, { ...content, title: 'New title' }, 0)).toEqual({ image: 't.png', exact: false });
    expect(previewFor(deck, content, 0)).toEqual({ image: 't.png', exact: true });
  });

  it('has no preview for hand-written LaTeX or an unbuilt deck', () => {
    expect(previewFor({ slides: ['x'], builtContent: null }, built, 1).image).toBe('');
    expect(previewFor({ slides: [], builtContent: built }, built, 1).image).toBe('');
  });
});

describe('picture names', () => {
  const deck = { slides: [{ image: { name: 'img2' } }, { image: null }, { image: { name: 'img3' } }] };

  it('picks a name no slide or stored picture uses', () => {
    expect(nextImageName(deck, { 'img1.png': 'x' })).toBe('img4');
    expect(nextImageName({ slides: [] }, {})).toBe('img1');
  });

  it('keeps only pictures that a slide still shows', () => {
    expect(usedImages(deck, { 'img1.png': 'a', 'img2.jpg': 'b', 'img3.png': 'c' })).toEqual({ 'img2.jpg': 'b', 'img3.png': 'c' });
  });
});
