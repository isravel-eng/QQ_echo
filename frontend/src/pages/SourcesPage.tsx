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
import { Button } from '../components/ui/Button';
import { PageHeader } from '../components/ui/PageHeader';
import { api } from '../services/api';
import type { SourceItem, SourceType } from '../types/api';
import { formatSourcePlatform, formatTimestamp } from '../utils/format';

interface SourceCategoryGroup {
  key: string;
  label: string;
  items: SourceItem[];
}

function getSourceCategory(sourceType: SourceType): { key: string; label: string; order: number } {
  switch (sourceType) {
    case 'upload':
    case 'manual':
      return { key: 'manual', label: 'Manual Knowledge', order: 1 };
    case 'gmail':
    case 'outlook':
      return { key: 'email', label: 'Email Channels', order: 2 };
    case 'teams':
      return { key: 'meetings', label: 'Meetings & Collaboration', order: 3 };
    case 'drive':
    case 'onedrive':
    case 'sharepoint':
      return { key: 'documents', label: 'Document Platforms', order: 4 };
    default:
      return { key: 'automation', label: 'Automation & Webhooks', order: 5 };
  }
}

function groupSources(sources: SourceItem[]): SourceCategoryGroup[] {
  const map = new Map<string, { label: string; order: number; items: SourceItem[] }>();
  for (const source of sources) {
    const cat = getSourceCategory(source.source_type);
    const existing = map.get(cat.key);
    if (existing) {
      existing.items.push(source);
    } else {
      map.set(cat.key, { label: cat.label, order: cat.order, items: [source] });
    }
  }
  return Array.from(map.entries())
    .sort((a, b) => a[1].order - b[1].order)
    .map(([key, val]) => ({ key, label: val.label, items: val.items }));
}

function ConnectorIcon({ sourceType }: { sourceType: SourceType }) {
  const props = {
    className: 'h-4 w-4',
    strokeWidth: 1.75,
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
  const groups = groupSources(sources);
  const connectedCount = sources.filter((s) => s.status === 'connected').length;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Ingestion Channels"
        title="Sources & Connectors"
        description="Live connector inventory reported by the backend. Sync schedules and credentials are managed outside the browser."
        meta={
          sources.length > 0 ? (
            <p className="text-xs tabular-nums text-ink-muted">
              {connectedCount} connected · {sources.length - connectedCount} not configured
            </p>
          ) : undefined
        }
        actions={
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void sourcesQuery.refetch()}
            disabled={sourcesQuery.isFetching}
            iconLeft={
              <RefreshCw
                className={`h-3.5 w-3.5 ${sourcesQuery.isFetching ? 'animate-spin' : ''}`}
                strokeWidth={1.75}
                aria-hidden="true"
              />
            }
          >
            Refresh
          </Button>
        }
      />

      {/* Honest Architectural Notice */}
      <div className="flex items-start gap-3 rounded-xl border border-info-border bg-info-bg/70 px-4 py-3.5 text-xs text-info-text">
        <Info className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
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
          icon={<PlugZap className="h-5 w-5 text-accent" strokeWidth={1.75} aria-hidden="true" />}
          title="No source connectors reported"
          description="The backend returned an empty connector registry."
        />
      ) : (
        <div className="space-y-8">
          {groups.map((group) => (
            <section key={group.key} aria-label={group.label} className="space-y-3.5">
              <div className="flex items-center justify-between border-b border-border pb-2">
                <h2 className="text-xs font-semibold tracking-wider text-ink-muted uppercase">
                  {group.label}
                </h2>
                <span className="text-xs tabular-nums text-ink-muted">
                  {group.items.length} {group.items.length === 1 ? 'channel' : 'channels'}
                </span>
              </div>

              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                {group.items.map((source) => {
                  const isConnected = source.status === 'connected';
                  return (
                    <article
                      key={source.id}
                      className={`rounded-xl border p-5 flex flex-col justify-between space-y-4 ${
                        isConnected
                          ? 'card-surface border-border'
                          : 'border-border bg-canvas/80'
                      }`}
                    >
                      <div className="space-y-3">
                        <div className="flex items-start justify-between gap-3">
                          <div className="flex items-center gap-3 min-w-0">
                            <div
                              className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border ${
                                isConnected
                                  ? 'border-accent-border bg-accent-soft text-accent'
                                  : 'border-border bg-surface text-ink-muted'
                              }`}
                            >
                              <ConnectorIcon sourceType={source.source_type} />
                            </div>
                            <div className="min-w-0">
                              <h3 className="truncate text-sm font-semibold text-ink">
                                {source.name || formatSourcePlatform(source.source_type)}
                              </h3>
                              <p className="text-xs text-ink-muted">
                                {formatSourcePlatform(source.source_type)}
                              </p>
                            </div>
                          </div>
                          <StatusBadge status={source.status} showDot />
                        </div>

                        {source.note && (
                          <p className="text-xs leading-relaxed text-ink-secondary">
                            {source.note}
                          </p>
                        )}

                        {source.last_error && (
                          <div
                            role="alert"
                            className="flex items-start gap-2 rounded-lg border border-crimson-border bg-crimson-bg px-3.5 py-2.5 text-xs text-crimson-text"
                          >
                            <AlertCircle
                              className="mt-0.5 h-3.5 w-3.5 shrink-0"
                              strokeWidth={1.75}
                              aria-hidden="true"
                            />
                            <span>{source.last_error}</span>
                          </div>
                        )}
                      </div>

                      <dl className="grid grid-cols-2 gap-3 border-t border-border pt-3.5 text-xs">
                        <div>
                          <dt className="text-ink-muted">Documents processed</dt>
                          <dd className="mt-0.5 font-semibold tabular-nums text-ink">
                            {source.documents_processed.toLocaleString()}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-ink-muted">Authorized account</dt>
                          <dd className="mt-0.5 truncate font-medium text-ink-secondary">
                            {source.account || 'Not configured'}
                          </dd>
                        </div>
                        <div className="col-span-2 flex items-center gap-1.5 text-xs tabular-nums text-ink-muted">
                          <Clock className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                          <span>
                            Last sync:{' '}
                            {source.last_sync_at
                              ? formatTimestamp(source.last_sync_at)
                              : 'Never synced'}
                          </span>
                        </div>
                      </dl>
                    </article>
                  );
                })}
              </div>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
