import { useQuery, useQueryClient } from '@tanstack/react-query';
import { FileUp, Loader2, RefreshCw, Upload } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { EmptyState } from '../components/EmptyState';
import { ErrorPanel } from '../components/ErrorPanel';
import { FileDropzone } from '../components/FileDropzone';
import { JobProgress } from '../components/JobProgress';
import { TableSkeleton } from '../components/LoadingSkeleton';
import { StatusBadge } from '../components/StatusBadge';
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
      <div className="border-b border-border pb-5">
        <p className="text-[11px] font-medium tracking-wider text-ink-muted uppercase">
          Knowledge Ingestion
        </p>
        <h1 className="editorial-heading mt-1 text-2xl sm:text-3xl font-semibold text-ink">
          Documents &amp; Upload
        </h1>
        <p className="mt-1 text-sm text-ink-secondary">
          Ingest project reports, postmortems, and notes into organizational memory and track asynchronous processing jobs.
        </p>
      </div>

      {/* Upload Form */}
      <section aria-label="Upload document" className="card-surface rounded-md p-6">
        <form onSubmit={handleUploadSubmit} className="space-y-5" noValidate>
          <div className="space-y-1">
            <h2 className="editorial-heading text-lg font-semibold text-ink">
              Upload Source Record
            </h2>
            <p className="text-xs text-ink-secondary">
              Uploaded files are queued for text extraction, chunking, embedding, and cross-project discovery matching.
            </p>
          </div>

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
                className="mt-1.5 block w-full rounded border border-border-strong bg-surface px-2.5 py-2 text-xs text-ink"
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
                className="mt-1.5 block w-full rounded border border-border-strong bg-surface px-2.5 py-2 text-xs text-ink"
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
                className="mt-1.5 block w-full rounded border border-border-strong bg-surface px-2.5 py-2 text-xs text-ink tabular-nums"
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
                  className="mt-1.5 block w-full rounded border border-border-strong bg-surface px-2.5 py-2 text-xs text-ink"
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
            <button
              type="submit"
              disabled={isUploading}
              className="inline-flex items-center gap-2 rounded bg-accent px-4 py-2 text-xs font-medium text-white hover:bg-accent-hover disabled:opacity-50"
            >
              {isUploading ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.5} aria-hidden="true" />
                  Uploading...
                </>
              ) : (
                <>
                  <Upload className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
                  Upload &amp; Queue Ingestion
                </>
              )}
            </button>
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

      {/* Ingestion Jobs History Table */}
      <section aria-label="Ingestion jobs history" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="editorial-heading text-lg font-semibold text-ink">
            Ingestion Job History
          </h2>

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
              className="rounded border border-border-strong bg-surface px-2.5 py-1.5 text-xs text-ink"
            >
              {JOB_STATUS_FILTERS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={() => void jobsQuery.refetch()}
              disabled={jobsQuery.isFetching}
              className="inline-flex items-center gap-1.5 rounded border border-border-strong bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:bg-surface-recessed disabled:opacity-50"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${jobsQuery.isFetching ? 'animate-spin' : ''}`}
                strokeWidth={1.5}
                aria-hidden="true"
              />
              Refresh
            </button>
          </div>
        </div>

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
            icon={<FileUp className="h-5 w-5" strokeWidth={1.5} aria-hidden="true" />}
            title="No ingestion jobs found"
            description="Upload a supported document above or clear the status filter to view past ingestion jobs."
          />
        ) : (
          <div className="card-surface rounded-md overflow-hidden">
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-border text-left text-xs">
                <thead className="bg-surface-recessed text-[11px] font-semibold tracking-wider text-ink-muted uppercase">
                  <tr>
                    <th scope="col" className="px-4 py-3">
                      Document
                    </th>
                    <th scope="col" className="px-4 py-3">
                      Status
                    </th>
                    <th scope="col" className="px-4 py-3">
                      Stage
                    </th>
                    <th scope="col" className="px-4 py-3 text-right">
                      Units
                    </th>
                    <th scope="col" className="px-4 py-3 text-right">
                      Attempts
                    </th>
                    <th scope="col" className="px-4 py-3">
                      Updated
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border bg-surface">
                  {jobs.map((job) => (
                    <tr key={job.job_id} className="hover:bg-canvas/70">
                      <td className="px-4 py-3">
                        <div className="font-medium text-ink">
                          {job.document_title || 'Untitled document'}
                        </div>
                        <div className="font-mono text-[11px] text-ink-muted">
                          {job.job_id.slice(0, 8)}
                        </div>
                        {job.error && (
                          <div className="mt-1 text-[11px] text-crimson-text">{job.error}</div>
                        )}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap">
                        <StatusBadge status={job.status} />
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap text-ink-secondary">
                        {job.stage ? formatLabel(job.stage) : '—'}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-ink">
                        {job.knowledge_units_count ?? '—'}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-ink-secondary">
                        {job.attempts}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap tabular-nums text-ink-muted">
                        {formatTimestamp(job.updated_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {jobsQuery.data?.next_cursor && (
              <div className="flex justify-end border-t border-border bg-canvas px-4 py-3">
                <button
                  type="button"
                  onClick={() => setCursor(jobsQuery.data?.next_cursor ?? null)}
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
