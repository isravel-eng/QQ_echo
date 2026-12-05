export function formatEventDate(isoString: string | null | undefined): string {
  if (!isoString) return 'Date unavailable';
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return isoString;
  return new Intl.DateTimeFormat('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  }).format(date);
}

export function formatTimestamp(isoString: string | null | undefined): string {
  if (!isoString) return '—';
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return isoString;
  return new Intl.DateTimeFormat('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'UTC',
    timeZoneName: 'short',
  }).format(date);
}

export function formatScore(score: number | null | undefined): string {
  if (score === null || score === undefined || Number.isNaN(score)) return '—';
  return score.toFixed(2);
}

export function formatPercentile(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  const pct = value * 100;
  return `${pct.toFixed(1)}th pct`;
}

export function formatLabel(raw: string | null | undefined): string {
  if (!raw) return 'Unknown';
  return raw
    .split('_')
    .map((part) => (part ? part[0].toUpperCase() + part.slice(1) : ''))
    .join(' ');
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatSourcePlatform(sourceType: string | null | undefined): string {
  switch (sourceType) {
    case 'gmail':
      return 'Gmail';
    case 'outlook':
      return 'Outlook';
    case 'teams':
      return 'Microsoft Teams';
    case 'drive':
      return 'Google Drive';
    case 'onedrive':
      return 'OneDrive';
    case 'sharepoint':
      return 'SharePoint';
    case 'upload':
      return 'Manual Upload';
    case 'manual':
      return 'Manual Entry';
    case 'webhook':
      return 'Webhook / Activepieces';
    default:
      return formatLabel(sourceType);
  }
}
