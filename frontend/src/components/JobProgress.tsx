import { Check, CheckCircle2, Loader2, RefreshCw, XCircle } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { api } from '../services/api';
import type { IngestionJob, JobStage } from '../types/api';
import { formatLabel, formatTimestamp } from '../utils/format';
import { ErrorPanel } from './ErrorPanel';
import { StatusBadge } from './StatusBadge';

const PIPELINE_STAGES: JobStage[] = [
  'validation',
  'extraction',
  'deduplication',
  'classification',
  'chunking',
  'embedding',
  'discovery',
  'storage',
  'completed',
];

const BACKOFF_MS = [1000, 2000, 4000, 8000] as const;

interface JobProgressProps {
  jobId: string;
  initialDocumentId?: string;
  deduplicated?: boolean;
  onTerminal?: (job: IngestionJob) => void;
}

export function JobProgress({
  jobId,
  initialDocumentId,
  deduplicated = false,
  onTerminal,
}: JobProgressProps) {
  const [job, setJob] = useState<IngestionJob | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [pollCount, setPollCount] = useState(0);
  const onTerminalRef = useRef(onTerminal);
  useEffect(() => {
    onTerminalRef.current = onTerminal;
  }, [onTerminal]);

  useEffect(() => {
    let cancelled = false;
    let timerId: ReturnType<typeof setTimeout> | null = null;
    let attemptIndex = 0;

    const poll = async () => {
      try {
        const result = await api.getIngestionJob(jobId);
        if (cancelled) return;
        setJob(result);
        setError(null);
        setPollCount((c) => c + 1);

        const isTerminal =
          result.status === 'completed' ||
          result.status === 'failed' ||
          result.status === 'skipped';

        if (isTerminal) {
          onTerminalRef.current?.(result);
          return;
        }

        const delay = BACKOFF_MS[Math.min(attemptIndex, BACKOFF_MS.length - 1)];
        attemptIndex += 1;
        timerId = setTimeout(poll, delay);
      } catch (err) {
        if (cancelled) return;
        setError(err);
      }
    };

    void poll();

    return () => {
      cancelled = true;
      if (timerId !== null) {
        clearTimeout(timerId);
      }
    };
  }, [jobId]);

  const currentStageIdx = job?.stage
    ? PIPELINE_STAGES.indexOf(job.stage as JobStage)
    : -1;

  const isRunning = !job || job.status === 'queued' || job.status === 'processing';

  return (
    <section
      aria-label="Active ingestion job status"
      className="card-surface rounded-xl p-5 sm:p-6 space-y-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            {isRunning && (
              <Loader2 className="h-4 w-4 animate-spin text-accent" strokeWidth={1.75} aria-hidden="true" />
            )}
            {job?.status === 'completed' && (
              <CheckCircle2 className="h-4 w-4 text-sage-text" strokeWidth={1.75} aria-hidden="true" />
            )}
            {job?.status === 'failed' && (
              <XCircle className="h-4 w-4 text-crimson-text" strokeWidth={1.75} aria-hidden="true" />
            )}
            <h3 className="text-[15px] font-semibold text-ink">
              {job?.document_title || 'Ingestion Job'}
            </h3>
            <StatusBadge status={job?.status ?? 'queued'} showDot />
          </div>
          <p className="font-mono text-xs text-ink-muted">
            Job ID: {jobId}
            {(job?.document_id ?? initialDocumentId) &&
              ` · Doc: ${job?.document_id ?? initialDocumentId}`}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-4 text-xs tabular-nums text-ink-muted">
          {job && <span>Attempts: {job.attempts}</span>}
          {job?.knowledge_units_count !== null && job?.knowledge_units_count !== undefined && (
            <span className="font-semibold text-ink">
              Knowledge units: {job.knowledge_units_count}
            </span>
          )}
          {pollCount > 0 && isRunning && (
            <span className="inline-flex items-center gap-1 text-accent">
              <RefreshCw className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
              Polling with backoff
            </span>
          )}
        </div>
      </div>

      {deduplicated && (
        <div className="rounded-lg border border-info-border bg-info-bg px-4 py-2.5 text-xs text-info-text">
          Content hash matched an existing document; Echo linked this upload without duplicating
          knowledge chunks.
        </div>
      )}

      {error ? (
        <ErrorPanel error={error} title="Failed to retrieve ingestion job status" />
      ) : (
        <>
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-secondary">
              <span className="font-medium text-ink">
                Current stage: {job?.stage ? formatLabel(job.stage) : 'Queued'}
              </span>
              {job?.updated_at && (
                <span className="tabular-nums text-ink-muted">
                  Updated {formatTimestamp(job.updated_at)}
                </span>
              )}
            </div>

            <ol
              className="grid grid-cols-1 gap-2 sm:grid-cols-3 lg:grid-cols-9"
              aria-label="Ingestion pipeline stages"
            >
              {PIPELINE_STAGES.map((stage, idx) => {
                const isCompletedStage =
                  job?.status === 'completed' ||
                  (currentStageIdx >= 0 && idx < currentStageIdx);
                const isActive = job?.stage === stage && isRunning;
                const isFailedHere = job?.status === 'failed' && job?.stage === stage;

                return (
                  <li
                    key={stage}
                    className={`flex items-center lg:flex-col lg:items-center gap-2 lg:gap-1 rounded-lg border px-2.5 py-2 text-xs font-medium ${
                      isFailedHere
                        ? 'border-crimson-border bg-crimson-bg text-crimson-text'
                        : isActive
                          ? 'border-accent bg-accent-soft text-accent'
                          : isCompletedStage
                            ? 'border-sage-border bg-sage-bg text-sage-text'
                            : 'border-border bg-canvas text-ink-muted'
                    }`}
                  >
                    <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-current/25 text-[10px] font-semibold tabular-nums">
                      {isCompletedStage ? (
                        <Check className="h-3 w-3" strokeWidth={2.25} aria-hidden="true" />
                      ) : (
                        idx + 1
                      )}
                    </span>
                    <span className="truncate text-[11px]">{formatLabel(stage)}</span>
                  </li>
                );
              })}
            </ol>
          </div>

          {job?.status === 'failed' && (
            <div
              role="alert"
              className="rounded-xl border border-crimson-border bg-crimson-bg px-4 py-3.5 text-xs text-crimson-text space-y-1"
            >
              <p className="font-semibold">Ingestion failed</p>
              <p>{job.error || 'The background worker could not process this document.'}</p>
              <p className="text-ink-secondary">
                Verify the file is readable and not corrupted, then re-upload using the form above.
              </p>
            </div>
          )}
        </>
      )}
    </section>
  );
}
