import { useQuery } from '@tanstack/react-query';
import { Cpu, Globe, ShieldAlert, ShieldCheck } from 'lucide-react';
import { useState } from 'react';
import { EmptyState } from '../components/EmptyState';
import { ErrorPanel } from '../components/ErrorPanel';
import { TableSkeleton } from '../components/LoadingSkeleton';
import { StatusBadge } from '../components/StatusBadge';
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
      <div className="border-b border-border pb-5">
        <p className="text-[11px] font-medium tracking-wider text-ink-muted uppercase">
          Governance &amp; Runtime Transparency
        </p>
        <h1 className="editorial-heading mt-1 text-2xl sm:text-3xl font-semibold text-ink">
          Settings &amp; Governance
        </h1>
        <p className="mt-1 text-sm text-ink-secondary">
          Deployment runtime configuration, AI provider mode, data privacy notice, and role-gated audit trail.
        </p>
      </div>

      {/* Prominent Privacy & Synthetic Data Notice */}
      <section
        aria-label="Privacy and synthetic data notice"
        className="rounded-md border border-ochre-border bg-ochre-bg p-5 flex items-start gap-3.5"
      >
        <ShieldAlert
          className="mt-0.5 h-5 w-5 shrink-0 text-ochre-text"
          strokeWidth={1.5}
          aria-hidden="true"
        />
        <div className="space-y-1 text-xs leading-relaxed text-ochre-text">
          <h2 className="text-sm font-semibold">
            Privacy &amp; Synthetic Data Notice
          </h2>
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
        <section aria-label="AI provider and embedding status" className="card-surface rounded-md p-5 space-y-4">
          <div className="flex items-center justify-between border-b border-border pb-3">
            <div className="flex items-center gap-2">
              <Cpu className="h-4 w-4 text-accent" strokeWidth={1.5} aria-hidden="true" />
              <h2 className="editorial-heading text-base font-semibold text-ink">
                AI &amp; Embedding Runtime
              </h2>
            </div>
            {mode && (
              <StatusBadge
                status={mode.llm_live ? 'live' : 'mock'}
                label={mode.llm_live ? 'Live LLM' : 'Mock AI Mode'}
              />
            )}
          </div>

          {mode ? (
            <dl className="grid grid-cols-2 gap-4 text-xs">
              <div>
                <dt className="text-[11px] text-ink-muted">Authentication mode</dt>
                <dd className="mt-0.5 font-medium text-ink">{formatLabel(mode.auth_mode)}</dd>
              </div>
              <div>
                <dt className="text-[11px] text-ink-muted">Demo dataset</dt>
                <dd className="mt-0.5 font-medium text-ink">
                  {mode.demo_mode ? 'Enabled (Synthetic)' : 'Disabled'}
                </dd>
              </div>
              <div>
                <dt className="text-[11px] text-ink-muted">LLM provider</dt>
                <dd className="mt-0.5 font-medium text-ink">
                  {mode.llm_provider.toUpperCase()}
                  {mode.llm_target_type ? ` (${formatLabel(mode.llm_target_type)})` : ''}
                </dd>
              </div>
              <div>
                <dt className="text-[11px] text-ink-muted">LLM model / Stack</dt>
                <dd className="mt-0.5 font-mono text-[11px] text-ink">{mode.llm_model ?? 'None (Mock)'}</dd>
              </div>
              <div>
                <dt className="text-[11px] text-ink-muted">GitHub OAuth connector</dt>
                <dd className="mt-0.5 font-medium text-ink">
                  {mode.adaption_github_connector_enabled
                    ? 'Adaption-managed OAuth (read-only)'
                    : 'Disabled'}
                </dd>
              </div>
              <div>
                <dt className="text-[11px] text-ink-muted">Direct MCP OAuth 2.1</dt>
                <dd className="mt-0.5 font-medium text-ink">
                  {mode.adaption_mcp_oauth_enabled ? 'Enabled (Opt-in)' : 'Disabled by default'}
                </dd>
              </div>
              <div>
                <dt className="text-[11px] text-ink-muted">Embedding provider</dt>
                <dd className="mt-0.5 font-medium text-ink">{mode.embedding_provider}</dd>
              </div>
              <div>
                <dt className="text-[11px] text-ink-muted">Embedding model &amp; dim</dt>
                <dd className="mt-0.5 font-mono text-[11px] tabular-nums text-ink">
                  {mode.embedding_model} ({mode.embedding_dimension}d)
                </dd>
              </div>
            </dl>
          ) : (
            <p className="text-xs text-ink-muted">Mode details unavailable.</p>
          )}
        </section>

        <section aria-label="Session and endpoint configuration" className="card-surface rounded-md p-5 space-y-4">
          <div className="flex items-center justify-between border-b border-border pb-3">
            <div className="flex items-center gap-2">
              <Globe className="h-4 w-4 text-accent" strokeWidth={1.5} aria-hidden="true" />
              <h2 className="editorial-heading text-base font-semibold text-ink">
                Session &amp; API Configuration
              </h2>
            </div>
            {user && <StatusBadge status={user.role} />}
          </div>

          <dl className="space-y-3 text-xs">
            <div className="flex justify-between gap-4">
              <dt className="text-ink-muted">Organization</dt>
              <dd className="font-medium text-ink">{organization?.name ?? '—'}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-ink-muted">Signed-in user</dt>
              <dd className="font-medium text-ink">
                {user ? `${user.name} (${user.email})` : '—'}
              </dd>
            </div>
            <div>
              <dt className="text-ink-muted">Public API Base URL (VITE_API_BASE_URL)</dt>
              <dd className="mt-1 rounded border border-border bg-surface-recessed px-2.5 py-1.5 font-mono text-[11px] text-ink break-all">
                {API_BASE_URL}
              </dd>
            </div>
            <div>
              <dt className="text-ink-muted">Granted permissions ({permissions.length})</dt>
              <dd className="mt-1.5 flex flex-wrap gap-1.5">
                {permissions.length === 0 ? (
                  <span className="text-ink-muted">None listed</span>
                ) : (
                  permissions.map((perm) => (
                    <span
                      key={perm}
                      className="rounded-sm border border-border bg-canvas px-2 py-0.5 font-mono text-[10px] text-ink-secondary"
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
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-accent" strokeWidth={1.5} aria-hidden="true" />
          <h2 className="editorial-heading text-lg font-semibold text-ink">
            Governance Audit Logs
          </h2>
        </div>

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
          <div className="card-surface rounded-md overflow-hidden">
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-border text-left text-xs">
                <thead className="bg-surface-recessed text-[11px] font-semibold tracking-wider text-ink-muted uppercase">
                  <tr>
                    <th scope="col" className="px-4 py-3">
                      Timestamp
                    </th>
                    <th scope="col" className="px-4 py-3">
                      Actor
                    </th>
                    <th scope="col" className="px-4 py-3">
                      Action
                    </th>
                    <th scope="col" className="px-4 py-3">
                      Resource
                    </th>
                    <th scope="col" className="px-4 py-3">
                      Outcome
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border bg-surface">
                  {auditLogs.map((entry) => (
                    <tr key={entry.id} className="hover:bg-canvas/70">
                      <td className="px-4 py-3 whitespace-nowrap tabular-nums text-ink-muted">
                        {formatTimestamp(entry.created_at)}
                      </td>
                      <td className="px-4 py-3 text-ink">
                        {entry.actor_email || entry.actor_id || 'System'}
                      </td>
                      <td className="px-4 py-3 font-mono text-[11px] text-ink">
                        {entry.action}
                      </td>
                      <td className="px-4 py-3 text-ink-secondary">
                        {formatLabel(entry.resource_type)}
                        {entry.resource_id ? (
                          <span className="ml-1.5 font-mono text-[11px] text-ink-muted">
                            {entry.resource_id.slice(0, 8)}
                          </span>
                        ) : null}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap">
                        <StatusBadge status={entry.outcome} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {auditLogsQuery.data?.next_cursor && (
              <div className="flex justify-end border-t border-border bg-canvas px-4 py-3">
                <button
                  type="button"
                  onClick={() => setCursor(auditLogsQuery.data?.next_cursor ?? null)}
                  className="rounded border border-border-strong bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:bg-surface-recessed"
                >
                  Next page
                </button>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
