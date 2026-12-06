import { useQuery } from '@tanstack/react-query';
import { Cpu, Globe, ShieldAlert, ShieldCheck } from 'lucide-react';
import { useState } from 'react';
import { EmptyState } from '../components/EmptyState';
import { ErrorPanel } from '../components/ErrorPanel';
import { TableSkeleton } from '../components/LoadingSkeleton';
import { StatusBadge } from '../components/StatusBadge';
import { Button } from '../components/ui/Button';
import { PageHeader } from '../components/ui/PageHeader';
import { SectionHeader } from '../components/ui/SectionHeader';
import { useAuth } from '../contexts/AuthContext';
import { api, API_BASE_URL } from '../services/api';
import { formatLabel, formatTimestamp } from '../utils/format';

export function SettingsPage() {
  const { user, organization, mode, permissions } = useAuth();
  const [cursor, setCursor] = useState<string | null>(null);

  const auditLogsQuery = useQuery({
    queryKey: ['audit-logs', cursor],
    queryFn: ({ signal }) => api.getAuditLogs({ limit: 20, cursor }, signal),
    retry: false,
  });

  const auditLogs = auditLogsQuery.data?.items ?? [];

  return (
    <div className="space-y-8">
      {/* Header */}
      <PageHeader
        eyebrow="Governance & Runtime Transparency"
        title="Settings & Governance"
        description="Deployment runtime configuration, AI provider mode, data privacy notice, and role-gated audit trail."
      />

      {/* Prominent Privacy & Synthetic Data Notice */}
      <section
        aria-label="Privacy and synthetic data notice"
        className="rounded-xl border border-ochre-border bg-ochre-bg p-5 flex items-start gap-3.5"
      >
        <ShieldAlert
          className="mt-0.5 h-5 w-5 shrink-0 text-ochre-text"
          strokeWidth={1.75}
          aria-hidden="true"
        />
        <div className="space-y-1 text-xs sm:text-[13px] leading-relaxed text-ochre-text">
          <h2 className="text-sm font-semibold">Privacy &amp; Synthetic Data Notice</h2>
          <p>
            This environment is intended for synthetic demonstration and evaluation data. When live
            free-tier hosted LLM providers are enabled, third-party API providers may log or use
            submitted prompts according to their free-tier terms. Do not upload confidential
            personal data, customer PII, or production secrets into a free-tier demo deployment.
          </p>
        </div>
      </section>

      {/* Deployment & AI Provider Grid */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <section
          aria-label="AI provider and embedding status"
          className="card-surface rounded-xl p-6 space-y-5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3.5">
            <div className="flex items-center gap-2">
              <Cpu className="h-4 w-4 text-accent" strokeWidth={1.75} aria-hidden="true" />
              <h2 className="editorial-heading text-lg font-semibold text-ink">
                AI &amp; Embedding Runtime
              </h2>
            </div>
            {mode && (
              <StatusBadge
                status={mode.llm_live ? 'live' : 'mock'}
                label={mode.llm_live ? 'Live LLM' : 'Mock AI Mode'}
                showDot
              />
            )}
          </div>

          {mode ? (
            <dl className="grid grid-cols-1 gap-4 text-xs sm:grid-cols-2">
              <div className="rounded-lg border border-border bg-canvas px-3.5 py-2.5">
                <dt className="text-ink-muted">Authentication mode</dt>
                <dd className="mt-1 font-semibold text-ink">{formatLabel(mode.auth_mode)}</dd>
              </div>
              <div className="rounded-lg border border-border bg-canvas px-3.5 py-2.5">
                <dt className="text-ink-muted">Demo dataset</dt>
                <dd className="mt-1 font-semibold text-ink">
                  {mode.demo_mode ? 'Enabled (Synthetic)' : 'Disabled'}
                </dd>
              </div>
              <div className="rounded-lg border border-border bg-canvas px-3.5 py-2.5">
                <dt className="text-ink-muted">LLM provider</dt>
                <dd className="mt-1 font-semibold text-ink">
                  {mode.llm_provider.toUpperCase()}
                  {mode.llm_target_type ? ` (${formatLabel(mode.llm_target_type)})` : ''}
                </dd>
              </div>
              <div className="rounded-lg border border-border bg-canvas px-3.5 py-2.5">
                <dt className="text-ink-muted">LLM model / Stack</dt>
                <dd className="mt-1 font-mono text-xs text-ink break-all">
                  {mode.llm_model ?? 'None (Mock)'}
                </dd>
              </div>
              <div className="rounded-lg border border-border bg-canvas px-3.5 py-2.5">
                <dt className="text-ink-muted">GitHub OAuth connector</dt>
                <dd className="mt-1 font-semibold text-ink">
                  {mode.adaption_github_connector_enabled
                    ? 'Adaption-managed OAuth (read-only)'
                    : 'Disabled'}
                </dd>
              </div>
              <div className="rounded-lg border border-border bg-canvas px-3.5 py-2.5">
                <dt className="text-ink-muted">Direct MCP OAuth 2.1</dt>
                <dd className="mt-1 font-semibold text-ink">
                  {mode.adaption_mcp_oauth_enabled ? 'Enabled (Opt-in)' : 'Disabled by default'}
                </dd>
              </div>
              <div className="rounded-lg border border-border bg-canvas px-3.5 py-2.5">
                <dt className="text-ink-muted">Embedding provider</dt>
                <dd className="mt-1 font-semibold text-ink">{mode.embedding_provider}</dd>
              </div>
              <div className="rounded-lg border border-border bg-canvas px-3.5 py-2.5">
                <dt className="text-ink-muted">Embedding model &amp; dim</dt>
                <dd className="mt-1 font-mono text-xs tabular-nums text-ink">
                  {mode.embedding_model} ({mode.embedding_dimension}d)
                </dd>
              </div>
            </dl>
          ) : (
            <p className="text-xs text-ink-muted">Mode details unavailable.</p>
          )}
        </section>

        <section
          aria-label="Session and endpoint configuration"
          className="card-surface rounded-xl p-6 space-y-5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3.5">
            <div className="flex items-center gap-2">
              <Globe className="h-4 w-4 text-accent" strokeWidth={1.75} aria-hidden="true" />
              <h2 className="editorial-heading text-lg font-semibold text-ink">
                Session &amp; API Configuration
              </h2>
            </div>
            {user && <StatusBadge status={user.role} />}
          </div>

          <dl className="space-y-4 text-xs">
            <div className="flex items-center justify-between gap-4 border-b border-border/70 pb-3">
              <dt className="text-ink-muted">Organization</dt>
              <dd className="font-semibold text-ink">{organization?.name ?? '—'}</dd>
            </div>
            <div className="flex items-center justify-between gap-4 border-b border-border/70 pb-3">
              <dt className="text-ink-muted">Signed-in user</dt>
              <dd className="font-semibold text-ink text-right">
                {user ? `${user.name} (${user.email})` : '—'}
              </dd>
            </div>
            <div>
              <dt className="text-ink-muted">Public API Base URL (VITE_API_BASE_URL)</dt>
              <dd className="mt-1.5 rounded-lg border border-border bg-canvas px-3 py-2 font-mono text-xs text-ink break-all">
                {API_BASE_URL}
              </dd>
            </div>
            <div>
              <dt className="text-ink-muted">Granted permissions ({permissions.length})</dt>
              <dd className="mt-2 flex flex-wrap gap-1.5">
                {permissions.length === 0 ? (
                  <span className="text-ink-muted">None listed</span>
                ) : (
                  permissions.map((perm) => (
                    <span
                      key={perm}
                      className="rounded-md border border-border bg-canvas px-2.5 py-1 font-mono text-[11px] text-ink-secondary"
                    >
                      {perm}
                    </span>
                  ))
                )}
              </dd>
            </div>
          </dl>
        </section>
      </div>

      {/* Admin Audit Log Viewer */}
      <section aria-label="Audit logs" className="space-y-4">
        <SectionHeader
          icon={<ShieldCheck className="h-5 w-5" strokeWidth={1.75} aria-hidden="true" />}
          title="Governance Audit Logs"
          description="Immutable read-only trail of authentication, retrieval, and administrative events."
        />

        {auditLogsQuery.isPending ? (
          <TableSkeleton rows={5} />
        ) : auditLogsQuery.isError ? (
          <ErrorPanel
            error={auditLogsQuery.error}
            title="Audit logs restricted or unavailable"
            onRetry={() => void auditLogsQuery.refetch()}
          />
        ) : auditLogs.length === 0 ? (
          <EmptyState
            title="No audit log entries recorded"
            description="Administrative and access events will appear here as actions occur."
          />
        ) : (
          <div className="card-surface rounded-xl overflow-hidden">
            {/* Desktop Table */}
            <div className="hidden md:block overflow-x-auto">
              <table className="min-w-full divide-y divide-border text-left text-xs">
                <thead className="bg-canvas text-xs font-semibold text-ink-secondary">
                  <tr>
                    <th scope="col" className="px-5 py-3.5">
                      Timestamp
                    </th>
                    <th scope="col" className="px-5 py-3.5">
                      Actor
                    </th>
                    <th scope="col" className="px-5 py-3.5">
                      Action
                    </th>
                    <th scope="col" className="px-5 py-3.5">
                      Resource
                    </th>
                    <th scope="col" className="px-5 py-3.5">
                      Outcome
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border bg-surface">
                  {auditLogs.map((entry) => (
                    <tr key={entry.id} className="hover:bg-canvas/70 transition-colors">
                      <td className="px-5 py-3.5 whitespace-nowrap tabular-nums text-ink-muted">
                        {formatTimestamp(entry.created_at)}
                      </td>
                      <td className="px-5 py-3.5 font-medium text-ink">
                        {entry.actor_email || entry.actor_id || 'System'}
                      </td>
                      <td className="px-5 py-3.5 font-mono text-xs text-ink">{entry.action}</td>
                      <td className="px-5 py-3.5 text-ink-secondary">
                        {formatLabel(entry.resource_type)}
                        {entry.resource_id ? (
                          <span className="ml-1.5 font-mono text-[11px] text-ink-muted">
                            {entry.resource_id.slice(0, 8)}
                          </span>
                        ) : null}
                      </td>
                      <td className="px-5 py-3.5 whitespace-nowrap">
                        <StatusBadge status={entry.outcome} showDot />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Mobile Stacked Cards */}
            <div className="divide-y divide-border md:hidden">
              {auditLogs.map((entry) => (
                <div key={entry.id} className="p-4 space-y-2 text-xs">
                  <div className="flex items-start justify-between gap-2">
                    <span className="font-mono font-semibold text-ink">{entry.action}</span>
                    <StatusBadge status={entry.outcome} showDot />
                  </div>
                  <div className="text-ink-secondary">
                    {entry.actor_email || entry.actor_id || 'System'}
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-ink-muted">
                    <span>
                      {formatLabel(entry.resource_type)}
                      {entry.resource_id ? ` · ${entry.resource_id.slice(0, 8)}` : ''}
                    </span>
                    <span className="tabular-nums">{formatTimestamp(entry.created_at)}</span>
                  </div>
                </div>
              ))}
            </div>

            {auditLogsQuery.data?.next_cursor && (
              <div className="flex justify-end border-t border-border bg-canvas px-5 py-3">
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => setCursor(auditLogsQuery.data?.next_cursor ?? null)}
                >
                  Next page
                </Button>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
