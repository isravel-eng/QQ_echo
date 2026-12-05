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
      className="card-surface rounded-md p-5 sm:p-6 space-y-5"
      aria-label={`Discovery: ${discovery.title}`}
    >
      {/* Top header row */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1.5 min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            {isOverlookedCandidate && (
              <StatusBadge
                status="overlooked"
                label="Potentially overlooked knowledge"
                tone="accent"
              />
            )}
            <StatusBadge status={discovery.status} />
            <StatusBadge
              status={discovery.historical_outcome}
              label={`Outcome: ${discovery.historical_outcome}`}
            />
          </div>

          <h3 className="editorial-heading text-lg font-semibold leading-snug text-ink">
            <Link
              to={`/discoveries/${discovery.discovery_id}`}
              className="hover:text-accent"
            >
              {discovery.title}
            </Link>
          </h3>

          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-muted">
            {discovery.historical_project && (
              <span>
                Historical project:{' '}
                <strong className="font-medium text-ink-secondary">
                  {discovery.historical_project}
                </strong>
              </span>
            )}
            <span className="tabular-nums">
              Historical event: {formatEventDate(discovery.historical_date)}
            </span>
          </div>
        </div>
      </div>

      {/* Trigger context -> Historical evidence comparison */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded border border-border bg-canvas px-4 py-3.5 space-y-1.5">
          <div className="flex items-center justify-between gap-2 text-[11px] font-medium tracking-wider text-ink-muted uppercase">
            <span>Current Trigger Context</span>
            {discovery.trigger.project && (
              <span className="text-ink-secondary">{discovery.trigger.project}</span>
            )}
          </div>
          <p className="text-sm font-medium text-ink">{discovery.trigger.title}</p>
          <p className="text-sm leading-relaxed text-ink-secondary line-clamp-3">
            {discovery.trigger.snippet}
          </p>
          {discovery.trigger.event_date && (
            <p className="pt-1 text-xs tabular-nums text-ink-muted">
              Event date: {formatEventDate(discovery.trigger.event_date)}
            </p>
          )}
        </div>

        <EvidenceQuote
          label="Historical Source Passage"
          quote={discovery.snippet}
          title={discovery.source_reference.title ?? discovery.title}
          project={discovery.historical_project}
          eventDate={discovery.historical_date}
          page={discovery.source_reference.page}
          section={discovery.source_reference.section}
        />
      </div>

      {/* Separate relevance & overlooked scores */}
      <div className="grid grid-cols-1 gap-4 border-y border-border/80 py-4 sm:grid-cols-2">
        <ScoreBar
          label="Relevance score"
          score={discovery.relevance_score}
          tooltip="Ranking score (0–1), not a probability. Combines semantic similarity, keyword match, entity overlap, and graph relationships."
          variant="primary"
        />
        <ScoreBar
          label="Overlooked score"
          score={discovery.overlooked_score}
          tooltip="Ranking score (0–1), not a probability. Estimates likelihood that this historical record is outside active project attention (not merely age)."
          variant="secondary"
        />
      </div>

      {/* Discovery reasons */}
      {discovery.discovery_reason.length > 0 && (
        <div className="space-y-1.5">
          <span className="text-[11px] font-medium tracking-wider text-ink-muted uppercase">
            Why surfaced
          </span>
          <div className="flex flex-wrap gap-1.5">
            {discovery.discovery_reason.map((reason, idx) => (
              <span
                key={`${reason}-${idx}`}
                className="inline-flex items-center rounded-sm border border-border bg-surface-recessed px-2.5 py-1 text-xs text-ink-secondary"
              >
                {reason}
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Recorded feedback note if present */}
      {discovery.feedback && (
        <div className="rounded border border-border bg-canvas px-3.5 py-2.5 text-xs text-ink-secondary">
          <span className="font-medium text-ink">Reviewer note:</span> {discovery.feedback}
        </div>
      )}

      {/* Action footer */}
      <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
        <div className="flex flex-wrap items-center gap-3">
          <Link
            to={`/evidence/${discovery.knowledge_id}`}
            className="inline-flex items-center gap-1.5 rounded border border-border-strong bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:border-accent hover:text-accent"
          >
            <FileSearch className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
            Inspect Evidence
          </Link>

          <Link
            to={`/discoveries/${discovery.discovery_id}`}
            className="inline-flex items-center gap-1.5 rounded border border-border bg-surface px-3 py-1.5 text-xs font-medium text-ink-secondary hover:border-border-strong hover:text-ink"
          >
            <GitCompare className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
            Compare Details
            <ArrowRight className="h-3 w-3" strokeWidth={1.5} aria-hidden="true" />
          </Link>

          {discovery.source_reference.url && (
            <a
              href={discovery.source_reference.url}
              target="_blank"
              rel="noreferrer noopener"
              className="inline-flex items-center gap-1 text-xs text-ink-muted hover:text-accent"
            >
              Original source
              <ExternalLink className="h-3 w-3" strokeWidth={1.5} aria-hidden="true" />
            </a>
          )}
        </div>

        <div className="flex items-center gap-2">
          {canConfirm && (
            <button
              type="button"
              disabled={isUpdating}
              onClick={() => onConfirmUseful(discovery)}
              className="inline-flex items-center gap-1.5 rounded bg-accent px-3.5 py-1.5 text-xs font-medium text-white hover:bg-accent-hover disabled:opacity-50"
            >
              {isUpdating ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.5} aria-hidden="true" />
              ) : (
                <Check className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
              )}
              Confirm Useful
            </button>
          )}
          {canDismiss && (
            <button
              type="button"
              disabled={isUpdating}
              onClick={() => onRequestDismiss(discovery)}
              className="inline-flex items-center gap-1.5 rounded border border-border-strong bg-surface px-3 py-1.5 text-xs font-medium text-ink-secondary hover:bg-surface-recessed hover:text-ink disabled:opacity-50"
            >
              <X className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
              Dismiss
            </button>
          )}
        </div>
      </div>
    </article>
  );
}
