import { Moon, Sun } from 'lucide-react';

import { BreakdownCard } from '@/components/overview/breakdown-card';
import { QueryRegion } from '@/components/overview/query-region';
import { useTheme } from '@/hooks/theme.context';
import { readSingleCount, toBreakdown } from '@/lib/category-counts';
import {
  charactersByAlignmentQuery,
  charactersByEyeColorQuery,
  totalCharactersQuery,
} from '@/queries';

const EYE_COLORS_SHOWN = 8;

function ThemeToggle() {
  const { isDark, toggleTheme } = useTheme();
  const Icon = isDark ? Sun : Moon;
  return (
    <button
      type="button"
      onClick={toggleTheme}
      aria-label={isDark ? 'Use light theme' : 'Use dark theme'}
      className="rounded-md border border-border p-200 hover:bg-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
    >
      <Icon aria-hidden="true" className="icon-size-300" />
    </button>
  );
}

function App() {
  return (
    <main className="min-h-full bg-background text-foreground">
      <div className="mx-auto flex max-w-[64rem] flex-col gap-600 p-600">
        <header className="flex items-start justify-between gap-400">
          <div>
            <h1 className="font-heading text-hero-800 font-bold leading-hero-800">
              Marvel characters
            </h1>
            <p className="mt-100 text-300 text-muted-foreground">
              Live from the SampleModel-PQLAssert semantic model
            </p>
          </div>
          <ThemeToggle />
        </header>

        <QueryRegion name="the character total" query={totalCharactersQuery}>
          {(table) => (
            <p className="flex items-baseline gap-300">
              <span className="font-heading text-hero-1000 font-bold leading-hero-1000">
                {readSingleCount(table, '[Characters]').toLocaleString('en-US')}
              </span>
              <span className="text-400 text-muted-foreground">characters</span>
            </p>
          )}
        </QueryRegion>

        <div className="grid items-start gap-500 md:grid-cols-5">
          <div className="md:col-span-2">
            <QueryRegion
              name="characters by alignment"
              query={charactersByAlignmentQuery}
            >
              {(table) => (
                <BreakdownCard
                  title="By alignment"
                  categoryLabel="Alignment"
                  breakdown={toBreakdown(
                    table,
                    'AlignmentDim[Alignment]',
                    '[Characters]'
                  )}
                />
              )}
            </QueryRegion>
          </div>
          <div className="md:col-span-3">
            <QueryRegion
              name="characters by eye color"
              query={charactersByEyeColorQuery}
            >
              {(table) => (
                <BreakdownCard
                  title="By eye color"
                  categoryLabel="Eye color"
                  breakdown={toBreakdown(
                    table,
                    'EyeColorDim[Eye Color]',
                    '[Characters]',
                    EYE_COLORS_SHOWN
                  )}
                />
              )}
            </QueryRegion>
          </div>
        </div>
      </div>
    </main>
  );
}

export default App;
