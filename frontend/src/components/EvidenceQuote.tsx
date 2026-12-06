import type { SourceType } from '../types/api';
import { formatEventDate, formatSourcePlatform, formatTimestamp } from '../utils/format';

interface EvidenceQuoteProps {
  quote: string;
  sourceType?: SourceType | string | null;
  title?: string | null;
  project?: string | null;
  eventDate?: string | null;
  ingestedDate?: string | null;
  page?: number | null;
  section?: string | null;
  className?: string;
}

export function EvidenceQuote({
  quote,
  sourceType,
  title,
  project,
  eventDate,
  ingestedDate,
  page,
  section,
  className = '',
}: EvidenceQuoteProps) {
  const hasMetadata = Boolean(
    title || sourceType || project || eventDate || ingestedDate || page !== undefined || section,
  );

  return (
    <figure
      className={`rounded-xl border border-border bg-canvas px-4 py-4 sm:px-5 border-l-[3px] border-l-accent space-y-3 ${className}`}
    >
      <blockquote className="evidence-serif text-[15px] leading-relaxed text-ink whitespace-pre-line">
        “{quote}”
      </blockquote>

      {hasMetadata && (
        <figcaption className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-border/80 pt-2.5 text-xs text-ink-muted">
          {title && <span className="font-medium text-ink">{title}</span>}
          {project && (
            <span className="rounded-md border border-accent-border bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-accent">
              {project}
            </span>
          )}
          {sourceType && <span>{formatSourcePlatform(sourceType)}</span>}
          {page !== null && page !== undefined && <span className="tabular-nums">Page {page}</span>}
          {section && <span>§ {section}</span>}
          {eventDate && (
            <span className="tabular-nums">Event: {formatEventDate(eventDate)}</span>
          )}
          {ingestedDate && (
            <span className="tabular-nums">Recorded: {formatTimestamp(ingestedDate)}</span>
          )}
        </figcaption>
      )}
    </figure>
  );
}
