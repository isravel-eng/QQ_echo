import { SourceChip } from './SourceChip';

interface EvidenceQuoteProps {
  quote: string;
  label?: string;
  sourceType?: string | null;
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
  label,
  sourceType,
  title,
  project,
  eventDate,
  ingestedDate,
  page,
  section,
  className = '',
}: EvidenceQuoteProps) {
  return (
    <figure
      className={`rounded-r border border-border border-l-[3px] border-l-accent bg-surface-recessed px-4 py-3.5 ${className}`}
    >
      {label && (
        <div className="mb-1.5 text-[11px] font-medium tracking-wider text-ink-muted uppercase">
          {label}
        </div>
      )}
      <blockquote className="evidence-serif text-[15px] leading-relaxed text-ink">
        “{quote}”
      </blockquote>
      {(sourceType || title || project || eventDate || ingestedDate || page != null || section) && (
        <figcaption className="mt-2.5 border-t border-border/80 pt-2">
          <SourceChip
            sourceType={sourceType}
            title={title}
            project={project}
            eventDate={eventDate}
            ingestedDate={ingestedDate}
            page={page}
            section={section}
          />
        </figcaption>
      )}
    </figure>
  );
}
