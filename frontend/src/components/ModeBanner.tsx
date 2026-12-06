import { Cpu, Database, FlaskConical } from 'lucide-react';
import type { DeploymentMode } from '../types/api';

interface ModeBannerProps {
  mode: DeploymentMode | null;
}

export function ModeBanner({ mode }: ModeBannerProps) {
  if (!mode) return null;

  const isMock = !mode.llm_live;
  const providerRaw = (mode.llm_provider || '').toLowerCase();
  const providerLabel = isMock
    ? 'Mock AI Mode'
    : providerRaw === 'adaption'
      ? 'Adaption LLM (Live Inference)'
      : providerRaw
        ? `${mode.llm_provider.toUpperCase()} (Live Inference)`
        : 'Live AI';

  const modelDetail = mode.llm_model || null;

  return (
    <div
      role="status"
      aria-label="Runtime environment indicators"
      className="flex flex-wrap items-center gap-1.5"
    >
      {mode.demo_mode && (
        <span
          title="Loaded with synthetic demonstration records for safe evaluation"
          className="inline-flex items-center gap-1.5 rounded-md border border-ochre-border bg-ochre-bg px-2.5 py-1 text-[11px] font-semibold text-ochre-text"
        >
          <Database className="h-3 w-3 shrink-0" strokeWidth={2} aria-hidden="true" />
          <span>Synthetic Demo Dataset</span>
        </span>
      )}

      <span
        title={
          isMock
            ? 'Deterministic local mock inference (no external API calls)'
            : `Live LLM inference${modelDetail ? ` via ${modelDetail}` : ''}`
        }
        className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-[11px] font-semibold ${
          isMock
            ? 'border-slate-border bg-slate-bg text-slate-text'
            : 'border-sage-border bg-sage-bg text-sage-text'
        }`}
      >
        {isMock ? (
          <FlaskConical className="h-3 w-3 shrink-0" strokeWidth={2} aria-hidden="true" />
        ) : (
          <span className="h-1.5 w-1.5 rounded-full bg-sage-text shrink-0" aria-hidden="true" />
        )}
        <span>{providerLabel}</span>
      </span>

      {!isMock && modelDetail && (
        <span
          className="hidden 2xl:inline-flex items-center gap-1 rounded-md border border-border bg-canvas px-2 py-1 font-mono text-[11px] text-ink-muted max-w-[200px] truncate"
          title={modelDetail}
        >
          <Cpu className="h-3 w-3 shrink-0 text-ink-muted" strokeWidth={1.75} aria-hidden="true" />
          <span className="truncate">{modelDetail}</span>
        </span>
      )}
    </div>
  );
}
