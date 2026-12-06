import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ArrowLeft,
  Check,
  ExternalLink,
  FileSearch,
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
import { Button } from '../components/ui/Button';
import { SectionHeader } from '../components/ui/SectionHeader';
import { TechnicalDetails } from '../components/ui/TechnicalDetails';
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
          <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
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
      <div className="flex flex-wrap items-center justify-between gap-4">
        <Link
          to="/discoveries"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-secondary hover:text-accent transition-colors"
        >
          <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
          Back to Forgotten Knowledge
        </Link>
        <span className="text-xs tabular-nums text-ink-muted">
          Surfaced {formatTimestamp(discovery.created_at)}
        </span>
      </div>

      {/* Executive Summary & Decision Bar */}
      <header className="card-surface rounded-xl overflow-hidden">
        <div className="p-6 space-y-4">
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
              label={`Historical outcome: ${discovery.historical_outcome}`}
            />
          </div>

          <h1 className="editorial-heading text-[26px] sm:text-[30px] font-semibold leading-tight text-ink">
            {discovery.title}
          </h1>

          <p className="max-w-4xl text-sm sm:text-[15px] leading-relaxed text-ink-secondary">
            {discovery.explanation}
          </p>
        </div>

        {/* Action Bar */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border bg-canvas/70 px-6 py-4">
          <div className="flex flex-wrap items-center gap-2.5">
            <Link
              to={`/evidence/${discovery.knowledge_id}`}
              className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-border-strong bg-surface px-3.5 py-1.5 text-xs font-medium text-ink hover:border-accent hover:text-accent transition-colors"
            >
              <FileSearch className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              Inspect Historical Evidence
            </Link>
            <Link
              to={`/evidence/${discovery.trigger.knowledge_id}`}
              className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-border bg-surface px-3.5 py-1.5 text-xs font-medium text-ink-secondary hover:border-border-strong hover:text-ink transition-colors"
            >
              Inspect Trigger Record
            </Link>
            {discovery.source_reference.url && (
              <a
                href={discovery.source_reference.url}
                target="_blank"
                rel="noreferrer noopener"
                className="inline-flex items-center gap-1 px-1 text-xs font-medium text-accent hover:underline"
              >
                Original source
                <ExternalLink className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              </a>
            )}
          </div>

          <div className="flex items-center gap-2">
            {canConfirm && (
              <Button
                variant="primary"
                size="sm"
                loading={feedbackMutation.isPending}
                onClick={() => feedbackMutation.mutate({ nextStatus: 'confirmed_useful' })}
                iconLeft={<Check className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />}
              >
                Confirm Useful
              </Button>
            )}
            {canDismiss && (
              <Button
                variant="secondary"
                size="sm"
                disabled={feedbackMutation.isPending}
                onClick={() => setDismissOpen(true)}
                iconLeft={<X className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />}
              >
                Dismiss
              </Button>
            )}
          </div>
        </div>
      </header>

      {feedbackError !== null && (
        <ErrorPanel error={feedbackError} title="Feedback update failed" />
      )}

      {/* Side-by-Side Trigger vs Historical Record Comparison */}
      <section
        aria-label="Trigger and historical record comparison"
        className="grid grid-cols-1 gap-5 lg:grid-cols-2"
      >
        <div className="card-surface rounded-xl p-5 sm:p-6 space-y-3.5">
          <div className="flex items-center justify-between gap-2 border-b border-border pb-3">
            <h2 className="text-xs font-semibold text-ink-secondary">Current Trigger Context</h2>
            {discovery.trigger.project && (
              <span className="rounded-md border border-border bg-canvas px-2.5 py-0.5 text-xs font-medium text-ink">
                {discovery.trigger.project}
              </span>
            )}
          </div>
          <h3 className="editorial-heading text-lg font-semibold text-ink">
            {discovery.trigger.title}
          </h3>
          {discovery.trigger.event_date && (
            <p className="text-xs tabular-nums text-ink-muted">
              Event date: {formatEventDate(discovery.trigger.event_date)}
            </p>
          )}
          <div className="rounded-xl border border-border bg-canvas p-4 text-sm leading-relaxed text-ink whitespace-pre-line">
            {discovery.trigger_content || discovery.trigger.snippet}
          </div>
        </div>

        <div className="card-surface rounded-xl p-5 sm:p-6 space-y-3.5">
          <div className="flex items-center justify-between gap-2 border-b border-border pb-3">
            <h2 className="text-xs font-semibold text-ink-secondary">Historical Record</h2>
            {discovery.historical_project && (
              <span className="rounded-md border border-accent-border bg-accent-soft px-2.5 py-0.5 text-xs font-medium text-accent">
                {discovery.historical_project}
              </span>
            )}
          </div>
          <h3 className="editorial-heading text-lg font-semibold text-ink">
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

      {/* Transparent "Why This Matched" Breakdown */}
      <section aria-label="Scoring breakdown" className="card-surface rounded-xl p-6 space-y-5">
        <SectionHeader
          title="Why This Matched"
          description={
            discovery.scoring.note ||
            'Scores are ranking indicators in [0, 1], not statistical probabilities.'
          }
        />

        <div className="grid grid-cols-1 gap-5 rounded-xl border border-border bg-canvas/70 p-4 sm:grid-cols-2">
          <ScoreBar label="Relevance score" score={discovery.relevance_score} variant="primary" />
          <ScoreBar
            label="Overlooked score"
            score={discovery.overlooked_score}
            variant="secondary"
          />
        </div>

        <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
          {(
            [
              [
                'Semantic similarity',
                discovery.score_components.semantic_similarity,
                discovery.scoring.weights?.semantic_similarity,
              ],
              [
                'Keyword score',
                discovery.score_components.keyword_score,
                discovery.scoring.weights?.keyword_score,
              ],
              [
                'Entity overlap',
                discovery.score_components.entity_overlap,
                discovery.scoring.weights?.entity_overlap,
              ],
              [
                'Relationship score',
                discovery.score_components.relationship_score,
                discovery.scoring.weights?.relationship_score,
              ],
            ] as const
          ).map(([label, value, weight]) => (
            <div key={label} className="rounded-xl border border-border bg-canvas p-4 space-y-1">
              <div className="text-xs font-medium text-ink-muted">{label}</div>
              <div className="text-2xl font-semibold tabular-nums text-ink">
                {formatScore(value)}
              </div>
              {weight !== undefined && (
                <div className="text-xs tabular-nums text-ink-muted">
                  Weight: {formatScore(weight)}
                </div>
              )}
            </div>
          ))}
        </div>

        <div className="space-y-2 border-t border-border pt-4">
          <h3 className="text-xs font-semibold text-ink-secondary">Discovery Reasons</h3>
          <ul className="list-disc space-y-1.5 pl-5 text-sm text-ink-secondary">
            {discovery.discovery_reason.map((reason, idx) => (
              <li key={`${reason}-${idx}`}>{reason}</li>
            ))}
          </ul>
        </div>

        {/* Technical Scoring Formulas tucked cleanly into Progressive Disclosure */}
        <TechnicalDetails summary="Scoring formulas & methodology">
          <div className="space-y-2.5 text-xs">
            <div>
              <span className="font-semibold text-ink">Relevance formula: </span>
              <code className="font-mono text-ink-secondary">{discovery.scoring.formula}</code>
            </div>
            <div>
              <span className="font-semibold text-ink">Overlooked formula: </span>
              <code className="font-mono text-ink-secondary">
                {discovery.scoring.overlooked_formula}
              </code>
            </div>
          </div>
        </TechnicalDetails>

        {discovery.feedback && (
          <div className="rounded-xl border border-border bg-canvas px-4 py-3 text-xs text-ink-secondary">
            <span className="font-semibold text-ink">Recorded feedback:</span> {discovery.feedback}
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
          <label htmlFor="detail-dismiss-note" className="block text-xs font-medium text-ink">
            Optional feedback note
          </label>
          <textarea
            id="detail-dismiss-note"
            rows={3}
            value={dismissNote}
            onChange={(e) => setDismissNote(e.target.value)}
            className="echo-input mt-1.5 text-xs"
          />
        </div>
      </ConfirmDialog>
    </div>
  );
}
