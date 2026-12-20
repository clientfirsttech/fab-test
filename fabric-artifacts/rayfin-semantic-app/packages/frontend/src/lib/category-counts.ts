/** The label the model gives rows with no recorded value. */
const NOT_AVAILABLE = 'Not Available';

interface ResultTable {
  columns: readonly { name: string }[];
  rows: readonly (readonly unknown[])[];
}

export interface CategoryCount {
  label: string;
  count: number;
}

export interface CategoryBreakdown {
  known: CategoryCount[];
  /** Characters the model has no value for. */
  notAvailable: number;
  total: number;
}

function columnIndex(table: ResultTable, name: string): number {
  const index = table.columns.findIndex((column) => column.name === name);
  if (index < 0) {
    throw new Error(`The query result has no column named ${name}.`);
  }
  return index;
}

function toCount(value: unknown): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new Error('The query returned a count that is not a number.');
  }
  return value;
}

export function readSingleCount(table: ResultTable, column: string): number {
  const index = columnIndex(table, column);
  if (table.rows.length !== 1) {
    throw new Error(`Expected one row for ${column}.`);
  }
  return toCount(table.rows[0][index]);
}

/**
 * Splits grouped rows into known categories, largest first, and the count with
 * no recorded value. Categories past `limit` fold into one "Other" row.
 */
export function toBreakdown(
  table: ResultTable,
  labelColumn: string,
  countColumn: string,
  limit = Infinity
): CategoryBreakdown {
  const labelIndex = columnIndex(table, labelColumn);
  const countIndex = columnIndex(table, countColumn);
  const all = table.rows.map((row) => ({
    label: String(row[labelIndex] ?? NOT_AVAILABLE),
    count: toCount(row[countIndex]),
  }));

  const sum = (rows: CategoryCount[]) =>
    rows.reduce((running, row) => running + row.count, 0);
  const known = all
    .filter((row) => row.label !== NOT_AVAILABLE)
    .sort((a, b) => b.count - a.count);
  const folded = known.slice(limit);

  return {
    known:
      folded.length > 0
        ? [
            ...known.slice(0, limit),
            { label: `Other (${folded.length})`, count: sum(folded) },
          ]
        : known,
    notAvailable: sum(all.filter((row) => row.label === NOT_AVAILABLE)),
    total: sum(all),
  };
}
