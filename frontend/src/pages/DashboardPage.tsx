import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowUpRight,
  BookOpen,
  FileText,
  Loader2,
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
import type {
  DashboardActivityItem,
  DashboardAnomalyExplanation,
  SourceType,
} from '../types/api';
import {
  formatEventDate,
  formatLabel,
  formatPercentile,
  formatScore,
  formatSourcePlatform,
  formatTimestamp,
} from '../utils/format';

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
  const [explanationsById, setExplanationsById] = useState<
    Record<string, DashboardAnomalyExplanation>
  >({});
  const [explainingId, setExplainingId] = useState<string | null>(null);
  const [explainErrors, setExplainErrors] = useState<Record<string, string>>({});

  const handleExplainAnomaly = async (anomalyId: string) => {
    if (explainingId) return;
    setExplainingId(anomalyId);
    setExplainErrors((prev) => {
      const next = { ...prev };
      delete next[anomalyId];
      return next;
    });
    try {
      const result = await api.explainAnomaly(anomalyId);
      setExplanationsById((prev) => ({ ...prev, [anomalyId]: result }));
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to generate anomaly explanation.';
      setExplainErrors((prev) => ({ ...prev, [anomalyId]: msg }));
    } finally {
      setExplainingId(null);
    }
  };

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

          {/* Anomaly Detection Panel (when present) */}
          {summary.anomalies.length > 0 && (
            <section
              aria-label="Project anomaly signals"
              className="card-surface rounded-md p-5 space-y-4 border-l-[3px] border-l-accent"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="flex items-start gap-2.5">
                  <AlertTriangle
                    className="mt-0.5 h-4 w-4 shrink-0 text-ochre-text"
                    strokeWidth={1.5}
                    aria-hidden="true"
                  />
                  <div>
                    <h2 className="editorial-heading text-base font-semibold text-ink">
                      Organizational Anomaly Detection
                    </h2>
                    <p className="text-xs text-ink-secondary">
                      Primary supplied Isolation Forest predictions alongside independent rules-baseline diagnostics. Calibrated scores are empirical anomaly percentiles against held-out normal scores, not failure probabilities.
                    </p>
                  </div>
                </div>
                {summary.anomalies.some(
                  (a) => a.primary_predictor === 'isolation_forest' || a.method === 'isolation_forest_primary',
                ) ? (
                  <StatusBadge status="isolation_forest_primary" label="Primary · Isolation Forest" tone="accent" />
                ) : (
                  <StatusBadge status="rules_baseline" label="Rules Baseline" tone="ochre" />
                )}
              </div>

              <div className="space-y-3">
                {summary.anomalies.map((anomaly, idx) => {
                  const isIfPrimary =
                    anomaly.primary_predictor === 'isolation_forest' ||
                    anomaly.method === 'isolation_forest_primary';
                  const isAnomaly =
                    anomaly.is_anomaly ?? (anomaly.severity === 'medium' || anomaly.severity === 'high');
                  const requiresReview =
                    anomaly.requires_human_review ?? anomaly.review_status === 'pending_review';
                  const featureWindow = anomaly.feature_window ?? '30d';
                  const modelStatus =
                    anomaly.model_status ?? (isIfPrimary ? 'loaded' : 'skipped_insufficient_history');

                  return (
                    <article
                      key={anomaly.anomaly_id ?? `${anomaly.project_id}-${idx}`}
                      className="rounded border border-border bg-canvas p-4 space-y-3"
                    >
                      {/* Header row: Project, anomaly status, severity, human review status, timestamp */}
                      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-semibold text-ink">{anomaly.project}</span>
                          <StatusBadge
                            status={isAnomaly ? 'anomaly_detected' : 'normal_activity'}
                            label={isAnomaly ? 'Anomaly Detected' : 'Normal Activity'}
                            tone={isAnomaly ? 'crimson' : 'sage'}
                          />
                          <StatusBadge status={anomaly.severity} label={`Severity: ${formatLabel(anomaly.severity)}`} />
                          <StatusBadge
                            status={requiresReview ? 'pending_review' : 'no_review_required'}
                            label={requiresReview ? 'Human Review Pending' : 'No Review Required'}
                            tone={requiresReview ? 'ochre' : 'slate'}
                          />
                        </div>
                        <span className="text-[11px] tabular-nums text-ink-muted">
                          Evaluated {formatTimestamp(anomaly.created_at)}
                        </span>
                      </div>

                      {/* 3-column metrics grid: Isolation Forest primary | Rules baseline diagnostic | Window & model metadata */}
                      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
                        {/* Primary Isolation Forest Prediction */}
                        <div className="rounded border border-border bg-surface p-3 space-y-1.5">
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                              Isolation Forest Prediction
                            </span>
                            <StatusBadge
                              status={modelStatus}
                              label={
                                modelStatus === 'loaded'
                                  ? 'Primary ML'
                                  : modelStatus === 'unavailable'
                                    ? 'Fallback'
                                    : 'Skipped'
                              }
                              tone={
                                modelStatus === 'loaded'
                                  ? 'accent'
                                  : modelStatus === 'unavailable'
                                    ? 'crimson'
                                    : 'ochre'
                              }
                            />
                          </div>

                          {modelStatus === 'loaded' && isIfPrimary ? (
                            <div className="space-y-1 text-xs tabular-nums">
                              <div className="flex items-baseline justify-between gap-2">
                                <span className="text-ink-secondary">Calibrated anomaly percentile</span>
                                <span className="text-sm font-semibold text-ink">
                                  {formatPercentile(anomaly.calibrated_percentile ?? anomaly.anomaly_score)}
                                </span>
                              </div>
                              <div className="flex items-baseline justify-between gap-2 text-[11px] text-ink-secondary">
                                <span>Stored threshold</span>
                                <span className="font-mono text-ink">
                                  {anomaly.percentile_threshold !== null && anomaly.percentile_threshold !== undefined
                                    ? formatPercentile(anomaly.percentile_threshold)
                                    : '—'}
                                  {anomaly.raw_threshold !== null && anomaly.raw_threshold !== undefined
                                    ? ` (raw ≥ ${anomaly.raw_threshold.toFixed(4)})`
                                    : ''}
                                </span>
                              </div>
                              {anomaly.raw_anomaly_score !== null && anomaly.raw_anomaly_score !== undefined && (
                                <div className="flex items-baseline justify-between gap-2 text-[11px] text-ink-secondary">
                                  <span>Raw anomaly score</span>
                                  <span className="font-mono text-ink">{anomaly.raw_anomaly_score.toFixed(4)}</span>
                                </div>
                              )}
                              <p className="pt-1 text-[11px] text-ink-muted">
                                Empirical anomaly percentile vs. held-out normal scores — not a probability.
                              </p>
                            </div>
                          ) : (
                            <div className="space-y-1 text-xs">
                              <p className="font-medium text-ink">
                                {modelStatus === 'unavailable'
                                  ? 'Model unavailable — rules-only fallback'
                                  : 'Insufficient historical baseline'}
                              </p>
                              <p className="text-[11px] text-ink-secondary">
                                {anomaly.model_unavailable_reason ??
                                  'Isolation Forest inference was skipped because prior comparison windows are unavailable.'}
                              </p>
                            </div>
                          )}
                        </div>

                        {/* Independent Rules-Baseline Diagnostic */}
                        <div className="rounded border border-border bg-surface p-3 space-y-1.5">
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                              Rules-Baseline Signal
                            </span>
                            {anomaly.rules_baseline ? (
                              <StatusBadge
                                status={anomaly.rules_baseline.is_anomaly ? 'warning' : 'normal'}
                                label={anomaly.rules_baseline.is_anomaly ? 'Rules Flagged' : 'Rules Normal'}
                                tone={anomaly.rules_baseline.is_anomaly ? 'ochre' : 'slate'}
                              />
                            ) : (
                              <StatusBadge status="rules_baseline" label="Diagnostic" tone="slate" />
                            )}
                          </div>

                          {anomaly.rules_baseline ? (
                            <div className="space-y-1 text-xs tabular-nums">
                              <div className="flex items-baseline justify-between gap-2">
                                <span className="text-ink-secondary">Rules diagnostic score</span>
                                <span className="font-semibold text-ink">
                                  {formatScore(anomaly.rules_baseline.score)} ({formatLabel(anomaly.rules_baseline.severity)})
                                </span>
                              </div>
                              <div className="flex items-baseline justify-between gap-2 text-[11px] text-ink-secondary">
                                <span>Baseline history</span>
                                <span>{formatLabel(anomaly.rules_baseline.baseline_status)}</span>
                              </div>
                              <div className="flex items-baseline justify-between gap-2 text-[11px] text-ink-muted">
                                <span>Rules version</span>
                                <span className="font-mono">{anomaly.rules_baseline.model_version}</span>
                              </div>
                            </div>
                          ) : (
                            <div className="space-y-1 text-xs tabular-nums">
                              <div className="flex items-baseline justify-between gap-2">
                                <span className="text-ink-secondary">Baseline score</span>
                                <span className="font-semibold text-ink">{formatScore(anomaly.anomaly_score)}</span>
                              </div>
                              <p className="text-[11px] text-ink-muted">
                                Independent rules diagnostic (not weighted with ML output).
                              </p>
                            </div>
                          )}
                        </div>

                        {/* Model Version & Historical Feature Window */}
                        <div className="rounded border border-border bg-surface p-3 space-y-1.5">
                          <span className="block text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                            Model &amp; Feature Window
                          </span>
                          <div className="space-y-1 text-xs">
                            <div className="flex items-baseline justify-between gap-2">
                              <span className="text-ink-secondary">Model version</span>
                              <span className="font-mono text-[11px] text-ink truncate" title={anomaly.model_version}>
                                {anomaly.model_version}
                              </span>
                            </div>
                            <div className="flex items-baseline justify-between gap-2 tabular-nums">
                              <span className="text-ink-secondary">Feature window</span>
                              <span className="text-[11px] text-ink">
                                {featureWindow}
                                {anomaly.window_start && anomaly.window_end
                                  ? ` (${formatEventDate(anomaly.window_start)} – ${formatEventDate(anomaly.window_end)})`
                                  : ''}
                              </span>
                            </div>
                            <div className="flex items-baseline justify-between gap-2">
                              <span className="text-ink-secondary">Method</span>
                              <span className="font-mono text-[11px] text-ink-muted">{anomaly.method}</span>
                            </div>
                            {anomaly.training_data_type === 'synthetic_demo_only' && (
                              <p className="pt-0.5 text-[11px] text-ochre-text">
                                Synthetic-demo calibration artifact
                              </p>
                            )}
                          </div>
                        </div>
                      </div>

                      {/* Reason codes & five-feature snapshot */}
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="text-[11px] font-medium text-ink-muted">Reason codes:</span>
                          {anomaly.reason_codes.length > 0 ? (
                            anomaly.reason_codes.map((code) => (
                              <span
                                key={code}
                                className="rounded-sm border border-border bg-surface px-2 py-0.5 text-[11px] text-ink-secondary"
                              >
                                {formatLabel(code)}
                              </span>
                            ))
                          ) : (
                            <span className="text-[11px] text-ink-muted">None triggered</span>
                          )}
                        </div>
                        {anomaly.input_features && (
                          <div className="flex flex-wrap gap-2 text-[11px] tabular-nums text-ink-muted font-mono">
                            <span>inc={anomaly.input_features.incident_count ?? '—'}</span>
                            <span>prev_avg={anomaly.input_features.previous_incident_average ?? '—'}</span>
                            <span>repeat={anomaly.input_features.repeated_issue_ratio ?? '—'}</span>
                            <span>unresolved={anomaly.input_features.unresolved_incidents ?? '—'}</span>
                            <span>reversals={anomaly.input_features.decision_reversal_count ?? '—'}</span>
                          </div>
                        )}
                      </div>

                      {/* Related source documents (ACL-filtered) */}
                      {anomaly.related_documents && anomaly.related_documents.length > 0 && (
                        <div className="border-t border-border pt-2.5 space-y-1.5">
                          <span className="block text-[11px] font-medium text-ink-muted">
                            Related source documents ({anomaly.related_documents.length})
                          </span>
                          <div className="flex flex-wrap gap-2">
                            {anomaly.related_documents.map((doc) => {
                              const href = doc.knowledge_id ? `/evidence/${doc.knowledge_id}` : '/documents';
                              return (
                                <Link
                                  key={doc.document_id}
                                  to={href}
                                  className="inline-flex items-center gap-1.5 rounded border border-border bg-surface px-2.5 py-1 text-xs text-ink hover:border-accent hover:text-accent"
                                >
                                  <FileText className="h-3 w-3 shrink-0 text-ink-muted" strokeWidth={1.5} aria-hidden="true" />
                                  <span className="max-w-[260px] truncate">{doc.title}</span>
                                  {doc.event_date && (
                                    <span className="text-[10px] tabular-nums text-ink-muted">
                                      {formatEventDate(doc.event_date)}
                                    </span>
                                  )}
                                </Link>
                              );
                            })}
                          </div>
                        </div>
                      )}

                      {/* Read-only Adaption LLM Anomaly Explanation (never alters Isolation Forest prediction) */}
                      {(() => {
                        const activeExplanation =
                          (anomaly.anomaly_id ? explanationsById[anomaly.anomaly_id] : undefined) ??
                          anomaly.llm_explanation ??
                          null;
                        const isLoadingExplain = Boolean(
                          anomaly.anomaly_id && explainingId === anomaly.anomaly_id,
                        );
                        const explainErr = anomaly.anomaly_id
                          ? explainErrors[anomaly.anomaly_id]
                          : undefined;

                        return (
                          <div className="border-t border-border pt-3 space-y-2">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                                  Adaption LLM Explanation (Read-Only)
                                </span>
                                {activeExplanation && (
                                  <>
                                    <StatusBadge
                                      status={activeExplanation.provider.mode}
                                      label={`PROVIDER: ${activeExplanation.provider.name.split('->')[0].toUpperCase()}`}
                                      tone={
                                        activeExplanation.provider.mode === 'live' &&
                                        !activeExplanation.provider.fallback_used
                                          ? 'accent'
                                          : 'ochre'
                                      }
                                    />
                                    {activeExplanation.provider.mode === 'live' &&
                                      !activeExplanation.provider.fallback_used && (
                                        <StatusBadge status="live" label="LIVE INFERENCE" tone="sage" />
                                      )}
                                    {activeExplanation.provider.model && (
                                      <span className="font-mono text-[11px] text-ink-muted">
                                        {activeExplanation.provider.model}
                                      </span>
                                    )}
                                  </>
                                )}
                              </div>
                              {anomaly.anomaly_id && (
                                <button
                                  type="button"
                                  disabled={Boolean(explainingId)}
                                  onClick={() => void handleExplainAnomaly(anomaly.anomaly_id!)}
                                  className="inline-flex items-center gap-1.5 rounded border border-border-strong bg-surface px-2.5 py-1 text-[11px] font-medium text-ink hover:border-accent hover:text-accent disabled:opacity-50"
                                >
                                  {isLoadingExplain ? (
                                    <>
                                      <Loader2 className="h-3 w-3 animate-spin" strokeWidth={1.5} aria-hidden="true" />
                                      Generating explanation...
                                    </>
                                  ) : (
                                    <>
                                      <Sparkles className="h-3 w-3" strokeWidth={1.5} aria-hidden="true" />
                                      {activeExplanation ? 'Refresh Explanation' : 'Explain with Adaption'}
                                    </>
                                  )}
                                </button>
                              )}
                            </div>

                            {explainErr && (
                              <p role="alert" className="text-xs text-crimson-text">
                                {explainErr}
                              </p>
                            )}

                            {activeExplanation ? (
                              <div className="rounded border border-border bg-surface p-3 space-y-2 text-xs">
                                <p className="leading-relaxed text-ink">{activeExplanation.summary}</p>
                                {activeExplanation.provider.fallback_used && (
                                  <p className="text-[11px] text-ochre-text">
                                    Fallback used: {activeExplanation.provider.fallback_reason ?? 'Live provider unavailable'}
                                  </p>
                                )}
                                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-ink-muted">
                                  <span>{activeExplanation.immutable_prediction_note}</span>
                                  {activeExplanation.provider.usage && (
                                    <span className="tabular-nums font-mono">
                                      {activeExplanation.provider.usage.total_tokens ?? '—'} tokens
                                    </span>
                                  )}
                                </div>
                              </div>
                            ) : (
                              <p className="text-[11px] text-ink-muted">
                                Generate an evidence-grounded Adaption explanation for this window without altering the authoritative Isolation Forest prediction.
                              </p>
                            )}
                          </div>
                        );
                      })()}
                    </article>
                  );
                })}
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
