import { ArrowUpRight } from 'lucide-react';
import type { ReactNode } from 'react';
import { Link } from 'react-router';

interface MetricCardProps {
  label: string;
  value: number | string;
  icon: ReactNode;
  to?: string;
  helper?: string;
  tone?: 'default' | 'accent' | 'warning';
}

const ICON_TONE: Record<NonNullable<MetricCardProps['tone']>, string> = {
  default: 'bg-surface-recessed text-ink-secondary border-border',
  accent: 'bg-accent-soft text-accent border-accent-border',
  warning: 'bg-ochre-bg text-ochre-text border-ochre-border',
};

export function MetricCard({
  label,
  value,
  icon,
  to,
  helper,
  tone = 'default',
}: MetricCardProps) {
  const formattedValue = typeof value === 'number' ? value.toLocaleString() : value;

  const content = (
    <>
      <div className="flex items-center justify-between gap-3">
        <span className="text-[13px] font-medium text-ink-secondary">{label}</span>
        <span
          className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border ${ICON_TONE[tone]}`}
        >
          {icon}
        </span>
      </div>
      <div className="mt-3 flex items-baseline justify-between gap-2">
        <span className="text-3xl font-semibold tracking-tight tabular-nums text-ink">
          {formattedValue}
        </span>
        {to && (
          <ArrowUpRight
            className="h-4 w-4 text-ink-muted transition-transform duration-150 group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-accent"
            strokeWidth={1.75}
            aria-hidden="true"
          />
        )}
      </div>
      {helper && <p className="mt-1.5 text-xs text-ink-muted">{helper}</p>}
    </>
  );

  if (to) {
    return (
      <Link
        to={to}
        className="card-surface-interactive group block rounded-xl p-5"
      >
        {content}
      </Link>
    );
  }

  return <div className="card-surface rounded-xl p-5">{content}</div>;
}
