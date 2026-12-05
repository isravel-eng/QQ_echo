import {
  Calendar,
  Clock,
  FileText,
  Folder,
  Globe,
  Mail,
  MessageSquare,
  Upload,
  Webhook,
} from 'lucide-react';
import { formatEventDate, formatSourcePlatform } from '../utils/format';

interface SourceChipProps {
  sourceType?: string | null;
  title?: string | null;
  project?: string | null;
  eventDate?: string | null;
  ingestedDate?: string | null;
  page?: number | null;
  section?: string | null;
  className?: string;
}

function PlatformIcon({ sourceType }: { sourceType?: string | null }) {
  const props = { className: 'h-3.5 w-3.5 shrink-0 text-ink-muted', strokeWidth: 1.5, 'aria-hidden': true as const };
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

export function SourceChip({
  sourceType,
  title,
  project,
  eventDate,
  ingestedDate,
  page,
  section,
  className = '',
}: SourceChipProps) {
  return (
    <div
      className={`flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-muted ${className}`}
    >
      {sourceType && (
        <span className="inline-flex items-center gap-1 font-medium text-ink-secondary">
          <PlatformIcon sourceType={sourceType} />
          {formatSourcePlatform(sourceType)}
        </span>
      )}

      {title && (
        <span className="inline-flex items-center gap-1 truncate max-w-[260px] text-ink-secondary">
          {!sourceType && <FileText className="h-3.5 w-3.5 shrink-0 text-ink-muted" strokeWidth={1.5} aria-hidden="true" />}
          <span className="truncate">{title}</span>
        </span>
      )}

      {project && (
        <span className="inline-flex items-center gap-1">
          <Folder className="h-3.5 w-3.5 shrink-0" strokeWidth={1.5} aria-hidden="true" />
          <span>{project}</span>
        </span>
      )}

      {eventDate && (
        <span className="inline-flex items-center gap-1 tabular-nums" title="Event date (when the event occurred)">
          <Calendar className="h-3.5 w-3.5 shrink-0" strokeWidth={1.5} aria-hidden="true" />
          <span>Event: {formatEventDate(eventDate)}</span>
        </span>
      )}

      {ingestedDate && (
        <span className="inline-flex items-center gap-1 tabular-nums" title="Ingested date (when Echo recorded this)">
          <Clock className="h-3.5 w-3.5 shrink-0" strokeWidth={1.5} aria-hidden="true" />
          <span>Recorded: {formatEventDate(ingestedDate)}</span>
        </span>
      )}

      {page !== null && page !== undefined && (
        <span className="tabular-nums">p. {page}</span>
      )}

      {section && <span className="truncate max-w-[200px]">§ {section}</span>}
    </div>
  );
}
