interface SkeletonProps {
  count?: number;
  className?: string;
}

export function CardSkeleton({ count = 3, className = '' }: SkeletonProps) {
  return (
    <div className={`space-y-4 ${className}`} role="status" aria-label="Loading content">
      <span className="sr-only">Loading content...</span>
      {Array.from({ length: count }).map((_, idx) => (
        <div key={idx} className="card-surface rounded-md p-5 animate-pulse space-y-3">
          <div className="flex items-center justify-between gap-4">
            <div className="h-4 w-1/3 rounded bg-surface-recessed" />
            <div className="h-4 w-20 rounded bg-surface-recessed" />
          </div>
          <div className="h-3.5 w-5/6 rounded bg-surface-recessed" />
          <div className="h-3.5 w-2/3 rounded bg-surface-recessed" />
          <div className="flex gap-3 pt-2">
            <div className="h-3 w-24 rounded bg-surface-recessed" />
            <div className="h-3 w-28 rounded bg-surface-recessed" />
          </div>
        </div>
      ))}
    </div>
  );
}

export function StatGridSkeleton({ count = 4 }: { count?: number }) {
  return (
    <div
      className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4"
      role="status"
      aria-label="Loading metrics"
    >
      <span className="sr-only">Loading metrics...</span>
      {Array.from({ length: count }).map((_, idx) => (
        <div key={idx} className="card-surface rounded-md p-5 animate-pulse space-y-3">
          <div className="h-3 w-28 rounded bg-surface-recessed" />
          <div className="h-8 w-20 rounded bg-surface-recessed" />
          <div className="h-3 w-36 rounded bg-surface-recessed" />
        </div>
      ))}
    </div>
  );
}

export function TableSkeleton({ rows = 5 }: { rows?: number }) {
  return (
    <div className="card-surface rounded-md overflow-hidden" role="status" aria-label="Loading table">
      <span className="sr-only">Loading table...</span>
      <div className="h-10 bg-surface-recessed border-b border-border" />
      <div className="divide-y divide-border">
        {Array.from({ length: rows }).map((_, idx) => (
          <div key={idx} className="flex items-center gap-4 px-4 py-3.5 animate-pulse">
            <div className="h-3.5 w-1/3 rounded bg-surface-recessed" />
            <div className="h-3.5 w-20 rounded bg-surface-recessed" />
            <div className="h-3.5 w-24 rounded bg-surface-recessed" />
            <div className="h-3.5 w-24 rounded bg-surface-recessed ml-auto" />
          </div>
        ))}
      </div>
    </div>
  );
}
