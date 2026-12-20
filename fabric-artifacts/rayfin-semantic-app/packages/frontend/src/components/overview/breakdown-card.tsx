import type { CategoryBreakdown } from '@/lib/category-counts';

const number = new Intl.NumberFormat('en-US');
const percent = new Intl.NumberFormat('en-US', {
  style: 'percent',
  maximumFractionDigits: 1,
});

interface BreakdownCardProps {
  title: string;
  categoryLabel: string;
  breakdown: CategoryBreakdown;
}

/** One series of labelled bars, marked up as a table so every value is readable. */
export function BreakdownCard({
  title,
  categoryLabel,
  breakdown,
}: BreakdownCardProps) {
  const { known, notAvailable, total } = breakdown;
  const largest = Math.max(...known.map((row) => row.count), 1);

  return (
    <section className="rounded-xl border border-border bg-card p-500">
      {known.length === 0 ? (
        <>
          <h2 className="font-heading text-400 font-semibold">{title}</h2>
          <p className="mt-400 text-300 text-muted-foreground">
            The model returned no values to show.
          </p>
        </>
      ) : (
        <table className="w-full border-collapse text-300">
          <caption className="mb-400 text-left font-heading text-400 font-semibold">
            {title}
          </caption>
          <thead className="sr-only">
            <tr>
              <th scope="col">{categoryLabel}</th>
              <th scope="col">Relative size</th>
              <th scope="col">Characters</th>
              <th scope="col">Share of all characters</th>
            </tr>
          </thead>
          <tbody>
            {known.map((row) => (
              <tr key={row.label} className="hover:bg-hover">
                <th
                  scope="row"
                  className="whitespace-nowrap py-200 pr-300 text-left font-regular"
                >
                  {row.label}
                </th>
                <td className="w-full py-200" aria-hidden="true">
                  <div
                    className="h-400 rounded-r-md bg-brand-foreground"
                    style={{ width: `${(row.count / largest) * 100}%` }}
                  />
                </td>
                <td className="py-200 pl-300 text-right font-numeric font-semibold tabular-nums">
                  {number.format(row.count)}
                </td>
                <td className="py-200 pl-300 text-right font-numeric tabular-nums text-muted-foreground">
                  {percent.format(row.count / total)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {notAvailable > 0 && (
        <p className="mt-400 border-t border-border pt-300 text-200 text-muted-foreground">
          {number.format(notAvailable)} characters (
          {percent.format(notAvailable / total)}) have no recorded value.
        </p>
      )}
    </section>
  );
}
