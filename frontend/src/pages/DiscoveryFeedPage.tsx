import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { RefreshCw, Sparkles } from 'lucide-react';
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { DiscoveryCard } from '../components/DiscoveryCard';
import { EmptyState } from '../components/EmptyState';
import { ErrorPanel } from '../components/ErrorPanel';
import { CardSkeleton } from '../components/LoadingSkeleton';
import { Button } from '../components/ui/Button';
import { FilterToolbar } from '../components/ui/FilterToolbar';
import { PageHeader } from '../components/ui/PageHeader';
import { api } from '../services/api';
import type {
  DiscoveryItem,
  DiscoverySort,
  DiscoveryStatus,
  FeedbackStatus,
  PaginatedList,
} from '../types/api';

const STATUS_OPTIONS: Array<{ value: DiscoveryStatus | ''; label: string }> = [
  { value: '', label: 'All statuses' },
  { value: 'candidate', label: 'Candidate' },
  { value: 'surfaced', label: 'Surfaced' },
  { value: 'confirmed_useful', label: 'Confirmed useful' },
  { value: 'dismissed', label: 'Dismissed' },
  { value: 'resolved', label: 'Resolved' },
];

const SORT_OPTIONS: Array<{ value: DiscoverySort; label: string }> = [
  { value: 'relevance', label: 'Highest relevance' },
  { value: 'overlooked', label: 'Most potentially overlooked' },
  { value: 'recent', label: 'Most recent' },
];

export function DiscoveryFeedPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();

  const projectId = searchParams.get('project_id') || '';
  const status = (searchParams.get('status') || '') as DiscoveryStatus | '';
  const sort = (searchParams.get('sort') || 'relevance') as DiscoverySort;

  const [pendingDiscoveryId, setPendingDiscoveryId] = useState<string | null>(null);
  const [dismissTarget, setDismissTarget] = useState<DiscoveryItem | null>(null);
  const [dismissNote, setDismissNote] = useState('');
  const [feedbackError, setFeedbackError] = useState<unknown>(null);

  const updateParam = (key: string, value: string) => {
    const next = new URLSearchParams(searchParams);
    if (value) {
      next.set(key, value);
    } else {
      next.delete(key);
    }
    setSearchParams(next, { replace: true });
  };

  const projectsQuery = useQuery({
    queryKey: ['projects'],
    queryFn: ({ signal }) => api.getProjects(signal),
  });

  const discoveriesQueryKey = ['discoveries', projectId, status, sort] as const;

  const discoveriesQuery = useQuery({
    queryKey: discoveriesQueryKey,
    queryFn: ({ signal }) =>
      api.getDiscoveries(
        {
          project_id: projectId || undefined,
          status: status || undefined,
          sort,
          limit: 20,
        },
        signal,
      ),
  });

  // Strictly non-optimistic: only updates UI after server confirms PATCH
  const feedbackMutation = useMutation({
    mutationFn: ({
      discoveryId,
      nextStatus,
      feedback,
    }: {
      discoveryId: string;
      nextStatus: FeedbackStatus;
      feedback?: string;
    }) =>
      api.submitDiscoveryFeedback(discoveryId, {
        status: nextStatus,
        feedback: feedback?.trim() ? feedback.trim() : undefined,
      }),
    onMutate: ({ discoveryId }) => {
      setPendingDiscoveryId(discoveryId);
      setFeedbackError(null);
    },
    onSuccess: (updatedItem) => {
      queryClient.setQueryData<PaginatedList<DiscoveryItem>>(discoveriesQueryKey, (prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          items: prev.items.map((item) =>
            item.discovery_id === updatedItem.discovery_id ? updatedItem : item,
          ),
        };
      });
      setDismissTarget(null);
      setDismissNote('');
    },
    onError: (err) => {
      setFeedbackError(err);
    },
    onSettled: () => {
      setPendingDiscoveryId(null);
    },
  });

  const handleConfirmUseful = (item: DiscoveryItem) => {
    if (feedbackMutation.isPending) return;
    feedbackMutation.mutate({
      discoveryId: item.discovery_id,
      nextStatus: 'confirmed_useful',
    });
  };

  const handleConfirmDismiss = () => {
    if (!dismissTarget || feedbackMutation.isPending) return;
    feedbackMutation.mutate({
      discoveryId: dismissTarget.discovery_id,
      nextStatus: 'dismissed',
      feedback: dismissNote,
    });
  };

  const items = discoveriesQuery.data?.items ?? [];

  return (
    <div className="space-y-6">
      {/* Header */}
      <PageHeader
        eyebrow="Proactive Cross-Project Recall"
        title="Forgotten Knowledge"
        description="Historical lessons and incidents worth revisiting when relevant to active engineering work."
        actions={
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void discoveriesQuery.refetch()}
            disabled={discoveriesQuery.isFetching}
            iconLeft={
              <RefreshCw
                className={`h-3.5 w-3.5 ${discoveriesQuery.isFetching ? 'animate-spin' : ''}`}
                strokeWidth={1.75}
                aria-hidden="true"
              />
            }
          >
            Refresh
          </Button>
        }
      />

      {/* Filter Bar */}
      <FilterToolbar label="Discovery filters">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div>
            <label htmlFor="disc-project" className="block text-xs font-medium text-ink-secondary">
              Project
            </label>
            <select
              id="disc-project"
              value={projectId}
              onChange={(e) => updateParam('project_id', e.target.value)}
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
            <label htmlFor="disc-status" className="block text-xs font-medium text-ink-secondary">
              Status
            </label>
            <select
              id="disc-status"
              value={status}
              onChange={(e) => updateParam('status', e.target.value)}
              className="echo-control-compact mt-1"
            >
              {STATUS_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="disc-sort" className="block text-xs font-medium text-ink-secondary">
              Sort order
            </label>
            <select
              id="disc-sort"
              value={sort}
              onChange={(e) => updateParam('sort', e.target.value)}
              className="echo-control-compact mt-1"
            >
              {SORT_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
        </div>
      </FilterToolbar>

      {feedbackError !== null && (
        <ErrorPanel
          error={feedbackError}
          title="Could not save discovery feedback"
          onRetry={() => setFeedbackError(null)}
        />
      )}

      {/* Results */}
      {discoveriesQuery.isPending ? (
        <CardSkeleton count={3} />
      ) : discoveriesQuery.isError ? (
        <ErrorPanel
          error={discoveriesQuery.error}
          title="Unable to load discoveries"
          onRetry={() => void discoveriesQuery.refetch()}
        />
      ) : items.length === 0 ? (
        <EmptyState
          icon={<Sparkles className="h-5 w-5 text-accent" strokeWidth={1.75} aria-hidden="true" />}
          title="No discoveries found"
          description="No potentially overlooked historical records match your active filters. Try clearing filters or ingesting a new project document."
          action={
            projectId || status ? (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setSearchParams({}, { replace: true })}
              >
                Clear filters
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
      ) : (
        <div className="space-y-4">
          <div className="flex items-center justify-between text-xs text-ink-muted tabular-nums">
            <span>
              Showing {items.length} {items.length === 1 ? 'discovery' : 'discoveries'}
            </span>
            {(projectId || status) && (
              <button
                type="button"
                onClick={() => setSearchParams({}, { replace: true })}
                className="font-medium text-accent hover:underline cursor-pointer"
              >
                Clear filters
              </button>
            )}
          </div>
          {items.map((discovery) => (
            <DiscoveryCard
              key={discovery.discovery_id}
              discovery={discovery}
              isUpdating={pendingDiscoveryId === discovery.discovery_id}
              onConfirmUseful={handleConfirmUseful}
              onRequestDismiss={(item) => {
                setDismissTarget(item);
                setDismissNote('');
              }}
            />
          ))}
        </div>
      )}

      {/* Dismiss Confirmation Dialog */}
      <ConfirmDialog
        open={Boolean(dismissTarget)}
        title="Dismiss this discovery?"
        description={
          dismissTarget
            ? `Dismissing "${dismissTarget.title}" marks it as not applicable to the current trigger context. This action is recorded in the backend.`
            : ''
        }
        confirmLabel="Dismiss Discovery"
        isSubmitting={feedbackMutation.isPending}
        onConfirm={handleConfirmDismiss}
        onCancel={() => {
          if (!feedbackMutation.isPending) {
            setDismissTarget(null);
            setDismissNote('');
          }
        }}
      >
        <div>
          <label
            htmlFor="dismiss-feedback-note"
            className="block text-xs font-medium text-ink"
          >
            Optional feedback note
          </label>
          <textarea
            id="dismiss-feedback-note"
            rows={3}
            value={dismissNote}
            onChange={(e) => setDismissNote(e.target.value)}
            placeholder="Explain why this historical match is not relevant (optional)"
            className="echo-input mt-1.5 text-xs"
          />
        </div>
      </ConfirmDialog>
    </div>
  );
}
