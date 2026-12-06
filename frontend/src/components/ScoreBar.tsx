import { formatScore } from '../utils/format';

interface ScoreBarProps {
  label: string;
  score: number;
  variant?: 'primary' | 'secondary';
  caption?: string;
  className?: string;
}

export function ScoreBar({
  label,
  score,
  variant = 'primary',
  caption,
  className = '',
}: ScoreBarProps) {
  const clamped = Number.isFinite(score) ? Math.max(0, Math.min(1, score)) : 0;
  const percent = Math.round(clamped * 100);
  const fillClass = variant === 'primary' ? 'bg-accent' : 'bg-ochre-text';

  return (
    <div className={`space-y-1.5 ${className}`}>
      <div className="flex items-baseline justify-between gap-2 text-xs">
        <span className="font-medium text-ink-secondary">{label}</span>
        <span className="font-semibold tabular-nums text-ink">{formatScore(clamped)}</span>
      </div>
      <div
        role="progressbar"
        aria-label={label}
        aria-valuenow={Number(clamped.toFixed(2))}
        aria-valuemin={0}
        aria-valuemax={1}
        className="h-2 w-full overflow-hidden rounded-full bg-surface-recessed"
      >
        <div
          className={`h-full rounded-full transition-[width] duration-300 ${fillClass}`}
          style={{ width: `${percent}%` }}
        />
      </div>
      {caption && <p className="text-[11px] text-ink-muted">{caption}</p>}
    </div>
  );
}
