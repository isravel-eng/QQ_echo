import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowUpRight,
  BookOpen,
  FileText,
  PlugZap,
  RefreshCw,
  Sparkles,
} from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router';
import { EmptyState } from '../components/EmptyState';
import { ErrorPanel } from '../components/ErrorPanel';
import { CardSkeleton, StatGridSkeleton } from '../components/LoadingSkeleton';
import { StatusBadge } from '../components/StatusBadge';
import { api } from '../services/api';
import type { DashboardActivityItem, SourceType } from '../types/api';
import { formatLabel, formatScore, formatSourcePlatform, formatTimestamp } from '../utils/format';

const SOURCE_OPTIONS: SourceType[] = [
  'gmail',
  'outlook',
  'teams',
  'drive',
  'onedrive',
  'sharepoint',
  'upload',
  'manual',
  'webhook',
];

function resolveActivityLink(item: DashboardActivityItem): string | null {
  switch (item.resource_type) {
    case 'discovery':
      return `/discoveries/${item.resource_id}`;
    case 'knowledge':
      return `/evidence/${item.resource_id}`;
    case 'decision':
      return `/decisions/${item.resource_id}`;
    case 'document':
    case 'job':
      return '/documents';
    default:
      return null;
  }
}

export function DashboardPage() {
  const [projectId, setProjectId] = useState('');
  const [sourceType, setSourceType] = useState<SourceType | ''>('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');

  const projectsQuery = useQuery({
    queryKey: ['projects'],
    queryFn: ({ signal }) => api.getProjects(signal),
  });

  const summaryQuery = useQuery({
    queryKey: ['dashboard-summary', projectId, sourceType, dateFrom, dateTo],
    queryFn: ({ signal }) =>
      api.getDashboardSummary(
        {
          project_id: projectId || undefined,
          source_type: sourceType || undefined,
          date_from: dateFrom || undefined,
          date_to: dateTo || undefined,
        },
        signal,
      ),
  });

  const summary = summaryQuery.data;
  const hasFilters = Boolean(projectId || sourceType || dateFrom || dateTo);

  const resetFilters = () => {
    setProjectId('');
    setSourceType('');
    setDateFrom('');
    setDateTo('');
  };

  return (
    <div className="space-y-8">
      {/* Page header */}
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-border pb-5">
        <div>
          <p className="text-[11px] font-medium tracking-wider text-ink-muted uppercase">
            Organizational Overview
          </p>
          <h1 className="editorial-heading mt-1 text-2xl sm:text-3xl font-semibold text-ink">
            Memory Dashboard
          </h1>
          <p className="mt-1 text-sm text-ink-secondary">
            Live summary of ingested records, indexed knowledge units, and overlooked historical discoveries.
          </p>
        </div>

        <div className="flex items-center gap-3">
          {summary?.generated_at && (
            <span className="text-xs tabular-nums text-ink-muted">
              Updated {formatTimestamp(summary.generated_at)}
            </span>
          )}
          <button
            type="button"
            onClick={() => void summaryQuery.refetch()}
            disabled={summaryQuery.isFetching}
            className="inline-flex items-center gap-1.5 rounded border border-border-strong bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:bg-surface-recessed disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${summaryQuery.isFetching ? 'animate-spin' : ''}`}
              strokeWidth={1.5}
              aria-hidden="true"
            />
            Refresh
          </button>
        </div>
      </div>

      {/* Filter bar */}
      <section aria-label="Dashboard filters" className="card-surface rounded-md p-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <div>
            <label htmlFor="dash-project" className="block text-[11px] font-medium text-ink-muted uppercase tracking-wide">
              Project
            </label>
            <select
              id="dash-project"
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

          <div>
            <label htmlFor="dash-source" className="block text-[11px] font-medium text-ink-muted uppercase tracking-wide">
              Source
            </label>
            <select
              id="dash-source"
              value={sourceType}
              onChange={(e) => setSourceType(e.target.value as SourceType | '')}
              className="mt-1 block w-full rounded border border-border-strong bg-surface px-2.5 py-1.5 text-xs text-ink"
            >
              <option value="">All sources</option>
              {SOURCE_OPTIONS.map((st) => (
                <option key={st} value={st}>
                  {formatSourcePlatform(st)}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="dash-from" className="block text-[11px] font-medium text-ink-muted uppercase tracking-wide">
              From date
            </label>
            <input
              id="dash-from"
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="mt-1 block w-full rounded border border-border-strong bg-surface px-2.5 py-1.5 text-xs text-ink tabular-nums"
            />
          </div>

          <div>
            <label htmlFor="dash-to" className="block text-[11px] font-medium text-ink-muted uppercase tracking-wide">
              To date
            </label>
            <input
              id="dash-to"
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="mt-1 block w-full rounded border border-border-strong bg-surface px-2.5 py-1.5 text-xs text-ink tabular-nums"
            />
          </div>

          <div className="flex items-end">
            {hasFilters ? (
              <button
                type="button"
                onClick={resetFilters}
                className="w-full rounded border border-border-strong bg-surface-recessed px-3 py-1.5 text-xs font-medium text-ink-secondary hover:text-ink"
              >
                Clear filters
              </button>
            ) : (
              <Link
                to="/ask"
                className="inline-flex w-full items-center justify-center gap-1.5 rounded bg-accent px-3 py-1.5 text-xs font-medium text-white hover:bg-accent-hover"
              >
                Ask Memory
                <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
              </Link>
            )}
          </div>
        </div>
      </section>

      {/* Main summary content */}
      {summaryQuery.isPending ? (
        <div className="space-y-6">
          <StatGridSkeleton count={4} />
          <CardSkeleton count={2} />
        </div>
      ) : summaryQuery.isError ? (
        <ErrorPanel
          error={summaryQuery.error}
          title="Could not load dashboard summary"
          onRetry={() => void summaryQuery.refetch()}
        />
      ) : summary ? (
        <div className="space-y-6">
          {/* 4 KPI Cards */}
          <section aria-label="Key metrics" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Link
              to="/documents"
              className="card-surface-interactive group rounded-md p-5 flex flex-col justify-between"
            >
              <div className="flex items-center justify-between text-xs text-ink-muted">
                <span className="font-medium uppercase tracking-wider">Documents Processed</span>
                <FileText className="h-4 w-4 text-ink-muted group-hover:text-accent" strokeWidth={1.5} aria-hidden="true" />
              </div>
              <div className="editorial-heading mt-3 text-3xl font-semibold tabular-nums text-ink">
                {summary.documents_processed.toLocaleString()}
              </div>
              <div className="mt-2 flex items-center gap-1 text-xs text-ink-secondary group-hover:text-accent">
                <span>View documents &amp; uploads</span>
                <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
              </div>
            </Link>

            <Link
              to="/ask"
              className="card-surface-interactive group rounded-md p-5 flex flex-col justify-between"
            >
              <div className="flex items-center justify-between text-xs text-ink-muted">
                <span className="font-medium uppercase tracking-wider">Knowledge Units</span>
                <BookOpen className="h-4 w-4 text-ink-muted group-hover:text-accent" strokeWidth={1.5} aria-hidden="true" />
              </div>
              <div className="editorial-heading mt-3 text-3xl font-semibold tabular-nums text-ink">
                {summary.knowledge_units.toLocaleString()}
              </div>
              <div className="mt-2 flex items-center gap-1 text-xs text-ink-secondary group-hover:text-accent">
                <span>Search organizational memory</span>
                <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
              </div>
            </Link>

            <Link
              to="/discoveries"
              className="card-surface-interactive group rounded-md p-5 flex flex-col justify-between border-l-[3px] border-l-accent"
            >
              <div className="flex items-center justify-between text-xs text-ink-muted">
                <span className="font-medium uppercase tracking-wider">Pending Discoveries</span>
                <Sparkles className="h-4 w-4 text-accent" strokeWidth={1.5} aria-hidden="true" />
              </div>
              <div className="editorial-heading mt-3 text-3xl font-semibold tabular-nums text-ink">
                {summary.discoveries_pending.toLocaleString()}
              </div>
              <div className="mt-2 flex items-center gap-1 text-xs font-medium text-accent">
                <span>Review overlooked knowledge</span>
                <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
              </div>
            </Link>

            <Link
              to="/sources"
              className="card-surface-interactive group rounded-md p-5 flex flex-col justify-between"
            >
              <div className="flex items-center justify-between text-xs text-ink-muted">
                <span className="font-medium uppercase tracking-wider">Active Sources</span>
                <PlugZap className="h-4 w-4 text-ink-muted group-hover:text-accent" strokeWidth={1.5} aria-hidden="true" />
              </div>
              <div className="editorial-heading mt-3 text-3xl font-semibold tabular-nums text-ink">
                {summary.active_sources.toLocaleString()}
              </div>
              <div className="mt-2 flex items-center gap-1 text-xs text-ink-secondary group-hover:text-accent">
                <span>Inspect connector status</span>
                <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
              </div>
            </Link>
          </section>

          {/* Ingestion Pipeline Status Strip */}
          <section aria-label="Ingestion pipeline status" className="card-surface rounded-md p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-xs font-semibold tracking-wider text-ink-muted uppercase">
                Ingestion Pipeline Status
              </h2>
              <Link to="/documents" className="text-xs font-medium text-accent hover:underline">
                View job history
              </Link>
            </div>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
              {(
                [
                  ['queued', summary.ingestion_status.queued],
                  ['processing', summary.ingestion_status.processing],
                  ['completed', summary.ingestion_status.completed],
                  ['failed', summary.ingestion_status.failed],
                  ['skipped', summary.ingestion_status.skipped],
                ] as const
              ).map(([status, count]) => (
                <div
                  key={status}
                  className="rounded border border-border bg-canvas px-3.5 py-2.5 flex items-center justify-between gap-2"
                >
                  <StatusBadge status={status} />
                  <span className="text-base font-semibold tabular-nums text-ink">{count}</span>
                </div>
              ))}
            </div>
          </section>

          {/* Anomaly Signal Panel (when present) */}
          {summary.anomalies.length > 0 && (
            <section
              aria-label="Project anomaly signals"
              className="card-surface rounded-md p-5 space-y-4 border-l-[3px] border-l-ochre-text"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="flex items-start gap-2.5">
                  <AlertTriangle
                    className="mt-0.5 h-4 w-4 shrink-0 text-ochre-text"
                    strokeWidth={1.5}
                    aria-hidden="true"
                  />
                  <div>
                    <h2 className="text-sm font-semibold text-ink">
                      Experimental Activity Signals
                    </h2>
                    <p className="text-xs text-ink-secondary">
                      Rules baseline / anomaly detector signal — indicates unusual project activity patterns, not a failure probability.
                    </p>
                  </div>
                </div>
                <StatusBadge status="warning" label="Baseline signal" tone="ochre" />
              </div>

              <div className="divide-y divide-border rounded border border-border bg-canvas">
                {summary.anomalies.map((anomaly, idx) => (
                  <div
                    key={`${anomaly.project_id}-${idx}`}
                    className="flex flex-wrap items-start justify-between gap-3 px-4 py-3"
                  >
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-medium text-ink">{anomaly.project}</span>
                        <StatusBadge status={anomaly.severity} />
                        <span className="font-mono text-[11px] text-ink-muted">
                          {anomaly.method} ({anomaly.model_version})
                        </span>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {anomaly.reason_codes.map((code) => (
                          <span
                            key={code}
                            className="rounded-sm border border-border bg-surface px-2 py-0.5 text-[11px] text-ink-secondary"
                          >
                            {formatLabel(code)}
                          </span>
                        ))}
                      </div>
                    </div>
                    <div className="text-right text-xs tabular-nums">
                      <div className="font-semibold text-ink">
                        Score: {formatScore(anomaly.anomaly_score)}
                      </div>
                      <div className="text-[11px] text-ink-muted">
                        {formatTimestamp(anomaly.created_at)}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* Recent Organizational Activity */}
          <section aria-label="Recent organizational activity" className="card-surface rounded-md">
            <div className="flex items-center justify-between border-b border-border px-5 py-4">
              <h2 className="editorial-heading text-base font-semibold text-ink">
                Recent Organizational Activity
              </h2>
              <Link to="/timeline" className="text-xs font-medium text-accent hover:underline">
                Full timeline
              </Link>
            </div>

            {summary.recent_activity.length === 0 ? (
              <div className="p-6">
                <EmptyState
                  title="No recent activity matches these filters"
                  description="Clear active filters or upload a new project record to populate organizational memory."
                  action={
                    hasFilters ? (
                      <button
                        type="button"
                        onClick={resetFilters}
                        className="rounded border border-border-strong bg-surface px-3.5 py-1.5 text-xs font-medium text-ink hover:bg-surface-recessed"
                      >
                        Reset filters
                      </button>
                    ) : (
                      <Link
                        to="/documents"
                        className="rounded bg-accent px-3.5 py-1.5 text-xs font-medium text-white hover:bg-accent-hover"
                      >
                        Upload a document
                      </Link>
                    )
                  }
                />
              </div>
            ) : (
              <ul className="divide-y divide-border">
                {summary.recent_activity.map((item, idx) => {
                  const href = resolveActivityLink(item);
                  return (
                    <li
                      key={`${item.resource_id}-${idx}`}
                      className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 hover:bg-canvas/70"
                    >
                      <div className="flex min-w-0 items-center gap-3">
                        <StatusBadge status={item.type} tone="slate" />
                        <div className="min-w-0">
                          {href ? (
                            <Link
                              to={href}
                              className="block truncate text-sm font-medium text-ink hover:text-accent"
                            >
                              {item.title}
                            </Link>
                          ) : (
                            <span className="block truncate text-sm font-medium text-ink">
                              {item.title}
                            </span>
                          )}
                          <span className="text-[11px] text-ink-muted">
                            {formatLabel(item.resource_type)}
                          </span>
                        </div>
                      </div>
                      <span className="text-xs tabular-nums text-ink-muted">
                        {formatTimestamp(item.at)}
                      </span>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        </div>
      ) : null}
    </div>
  );
}
