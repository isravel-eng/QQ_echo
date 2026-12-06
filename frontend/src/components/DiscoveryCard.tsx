import {
  ArrowRight,
  Check,
  ExternalLink,
  FileSearch,
  GitCompare,
  Loader2,
  X,
} from 'lucide-react';
import { Link } from 'react-router';
import type { DiscoveryItem } from '../types/api';
import { formatEventDate } from '../utils/format';
import { EvidenceQuote } from './EvidenceQuote';
import { ScoreBar } from './ScoreBar';
import { StatusBadge } from './StatusBadge';

interface DiscoveryCardProps {
  discovery: DiscoveryItem;
  isUpdating?: boolean;
  onConfirmUseful: (discovery: DiscoveryItem) => void;
  onRequestDismiss: (discovery: DiscoveryItem) => void;
}

export function DiscoveryCard({
  discovery,
  isUpdating = false,
  onConfirmUseful,
  onRequestDismiss,
}: DiscoveryCardProps) {
  const isOverlookedCandidate = discovery.overlooked_score >= 0.45;
  const canConfirm =
    discovery.status !== 'confirmed_useful' &&
    discovery.status !== 'resolved' &&
    discovery.status !== 'dismissed';
  const canDismiss = discovery.status !== 'dismissed' && discovery.status !== 'resolved';

  return (
    <article
      className="card-surface rounded-xl overflow-hidden"
      aria-label={`Discovery: ${discovery.title}`}
    >
      {/* Top Status & Editorial Title Header */}
      <div className="p-5 sm:p-6 space-y-4">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            {isOverlookedCandidate && (
              <StatusBadge
                status="overlooked"
                label="Potentially overlooked knowledge"
                tone="accent"
                showDot
              />
            )}
            <StatusBadge status={discovery.status} showDot />
            <StatusBadge
              status={discovery.historical_outcome}
              label={`Outcome: ${discovery.historical_outcome}`}
            />
          </div>

          <h3 className="editorial-heading text-xl font-semibold leading-snug text-ink">
            <Link
              to={`/discoveries/${discovery.discovery_id}`}
              className="hover:text-accent transition-colors"
            >
              {discovery.title}
            </Link>
          </h3>

          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-muted">
            {discovery.historical_project && (
              <span>
                Historical project:{' '}
                <strong className="font-semibold text-ink-secondary">
                  {discovery.historical_project}
                </strong>
              </span>
            )}
            <span className="tabular-nums">
              Historical event: {formatEventDate(discovery.historical_date)}
            </span>
          </div>
        </div>

        {/* 2-Column Trigger Context vs Historical Evidence Comparison */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="rounded-xl border border-border bg-canvas p-4 sm:p-5 space-y-2">
            <div className="flex items-center justify-between gap-2 text-xs">
              <span className="font-semibold text-ink-secondary">Current Trigger Context</span>
              {discovery.trigger.project && (
                <span className="rounded-md border border-border bg-surface px-2 py-0.5 text-[11px] font-medium text-ink">
                  {discovery.trigger.project}
                </span>
              )}
            </div>
            <p className="text-sm font-semibold text-ink">{discovery.trigger.title}</p>
            <p className="text-sm leading-relaxed text-ink-secondary line-clamp-3">
              {discovery.trigger.snippet}
            </p>
            {discovery.trigger.event_date && (
              <p className="pt-1 text-xs tabular-nums text-ink-muted">
                Event date: {formatEventDate(discovery.trigger.event_date)}
              </p>
            )}
          </div>

          <div className="flex flex-col">
            <EvidenceQuote
              quote={discovery.snippet}
              title={discovery.source_reference.title ?? discovery.title}
              project={discovery.historical_project}
              eventDate={discovery.historical_date}
              page={discovery.source_reference.page}
              section={discovery.source_reference.section}
              className="flex-1"
            />
          </div>
        </div>

        {/* Separate Relevance & Overlooked Ranking Scores */}
        <div className="grid grid-cols-1 gap-4 rounded-xl border border-border bg-canvas/70 p-4 sm:grid-cols-2">
          <ScoreBar
            label="Relevance score"
            score={discovery.relevance_score}
            caption="Ranking indicator in [0, 1] — not a probability."
            variant="primary"
          />
          <ScoreBar
            label="Overlooked score"
            score={discovery.overlooked_score}
            caption="Estimated cross-project attention gap — not a probability."
            variant="secondary"
          />
        </div>

        {/* Discovery Reasons */}
        {discovery.discovery_reason.length > 0 && (
          <div className="space-y-1.5">
            <span className="text-xs font-medium text-ink-muted">Why surfaced</span>
            <div className="flex flex-wrap gap-1.5">
              {discovery.discovery_reason.map((reason, idx) => (
                <span
                  key={`${reason}-${idx}`}
                  className="inline-flex items-center rounded-md border border-border bg-surface-recessed px-2.5 py-1 text-xs text-ink-secondary"
                >
                  {reason}
                </span>
              ))}
            </div>
          </div>
        )}

        {/* Recorded Feedback Note */}
        {discovery.feedback && (
          <div className="rounded-xl border border-border bg-canvas px-4 py-3 text-xs text-ink-secondary">
            <span className="font-semibold text-ink">Reviewer note:</span> {discovery.feedback}
          </div>
        )}
      </div>

      {/* Action Footer Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border bg-canvas/70 px-5 py-3.5 sm:px-6">
        <div className="flex flex-wrap items-center gap-2.5">
          <Link
            to={`/evidence/${discovery.knowledge_id}`}
            className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-border-strong bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:border-accent hover:text-accent transition-colors"
          >
            <FileSearch className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            Inspect Evidence
          </Link>

          <Link
            to={`/discoveries/${discovery.discovery_id}`}
            className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs font-medium text-ink-secondary hover:border-border-strong hover:text-ink transition-colors"
          >
            <GitCompare className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            Compare Details
            <ArrowRight className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
          </Link>

          {discovery.source_reference.url && (
            <a
              href={discovery.source_reference.url}
              target="_blank"
              rel="noreferrer noopener"
              className="inline-flex items-center gap-1 px-1 text-xs font-medium text-ink-muted hover:text-accent"
            >
              Original source
              <ExternalLink className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
            </a>
          )}
        </div>

        <div className="flex items-center gap-2">
          {canConfirm && (
            <button
              type="button"
              disabled={isUpdating}
              onClick={() => onConfirmUseful(discovery)}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg bg-accent px-3.5 py-1.5 text-xs font-medium text-white hover:bg-accent-hover disabled:opacity-50 cursor-pointer shadow-xs transition-colors"
            >
              {isUpdating ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.75} aria-hidden="true" />
              ) : (
                <Check className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              )}
              Confirm Useful
            </button>
          )}
          {canDismiss && (
            <button
              type="button"
              disabled={isUpdating}
              onClick={() => onRequestDismiss(discovery)}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-border-strong bg-surface px-3.5 py-1.5 text-xs font-medium text-ink-secondary hover:bg-surface-recessed hover:text-ink disabled:opacity-50 cursor-pointer transition-colors"
            >
              <X className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              Dismiss
            </button>
          )}
        </div>
      </div>
    </article>
  );
}
