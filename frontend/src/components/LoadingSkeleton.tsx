export function MetricSkeleton({ count = 4 }: { count?: number }) {
  return (
    <div
      className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4"
      role="status"
      aria-label="Loading metrics"
    >
      {Array.from({ length: count }).map((_, idx) => (
        <div key={idx} className="card-surface rounded-xl p-5 space-y-3 animate-pulse">
          <div className="flex items-center justify-between">
            <div className="h-3.5 w-24 rounded bg-surface-recessed" />
            <div className="h-8 w-8 rounded-lg bg-surface-recessed" />
          </div>
          <div className="h-8 w-20 rounded bg-surface-recessed" />
        </div>
      ))}
    </div>
  );
}

export function CardSkeleton({ count = 3 }: { count?: number }) {
  return (
    <div className="space-y-4" role="status" aria-label="Loading records">
      {Array.from({ length: count }).map((_, idx) => (
        <div key={idx} className="card-surface rounded-xl p-6 space-y-3 animate-pulse">
          <div className="flex items-center gap-2">
            <div className="h-5 w-20 rounded-md bg-surface-recessed" />
            <div className="h-5 w-28 rounded-md bg-surface-recessed" />
          </div>
          <div className="h-5 w-2/3 rounded bg-surface-recessed" />
          <div className="h-4 w-full rounded bg-surface-recessed" />
          <div className="h-4 w-5/6 rounded bg-surface-recessed" />
        </div>
      ))}
    </div>
  );
}

export function TableSkeleton({ rows = 5 }: { rows?: number }) {
  return (
    <div
      className="card-surface rounded-xl overflow-hidden animate-pulse"
      role="status"
      aria-label="Loading table"
    >
      <div className="border-b border-border bg-surface-recessed px-5 py-3.5">
        <div className="h-3.5 w-48 rounded bg-border" />
      </div>
      <div className="divide-y divide-border">
        {Array.from({ length: rows }).map((_, idx) => (
          <div key={idx} className="flex items-center justify-between gap-4 px-5 py-4">
            <div className="h-4 w-1/3 rounded bg-surface-recessed" />
            <div className="h-4 w-24 rounded bg-surface-recessed" />
            <div className="h-4 w-28 rounded bg-surface-recessed" />
          </div>
        ))}
      </div>
    </div>
  );
}
