import { ArrowUpRight, FileText } from 'lucide-react';
import { Link } from 'react-router';
import type { AskCitation } from '../types/api';
import { formatEventDate } from '../utils/format';
import { SourceChip } from './SourceChip';

interface CitationCardProps {
  citation: AskCitation;
  index?: number;
}

export function CitationCard({ citation, index }: CitationCardProps) {
  return (
    <Link
      to={`/evidence/${citation.knowledge_id}`}
      aria-label={`Inspect evidence from ${citation.title}`}
      className="card-surface-interactive group flex flex-col justify-between rounded-xl p-4 sm:p-5 space-y-3"
    >
      <div className="space-y-2.5">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-start gap-2.5 min-w-0">
            <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md border border-border bg-surface-recessed text-[11px] font-semibold tabular-nums text-ink-secondary group-hover:border-accent-border group-hover:bg-accent-soft group-hover:text-accent">
              {index !== undefined ? (
                index + 1
              ) : (
                <FileText className="h-3.5 w-3.5" aria-hidden="true" />
              )}
            </span>
            <div className="min-w-0">
              <h4 className="text-sm font-semibold leading-snug text-ink group-hover:text-accent transition-colors">
                {citation.title}
              </h4>
              {citation.event_date && (
                <p className="mt-0.5 text-xs tabular-nums text-ink-muted">
                  Event date: {formatEventDate(citation.event_date)}
                </p>
              )}
            </div>
          </div>
          <ArrowUpRight
            className="h-4 w-4 shrink-0 text-ink-muted transition-transform duration-150 group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-accent"
            strokeWidth={1.75}
            aria-hidden="true"
          />
        </div>

        <blockquote className="evidence-serif border-l-2 border-accent/50 pl-3 text-[13.5px] leading-relaxed text-ink-secondary line-clamp-3">
          “{citation.snippet}”
        </blockquote>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-2.5">
        <SourceChip
          project={citation.project}
          eventDate={citation.event_date}
          page={citation.page}
          section={citation.section}
        />
        <span className="text-xs font-medium text-accent">Inspect evidence</span>
      </div>
    </Link>
  );
}
