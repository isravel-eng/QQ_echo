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
import { FilterToolbar, SegmentedControl } from '../components/ui/FilterToolbar';
import { PageHeader } from '../components/ui/PageHeader';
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
      <PageHeader
        eyebrow="Institutional Chronology"
        title="Timeline & Decisions"
        description="Chronological history preserving supersessions, contradictions, and original event dates distinct from ingestion timestamps."
        actions={
          <SegmentedControl
            label="Timeline views"
            value={activeTab}
            onChange={setActiveTab}
            options={[
              {
                value: 'events',
                label: 'Events Timeline',
                icon: <Clock3 className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />,
              },
              {
                value: 'decisions',
                label: 'Decisions Ledger',
                icon: <Scale className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />,
              },
            ]}
          />
        }
      />

      {/* Filters */}
      <FilterToolbar label="Timeline filters">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <label htmlFor="tl-project" className="block text-xs font-medium text-ink-secondary">
              Project
            </label>
            <select
              id="tl-project"
              value={projectId}
              onChange={(e) => setProjectId(e.target.value)}
              className="echo-control-compact mt-1"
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
                  className="block text-xs font-medium text-ink-secondary"
                >
                  Event type
                </label>
                <select
                  id="tl-event-type"
                  value={eventType}
                  onChange={(e) => setEventType(e.target.value)}
                  className="echo-control-compact mt-1"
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
                <label htmlFor="tl-from" className="block text-xs font-medium text-ink-secondary">
                  From date
                </label>
                <input
                  id="tl-from"
                  type="date"
                  value={fromDate}
                  onChange={(e) => setFromDate(e.target.value)}
                  className="echo-control-compact mt-1 tabular-nums"
                />
              </div>
              <div>
                <label htmlFor="tl-to" className="block text-xs font-medium text-ink-secondary">
                  To date
                </label>
                <input
                  id="tl-to"
                  type="date"
                  value={toDate}
                  onChange={(e) => setToDate(e.target.value)}
                  className="echo-control-compact mt-1 tabular-nums"
                />
              </div>
            </>
          ) : (
            <div>
              <label
                htmlFor="tl-decision-status"
                className="block text-xs font-medium text-ink-secondary"
              >
                Decision status
              </label>
              <select
                id="tl-decision-status"
                value={decisionStatus}
                onChange={(e) => setDecisionStatus(e.target.value)}
                className="echo-control-compact mt-1"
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
      </FilterToolbar>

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
            icon={<Clock3 className="h-5 w-5 text-accent" strokeWidth={1.75} aria-hidden="true" />}
            title="No timeline events found"
            description="Adjust project, event type, or date filters to view chronological organizational events."
          />
        ) : (
          <ol className="relative space-y-4 border-l-2 border-border pl-6 ml-2.5">
            {timelineQuery.data?.items.map((item) => (
              <li key={item.event_id} className="relative">
                <span
                  aria-hidden="true"
                  className="absolute -left-[31px] top-6 h-3 w-3 rounded-full border-2 border-accent bg-surface ring-4 ring-canvas"
                />
                <article className="card-surface rounded-xl p-5 sm:p-6 space-y-3.5">
                  <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                    <div className="space-y-1.5 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge status={item.event_type} tone="slate" />
                        <StatusBadge status={item.status} showDot />
                        {item.project && (
                          <span className="rounded-md border border-border bg-canvas px-2 py-0.5 text-xs font-medium text-ink-secondary">
                            {item.project}
                          </span>
                        )}
                      </div>
                      <h2 className="editorial-heading text-lg font-semibold text-ink">
                        {item.knowledge_id ? (
                          <Link
                            to={`/evidence/${item.knowledge_id}`}
                            className="hover:text-accent transition-colors"
                          >
                            {item.title}
                          </Link>
                        ) : (
                          item.title
                        )}
                      </h2>
                    </div>

                    <div className="flex flex-row sm:flex-col items-start sm:items-end gap-3 sm:gap-1 text-xs tabular-nums shrink-0">
                      <span className="inline-flex items-center gap-1.5 font-semibold text-ink">
                        <Calendar className="h-3.5 w-3.5 text-accent" strokeWidth={1.75} aria-hidden="true" />
                        Event: {formatEventDate(item.event_date)}
                      </span>
                      <span className="inline-flex items-center gap-1.5 text-ink-muted">
                        <Clock className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                        Recorded: {formatEventDate(item.created_at)}
                      </span>
                    </div>
                  </div>

                  {/* Relationship / supersession / contradiction banner */}
                  {item.relationship && (
                    <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-xl border border-border bg-canvas px-4 py-2.5 text-xs">
                      <div className="flex flex-wrap items-center gap-2">
                        <GitBranch className="h-3.5 w-3.5 text-ink-muted" strokeWidth={1.75} aria-hidden="true" />
                        <StatusBadge status={item.relationship.relationship_type} />
                        {item.relationship.rationale && (
                          <span className="text-ink-secondary">
                            {item.relationship.rationale}
                          </span>
                        )}
                        {item.relationship.requires_human_review && (
                          <span className="inline-flex items-center gap-1 font-medium text-ochre-text">
                            <AlertTriangle className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                            Requires human review
                          </span>
                        )}
                      </div>
                      <Link
                        to={`/evidence/${item.relationship.related_knowledge_id}`}
                        className="font-semibold text-accent hover:underline"
                      >
                        View linked record
                      </Link>
                    </div>
                  )}

                  {/* Footer links */}
                  <div className="flex flex-wrap items-center gap-4 border-t border-border/80 pt-3 text-xs">
                    {item.knowledge_id && (
                      <Link
                        to={`/evidence/${item.knowledge_id}`}
                        className="inline-flex items-center gap-1 font-semibold text-accent hover:underline"
                      >
                        Inspect evidence
                        <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                      </Link>
                    )}
                    {item.source_document_id && (
                      <span className="inline-flex items-center gap-1 font-mono text-[11px] text-ink-muted">
                        <FileText className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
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
          icon={<Scale className="h-5 w-5 text-accent" strokeWidth={1.75} aria-hidden="true" />}
          title="No recorded decisions found"
          description="No architectural or operational decisions match your selected project and status."
        />
      ) : (
        <div className="space-y-3.5">
          {decisionsQuery.data?.items.map((decision) => (
            <Link
              key={decision.decision_id}
              to={`/decisions/${decision.decision_id}`}
              className="card-surface-interactive group block rounded-xl p-5 sm:p-6 space-y-3"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1.5 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge status={decision.status} showDot />
                    {decision.project && (
                      <span className="rounded-md border border-border bg-canvas px-2 py-0.5 text-xs font-medium text-ink-secondary">
                        {decision.project}
                      </span>
                    )}
                    {decision.supersedes_id && (
                      <StatusBadge status="supersedes" label="Supersedes earlier decision" />
                    )}
                  </div>
                  <h2 className="editorial-heading text-lg font-semibold text-ink group-hover:text-accent transition-colors">
                    {decision.title}
                  </h2>
                </div>
                <span className="text-xs font-medium tabular-nums text-ink-muted shrink-0">
                  {formatEventDate(decision.decision_date)}
                </span>
              </div>

              <p className="text-sm leading-relaxed text-ink-secondary line-clamp-2">
                {decision.statement}
              </p>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/80 pt-3 text-xs text-ink-muted">
                <span>Owner: {decision.owner?.name || 'Unassigned'}</span>
                <span className="inline-flex items-center gap-1 font-semibold text-accent">
                  Inspect decision &amp; lineage
                  <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                </span>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
