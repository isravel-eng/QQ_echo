import { ShieldAlert } from 'lucide-react';
import type { DeploymentMode } from '../types/api';

interface ModeBannerProps {
  mode: DeploymentMode | null;
}

export function ModeBanner({ mode }: ModeBannerProps) {
  if (!mode) return null;
  if (!mode.demo_mode && mode.llm_live) return null;

  const segments: string[] = [];
  if (mode.demo_mode) {
    segments.push('Synthetic Demo Dataset');
  }
  if (!mode.llm_live) {
    segments.push(`Deterministic Mock AI (${mode.llm_provider})`);
  } else {
    segments.push(`Live LLM (${mode.llm_model})`);
  }

  return (
    <div
      role="status"
      aria-label="Deployment mode notice"
      className="flex items-center gap-2 rounded-sm border border-ochre-border bg-ochre-bg px-2.5 py-1 text-xs text-ochre-text"
    >
      <ShieldAlert className="h-3.5 w-3.5 shrink-0" strokeWidth={1.5} aria-hidden="true" />
      <span className="font-medium">{segments.join(' · ')}</span>
      <span className="hidden xl:inline text-ochre-text/80">
        — Not live production AI
      </span>
    </div>
  );
}
