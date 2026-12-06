import { Calendar, FolderKanban, Globe, Mail, MessageSquare, Upload, FileText } from 'lucide-react';
import type { SourceType } from '../types/api';
import { formatEventDate, formatSourcePlatform } from '../utils/format';

interface SourceChipProps {
  sourceType?: SourceType | string | null;
  project?: string | null;
  eventDate?: string | null;
  page?: number | null;
  section?: string | null;
  className?: string;
}

function PlatformGlyph({ sourceType }: { sourceType: string }) {
  const cls = 'h-3.5 w-3.5 shrink-0 text-ink-muted';
  switch (sourceType.toLowerCase()) {
    case 'gmail':
    case 'outlook':
      return <Mail className={cls} strokeWidth={1.75} aria-hidden="true" />;
    case 'teams':
      return <MessageSquare className={cls} strokeWidth={1.75} aria-hidden="true" />;
    case 'drive':
    case 'onedrive':
    case 'sharepoint':
      return <Globe className={cls} strokeWidth={1.75} aria-hidden="true" />;
    case 'upload':
    case 'manual':
      return <Upload className={cls} strokeWidth={1.75} aria-hidden="true" />;
    default:
      return <FileText className={cls} strokeWidth={1.75} aria-hidden="true" />;
  }
}

export function SourceChip({
  sourceType,
  project,
  eventDate,
  page,
  section,
  className = '',
}: SourceChipProps) {
  return (
    <div className={`flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-muted ${className}`}>
      {project && (
        <span className="inline-flex items-center gap-1 font-medium text-ink-secondary">
          <FolderKanban className="h-3.5 w-3.5 text-ink-muted" strokeWidth={1.75} aria-hidden="true" />
          {project}
        </span>
      )}
      {sourceType && (
        <span className="inline-flex items-center gap-1">
          <PlatformGlyph sourceType={sourceType} />
          {formatSourcePlatform(sourceType)}
        </span>
      )}
      {eventDate && (
        <span className="inline-flex items-center gap-1 tabular-nums">
          <Calendar className="h-3.5 w-3.5 text-ink-muted" strokeWidth={1.75} aria-hidden="true" />
          {formatEventDate(eventDate)}
        </span>
      )}
      {page !== null && page !== undefined && <span className="tabular-nums">p. {page}</span>}
      {section && <span className="truncate max-w-[180px]">{section}</span>}
    </div>
  );
}
