import { ArrowUpRight, FileText } from 'lucide-react';
import { Link } from 'react-router';
import type { AskCitation } from '../types/api';
import { SourceChip } from './SourceChip';

interface CitationCardProps {
  citation: AskCitation;
  index: number;
}

export function CitationCard({ citation, index }: CitationCardProps) {
  return (
    <Link
      to={`/evidence/${citation.knowledge_id}`}
      className="card-surface-interactive group block rounded-md p-3.5 focus-visible:outline-accent"
      aria-label={`Inspect evidence from ${citation.title}`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-2.5">
          <span className="mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-sm bg-accent-soft text-[11px] font-semibold tabular-nums text-accent border border-accent-border">
            {index + 1}
          </span>
          <div className="min-w-0 space-y-1">
            <div className="flex items-center gap-1.5 text-sm font-medium text-ink group-hover:text-accent">
              <FileText className="h-3.5 w-3.5 shrink-0 text-ink-muted group-hover:text-accent" strokeWidth={1.5} aria-hidden="true" />
              <span className="truncate">{citation.title}</span>
            </div>
            <p className="evidence-serif line-clamp-2 text-[13.5px] leading-relaxed text-ink-secondary">
              “{citation.snippet}”
            </p>
          </div>
        </div>
        <ArrowUpRight
          className="h-4 w-4 shrink-0 text-ink-muted group-hover:text-accent"
          strokeWidth={1.5}
          aria-hidden="true"
        />
      </div>
      <div className="mt-2.5 border-t border-border/70 pt-2 pl-7">
        <SourceChip
          project={citation.project}
          eventDate={citation.event_date}
          page={citation.page}
          section={citation.section}
        />
      </div>
    </Link>
  );
}
