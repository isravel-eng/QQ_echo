import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ArrowLeft,
  Check,
  ExternalLink,
  FileSearch,
  Loader2,
  X,
} from 'lucide-react';
import { useState } from 'react';
import { Link, useParams } from 'react-router';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { ErrorPanel } from '../components/ErrorPanel';
import { EvidenceQuote } from '../components/EvidenceQuote';
import { CardSkeleton } from '../components/LoadingSkeleton';
import { ScoreBar } from '../components/ScoreBar';
import { StatusBadge } from '../components/StatusBadge';
import { api } from '../services/api';
import type { DiscoveryDetail, FeedbackStatus } from '../types/api';
import { formatEventDate, formatScore, formatTimestamp } from '../utils/format';

export function DiscoveryDetailPage() {
  const { discoveryId = '' } = useParams<{ discoveryId: string }>();
  const queryClient = useQueryClient();

  const [dismissOpen, setDismissOpen] = useState(false);
  const [dismissNote, setDismissNote] = useState('');
  const [feedbackError, setFeedbackError] = useState<unknown>(null);

  const queryKey = ['discovery', discoveryId] as const;

  const detailQuery = useQuery({
    queryKey,
    enabled: Boolean(discoveryId),
    queryFn: ({ signal }) => api.getDiscovery(discoveryId, signal),
  });

  const feedbackMutation = useMutation({
    mutationFn: ({
      nextStatus,
      feedback,
    }: {
      nextStatus: FeedbackStatus;
      feedback?: string;
    }) =>
      api.submitDiscoveryFeedback(discoveryId, {
        status: nextStatus,
        feedback: feedback?.trim() ? feedback.trim() : undefined,
      }),
    onMutate: () => {
      setFeedbackError(null);
    },
    onSuccess: (updatedItem) => {
      queryClient.setQueryData<DiscoveryDetail>(queryKey, (prev) =>
        prev ? { ...prev, ...updatedItem } : prev,
      );
      setDismissOpen(false);
      setDismissNote('');
    },
    onError: (err) => {
      setFeedbackError(err);
    },
  });

  if (detailQuery.isPending) {
    return <CardSkeleton count={3} />;
  }

  if (detailQuery.isError) {
    return (
      <div className="space-y-4">
        <Link
          to="/discoveries"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-secondary hover:text-accent"
        >
          <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
          Back to discoveries
        </Link>
        <ErrorPanel
          error={detailQuery.error}
          title="Unable to load discovery details"
          onRetry={() => void detailQuery.refetch()}
        />
      </div>
    );
  }

  const discovery = detailQuery.data;
  if (!discovery) return null;

  const isOverlookedCandidate = discovery.overlooked_score >= 0.45;
  const canConfirm =
    discovery.status !== 'confirmed_useful' &&
    discovery.status !== 'resolved' &&
    discovery.status !== 'dismissed';
  const canDismiss = discovery.status !== 'dismissed' && discovery.status !== 'resolved';

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <Link
          to="/discoveries"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-secondary hover:text-accent"
        >
          <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
          Back to Forgotten Knowledge Feed
        </Link>
        <span className="text-xs tabular-nums text-ink-muted">
          Surfaced {formatTimestamp(discovery.created_at)}
        </span>
      </div>

      {/* Editorial Title Block */}
      <header className="card-surface rounded-md p-6 space-y-4">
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
            label={`Historical outcome: ${discovery.historical_outcome}`}
          />
        </div>

        <h1 className="editorial-heading text-2xl sm:text-3xl font-semibold text-ink">
          {discovery.title}
        </h1>

        <p className="text-sm leading-relaxed text-ink-secondary">{discovery.explanation}</p>

        {/* Actions */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
          <div className="flex flex-wrap items-center gap-3">
            <Link
              to={`/evidence/${discovery.knowledge_id}`}
              className="inline-flex items-center gap-1.5 rounded border border-border-strong bg-surface px-3.5 py-2 text-xs font-medium text-ink hover:border-accent hover:text-accent"
            >
              <FileSearch className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
              Inspect Historical Evidence
            </Link>
            <Link
              to={`/evidence/${discovery.trigger.knowledge_id}`}
              className="inline-flex items-center gap-1.5 rounded border border-border bg-surface px-3.5 py-2 text-xs font-medium text-ink-secondary hover:text-ink"
            >
              Inspect Trigger Record
            </Link>
            {discovery.source_reference.url && (
              <a
                href={discovery.source_reference.url}
                target="_blank"
                rel="noreferrer noopener"
                className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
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
                disabled={feedbackMutation.isPending}
                onClick={() =>
                  feedbackMutation.mutate({ nextStatus: 'confirmed_useful' })
                }
                className="inline-flex items-center gap-1.5 rounded bg-accent px-3.5 py-2 text-xs font-medium text-white hover:bg-accent-hover disabled:opacity-50"
              >
                {feedbackMutation.isPending ? (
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
                disabled={feedbackMutation.isPending}
                onClick={() => setDismissOpen(true)}
                className="inline-flex items-center gap-1.5 rounded border border-border-strong bg-surface px-3.5 py-2 text-xs font-medium text-ink-secondary hover:bg-surface-recessed hover:text-ink disabled:opacity-50"
              >
                <X className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
                Dismiss
              </button>
            )}
          </div>
        </div>
      </header>

      {feedbackError !== null && (
        <ErrorPanel error={feedbackError} title="Feedback update failed" />
      )}

      {/* Side-by-Side Comparison */}
      <section aria-label="Trigger and historical record comparison" className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <div className="card-surface rounded-md p-5 space-y-3">
          <div className="flex items-center justify-between border-b border-border pb-2.5">
            <h2 className="text-xs font-semibold tracking-wider text-ink-muted uppercase">
              Current Trigger Context
            </h2>
            {discovery.trigger.project && (
              <span className="text-xs font-medium text-ink">{discovery.trigger.project}</span>
            )}
          </div>
          <h3 className="editorial-heading text-base font-semibold text-ink">
            {discovery.trigger.title}
          </h3>
          {discovery.trigger.event_date && (
            <p className="text-xs tabular-nums text-ink-muted">
              Event date: {formatEventDate(discovery.trigger.event_date)}
            </p>
          )}
          <div className="rounded border border-border bg-canvas p-4 text-sm leading-relaxed text-ink whitespace-pre-line">
            {discovery.trigger_content || discovery.trigger.snippet}
          </div>
        </div>

        <div className="card-surface rounded-md p-5 space-y-3">
          <div className="flex items-center justify-between border-b border-border pb-2.5">
            <h2 className="text-xs font-semibold tracking-wider text-ink-muted uppercase">
              Historical Record
            </h2>
            {discovery.historical_project && (
              <span className="text-xs font-medium text-accent">
                {discovery.historical_project}
              </span>
            )}
          </div>
          <h3 className="editorial-heading text-base font-semibold text-ink">
            {discovery.source_reference.title ?? discovery.title}
          </h3>
          <p className="text-xs tabular-nums text-ink-muted">
            Historical event date: {formatEventDate(discovery.historical_date)}
          </p>
          <EvidenceQuote
            quote={discovery.historical_content || discovery.snippet}
            title={discovery.source_reference.title}
            project={discovery.historical_project}
            eventDate={discovery.historical_date}
            page={discovery.source_reference.page}
            section={discovery.source_reference.section}
          />
        </div>
      </section>

      {/* Transparent "Why This Matched" Score Breakdown */}
      <section aria-label="Scoring breakdown" className="card-surface rounded-md p-6 space-y-5">
        <div className="border-b border-border pb-3">
          <h2 className="editorial-heading text-lg font-semibold text-ink">
            Why This Matched
          </h2>
          <p className="mt-1 text-xs text-ink-secondary">
            {discovery.scoring.note ||
              'Scores are ranking indicators in [0, 1], not statistical probabilities.'}
          </p>
        </div>

        <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
          <ScoreBar
            label="Relevance score"
            score={discovery.relevance_score}
            variant="primary"
          />
          <ScoreBar
            label="Overlooked score"
            score={discovery.overlooked_score}
            variant="secondary"
          />
        </div>

        <div className="grid grid-cols-1 gap-4 border-t border-border pt-4 sm:grid-cols-2 lg:grid-cols-4">
          {(
            [
              ['Semantic similarity', discovery.score_components.semantic_similarity, discovery.scoring.weights?.semantic_similarity],
              ['Keyword score', discovery.score_components.keyword_score, discovery.scoring.weights?.keyword_score],
              ['Entity overlap', discovery.score_components.entity_overlap, discovery.scoring.weights?.entity_overlap],
              ['Relationship score', discovery.score_components.relationship_score, discovery.scoring.weights?.relationship_score],
            ] as const
          ).map(([label, value, weight]) => (
            <div key={label} className="rounded border border-border bg-canvas p-3.5 space-y-1">
              <div className="text-[11px] font-medium text-ink-muted">{label}</div>
              <div className="editorial-heading text-xl font-semibold tabular-nums text-ink">
                {formatScore(value)}
              </div>
              {weight !== undefined && (
                <div className="text-[11px] tabular-nums text-ink-muted">
                  Weight: {formatScore(weight)}
                </div>
              )}
            </div>
          ))}
        </div>

        {/* Formulas & Reasons */}
        <div className="grid grid-cols-1 gap-4 border-t border-border pt-4 lg:grid-cols-2">
          <div className="space-y-1.5">
            <h3 className="text-[11px] font-semibold tracking-wider text-ink-muted uppercase">
              Discovery Reasons
            </h3>
            <ul className="list-disc space-y-1 pl-5 text-xs text-ink-secondary">
              {discovery.discovery_reason.map((reason, idx) => (
                <li key={`${reason}-${idx}`}>{reason}</li>
              ))}
            </ul>
          </div>

          <div className="space-y-2 rounded border border-border bg-surface-recessed p-3.5 text-xs">
            <div>
              <span className="font-medium text-ink">Relevance formula: </span>
              <code className="font-mono text-[11px] text-ink-secondary">
                {discovery.scoring.formula}
              </code>
            </div>
            <div>
              <span className="font-medium text-ink">Overlooked formula: </span>
              <code className="font-mono text-[11px] text-ink-secondary">
                {discovery.scoring.overlooked_formula}
              </code>
            </div>
          </div>
        </div>

        {discovery.feedback && (
          <div className="rounded border border-border bg-canvas px-4 py-3 text-xs text-ink-secondary">
            <span className="font-medium text-ink">Recorded feedback:</span> {discovery.feedback}
            {discovery.feedback_at && (
              <span className="ml-2 tabular-nums text-ink-muted">
                ({formatTimestamp(discovery.feedback_at)})
              </span>
            )}
          </div>
        )}
      </section>

      <ConfirmDialog
        open={dismissOpen}
        title="Dismiss this discovery?"
        description="This marks the historical match as dismissed in the backend."
        confirmLabel="Dismiss Discovery"
        isSubmitting={feedbackMutation.isPending}
        onConfirm={() =>
          feedbackMutation.mutate({ nextStatus: 'dismissed', feedback: dismissNote })
        }
        onCancel={() => {
          if (!feedbackMutation.isPending) {
            setDismissOpen(false);
            setDismissNote('');
          }
        }}
      >
        <div>
          <label
            htmlFor="detail-dismiss-note"
            className="block text-xs font-medium text-ink"
          >
            Optional feedback note
          </label>
          <textarea
            id="detail-dismiss-note"
            rows={3}
            value={dismissNote}
            onChange={(e) => setDismissNote(e.target.value)}
            className="mt-1.5 block w-full rounded border border-border-strong bg-surface px-3 py-2 text-xs text-ink focus:border-accent"
          />
        </div>
      </ConfirmDialog>
    </div>
  );
}
