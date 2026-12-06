import { ChevronDown } from 'lucide-react';
import type { ReactNode } from 'react';

interface TechnicalDetailsProps {
  summary: string;
  meta?: string;
  defaultOpen?: boolean;
  children: ReactNode;
  className?: string;
}

export function TechnicalDetails({
  summary,
  meta,
  defaultOpen = false,
  children,
  className = '',
}: TechnicalDetailsProps) {
  return (
    <details
      open={defaultOpen}
      className={`echo-disclosure rounded-xl border border-border bg-canvas ${className}`}
    >
      <summary className="flex cursor-pointer select-none items-center justify-between gap-3 px-4 py-3 text-xs font-medium text-ink-secondary hover:text-ink">
        <span className="flex items-center gap-2 min-w-0">
          <span className="font-semibold text-ink">{summary}</span>
          {meta && <span className="truncate font-mono text-[11px] text-ink-muted">{meta}</span>}
        </span>
        <ChevronDown
          className="echo-disclosure-chevron h-4 w-4 shrink-0 text-ink-muted transition-transform duration-150"
          strokeWidth={1.75}
          aria-hidden="true"
        />
      </summary>
      <div className="border-t border-border bg-surface/80 px-4 py-4 rounded-b-xl">
        {children}
      </div>
    </details>
  );
}
