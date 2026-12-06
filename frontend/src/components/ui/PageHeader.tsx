import type { ReactNode } from 'react';

interface PageHeaderProps {
  title: string;
  description?: string;
  eyebrow?: string;
  actions?: ReactNode;
  meta?: ReactNode;
}

export function PageHeader({ title, description, eyebrow, actions, meta }: PageHeaderProps) {
  return (
    <div className="flex flex-col gap-4 border-b border-border pb-6 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0 space-y-1.5">
        {eyebrow && (
          <p className="text-xs font-medium text-accent tracking-wide">{eyebrow}</p>
        )}
        <h1 className="editorial-heading text-[28px] sm:text-[32px] font-semibold leading-tight text-ink">
          {title}
        </h1>
        {description && (
          <p className="max-w-3xl text-sm sm:text-[15px] leading-relaxed text-ink-secondary">
            {description}
          </p>
        )}
        {meta && <div className="pt-1">{meta}</div>}
      </div>

      {actions && (
        <div className="flex flex-wrap items-center gap-2.5 shrink-0">{actions}</div>
      )}
    </div>
  );
}
