import { ShieldAlert, Sparkles } from 'lucide-react';
import type { DeploymentMode } from '../types/api';

interface ModeBannerProps {
  mode: DeploymentMode | null;
}

function formatProviderDisplay(provider: string): string {
  const norm = provider.trim().toLowerCase();
  if (norm === 'adaption') return 'Adaption LLM';
  if (norm === 'gemini' || norm === 'gemini-developer-api') return 'Gemini LLM';
  return provider;
}

export function ModeBanner({ mode }: ModeBannerProps) {
  if (!mode) return null;

  const isLive = Boolean(mode.llm_live);
  const providerLabel = formatProviderDisplay(mode.llm_provider);

  const segments: string[] = [];
  if (mode.demo_mode) {
    segments.push('Synthetic Demo Dataset');
  } else {
    segments.push('Organizational Workspace');
  }

  if (isLive) {
    segments.push(`${providerLabel} (Live Inference)`);
  } else {
    segments.push(`Deterministic Mock AI (${mode.llm_provider})`);
  }

  const toneClasses = isLive
    ? 'border-accent-border bg-accent-soft text-accent'
    : 'border-ochre-border bg-ochre-bg text-ochre-text';

  return (
    <div
      role="status"
      aria-label="Deployment mode notice"
      className={`flex items-center gap-2 rounded-sm border px-2.5 py-1 text-xs ${toneClasses}`}
    >
      {isLive ? (
        <Sparkles className="h-3.5 w-3.5 shrink-0" strokeWidth={1.5} aria-hidden="true" />
      ) : (
        <ShieldAlert className="h-3.5 w-3.5 shrink-0" strokeWidth={1.5} aria-hidden="true" />
      )}
      <span className="font-medium">{segments.join(' | ')}</span>
      {isLive && mode.llm_model && (
        <span className="hidden xl:inline font-mono text-[11px] opacity-85">
          · {mode.llm_model}
        </span>
      )}
      {!isLive && (
        <span className="hidden xl:inline text-ochre-text/80">
          — Not live production AI
        </span>
      )}
    </div>
  );
}
