import type { ReactNode } from 'react';

interface SectionHeaderProps {
  title: string;
  description?: string;
  badge?: ReactNode;
  actions?: ReactNode;
  icon?: ReactNode;
}

export function SectionHeader({
  title,
  description,
  badge,
  actions,
  icon,
}: SectionHeaderProps) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          {icon && <span className="text-accent shrink-0">{icon}</span>}
          <h2 className="editorial-heading text-lg sm:text-xl font-semibold text-ink">
            {title}
          </h2>
          {badge}
        </div>
        {description && (
          <p className="text-xs sm:text-[13px] leading-relaxed text-ink-secondary">
            {description}
          </p>
        )}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
    </div>
  );
}
