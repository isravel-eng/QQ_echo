import { useQuery } from '@tanstack/react-query';
import {
  AlertCircle,
  Clock,
  FileText,
  Globe,
  Info,
  Mail,
  MessageSquare,
  PlugZap,
  RefreshCw,
  Upload,
  Webhook,
} from 'lucide-react';
import { EmptyState } from '../components/EmptyState';
import { ErrorPanel } from '../components/ErrorPanel';
import { CardSkeleton } from '../components/LoadingSkeleton';
import { StatusBadge } from '../components/StatusBadge';
import { api } from '../services/api';
import type { SourceType } from '../types/api';
import { formatSourcePlatform, formatTimestamp } from '../utils/format';

function ConnectorIcon({ sourceType }: { sourceType: SourceType }) {
  const props = {
    className: 'h-4 w-4 text-ink-secondary',
    strokeWidth: 1.5,
    'aria-hidden': true as const,
  };
  switch (sourceType) {
    case 'gmail':
    case 'outlook':
      return <Mail {...props} />;
    case 'teams':
      return <MessageSquare {...props} />;
    case 'drive':
    case 'onedrive':
    case 'sharepoint':
      return <Globe {...props} />;
    case 'upload':
    case 'manual':
      return <Upload {...props} />;
    case 'webhook':
      return <Webhook {...props} />;
    default:
      return <FileText {...props} />;
  }
}

export function SourcesPage() {
  const sourcesQuery = useQuery({
    queryKey: ['sources'],
    queryFn: ({ signal }) => api.getSources(signal),
  });

  const sources = sourcesQuery.data?.items ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-border pb-5">
        <div>
          <p className="text-[11px] font-medium tracking-wider text-ink-muted uppercase">
            Ingestion Channels
          </p>
          <h1 className="editorial-heading mt-1 text-2xl sm:text-3xl font-semibold text-ink">
            Sources &amp; Connectors
          </h1>
          <p className="mt-1 text-sm text-ink-secondary">
            Live connector inventory reported by the backend. Sync schedules and credentials are managed outside the browser.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void sourcesQuery.refetch()}
          disabled={sourcesQuery.isFetching}
          className="inline-flex items-center gap-1.5 rounded border border-border-strong bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:bg-surface-recessed disabled:opacity-50"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${sourcesQuery.isFetching ? 'animate-spin' : ''}`}
            strokeWidth={1.5}
            aria-hidden="true"
          />
          Refresh
        </button>
      </div>

      {/* Honest architectural notice */}
      <div className="flex items-start gap-3 rounded-md border border-slate-border bg-slate-bg px-4 py-3 text-xs text-slate-text">
        <Info className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.5} aria-hidden="true" />
        <p className="leading-relaxed">
          External connectors (Gmail, Outlook, Microsoft Teams, Google Drive, OneDrive, SharePoint)
          remain <strong className="font-semibold">Not Configured</strong> until configured in the
          backend service or Activepieces automation workflows. OAuth tokens and webhook secrets are
          never stored or exposed in the browser.
        </p>
      </div>

      {sourcesQuery.isPending ? (
        <CardSkeleton count={4} />
      ) : sourcesQuery.isError ? (
        <ErrorPanel
          error={sourcesQuery.error}
          title="Unable to load connector sources"
          onRetry={() => void sourcesQuery.refetch()}
        />
      ) : sources.length === 0 ? (
        <EmptyState
          icon={<PlugZap className="h-5 w-5" strokeWidth={1.5} aria-hidden="true" />}
          title="No source connectors reported"
          description="The backend returned an empty connector registry."
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {sources.map((source) => (
            <article
              key={source.id}
              className="card-surface rounded-md p-5 flex flex-col justify-between space-y-4"
            >
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-3 min-w-0">
                    <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded border border-border bg-surface-recessed">
                      <ConnectorIcon sourceType={source.source_type} />
                    </div>
                    <div className="min-w-0">
                      <h2 className="truncate text-sm font-semibold text-ink">
                        {source.name || formatSourcePlatform(source.source_type)}
                      </h2>
                      <p className="text-xs text-ink-muted">
                        {formatSourcePlatform(source.source_type)}
                      </p>
                    </div>
                  </div>
                  <StatusBadge status={source.status} />
                </div>

                {source.note && (
                  <p className="text-xs leading-relaxed text-ink-secondary">{source.note}</p>
                )}

                {source.last_error && (
                  <div
                    role="alert"
                    className="flex items-start gap-2 rounded border border-crimson-border bg-crimson-bg px-3 py-2 text-xs text-crimson-text"
                  >
                    <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" strokeWidth={1.5} aria-hidden="true" />
                    <span>{source.last_error}</span>
                  </div>
                )}
              </div>

              <dl className="grid grid-cols-2 gap-3 border-t border-border pt-3 text-xs">
                <div>
                  <dt className="text-[11px] text-ink-muted">Documents processed</dt>
                  <dd className="mt-0.5 font-semibold tabular-nums text-ink">
                    {source.documents_processed.toLocaleString()}
                  </dd>
                </div>
                <div>
                  <dt className="text-[11px] text-ink-muted">Authorized account</dt>
                  <dd className="mt-0.5 truncate font-medium text-ink-secondary">
                    {source.account || 'Not configured'}
                  </dd>
                </div>
                <div className="col-span-2 flex items-center gap-1.5 text-[11px] tabular-nums text-ink-muted">
                  <Clock className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
                  <span>
                    Last sync:{' '}
                    {source.last_sync_at ? formatTimestamp(source.last_sync_at) : 'Never synced'}
                  </span>
                </div>
              </dl>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
