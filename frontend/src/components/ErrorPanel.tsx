import { AlertCircle, Clock, Lock, RefreshCw, SearchX } from 'lucide-react';
import { Link } from 'react-router';
import { ApiError } from '../services/api';

interface ErrorPanelProps {
  error: unknown;
  title?: string;
  onRetry?: () => void;
  className?: string;
}

export function ErrorPanel({ error, title, onRetry, className = '' }: ErrorPanelProps) {
  const apiError = error instanceof ApiError ? error : null;
  const status = apiError?.status;

  let heading = title ?? 'Unable to load this view';
  let description =
    apiError?.message ??
    (error instanceof Error ? error.message : 'An unexpected error occurred.');
  let Icon = AlertCircle;
  let toneBorder = 'border-crimson-border';
  let toneBg = 'bg-crimson-bg';
  let toneText = 'text-crimson-text';

  if (status === 401) {
    heading = title ?? 'Authentication required';
    description = apiError?.message || 'Your session has expired. Sign in to continue.';
    Icon = Lock;
  } else if (status === 403) {
    heading = title ?? 'Access denied';
    description =
      apiError?.message ||
      'You do not have permission to view this resource under your current role.';
    Icon = Lock;
    toneBorder = 'border-slate-border';
    toneBg = 'bg-slate-bg';
    toneText = 'text-slate-text';
  } else if (status === 404) {
    heading = title ?? 'Record unavailable';
    description =
      apiError?.message ||
      'This record could not be found, may have been removed, or is not accessible with your permissions.';
    Icon = SearchX;
    toneBorder = 'border-slate-border';
    toneBg = 'bg-slate-bg';
    toneText = 'text-slate-text';
  } else if (status === 409) {
    heading = title ?? 'State conflict';
    description =
      apiError?.message ||
      'This action conflicts with the current record state. Refresh to view the latest state.';
    toneBorder = 'border-ochre-border';
    toneBg = 'bg-ochre-bg';
    toneText = 'text-ochre-text';
  } else if (status === 422) {
    heading = title ?? 'Validation error';
    description = apiError?.message || 'Please correct the highlighted inputs and try again.';
    toneBorder = 'border-ochre-border';
    toneBg = 'bg-ochre-bg';
    toneText = 'text-ochre-text';
  } else if (status === 429) {
    heading = title ?? 'Rate limit reached';
    description = apiError?.retryAfter
      ? `Too many requests. Please wait ${apiError.retryAfter} seconds before retrying.`
      : apiError?.message || 'Too many requests. Please wait briefly before retrying.';
    Icon = Clock;
    toneBorder = 'border-ochre-border';
    toneBg = 'bg-ochre-bg';
    toneText = 'text-ochre-text';
  }

  return (
    <div
      role="alert"
      className={`rounded-xl border ${toneBorder} ${toneBg} p-5 ${className}`}
    >
      <div className="flex items-start gap-3.5">
        <Icon className={`mt-0.5 h-5 w-5 shrink-0 ${toneText}`} strokeWidth={1.75} aria-hidden="true" />
        <div className="min-w-0 flex-1 space-y-2.5">
          <div>
            <h3 className={`text-sm font-semibold ${toneText}`}>{heading}</h3>
            <p className="mt-1 text-sm leading-relaxed text-ink-secondary">{description}</p>
          </div>

          {apiError && apiError.details.length > 0 && (
            <ul className="list-disc space-y-1 pl-5 text-xs text-ink-secondary">
              {apiError.details.map((detail, idx) => (
                <li key={`${detail.field}-${idx}`}>
                  <span className="font-medium text-ink">{detail.field}:</span> {detail.message}
                </li>
              ))}
            </ul>
          )}

          {apiError?.requestId && (
            <p className="font-mono text-xs text-ink-muted">
              Request ID: {apiError.requestId}
            </p>
          )}

          <div className="flex flex-wrap items-center gap-3 pt-1">
            {status === 401 ? (
              <Link
                to="/login"
                className="inline-flex min-h-[38px] items-center rounded-lg bg-accent px-3.5 py-1.5 text-xs font-medium text-white hover:bg-accent-hover"
              >
                Sign in
              </Link>
            ) : (
              onRetry && (
                <button
                  type="button"
                  onClick={onRetry}
                  className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-border-strong bg-surface px-3.5 py-1.5 text-xs font-medium text-ink hover:bg-surface-recessed cursor-pointer"
                >
                  <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                  Retry
                </button>
              )
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
