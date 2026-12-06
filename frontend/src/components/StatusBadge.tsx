import { formatLabel } from '../utils/format';

export type BadgeTone = 'sage' | 'ochre' | 'crimson' | 'info' | 'slate' | 'accent';

const STATUS_TONE_MAP: Record<string, BadgeTone> = {
  // Sage: positive / confirmed / healthy
  confirmed_useful: 'sage',
  resolved: 'sage',
  supported: 'sage',
  completed: 'sage',
  connected: 'sage',
  active: 'sage',
  current: 'sage',
  accepted: 'sage',
  approved: 'sage',
  success: 'sage',
  live: 'sage',
  healthy: 'sage',
  ready: 'sage',
  normal: 'sage',

  // Ochre: pending / review / partial / processing
  candidate: 'ochre',
  surfaced: 'ochre',
  partial: 'ochre',
  processing: 'ochre',
  syncing: 'ochre',
  pending: 'ochre',
  review: 'ochre',
  warning: 'ochre',
  medium: 'ochre',
  mock: 'ochre',
  superseded: 'ochre',
  supersedes: 'ochre',
  unresolved: 'ochre',

  // Crimson: error / failed / contradiction / insufficient / critical
  failed: 'crimson',
  error: 'crimson',
  contradicts: 'crimson',
  contradicted: 'crimson',
  insufficient: 'crimson',
  high: 'crimson',
  critical: 'crimson',
  denied: 'crimson',
  rejected: 'crimson',
  not_ready: 'crimson',
  anomalous: 'crimson',

  // Info: informational / analytical
  info: 'info',
  incident: 'info',
  decision: 'info',

  // Accent: primary analytical highlights
  analyst: 'accent',
  overlooked: 'accent',

  // Slate: neutral / archived / unconfigured / dismissed
  dismissed: 'slate',
  not_configured: 'slate',
  skipped: 'slate',
  queued: 'slate',
  archived: 'slate',
  unknown: 'slate',
  low: 'slate',
  viewer: 'slate',
  admin: 'slate',
};

const TONE_CLASSES: Record<BadgeTone, string> = {
  sage: 'bg-sage-bg text-sage-text border-sage-border',
  ochre: 'bg-ochre-bg text-ochre-text border-ochre-border',
  crimson: 'bg-crimson-bg text-crimson-text border-crimson-border',
  info: 'bg-info-bg text-info-text border-info-border',
  slate: 'bg-slate-bg text-slate-text border-slate-border',
  accent: 'bg-accent-soft text-accent border-accent-border',
};

const DOT_CLASSES: Record<BadgeTone, string> = {
  sage: 'bg-sage-text',
  ochre: 'bg-ochre-text',
  crimson: 'bg-crimson-text',
  info: 'bg-info-text',
  slate: 'bg-ink-muted',
  accent: 'bg-accent',
};

interface StatusBadgeProps {
  status: string;
  label?: string;
  tone?: BadgeTone;
  showDot?: boolean;
  className?: string;
}

export function StatusBadge({
  status,
  label,
  tone,
  showDot = false,
  className = '',
}: StatusBadgeProps) {
  const normalized = status.toLowerCase();
  const resolvedTone = tone ?? STATUS_TONE_MAP[normalized] ?? 'slate';
  const displayLabel = label ?? formatLabel(status);

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-semibold tracking-wide ${TONE_CLASSES[resolvedTone]} ${className}`}
    >
      {showDot && (
        <span
          className={`h-1.5 w-1.5 shrink-0 rounded-full ${DOT_CLASSES[resolvedTone]}`}
          aria-hidden="true"
        />
      )}
      <span>{displayLabel}</span>
    </span>
  );
}
