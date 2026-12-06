import { FileText, UploadCloud, X } from 'lucide-react';
import { useRef, useState, type DragEvent } from 'react';
import { formatBytes } from '../utils/format';

const ALLOWED_EXTENSIONS = ['.pdf', '.docx', '.txt', '.md'] as const;
const MAX_UPLOAD_BYTES = 5 * 1024 * 1024; // 5 MB

function validateUploadFile(file: File): string | null {
  const lower = file.name.toLowerCase();
  const hasAllowedExt = ALLOWED_EXTENSIONS.some((ext) => lower.endsWith(ext));
  if (!hasAllowedExt) {
    return `Unsupported file type. Allowed formats: ${ALLOWED_EXTENSIONS.join(', ')}.`;
  }
  if (file.size === 0) {
    return 'The selected file is empty.';
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return `File exceeds the 5 MB limit (${formatBytes(file.size)}).`;
  }
  return null;
}

interface FileDropzoneProps {
  file: File | null;
  error: string | null;
  disabled?: boolean;
  onSelect: (file: File | null, validationError: string | null) => void;
}

export function FileDropzone({ file, error, disabled = false, onSelect }: FileDropzoneProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [isDragging, setIsDragging] = useState(false);

  const handleFile = (candidate: File | null) => {
    if (!candidate) {
      onSelect(null, null);
      return;
    }
    const validationError = validateUploadFile(candidate);
    if (validationError) {
      onSelect(null, validationError);
    } else {
      onSelect(candidate, null);
    }
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setIsDragging(false);
    if (disabled) return;
    const dropped = event.dataTransfer.files?.[0] ?? null;
    handleFile(dropped);
  };

  return (
    <div className="space-y-2">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          if (!disabled) setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
        className={`rounded-xl border-2 border-dashed p-7 text-center transition-colors ${
          isDragging
            ? 'border-accent bg-accent-soft'
            : error
              ? 'border-crimson-border bg-crimson-bg/40'
              : 'border-border-strong bg-canvas hover:border-accent/60'
        } ${disabled ? 'opacity-60 pointer-events-none' : ''}`}
      >
        <input
          ref={inputRef}
          id="document-upload-input"
          type="file"
          accept={ALLOWED_EXTENSIONS.join(',')}
          disabled={disabled}
          aria-label="Choose document to upload"
          className="sr-only"
          onChange={(e) => {
            const picked = e.target.files?.[0] ?? null;
            handleFile(picked);
            // Reset input so selecting the same file again triggers change
            e.target.value = '';
          }}
        />

        {file ? (
          <div className="flex items-center justify-between gap-3 rounded-xl border border-border bg-surface px-4 py-3.5 text-left shadow-xs">
            <div className="flex min-w-0 items-center gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-accent-border bg-accent-soft text-accent">
                <FileText className="h-5 w-5" strokeWidth={1.75} aria-hidden="true" />
              </div>
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold text-ink">{file.name}</p>
                <p className="text-xs tabular-nums text-ink-muted">{formatBytes(file.size)}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => onSelect(null, null)}
              disabled={disabled}
              aria-label="Remove selected file"
              className="rounded-lg p-2 text-ink-muted hover:bg-surface-recessed hover:text-ink cursor-pointer"
            >
              <X className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
            </button>
          </div>
        ) : (
          <div className="space-y-2.5">
            <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl border border-border bg-surface text-accent shadow-xs">
              <UploadCloud className="h-5 w-5" strokeWidth={1.75} aria-hidden="true" />
            </div>
            <div className="text-sm text-ink">
              <button
                type="button"
                onClick={() => inputRef.current?.click()}
                disabled={disabled}
                className="font-semibold text-accent underline-offset-4 hover:underline cursor-pointer"
              >
                Select a file
              </button>{' '}
              <span className="text-ink-secondary">or drag and drop here</span>
            </div>
            <p className="text-xs text-ink-muted">
              Supported formats: PDF, DOCX, TXT, MD · Maximum file size 5 MB
            </p>
          </div>
        )}
      </div>

      {error && (
        <p role="alert" className="text-xs font-medium text-crimson-text">
          {error}
        </p>
      )}
    </div>
  );
}
