import type { SemanticModelQueryResult } from '@microsoft/rayfin-connector-fabric-semanticmodel';
import type { ReactNode } from 'react';
import { ErrorBoundary } from 'react-error-boundary';

import { useSemanticModelQuery } from '@/hooks/use-semantic-model-query';

const CONNECTION = 'samplemodel-pqlassert';

type ResultTable = Extract<
  SemanticModelQueryResult,
  { status: 'success' }
>['table'];

function QueryError({ name, onRetry }: { name: string; onRetry: () => void }) {
  return (
    <div
      role="alert"
      className="rounded-xl border border-destructive bg-card p-500 text-300"
    >
      <p className="font-semibold">Couldn’t load {name}.</p>
      <p className="mt-100 text-muted-foreground">
        Check that you have access to the SampleModel-PQLAssert semantic model,
        then try again.
      </p>
      <button
        type="button"
        onClick={onRetry}
        className="mt-300 rounded-md bg-primary px-400 py-200 font-semibold text-primary-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
      >
        Try again
      </button>
    </div>
  );
}

interface QueryRegionProps {
  name: string;
  query: string;
  children: (table: ResultTable) => ReactNode;
}

/** Runs one query and owns its loading and error states. */
export function QueryRegion({ name, query, children }: QueryRegionProps) {
  const { data, error, refetch } = useSemanticModelQuery({
    connection: CONNECTION,
    query,
  });
  const retry = () => void refetch();

  if (error) return <QueryError name={name} onRetry={retry} />;
  if (data?.status !== 'success') {
    return (
      <div
        role="status"
        className="min-h-[12rem] animate-pulse rounded-xl bg-muted p-500 text-300 text-muted-foreground"
      >
        Loading {name}…
      </div>
    );
  }

  const { table } = data;
  return (
    <ErrorBoundary
      onReset={retry}
      fallbackRender={({ resetErrorBoundary }) => (
        <QueryError name={name} onRetry={resetErrorBoundary} />
      )}
    >
      <Rendered table={table}>{children}</Rendered>
    </ErrorBoundary>
  );
}

/** Renders inside the boundary, so an unexpected result shape is caught there. */
function Rendered({
  table,
  children,
}: {
  table: ResultTable;
  children: (table: ResultTable) => ReactNode;
}) {
  return children(table);
}
