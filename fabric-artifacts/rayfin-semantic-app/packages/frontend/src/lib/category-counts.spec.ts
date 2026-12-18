import { describe, expect, it } from 'vitest';

import { readSingleCount, toBreakdown } from './category-counts';

const table = {
  columns: [{ name: 'Dim[Color]' }, { name: '[Characters]' }],
  rows: [
    ['Not Available', 50],
    ['Blue', 10],
    ['Brown', 30],
    ['Green', 5],
    ['Red', 2],
  ],
};

describe('toBreakdown', () => {
  it('sorts known categories and separates rows with no value', () => {
    const result = toBreakdown(table, 'Dim[Color]', '[Characters]');
    expect(result.known.map((row) => row.label)).toEqual([
      'Brown',
      'Blue',
      'Green',
      'Red',
    ]);
    expect(result.notAvailable).toBe(50);
    expect(result.total).toBe(97);
  });

  it('folds categories past the limit without losing any count', () => {
    const result = toBreakdown(table, 'Dim[Color]', '[Characters]', 2);
    expect(result.known).toEqual([
      { label: 'Brown', count: 30 },
      { label: 'Blue', count: 10 },
      { label: 'Other (2)', count: 7 },
    ]);
    expect(result.total).toBe(97);
  });

  it('names a missing column instead of rendering blanks', () => {
    expect(() => toBreakdown(table, 'Dim[Colour]', '[Characters]')).toThrow(
      'no column named Dim[Colour]'
    );
  });
});

describe('readSingleCount', () => {
  it('rejects a value that is not a number', () => {
    expect(() =>
      readSingleCount(
        { columns: [{ name: '[Characters]' }], rows: [['12']] },
        '[Characters]'
      )
    ).toThrow('not a number');
  });
});
