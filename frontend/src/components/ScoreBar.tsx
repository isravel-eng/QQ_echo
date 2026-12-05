import { Info } from 'lucide-react';
import { useId, useState } from 'react';
import { formatScore } from '../utils/format';

interface ScoreBarProps {
  label: string;
  score: number;
  tooltip?: string;
  variant?: 'primary' | 'secondary';
  className?: string;
}

const DEFAULT_TOOLTIP = 'Ranking score (0–1), not a probability.';

export function ScoreBar({
  label,
  score,
  tooltip = DEFAULT_TOOLTIP,
  variant = 'primary',
  className = '',
}: ScoreBarProps) {
  const [showTip, setShowTip] = useState(false);
  const tooltipId = useId();
  const clamped = Math.max(0, Math.min(1, Number.isFinite(score) ? score : 0));
  const widthPct = Math.round(clamped * 100);

  return (
    <div className={`space-y-1.5 ${className}`}>
      <div className="flex items-center justify-between gap-2 text-xs">
        <div className="relative flex items-center gap-1.5">
          <span className="font-medium text-ink-secondary">{label}</span>
          <button
            type="button"
            aria-label={`${label}: ${tooltip}`}
            aria-describedby={showTip ? tooltipId : undefined}
            onMouseEnter={() => setShowTip(true)}
            onMouseLeave={() => setShowTip(false)}
            onFocus={() => setShowTip(true)}
            onBlur={() => setShowTip(false)}
            className="inline-flex h-4 w-4 items-center justify-center rounded-full text-ink-muted hover:text-ink"
          >
            <Info className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
          </button>
          {showTip && (
            <span
              id={tooltipId}
              role="tooltip"
              className="absolute bottom-full left-0 z-20 mb-1.5 w-56 rounded border border-border-strong bg-sidebar px-2.5 py-1.5 text-[11px] leading-relaxed text-white shadow-md"
            >
              {tooltip}
            </span>
          )}
        </div>
        <span className="tabular-nums font-semibold text-ink">{formatScore(clamped)}</span>
      </div>

      <div
        className="h-1.5 w-full overflow-hidden rounded-full bg-surface-recessed"
        role="progressbar"
        aria-label={label}
        aria-valuenow={Number(clamped.toFixed(2))}
        aria-valuemin={0}
        aria-valuemax={1}
      >
        <div
          className={`h-full rounded-full transition-all duration-300 ${
            variant === 'primary' ? 'bg-accent' : 'bg-ink-secondary'
          }`}
          style={{ width: `${widthPct}%` }}
        />
      </div>
    </div>
  );
}
