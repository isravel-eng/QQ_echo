import { useQuery, useQueryClient } from '@tanstack/react-query';
import { FileUp, RefreshCw, Upload } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { EmptyState } from '../components/EmptyState';
import { ErrorPanel } from '../components/ErrorPanel';
import { FileDropzone } from '../components/FileDropzone';
import { JobProgress } from '../components/JobProgress';
import { TableSkeleton } from '../components/LoadingSkeleton';
import { StatusBadge } from '../components/StatusBadge';
import { Button } from '../components/ui/Button';
import { PageHeader } from '../components/ui/PageHeader';
import { SectionHeader } from '../components/ui/SectionHeader';
import { useAuth } from '../contexts/AuthContext';
import { api } from '../services/api';
import type {
  JobStatus,
  KnowledgeType,
  UploadDocumentResponse,
  VisibilityLevel,
} from '../types/api';
import { formatLabel, formatTimestamp } from '../utils/format';

const KNOWLEDGE_TYPE_OPTIONS: KnowledgeType[] = [
  'incident',
  'report',
  'decision',
  'meeting_note',
  'project_update',
  'technical_discussion',
  'email',
  'other',
];

const JOB_STATUS_FILTERS: Array<{ value: JobStatus | ''; label: string }> = [
  { value: '', label: 'All statuses' },
  { value: 'queued', label: 'Queued' },
  { value: 'processing', label: 'Processing' },
  { value: 'completed', label: 'Completed' },
  { value: 'failed', label: 'Failed' },
  { value: 'skipped', label: 'Skipped' },
];

export function DocumentsPage() {
  const { hasRole } = useAuth();
  const queryClient = useQueryClient();

  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [projectId, setProjectId] = useState('');
  const [knowledgeType, setKnowledgeType] = useState<KnowledgeType>('incident');
  const [eventDate, setEventDate] = useState('');
  const [visibility, setVisibility] = useState<VisibilityLevel>('organization');

  const [isUploading, setIsUploading] = useState(false);
  const [uploadError, setUploadError] = useState<unknown>(null);
  const [activeUpload, setActiveUpload] = useState<UploadDocumentResponse | null>(null);

  const [statusFilter, setStatusFilter] = useState<JobStatus | ''>('');
  const [cursor, setCursor] = useState<string | null>(null);

  const canSetVisibility = hasRole('admin', 'analyst');

  const projectsQuery = useQuery({
    queryKey: ['projects'],
    queryFn: ({ signal }) => api.getProjects(signal),
  });

  const jobsQuery = useQuery({
    queryKey: ['ingestion-jobs', statusFilter, cursor],
    queryFn: ({ signal }) =>
      api.getIngestionJobs(
        {
          status: statusFilter || undefined,
          limit: 20,
          cursor,
        },
        signal,
      ),
  });

  const handleUploadSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isUploading) return;

    if (!file) {
      setFileError('Select a PDF, DOCX, TXT, or MD file (max 5 MB) to upload.');
      return;
    }

    setFileError(null);
    setUploadError(null);
    setIsUploading(true);

    try {
      const response = await api.uploadDocument({
        file,
        project_id: projectId || undefined,
        knowledge_type: knowledgeType,
        event_date: eventDate ? `${eventDate}T00:00:00Z` : undefined,
        visibility: canSetVisibility ? visibility : 'organization',
      });
      setActiveUpload(response);
      setFile(null);
      void queryClient.invalidateQueries({ queryKey: ['ingestion-jobs'] });
    } catch (err) {
      setUploadError(err);
    } finally {
      setIsUploading(false);
    }
  };

  const jobs = jobsQuery.data?.items ?? [];

  return (
    <div className="space-y-8">
      {/* Header */}
      <PageHeader
        eyebrow="Knowledge Ingestion"
        title="Documents & Upload"
        description="Ingest project reports, postmortems, and notes into organizational memory and track asynchronous processing jobs."
      />

      {/* Upload Workspace */}
      <section aria-label="Upload document" className="card-surface rounded-xl p-6">
        <form onSubmit={handleUploadSubmit} className="space-y-5" noValidate>
          <SectionHeader
            title="Upload Source Record"
            description="Uploaded files are queued for text extraction, chunking, embedding, and cross-project discovery matching."
          />

          <FileDropzone
            file={file}
            error={fileError}
            disabled={isUploading}
            onSelect={(picked, err) => {
              setFile(picked);
              setFileError(err);
              setUploadError(null);
            }}
          />

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <label htmlFor="upload-project" className="block text-xs font-medium text-ink">
                Project
              </label>
              <select
                id="upload-project"
                value={projectId}
                onChange={(e) => setProjectId(e.target.value)}
                disabled={isUploading}
                className="echo-input mt-1.5 text-xs"
              >
                <option value="">Unassigned / organization-wide</option>
                {projectsQuery.data?.items.map((proj) => (
                  <option key={proj.id} value={proj.id}>
                    {proj.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="upload-type" className="block text-xs font-medium text-ink">
                Knowledge type
              </label>
              <select
                id="upload-type"
                value={knowledgeType}
                onChange={(e) => setKnowledgeType(e.target.value as KnowledgeType)}
                disabled={isUploading}
                className="echo-input mt-1.5 text-xs"
              >
                {KNOWLEDGE_TYPE_OPTIONS.map((kt) => (
                  <option key={kt} value={kt}>
                    {formatLabel(kt)}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="upload-event-date" className="block text-xs font-medium text-ink">
                Event date (optional)
              </label>
              <input
                id="upload-event-date"
                type="date"
                value={eventDate}
                onChange={(e) => setEventDate(e.target.value)}
                disabled={isUploading}
                className="echo-input mt-1.5 text-xs tabular-nums"
              />
            </div>

            {canSetVisibility && (
              <div>
                <label htmlFor="upload-visibility" className="block text-xs font-medium text-ink">
                  Access visibility
                </label>
                <select
                  id="upload-visibility"
                  value={visibility}
                  onChange={(e) => setVisibility(e.target.value as VisibilityLevel)}
                  disabled={isUploading}
                  className="echo-input mt-1.5 text-xs"
                >
                  <option value="organization">Organization-wide</option>
                  <option value="restricted">Restricted (ACL)</option>
                </select>
              </div>
            )}
          </div>

          {uploadError !== null && (
            <ErrorPanel error={uploadError} title="Document upload failed" />
          )}

          <div className="flex justify-end border-t border-border pt-4">
            <Button
              type="submit"
              variant="primary"
              size="md"
              loading={isUploading}
              iconLeft={<Upload className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />}
            >
              {isUploading ? 'Uploading...' : 'Upload & Queue Ingestion'}
            </Button>
          </div>
        </form>
      </section>

      {/* Active Job Polling Progress */}
      {activeUpload && (
        <JobProgress
          key={activeUpload.job_id}
          jobId={activeUpload.job_id}
          initialDocumentId={activeUpload.document_id}
          deduplicated={activeUpload.deduplicated}
          onTerminal={() => {
            void queryClient.invalidateQueries({ queryKey: ['ingestion-jobs'] });
            void queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] });
          }}
        />
      )}

      {/* Ingestion Jobs History */}
      <section aria-label="Ingestion jobs history" className="space-y-4">
        <SectionHeader
          title="Ingestion Job History"
          description="Durable PostgreSQL ingestion queue history with stage progress and retry counts."
          actions={
            <div className="flex items-center gap-2.5">
              <label htmlFor="jobs-status-filter" className="sr-only">
                Filter jobs by status
              </label>
              <select
                id="jobs-status-filter"
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value as JobStatus | '');
                  setCursor(null);
                }}
                className="echo-control-compact w-auto"
              >
                {JOB_STATUS_FILTERS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>

              <Button
                variant="secondary"
                size="sm"
                onClick={() => void jobsQuery.refetch()}
                disabled={jobsQuery.isFetching}
                iconLeft={
                  <RefreshCw
                    className={`h-3.5 w-3.5 ${jobsQuery.isFetching ? 'animate-spin' : ''}`}
                    strokeWidth={1.75}
                    aria-hidden="true"
                  />
                }
              >
                Refresh
              </Button>
            </div>
          }
        />

        {jobsQuery.isPending ? (
          <TableSkeleton rows={5} />
        ) : jobsQuery.isError ? (
          <ErrorPanel
            error={jobsQuery.error}
            title="Could not load ingestion jobs"
            onRetry={() => void jobsQuery.refetch()}
          />
        ) : jobs.length === 0 ? (
          <EmptyState
            icon={<FileUp className="h-5 w-5 text-accent" strokeWidth={1.75} aria-hidden="true" />}
            title="No ingestion jobs found"
            description="Upload a supported document above or clear the status filter to view past ingestion jobs."
          />
        ) : (
          <div className="card-surface rounded-xl overflow-hidden">
            {/* Desktop Table */}
            <div className="hidden md:block overflow-x-auto">
              <table className="min-w-full divide-y divide-border text-left text-xs">
                <thead className="bg-canvas text-xs font-semibold text-ink-secondary">
                  <tr>
                    <th scope="col" className="px-5 py-3.5">
                      Document
                    </th>
                    <th scope="col" className="px-5 py-3.5">
                      Status
                    </th>
                    <th scope="col" className="px-5 py-3.5">
                      Stage
                    </th>
                    <th scope="col" className="px-5 py-3.5 text-right">
                      Units
                    </th>
                    <th scope="col" className="px-5 py-3.5 text-right">
                      Attempts
                    </th>
                    <th scope="col" className="px-5 py-3.5">
                      Updated
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border bg-surface">
                  {jobs.map((job) => (
                    <tr key={job.job_id} className="hover:bg-canvas/70 transition-colors">
                      <td className="px-5 py-3.5">
                        <div className="font-medium text-ink">
                          {job.document_title || 'Untitled document'}
                        </div>
                        <div className="font-mono text-[11px] text-ink-muted">
                          {job.job_id.slice(0, 8)}
                        </div>
                        {job.error && (
                          <div className="mt-1 rounded-md border border-crimson-border bg-crimson-bg px-2.5 py-1 text-[11px] text-crimson-text">
                            {job.error}
                          </div>
                        )}
                      </td>
                      <td className="px-5 py-3.5 whitespace-nowrap">
                        <StatusBadge status={job.status} showDot />
                      </td>
                      <td className="px-5 py-3.5 whitespace-nowrap text-ink-secondary">
                        {job.stage ? formatLabel(job.stage) : '—'}
                      </td>
                      <td className="px-5 py-3.5 text-right font-medium tabular-nums text-ink">
                        {job.knowledge_units_count ?? '—'}
                      </td>
                      <td className="px-5 py-3.5 text-right tabular-nums text-ink-secondary">
                        {job.attempts}
                      </td>
                      <td className="px-5 py-3.5 whitespace-nowrap tabular-nums text-ink-muted">
                        {formatTimestamp(job.updated_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Mobile Stacked Cards (zero horizontal overflow) */}
            <div className="divide-y divide-border md:hidden">
              {jobs.map((job) => (
                <div key={job.job_id} className="p-4 space-y-2.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="truncate text-sm font-medium text-ink">
                        {job.document_title || 'Untitled document'}
                      </div>
                      <div className="font-mono text-[11px] text-ink-muted">
                        {job.job_id.slice(0, 8)}
                      </div>
                    </div>
                    <StatusBadge status={job.status} showDot />
                  </div>
                  <dl className="grid grid-cols-3 gap-2 text-xs">
                    <div>
                      <dt className="text-ink-muted">Stage</dt>
                      <dd className="font-medium text-ink-secondary">
                        {job.stage ? formatLabel(job.stage) : '—'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-ink-muted">Units</dt>
                      <dd className="font-medium tabular-nums text-ink">
                        {job.knowledge_units_count ?? '—'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-ink-muted">Attempts</dt>
                      <dd className="font-medium tabular-nums text-ink-secondary">
                        {job.attempts}
                      </dd>
                    </div>
                  </dl>
                  <p className="text-[11px] tabular-nums text-ink-muted">
                    Updated {formatTimestamp(job.updated_at)}
                  </p>
                  {job.error && (
                    <p className="rounded-lg border border-crimson-border bg-crimson-bg px-3 py-2 text-xs text-crimson-text">
                      {job.error}
                    </p>
                  )}
                </div>
              ))}
            </div>

            {jobsQuery.data?.next_cursor && (
              <div className="flex justify-end border-t border-border bg-canvas px-5 py-3">
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => setCursor(jobsQuery.data?.next_cursor ?? null)}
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
