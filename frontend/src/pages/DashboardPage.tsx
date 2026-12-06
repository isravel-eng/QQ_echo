import { useQuery } from '@tanstack/react-query';
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  BookOpen,
  FileText,
  Filter,
  Loader2,
  PlugZap,
  RefreshCw,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router';
import { EmptyState } from '../components/EmptyState';
import { ErrorPanel } from '../components/ErrorPanel';
import { CardSkeleton, MetricSkeleton } from '../components/LoadingSkeleton';
import { StatusBadge } from '../components/StatusBadge';
import { Button } from '../components/ui/Button';
import { FilterToolbar } from '../components/ui/FilterToolbar';
import { MetricCard } from '../components/ui/MetricCard';
import { PageHeader } from '../components/ui/PageHeader';
import { SectionHeader } from '../components/ui/SectionHeader';
import { TechnicalDetails } from '../components/ui/TechnicalDetails';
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
      {/* Executive Page Header */}
      <PageHeader
        eyebrow="Organizational Overview"
        title="Memory Dashboard"
        description="Your organization's operational knowledge at a glance."
        meta={
          summary?.generated_at ? (
            <p className="text-xs tabular-nums text-ink-muted">
              Last refreshed {formatTimestamp(summary.generated_at)}
            </p>
          ) : undefined
        }
        actions={
          <>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => void summaryQuery.refetch()}
              disabled={summaryQuery.isFetching}
              iconLeft={
                <RefreshCw
                  className={`h-3.5 w-3.5 ${summaryQuery.isFetching ? 'animate-spin' : ''}`}
                  strokeWidth={1.75}
                  aria-hidden="true"
                />
              }
            >
              Refresh
            </Button>
            <Link
              to="/ask"
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg bg-accent px-3.5 py-1.5 text-xs font-medium text-white hover:bg-accent-hover transition-colors shadow-xs"
            >
              Ask Memory
              <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            </Link>
          </>
        }
      />

      {/* Main Content */}
      {summaryQuery.isPending ? (
        <div className="space-y-6">
          <MetricSkeleton count={4} />
          <CardSkeleton count={2} />
        </div>
      ) : summaryQuery.isError ? (
        <ErrorPanel
          error={summaryQuery.error}
          title="Could not load dashboard summary"
          onRetry={() => void summaryQuery.refetch()}
        />
      ) : summary ? (
        <div className="space-y-8">
          {/* 1. Primary KPI Overview (4 Compact Cards) */}
          <section aria-label="Key metrics" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard
              label="Documents Processed"
              value={summary.documents_processed}
              helper="View uploads & job history"
              to="/documents"
              icon={<FileText className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />}
            />
            <MetricCard
              label="Knowledge Units"
              value={summary.knowledge_units}
              helper="Search verified memory"
              to="/ask"
              icon={<BookOpen className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />}
            />
            <MetricCard
              label="Pending Discoveries"
              value={summary.discoveries_pending}
              helper="Review overlooked knowledge"
              to="/discoveries"
              tone={summary.discoveries_pending > 0 ? 'accent' : 'default'}
              icon={<Sparkles className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />}
            />
            <MetricCard
              label="Active Sources"
              value={summary.active_sources}
              helper="Inspect connector inventory"
              to="/sources"
              icon={<PlugZap className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />}
            />
          </section>

          {/* 2. Organizational Attention Section — Authoritative Isolation Forest Anomalies */}
          {summary.anomalies.length > 0 && (
            <section aria-label="Project anomaly signals" className="space-y-4">
              <SectionHeader
                icon={<ShieldAlert className="h-5 w-5" strokeWidth={1.75} aria-hidden="true" />}
                title="Organizational Anomaly Detection"
                description="Primary supplied Isolation Forest predictions shown alongside independent rules-baseline diagnostics. Calibrated percentiles measure empirical extremity against held-out normal windows, not probabilities."
                badge={
                  summary.anomalies.some(
                    (a) =>
                      a.primary_predictor === 'isolation_forest' ||
                      a.method === 'isolation_forest_primary',
                  ) ? (
                    <StatusBadge
                      status="isolation_forest_primary"
                      label="Primary · Isolation Forest"
                      tone="accent"
                      showDot
                    />
                  ) : (
                    <StatusBadge status="rules_baseline" label="Rules Baseline" tone="ochre" showDot />
                  )
                }
              />

              <div className="space-y-5">
                {summary.anomalies.map((anomaly, idx) => {
                  const isIfPrimary =
                    anomaly.primary_predictor === 'isolation_forest' ||
                    anomaly.method === 'isolation_forest_primary';
                  const isAnomaly =
                    anomaly.is_anomaly ??
                    (anomaly.severity === 'medium' || anomaly.severity === 'high');
                  const requiresReview =
                    anomaly.requires_human_review ?? anomaly.review_status === 'pending_review';
                  const featureWindow = anomaly.feature_window ?? '30d';
                  const modelStatus =
                    anomaly.model_status ??
                    (isIfPrimary ? 'loaded' : 'skipped_insufficient_history');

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

                  const borderAccent =
                    modelStatus === 'unavailable'
                      ? 'border-l-ochre-text'
                      : isAnomaly
                        ? 'border-l-crimson-text'
                        : 'border-l-sage-text';

                  return (
                    <article
                      key={anomaly.anomaly_id ?? `${anomaly.project_id}-${idx}`}
                      className={`card-surface rounded-xl overflow-hidden border-l-4 ${borderAccent}`}
                    >
                      {/* Top Status Header */}
                      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border bg-canvas/70 px-5 py-4 sm:px-6">
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="text-base font-semibold text-ink">{anomaly.project}</h3>
                          <StatusBadge
                            status={isAnomaly ? 'anomaly_detected' : 'normal_activity'}
                            label={isAnomaly ? 'Anomaly Detected' : 'Normal Activity'}
                            tone={isAnomaly ? 'crimson' : 'sage'}
                            showDot
                          />
                          <StatusBadge
                            status={anomaly.severity}
                            label={`Severity: ${formatLabel(anomaly.severity)}`}
                          />
                          <StatusBadge
                            status={requiresReview ? 'pending_review' : 'no_review_required'}
                            label={requiresReview ? 'Human Review Pending' : 'No Review Required'}
                            tone={requiresReview ? 'ochre' : 'slate'}
                          />
                        </div>
                        <span className="text-xs tabular-nums text-ink-muted">
                          Evaluated {formatTimestamp(anomaly.created_at)}
                        </span>
                      </div>

                      {/* Primary Prediction vs Independent Rules Diagnostic */}
                      <div className="p-5 sm:p-6 space-y-5">
                        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
                          {/* Dominant Primary Isolation Forest Panel (7 cols) */}
                          <div className="lg:col-span-7 rounded-xl border border-border bg-surface p-5 space-y-4">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div>
                                <p className="text-xs font-semibold text-ink">
                                  Isolation Forest Prediction
                                </p>
                                <p className="text-xs text-ink-muted">
                                  Authoritative ML anomaly detector ({featureWindow} window)
                                </p>
                              </div>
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
                              <div className="space-y-3">
                                <div className="flex flex-wrap items-end justify-between gap-4 border-b border-border pb-3">
                                  <div>
                                    <span className="block text-xs text-ink-secondary">
                                      Calibrated anomaly percentile
                                    </span>
                                    <span className="mt-1 block text-3xl font-semibold tracking-tight tabular-nums text-ink">
                                      {formatPercentile(
                                        anomaly.calibrated_percentile ?? anomaly.anomaly_score,
                                      )}
                                    </span>
                                  </div>

                                  <div className="flex flex-wrap gap-5 text-xs tabular-nums">
                                    <div>
                                      <span className="block text-ink-muted">Stored threshold</span>
                                      <span className="mt-0.5 block font-mono font-semibold text-ink">
                                        {anomaly.percentile_threshold !== null &&
                                        anomaly.percentile_threshold !== undefined
                                          ? formatPercentile(anomaly.percentile_threshold)
                                          : '—'}
                                      </span>
                                    </div>
                                    {anomaly.raw_anomaly_score !== null &&
                                      anomaly.raw_anomaly_score !== undefined && (
                                        <div>
                                          <span className="block text-ink-muted">Raw score</span>
                                          <span className="mt-0.5 block font-mono font-semibold text-ink">
                                            {anomaly.raw_anomaly_score.toFixed(4)}
                                          </span>
                                        </div>
                                      )}
                                  </div>
                                </div>

                                <p className="text-xs leading-relaxed text-ink-muted">
                                  Empirical anomaly percentile vs. held-out normal scores — not a
                                  probability.
                                  {anomaly.raw_threshold !== null &&
                                    anomaly.raw_threshold !== undefined && (
                                      <span className="ml-1 font-mono">
                                        (raw threshold ≥ {anomaly.raw_threshold.toFixed(4)})
                                      </span>
                                    )}
                                </p>
                              </div>
                            ) : (
                              <div className="rounded-lg border border-ochre-border bg-ochre-bg/60 p-3.5 space-y-1 text-xs">
                                <p className="font-semibold text-ink flex items-center gap-1.5">
                                  <AlertTriangle
                                    className="h-3.5 w-3.5 text-ochre-text shrink-0"
                                    strokeWidth={1.75}
                                    aria-hidden="true"
                                  />
                                  {modelStatus === 'unavailable'
                                    ? 'Model unavailable — rules-only fallback'
                                    : 'Insufficient historical baseline'}
                                </p>
                                <p className="text-ink-secondary leading-relaxed">
                                  {anomaly.model_unavailable_reason ??
                                    'Isolation Forest inference was skipped because prior comparison windows are unavailable.'}
                                </p>
                              </div>
                            )}

                            {/* Reason Codes */}
                            <div className="flex flex-wrap items-center gap-1.5 pt-1">
                              <span className="text-xs font-medium text-ink-muted mr-1">
                                Signals:
                              </span>
                              {anomaly.reason_codes.length > 0 ? (
                                anomaly.reason_codes.map((code) => (
                                  <span
                                    key={code}
                                    className="rounded-md border border-border bg-canvas px-2.5 py-0.5 text-xs font-medium text-ink-secondary"
                                  >
                                    {formatLabel(code)}
                                  </span>
                                ))
                              ) : (
                                <span className="text-xs text-ink-muted">None triggered</span>
                              )}
                            </div>
                          </div>

                          {/* Secondary Independent Rules-Baseline Diagnostic (5 cols) */}
                          <div className="lg:col-span-5 rounded-xl border border-border bg-canvas p-5 flex flex-col justify-between space-y-4">
                            <div className="space-y-3">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <div>
                                  <p className="text-xs font-semibold text-ink">
                                    Rules-Baseline Diagnostic
                                  </p>
                                  <p className="text-xs text-ink-muted">
                                    Independent heuristic check (not blended)
                                  </p>
                                </div>
                                {anomaly.rules_baseline ? (
                                  <StatusBadge
                                    status={anomaly.rules_baseline.is_anomaly ? 'warning' : 'normal'}
                                    label={
                                      anomaly.rules_baseline.is_anomaly
                                        ? 'Rules Flagged'
                                        : 'Rules Normal'
                                    }
                                    tone={anomaly.rules_baseline.is_anomaly ? 'ochre' : 'slate'}
                                  />
                                ) : (
                                  <StatusBadge
                                    status="rules_baseline"
                                    label="Diagnostic"
                                    tone="slate"
                                  />
                                )}
                              </div>

                              {anomaly.rules_baseline ? (
                                <dl className="space-y-2 border-t border-border pt-3 text-xs tabular-nums">
                                  <div className="flex items-center justify-between gap-2">
                                    <dt className="text-ink-secondary">Diagnostic score</dt>
                                    <dd className="font-semibold text-ink">
                                      {formatScore(anomaly.rules_baseline.score)} (
                                      {formatLabel(anomaly.rules_baseline.severity)})
                                    </dd>
                                  </div>
                                  <div className="flex items-center justify-between gap-2">
                                    <dt className="text-ink-secondary">Baseline history</dt>
                                    <dd className="font-medium text-ink">
                                      {formatLabel(anomaly.rules_baseline.baseline_status)}
                                    </dd>
                                  </div>
                                  <div className="flex items-center justify-between gap-2">
                                    <dt className="text-ink-muted">Rules version</dt>
                                    <dd className="font-mono text-ink-secondary">
                                      {anomaly.rules_baseline.model_version}
                                    </dd>
                                  </div>
                                </dl>
                              ) : (
                                <dl className="space-y-2 border-t border-border pt-3 text-xs tabular-nums">
                                  <div className="flex items-center justify-between gap-2">
                                    <dt className="text-ink-secondary">Baseline score</dt>
                                    <dd className="font-semibold text-ink">
                                      {formatScore(anomaly.anomaly_score)}
                                    </dd>
                                  </div>
                                </dl>
                              )}
                            </div>

                            {anomaly.training_data_type === 'synthetic_demo_only' && (
                              <p className="rounded-lg border border-ochre-border/80 bg-ochre-bg/60 px-3 py-2 text-xs text-ochre-text">
                                Synthetic-demo calibration artifact
                              </p>
                            )}
                          </div>
                        </div>

                        {/* Related Source Documents */}
                        {anomaly.related_documents && anomaly.related_documents.length > 0 && (
                          <div className="space-y-2">
                            <p className="text-xs font-medium text-ink-secondary">
                              Related source documents ({anomaly.related_documents.length})
                            </p>
                            <div className="flex flex-wrap gap-2">
                              {anomaly.related_documents.map((doc) => {
                                const href = doc.knowledge_id
                                  ? `/evidence/${doc.knowledge_id}`
                                  : '/documents';
                                return (
                                  <Link
                                    key={doc.document_id}
                                    to={href}
                                    className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:border-accent hover:text-accent transition-colors"
                                  >
                                    <FileText
                                      className="h-3.5 w-3.5 shrink-0 text-ink-muted"
                                      strokeWidth={1.75}
                                      aria-hidden="true"
                                    />
                                    <span className="max-w-[280px] truncate">{doc.title}</span>
                                    {doc.event_date && (
                                      <span className="text-[11px] tabular-nums text-ink-muted">
                                        {formatEventDate(doc.event_date)}
                                      </span>
                                    )}
                                  </Link>
                                );
                              })}
                            </div>
                          </div>
                        )}

                        {/* Progressive Disclosure: Technical Diagnostics & Feature Vector */}
                        <TechnicalDetails
                          summary="Model diagnostics & feature snapshot"
                          meta={`${featureWindow} window`}
                        >
                          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                            <dl className="space-y-2 text-xs">
                              <div className="flex justify-between gap-3">
                                <dt className="text-ink-muted">Model version</dt>
                                <dd className="font-mono text-ink">{anomaly.model_version}</dd>
                              </div>
                              <div className="flex justify-between gap-3">
                                <dt className="text-ink-muted">Detection method</dt>
                                <dd className="font-mono text-ink-secondary">{anomaly.method}</dd>
                              </div>
                              <div className="flex justify-between gap-3 tabular-nums">
                                <dt className="text-ink-muted">Feature window</dt>
                                <dd className="text-ink">
                                  {featureWindow}
                                  {anomaly.window_start && anomaly.window_end
                                    ? ` (${formatEventDate(anomaly.window_start)} – ${formatEventDate(anomaly.window_end)})`
                                    : ''}
                                </dd>
                              </div>
                            </dl>

                            {anomaly.input_features && (
                              <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-xs tabular-nums">
                                <div className="flex justify-between gap-2">
                                  <dt className="text-ink-muted">Incident count</dt>
                                  <dd className="font-mono font-medium text-ink">
                                    {anomaly.input_features.incident_count ?? '—'}
                                  </dd>
                                </div>
                                <div className="flex justify-between gap-2">
                                  <dt className="text-ink-muted">Prior avg</dt>
                                  <dd className="font-mono font-medium text-ink">
                                    {anomaly.input_features.previous_incident_average ?? '—'}
                                  </dd>
                                </div>
                                <div className="flex justify-between gap-2">
                                  <dt className="text-ink-muted">Repeated ratio</dt>
                                  <dd className="font-mono font-medium text-ink">
                                    {anomaly.input_features.repeated_issue_ratio ?? '—'}
                                  </dd>
                                </div>
                                <div className="flex justify-between gap-2">
                                  <dt className="text-ink-muted">Unresolved</dt>
                                  <dd className="font-mono font-medium text-ink">
                                    {anomaly.input_features.unresolved_incidents ?? '—'}
                                  </dd>
                                </div>
                                <div className="flex justify-between gap-2">
                                  <dt className="text-ink-muted">Reversals</dt>
                                  <dd className="font-mono font-medium text-ink">
                                    {anomaly.input_features.decision_reversal_count ?? '—'}
                                  </dd>
                                </div>
                              </dl>
                            )}
                          </div>
                        </TechnicalDetails>
                      </div>

                      {/* Visually Separated Read-Only Adaption Explanation Section */}
                      <div className="border-t border-border bg-canvas px-5 py-4 sm:px-6 space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-3">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-ink">
                              <Sparkles
                                className="h-3.5 w-3.5 text-accent"
                                strokeWidth={1.75}
                                aria-hidden="true"
                              />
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
                                    <StatusBadge
                                      status="live"
                                      label="LIVE INFERENCE"
                                      tone="sage"
                                    />
                                  )}
                                {activeExplanation.provider.model && (
                                  <span className="font-mono text-xs text-ink-muted">
                                    {activeExplanation.provider.model}
                                  </span>
                                )}
                              </>
                            )}
                          </div>

                          {anomaly.anomaly_id && (
                            <Button
                              variant="secondary"
                              size="sm"
                              disabled={Boolean(explainingId)}
                              onClick={() => void handleExplainAnomaly(anomaly.anomaly_id!)}
                              iconLeft={
                                isLoadingExplain ? (
                                  <Loader2
                                    className="h-3.5 w-3.5 animate-spin"
                                    strokeWidth={1.75}
                                    aria-hidden="true"
                                  />
                                ) : (
                                  <Sparkles
                                    className="h-3.5 w-3.5 text-accent"
                                    strokeWidth={1.75}
                                    aria-hidden="true"
                                  />
                                )
                              }
                            >
                              {isLoadingExplain
                                ? 'Generating explanation...'
                                : activeExplanation
                                  ? 'Refresh Explanation'
                                  : 'Explain with Adaption'}
                            </Button>
                          )}
                        </div>

                        {explainErr && (
                          <p role="alert" className="text-xs font-medium text-crimson-text">
                            {explainErr}
                          </p>
                        )}

                        {activeExplanation ? (
                          <div className="rounded-xl border border-border bg-surface p-4 space-y-2.5 text-sm">
                            <p className="leading-relaxed text-ink">
                              {activeExplanation.summary}
                            </p>
                            {activeExplanation.provider.fallback_used && (
                              <p className="text-xs font-medium text-ochre-text">
                                Fallback used:{' '}
                                {activeExplanation.provider.fallback_reason ??
                                  'Live provider unavailable'}
                              </p>
                            )}
                            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-2.5 text-xs text-ink-muted">
                              <span>{activeExplanation.immutable_prediction_note}</span>
                              {activeExplanation.provider.usage && (
                                <span className="tabular-nums font-mono">
                                  {activeExplanation.provider.usage.total_tokens ?? '—'} tokens
                                </span>
                              )}
                            </div>
                          </div>
                        ) : (
                          <p className="text-xs leading-relaxed text-ink-muted">
                            Generate an evidence-grounded Adaption narrative for this window.
                            Explanations are strictly read-only and never alter the authoritative
                            Isolation Forest prediction.
                          </p>
                        )}
                      </div>
                    </article>
                  );
                })}
              </div>
            </section>
          )}

          {/* 3. Compact Scope Filter Toolbar */}
          <FilterToolbar label="Dashboard filters">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <div className="flex items-center gap-2 text-xs font-semibold text-ink">
                <Filter className="h-3.5 w-3.5 text-ink-muted" strokeWidth={1.75} aria-hidden="true" />
                <span>Filter dashboard scope</span>
              </div>
              {hasFilters && (
                <button
                  type="button"
                  onClick={resetFilters}
                  className="text-xs font-medium text-accent hover:underline cursor-pointer"
                >
                  Clear filters
                </button>
              )}
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label htmlFor="dash-project" className="block text-xs font-medium text-ink-secondary">
                  Project
                </label>
                <select
                  id="dash-project"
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

              <div>
                <label htmlFor="dash-source" className="block text-xs font-medium text-ink-secondary">
                  Source
                </label>
                <select
                  id="dash-source"
                  value={sourceType}
                  onChange={(e) => setSourceType(e.target.value as SourceType | '')}
                  className="echo-control-compact mt-1"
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
                <label htmlFor="dash-from" className="block text-xs font-medium text-ink-secondary">
                  From date
                </label>
                <input
                  id="dash-from"
                  type="date"
                  value={dateFrom}
                  onChange={(e) => setDateFrom(e.target.value)}
                  className="echo-control-compact mt-1 tabular-nums"
                />
              </div>

              <div>
                <label htmlFor="dash-to" className="block text-xs font-medium text-ink-secondary">
                  To date
                </label>
                <input
                  id="dash-to"
                  type="date"
                  value={dateTo}
                  onChange={(e) => setDateTo(e.target.value)}
                  className="echo-control-compact mt-1 tabular-nums"
                />
              </div>
            </div>
          </FilterToolbar>

          {/* 4. Ingestion Pipeline Overview */}
          <section aria-label="Ingestion pipeline status" className="card-surface rounded-xl p-5 sm:p-6 space-y-4">
            <SectionHeader
              title="Ingestion Pipeline Overview"
              description="Current background queue distribution across all accessible ingestion jobs."
              actions={
                <Link
                  to="/documents"
                  className="inline-flex items-center gap-1 text-xs font-semibold text-accent hover:underline"
                >
                  View job history
                  <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                </Link>
              }
            />

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
              {(
                [
                  ['queued', summary.ingestion_status.queued],
                  ['processing', summary.ingestion_status.processing],
                  ['completed', summary.ingestion_status.completed],
                  ['failed', summary.ingestion_status.failed],
                  ['skipped', summary.ingestion_status.skipped],
                ] as const
              ).map(([status, count]) => {
                const highlightClass =
                  status === 'failed' && count > 0
                    ? 'border-crimson-border bg-crimson-bg/50'
                    : status === 'processing' && count > 0
                      ? 'border-ochre-border bg-ochre-bg/50'
                      : 'border-border bg-canvas';

                return (
                  <div
                    key={status}
                    className={`rounded-xl border px-4 py-3.5 flex flex-col justify-between gap-2 ${highlightClass}`}
                  >
                    <StatusBadge status={status} showDot />
                    <span className="text-2xl font-semibold tabular-nums text-ink">{count}</span>
                  </div>
                );
              })}
            </div>
          </section>

          {/* 5. Recent Organizational Activity */}
          <section aria-label="Recent organizational activity" className="card-surface rounded-xl overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-4 sm:px-6">
              <div className="flex items-center gap-2">
                <Activity className="h-4 w-4 text-accent" strokeWidth={1.75} aria-hidden="true" />
                <h2 className="editorial-heading text-lg font-semibold text-ink">
                  Recent Organizational Activity
                </h2>
              </div>
              <Link
                to="/timeline"
                className="inline-flex items-center gap-1 text-xs font-semibold text-accent hover:underline"
              >
                Full timeline
                <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              </Link>
            </div>

            {summary.recent_activity.length === 0 ? (
              <div className="p-6">
                <EmptyState
                  title="No recent activity matches these filters"
                  description="Clear active filters or upload a new project record to populate organizational memory."
                  className="border-0 shadow-none"
                  action={
                    hasFilters ? (
                      <Button variant="secondary" size="sm" onClick={resetFilters}>
                        Reset filters
                      </Button>
                    ) : (
                      <Link
                        to="/documents"
                        className="inline-flex min-h-[38px] items-center rounded-lg bg-accent px-4 py-2 text-xs font-medium text-white hover:bg-accent-hover"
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
                      className="flex flex-col gap-2 px-5 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-6 hover:bg-canvas/80 transition-colors"
                    >
                      <div className="flex min-w-0 items-start sm:items-center gap-3">
                        <StatusBadge status={item.type} tone="slate" className="shrink-0" />
                        <div className="min-w-0">
                          {href ? (
                            <Link
                              to={href}
                              className="block truncate text-sm font-medium text-ink hover:text-accent transition-colors"
                            >
                              {item.title}
                            </Link>
                          ) : (
                            <span className="block truncate text-sm font-medium text-ink">
                              {item.title}
                            </span>
                          )}
                        </div>
                      </div>

                      <div className="flex items-center justify-between sm:justify-end gap-3 text-xs tabular-nums text-ink-muted shrink-0">
                        <span>{formatTimestamp(item.at)}</span>
                        {href && (
                          <Link
                            to={href}
                            aria-label={`Open ${item.title}`}
                            className="inline-flex items-center gap-0.5 font-medium text-accent hover:underline"
                          >
                            <span>Inspect</span>
                            <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                          </Link>
                        )}
                      </div>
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
