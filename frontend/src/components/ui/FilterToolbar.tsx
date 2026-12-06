import type { ReactNode } from 'react';

interface FilterToolbarProps {
  label: string;
  children: ReactNode;
  className?: string;
}

export function FilterToolbar({ label, children, className = '' }: FilterToolbarProps) {
  return (
    <section
      aria-label={label}
      className={`card-surface rounded-xl p-4 sm:p-5 ${className}`}
    >
      {children}
    </section>
  );
}

export interface SegmentedTab<T extends string> {
  value: T;
  label: string;
  icon?: ReactNode;
}

interface SegmentedControlProps<T extends string> {
  label: string;
  value: T;
  options: Array<SegmentedTab<T>>;
  onChange: (value: T) => void;
}

export function SegmentedControl<T extends string>({
  label,
  value,
  options,
  onChange,
}: SegmentedControlProps<T>) {
  return (
    <div
      role="tablist"
      aria-label={label}
      className="inline-flex rounded-xl border border-border bg-surface-recessed p-1"
    >
      {options.map((opt) => {
        const selected = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            role="tab"
            aria-selected={selected}
            onClick={() => onChange(opt.value)}
            className={`inline-flex min-h-[36px] items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs sm:text-[13px] font-medium transition-colors cursor-pointer ${
              selected
                ? 'bg-surface text-ink shadow-xs'
                : 'text-ink-secondary hover:text-ink'
            }`}
          >
            {opt.icon}
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}
