import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowUpRight,
  Calendar,
  Clock,
  Clock3,
  FileText,
  GitBranch,
  Scale,
} from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router';
import { EmptyState } from '../components/EmptyState';
import { ErrorPanel } from '../components/ErrorPanel';
import { CardSkeleton } from '../components/LoadingSkeleton';
import { StatusBadge } from '../components/StatusBadge';
import { api } from '../services/api';
import { formatEventDate, formatLabel } from '../utils/format';

const EVENT_TYPE_OPTIONS = [
  'incident',
  'decision',
  'meeting_note',
  'report',
  'technical_discussion',
  'project_update',
  'email',
  'other',
];

const DECISION_STATUS_OPTIONS = ['current', 'superseded', 'contradicted', 'archived'];

export function TimelinePage() {
  const [activeTab, setActiveTab] = useState<'events' | 'decisions'>('events');

  // Filters
  const [projectId, setProjectId] = useState('');
  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');
  const [eventType, setEventType] = useState('');
  const [decisionStatus, setDecisionStatus] = useState('');

  const projectsQuery = useQuery({
    queryKey: ['projects'],
    queryFn: ({ signal }) => api.getProjects(signal),
  });

  const timelineQuery = useQuery({
    queryKey: ['timeline', projectId, fromDate, toDate, eventType],
    enabled: activeTab === 'events',
    queryFn: ({ signal }) =>
      api.getTimeline(
        {
          project_id: projectId || undefined,
          from: fromDate || undefined,
          to: toDate || undefined,
          event_type: eventType || undefined,
          limit: 50,
        },
        signal,
      ),
  });

  const decisionsQuery = useQuery({
    queryKey: ['decisions', projectId, decisionStatus],
    enabled: activeTab === 'decisions',
    queryFn: ({ signal }) =>
      api.getDecisions(
        {
          project_id: projectId || undefined,
          status: decisionStatus || undefined,
          limit: 50,
        },
        signal,
      ),
  });

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-border pb-5">
        <div>
          <p className="text-[11px] font-medium tracking-wider text-ink-muted uppercase">
            Institutional Chronology
          </p>
          <h1 className="editorial-heading mt-1 text-2xl sm:text-3xl font-semibold text-ink">
            Timeline &amp; Decisions
          </h1>
          <p className="mt-1 text-sm text-ink-secondary">
            Chronological history preserving supersessions, contradictions, and original event dates distinct from ingestion timestamps.
          </p>
        </div>

        <div
          role="tablist"
          aria-label="Timeline views"
          className="inline-flex rounded border border-border bg-surface-recessed p-1"
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'events'}
            onClick={() => setActiveTab('events')}
            className={`inline-flex items-center gap-1.5 rounded-sm px-3 py-1.5 text-xs font-medium ${
              activeTab === 'events'
                ? 'bg-surface text-ink shadow-xs'
                : 'text-ink-secondary hover:text-ink'
            }`}
          >
            <Clock3 className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
            Events Timeline
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'decisions'}
            onClick={() => setActiveTab('decisions')}
            className={`inline-flex items-center gap-1.5 rounded-sm px-3 py-1.5 text-xs font-medium ${
              activeTab === 'decisions'
                ? 'bg-surface text-ink shadow-xs'
                : 'text-ink-secondary hover:text-ink'
            }`}
          >
            <Scale className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
            Decisions Ledger
          </button>
        </div>
      </div>

      {/* Filters */}
      <section aria-label="Timeline filters" className="card-surface rounded-md p-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <label
              htmlFor="tl-project"
              className="block text-[11px] font-medium text-ink-muted uppercase tracking-wide"
            >
              Project
            </label>
            <select
              id="tl-project"
              value={projectId}
              onChange={(e) => setProjectId(e.target.value)}
              className="mt-1 block w-full rounded border border-border-strong bg-surface px-2.5 py-1.5 text-xs text-ink"
            >
              <option value="">All projects</option>
              {projectsQuery.data?.items.map((proj) => (
                <option key={proj.id} value={proj.id}>
                  {proj.name}
                </option>
              ))}
            </select>
          </div>

          {activeTab === 'events' ? (
            <>
              <div>
                <label
                  htmlFor="tl-event-type"
                  className="block text-[11px] font-medium text-ink-muted uppercase tracking-wide"
                >
                  Event type
                </label>
                <select
                  id="tl-event-type"
                  value={eventType}
                  onChange={(e) => setEventType(e.target.value)}
                  className="mt-1 block w-full rounded border border-border-strong bg-surface px-2.5 py-1.5 text-xs text-ink"
                >
                  <option value="">All event types</option>
                  {EVENT_TYPE_OPTIONS.map((type) => (
                    <option key={type} value={type}>
                      {formatLabel(type)}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label
                  htmlFor="tl-from"
                  className="block text-[11px] font-medium text-ink-muted uppercase tracking-wide"
                >
                  From date
                </label>
                <input
                  id="tl-from"
                  type="date"
                  value={fromDate}
                  onChange={(e) => setFromDate(e.target.value)}
                  className="mt-1 block w-full rounded border border-border-strong bg-surface px-2.5 py-1.5 text-xs text-ink tabular-nums"
                />
              </div>
              <div>
                <label
                  htmlFor="tl-to"
                  className="block text-[11px] font-medium text-ink-muted uppercase tracking-wide"
                >
                  To date
                </label>
                <input
                  id="tl-to"
                  type="date"
                  value={toDate}
                  onChange={(e) => setToDate(e.target.value)}
                  className="mt-1 block w-full rounded border border-border-strong bg-surface px-2.5 py-1.5 text-xs text-ink tabular-nums"
                />
              </div>
            </>
          ) : (
            <div>
              <label
                htmlFor="tl-decision-status"
                className="block text-[11px] font-medium text-ink-muted uppercase tracking-wide"
              >
                Decision status
              </label>
              <select
                id="tl-decision-status"
                value={decisionStatus}
                onChange={(e) => setDecisionStatus(e.target.value)}
                className="mt-1 block w-full rounded border border-border-strong bg-surface px-2.5 py-1.5 text-xs text-ink"
              >
                <option value="">All statuses</option>
                {DECISION_STATUS_OPTIONS.map((s) => (
                  <option key={s} value={s}>
                    {formatLabel(s)}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
      </section>

      {/* Tab Content */}
      {activeTab === 'events' ? (
        timelineQuery.isPending ? (
          <CardSkeleton count={4} />
        ) : timelineQuery.isError ? (
          <ErrorPanel
            error={timelineQuery.error}
            title="Unable to load timeline events"
            onRetry={() => void timelineQuery.refetch()}
          />
        ) : (timelineQuery.data?.items.length ?? 0) === 0 ? (
          <EmptyState
            icon={<Clock3 className="h-5 w-5" strokeWidth={1.5} aria-hidden="true" />}
            title="No timeline events found"
            description="Adjust project, event type, or date filters to view chronological organizational events."
          />
        ) : (
          <ol className="relative space-y-4 border-l border-border-strong pl-6 ml-2">
            {timelineQuery.data?.items.map((item) => (
              <li key={item.event_id} className="relative">
                <span
                  aria-hidden="true"
                  className="absolute -left-[29px] top-5 h-2.5 w-2.5 rounded-full border-2 border-accent bg-surface"
                />
                <article className="card-surface rounded-md p-5 space-y-3">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge status={item.event_type} tone="slate" />
                        <StatusBadge status={item.status} />
                        {item.project && (
                          <span className="text-xs font-medium text-ink-secondary">
                            {item.project}
                          </span>
                        )}
                      </div>
                      <h2 className="editorial-heading text-base font-semibold text-ink">
                        {item.knowledge_id ? (
                          <Link
                            to={`/evidence/${item.knowledge_id}`}
                            className="hover:text-accent"
                          >
                            {item.title}
                          </Link>
                        ) : (
                          item.title
                        )}
                      </h2>
                    </div>

                    <div className="flex flex-col items-end gap-1 text-xs tabular-nums text-ink-muted">
                      <span className="inline-flex items-center gap-1 font-medium text-ink">
                        <Calendar className="h-3.5 w-3.5 text-accent" strokeWidth={1.5} aria-hidden="true" />
                        Event: {formatEventDate(item.event_date)}
                      </span>
                      <span className="inline-flex items-center gap-1 text-[11px]">
                        <Clock className="h-3 w-3" strokeWidth={1.5} aria-hidden="true" />
                        Recorded: {formatEventDate(item.created_at)}
                      </span>
                    </div>
                  </div>

                  {/* Relationship / supersession / contradiction banner */}
                  {item.relationship && (
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-border bg-surface-recessed px-3.5 py-2 text-xs">
                      <div className="flex flex-wrap items-center gap-2">
                        <GitBranch className="h-3.5 w-3.5 text-ink-muted" strokeWidth={1.5} aria-hidden="true" />
                        <StatusBadge status={item.relationship.relationship_type} />
                        {item.relationship.rationale && (
                          <span className="text-ink-secondary">
                            {item.relationship.rationale}
                          </span>
                        )}
                        {item.relationship.requires_human_review && (
                          <span className="inline-flex items-center gap-1 text-[11px] font-medium text-ochre-text">
                            <AlertTriangle className="h-3 w-3" strokeWidth={1.5} aria-hidden="true" />
                            Requires human review
                          </span>
                        )}
                      </div>
                      <Link
                        to={`/evidence/${item.relationship.related_knowledge_id}`}
                        className="font-medium text-accent hover:underline"
                      >
                        View linked record
                      </Link>
                    </div>
                  )}

                  {/* Footer links */}
                  <div className="flex flex-wrap items-center gap-4 pt-1 text-xs">
                    {item.knowledge_id && (
                      <Link
                        to={`/evidence/${item.knowledge_id}`}
                        className="inline-flex items-center gap-1 font-medium text-accent hover:underline"
                      >
                        Inspect evidence
                        <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
                      </Link>
                    )}
                    {item.source_document_id && (
                      <span className="inline-flex items-center gap-1 font-mono text-[11px] text-ink-muted">
                        <FileText className="h-3 w-3" strokeWidth={1.5} aria-hidden="true" />
                        Doc {item.source_document_id.slice(0, 8)}
                      </span>
                    )}
                  </div>
                </article>
              </li>
            ))}
          </ol>
        )
      ) : decisionsQuery.isPending ? (
        <CardSkeleton count={3} />
      ) : decisionsQuery.isError ? (
        <ErrorPanel
          error={decisionsQuery.error}
          title="Unable to load decisions ledger"
          onRetry={() => void decisionsQuery.refetch()}
        />
      ) : (decisionsQuery.data?.items.length ?? 0) === 0 ? (
        <EmptyState
          icon={<Scale className="h-5 w-5" strokeWidth={1.5} aria-hidden="true" />}
          title="No recorded decisions found"
          description="No architectural or operational decisions match your selected project and status."
        />
      ) : (
        <div className="space-y-3">
          {decisionsQuery.data?.items.map((decision) => (
            <Link
              key={decision.decision_id}
              to={`/decisions/${decision.decision_id}`}
              className="card-surface-interactive block rounded-md p-5 space-y-2.5"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge status={decision.status} />
                    {decision.project && (
                      <span className="text-xs font-medium text-ink-secondary">
                        {decision.project}
                      </span>
                    )}
                    {decision.supersedes_id && (
                      <StatusBadge status="supersedes" label="Supersedes earlier decision" />
                    )}
                  </div>
                  <h2 className="editorial-heading text-base font-semibold text-ink">
                    {decision.title}
                  </h2>
                </div>
                <span className="text-xs tabular-nums text-ink-muted">
                  {formatEventDate(decision.decision_date)}
                </span>
              </div>

              <p className="text-sm leading-relaxed text-ink-secondary line-clamp-2">
                {decision.statement}
              </p>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs text-ink-muted">
                <span>Owner: {decision.owner?.name || 'Unassigned'}</span>
                <span className="inline-flex items-center gap-1 font-medium text-accent">
                  Inspect decision &amp; lineage
                  <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
                </span>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
