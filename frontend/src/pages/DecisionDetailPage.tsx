import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  Calendar,
  FileText,
  User,
} from 'lucide-react';
import { Link, useParams } from 'react-router';
import { ErrorPanel } from '../components/ErrorPanel';
import { EvidenceQuote } from '../components/EvidenceQuote';
import { CardSkeleton } from '../components/LoadingSkeleton';
import { StatusBadge } from '../components/StatusBadge';
import { api } from '../services/api';
import { formatEventDate } from '../utils/format';

export function DecisionDetailPage() {
  const { decisionId = '' } = useParams<{ decisionId: string }>();

  const decisionQuery = useQuery({
    queryKey: ['decision', decisionId],
    enabled: Boolean(decisionId),
    queryFn: ({ signal }) => api.getDecision(decisionId, signal),
  });

  if (decisionQuery.isPending) {
    return <CardSkeleton count={3} />;
  }

  if (decisionQuery.isError) {
    return (
      <div className="space-y-4">
        <Link
          to="/timeline"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-secondary hover:text-accent"
        >
          <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
          Back to Timeline &amp; Decisions
        </Link>
        <ErrorPanel
          error={decisionQuery.error}
          title="Unable to load decision record"
          onRetry={() => void decisionQuery.refetch()}
        />
      </div>
    );
  }

  const decision = decisionQuery.data;
  if (!decision) return null;

  return (
    <div className="space-y-6">
      <div>
        <Link
          to="/timeline"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-secondary hover:text-accent"
        >
          <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
          Back to Timeline &amp; Decisions
        </Link>
      </div>

      {/* Main Decision Record */}
      <article className="card-surface rounded-md p-6 space-y-5">
        <div className="space-y-2 border-b border-border pb-4">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={decision.status} />
            {decision.project && (
              <span className="text-xs font-medium text-ink-secondary">{decision.project}</span>
            )}
          </div>
          <h1 className="editorial-heading text-2xl sm:text-3xl font-semibold text-ink">
            {decision.title}
          </h1>
          <div className="flex flex-wrap items-center gap-4 text-xs text-ink-muted">
            <span className="inline-flex items-center gap-1 tabular-nums">
              <Calendar className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
              Decision date: {formatEventDate(decision.decision_date)}
            </span>
            <span className="inline-flex items-center gap-1">
              <User className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
              Owner: {decision.owner?.name || 'Unassigned'}
            </span>
            {decision.knowledge_id && (
              <Link
                to={`/evidence/${decision.knowledge_id}`}
                className="inline-flex items-center gap-1 font-medium text-accent hover:underline"
              >
                <FileText className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
                Open source record
              </Link>
            )}
          </div>
        </div>

        <div className="space-y-4">
          <div>
            <h2 className="text-[11px] font-semibold tracking-wider text-ink-muted uppercase">
              Decision Statement
            </h2>
            <p className="evidence-serif mt-1.5 text-base leading-relaxed text-ink">
              {decision.statement}
            </p>
          </div>

          {decision.rationale && (
            <div className="rounded border border-border bg-canvas p-4">
              <h2 className="text-[11px] font-semibold tracking-wider text-ink-muted uppercase">
                Rationale
              </h2>
              <p className="mt-1.5 text-sm leading-relaxed text-ink-secondary">
                {decision.rationale}
              </p>
            </div>
          )}
        </div>
      </article>

      {/* Lineage: Previous & Superseding Decisions */}
      {(decision.previous_decision || decision.superseding_decision) && (
        <section aria-label="Decision lineage" className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {decision.previous_decision && (
            <Link
              to={`/decisions/${decision.previous_decision.decision_id}`}
              className="card-surface-interactive rounded-md p-5 space-y-2"
            >
              <div className="flex items-center justify-between text-[11px] font-medium text-ink-muted uppercase tracking-wider">
                <span>Supersedes Previous Decision</span>
                <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
              </div>
              <h3 className="editorial-heading text-base font-semibold text-ink">
                {decision.previous_decision.title}
              </h3>
              <p className="text-xs text-ink-secondary line-clamp-2">
                {decision.previous_decision.statement}
              </p>
              <div className="flex items-center gap-2 pt-1">
                <StatusBadge status={decision.previous_decision.status} />
                <span className="text-xs tabular-nums text-ink-muted">
                  {formatEventDate(decision.previous_decision.decision_date)}
                </span>
              </div>
            </Link>
          )}

          {decision.superseding_decision && (
            <Link
              to={`/decisions/${decision.superseding_decision.decision_id}`}
              className="card-surface-interactive rounded-md p-5 space-y-2 border-l-[3px] border-l-ochre-text"
            >
              <div className="flex items-center justify-between text-[11px] font-medium text-ochre-text uppercase tracking-wider">
                <span>Superseded By Newer Decision</span>
                <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
              </div>
              <h3 className="editorial-heading text-base font-semibold text-ink">
                {decision.superseding_decision.title}
              </h3>
              <p className="text-xs text-ink-secondary line-clamp-2">
                {decision.superseding_decision.statement}
              </p>
              <div className="flex items-center gap-2 pt-1">
                <StatusBadge status={decision.superseding_decision.status} />
                <span className="text-xs tabular-nums text-ink-muted">
                  {formatEventDate(decision.superseding_decision.decision_date)}
                </span>
              </div>
            </Link>
          )}
        </section>
      )}

      {/* Conflicts */}
      {decision.conflicts.length > 0 && (
        <section aria-label="Detected conflicts" className="card-surface rounded-md p-5 space-y-3">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 text-crimson-text" strokeWidth={1.5} aria-hidden="true" />
            <h2 className="editorial-heading text-base font-semibold text-ink">
              Conflicts &amp; Contradictions ({decision.conflicts.length})
            </h2>
          </div>

          <div className="space-y-3">
            {decision.conflicts.map((conflict, idx) => (
              <div
                key={`${conflict.other_decision_id}-${idx}`}
                className="rounded border border-crimson-border bg-crimson-bg/40 p-4 space-y-2"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge status={conflict.relationship_type} />
                    {conflict.requires_human_review && (
                      <StatusBadge
                        status="review"
                        label="Requires human review"
                        tone="ochre"
                      />
                    )}
                  </div>
                  <Link
                    to={`/decisions/${conflict.other_decision_id}`}
                    className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
                  >
                    Compare decision
                    <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
                  </Link>
                </div>
                <h3 className="text-sm font-semibold text-ink">{conflict.other_title}</h3>
                {conflict.explanation && (
                  <p className="text-xs leading-relaxed text-ink-secondary">
                    {conflict.explanation}
                  </p>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Supporting Evidence Citations */}
      <section aria-label="Supporting evidence" className="card-surface rounded-md p-5 space-y-4">
        <h2 className="editorial-heading text-base font-semibold text-ink">
          Supporting Evidence ({decision.evidence.length})
        </h2>
        {decision.evidence.length === 0 ? (
          <p className="text-xs text-ink-muted">
            No supporting evidence citations are linked to this decision.
          </p>
        ) : (
          <div className="space-y-3">
            {decision.evidence.map((ev, idx) => (
              <div key={`${ev.knowledge_id}-${idx}`} className="space-y-1.5">
                <EvidenceQuote quote={ev.snippet} title={ev.title} />
                <div className="flex justify-end">
                  <Link
                    to={`/evidence/${ev.knowledge_id}`}
                    className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
                  >
                    Inspect full source passage
                    <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
                  </Link>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
