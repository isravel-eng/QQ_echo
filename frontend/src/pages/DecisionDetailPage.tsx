import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  Calendar,
  FileText,
  GitBranch,
  User,
} from 'lucide-react';
import { Link, useParams } from 'react-router';
import { ErrorPanel } from '../components/ErrorPanel';
import { EvidenceQuote } from '../components/EvidenceQuote';
import { CardSkeleton } from '../components/LoadingSkeleton';
import { StatusBadge } from '../components/StatusBadge';
import { SectionHeader } from '../components/ui/SectionHeader';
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
          <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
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
          className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-secondary hover:text-accent transition-colors"
        >
          <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
          Back to Timeline &amp; Decisions
        </Link>
      </div>

      {/* Main Decision Record */}
      <article className="card-surface rounded-xl overflow-hidden">
        <div className="border-b border-border bg-canvas/70 p-6 space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={decision.status} showDot />
            {decision.project && (
              <span className="rounded-md border border-accent-border bg-accent-soft px-2.5 py-0.5 text-xs font-medium text-accent">
                {decision.project}
              </span>
            )}
          </div>
          <h1 className="editorial-heading text-[26px] sm:text-[30px] font-semibold leading-tight text-ink">
            {decision.title}
          </h1>
          <div className="flex flex-wrap items-center gap-5 pt-1 text-xs text-ink-muted">
            <span className="inline-flex items-center gap-1.5 tabular-nums">
              <Calendar className="h-3.5 w-3.5 text-accent" strokeWidth={1.75} aria-hidden="true" />
              Decision date: {formatEventDate(decision.decision_date)}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <User className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              Owner: {decision.owner?.name || 'Unassigned'}
            </span>
            {decision.knowledge_id && (
              <Link
                to={`/evidence/${decision.knowledge_id}`}
                className="inline-flex items-center gap-1.5 font-semibold text-accent hover:underline"
              >
                <FileText className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                Open source record
              </Link>
            )}
          </div>
        </div>

        <div className="p-6 space-y-5">
          <div className="space-y-2">
            <h2 className="text-xs font-semibold text-ink-secondary">Decision Statement</h2>
            <p className="evidence-serif text-lg leading-relaxed text-ink">{decision.statement}</p>
          </div>

          {decision.rationale && (
            <div className="rounded-xl border border-border bg-canvas p-5 space-y-1.5">
              <h2 className="text-xs font-semibold text-ink-secondary">Rationale</h2>
              <p className="text-sm leading-relaxed text-ink-secondary">{decision.rationale}</p>
            </div>
          )}
        </div>
      </article>

      {/* Visual Decision Lineage Chain (only real API-returned predecessors/successors) */}
      {(decision.previous_decision || decision.superseding_decision) && (
        <section aria-label="Decision lineage" className="card-surface rounded-xl p-6 space-y-4">
          <SectionHeader
            icon={<GitBranch className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />}
            title="Decision Lineage"
            description="Verified supersession chain recorded in organizational memory."
          />

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {decision.previous_decision && (
              <Link
                to={`/decisions/${decision.previous_decision.decision_id}`}
                className="card-surface-interactive rounded-xl p-5 space-y-2.5"
              >
                <div className="flex items-center justify-between text-xs font-semibold text-ink-muted">
                  <span>Supersedes Previous Decision</span>
                  <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                </div>
                <h3 className="editorial-heading text-base font-semibold text-ink">
                  {decision.previous_decision.title}
                </h3>
                <p className="text-xs leading-relaxed text-ink-secondary line-clamp-2">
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
                className="card-surface-interactive rounded-xl p-5 space-y-2.5 border-l-4 border-l-ochre-text"
              >
                <div className="flex items-center justify-between text-xs font-semibold text-ochre-text">
                  <span>Superseded By Newer Decision</span>
                  <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                </div>
                <h3 className="editorial-heading text-base font-semibold text-ink">
                  {decision.superseding_decision.title}
                </h3>
                <p className="text-xs leading-relaxed text-ink-secondary line-clamp-2">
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
          </div>
        </section>
      )}

      {/* Conflicts & Contradictions */}
      {decision.conflicts.length > 0 && (
        <section aria-label="Detected conflicts" className="card-surface rounded-xl p-6 space-y-4">
          <SectionHeader
            icon={<AlertTriangle className="h-4 w-4 text-crimson-text" strokeWidth={1.75} aria-hidden="true" />}
            title={`Conflicts & Contradictions (${decision.conflicts.length})`}
            description="Potentially conflicting decisions flagged for engineering review."
          />

          <div className="space-y-3">
            {decision.conflicts.map((conflict, idx) => (
              <div
                key={`${conflict.other_decision_id}-${idx}`}
                className="rounded-xl border border-crimson-border bg-crimson-bg/40 p-4 sm:p-5 space-y-2.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge status={conflict.relationship_type} showDot />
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
                    className="inline-flex items-center gap-1 text-xs font-semibold text-accent hover:underline"
                  >
                    Compare decision
                    <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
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
      <section aria-label="Supporting evidence" className="card-surface rounded-xl p-6 space-y-4">
        <SectionHeader title={`Supporting Evidence (${decision.evidence.length})`} />
        {decision.evidence.length === 0 ? (
          <p className="text-xs text-ink-muted">
            No supporting evidence citations are linked to this decision.
          </p>
        ) : (
          <div className="space-y-4">
            {decision.evidence.map((ev, idx) => (
              <div key={`${ev.knowledge_id}-${idx}`} className="space-y-2">
                <EvidenceQuote quote={ev.snippet} title={ev.title} />
                <div className="flex justify-end">
                  <Link
                    to={`/evidence/${ev.knowledge_id}`}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-accent hover:underline"
                  >
                    Inspect full source passage
                    <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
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
