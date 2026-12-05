"""Single LLM orchestrator for grounded Q&A and read-only anomaly explanations (no agent swarm)."""

from __future__ import annotations

from ai_engine.config import EngineSettings, get_settings
from ai_engine.exceptions import LLMConfigurationError, LLMError
from ai_engine.reasoning.answer import validate_citations
from ai_engine.reasoning.llm_provider import (
    LLMProvider,
    build_extractive_response,
    resolve_provider,
)
from ai_engine.reasoning.prompts import (
    ANOMALY_EXPLANATION_SYSTEM_PROMPT,
    build_anomaly_explanation_prompt,
    contains_prompt_injection,
)
from ai_engine.schemas.contracts import (
    AnomalyExplanation,
    AnomalyResult,
    ContextItem,
    ConversationState,
    GroundedAnswer,
    ProviderInfo,
)


def _active_model_label(provider: LLMProvider, cfg: EngineSettings) -> tuple[str | None, str | None]:
    model = getattr(provider, "model", None)
    target_type = getattr(provider, "target_type", None)
    if model:
        return str(model), str(target_type) if target_type else None
    if provider.name == "adaption":
        return cfg.adaption_model or None, (
            "stack"
            if (cfg.adaption_model.startswith("stack:") or cfg.adaption_model.startswith("stack/"))
            else "hosted_model"
        )
    if provider.name == "gemini-developer-api":
        return cfg.gemini_model or None, "hosted_model"
    return None, "mock"


def generate_answer(
    question: str,
    context: list[ContextItem],
    conversation_state: ConversationState | None = None,
    settings: EngineSettings | None = None,
    provider: LLMProvider | None = None,
) -> GroundedAnswer:
    """Generate a strictly grounded answer with validated citations and safe runtime fallback.

    Note: `LLMConfigurationError` (e.g., missing ADAPTION_API_KEY or ADAPTION_MODEL when
    `LLM_PROVIDER=adaption`) is NEVER silently swallowed into MockLLMProvider.
    """
    cfg = settings or get_settings()
    warnings: list[str] = []

    if not question or not question.strip():
        return GroundedAnswer(
            answer="Please provide a question to search organizational memory.",
            confidence="insufficient",
            insufficient_evidence=True,
            citations=[],
            follow_up_suggestions=[],
            provider=ProviderInfo(name="none", mode="mock", target_type="mock", note="Empty question."),
            warnings=["empty_question"],
        )

    # Resolve provider upfront so invalid mandatory configuration fails explicitly even before context check.
    active = provider or resolve_provider(cfg)
    configured_model, configured_target = _active_model_label(active, cfg)

    if any(contains_prompt_injection(item.content) for item in context):
        warnings.append("prompt_injection_pattern_detected_in_source_and_isolated")

    if not context:
        raw = build_extractive_response(question, [])
        return GroundedAnswer(
            answer=raw.answer,
            confidence="insufficient",
            insufficient_evidence=True,
            citations=[],
            follow_up_suggestions=raw.follow_up_suggestions,
            provider=ProviderInfo(
                name=active.name,
                mode="mock" if active.mode == "mock" else "live",
                model=configured_model,
                target_type=configured_target,  # type: ignore[arg-type]
                note="No authorized evidence retrieved; model call skipped.",
            ),
            warnings=[*warnings, "no_context"],
        )

    fallback_used = False
    fallback_reason: str | None = None

    try:
        raw = active.synthesize(question, context, conversation_state)
    except LLMConfigurationError:
        raise
    except LLMError as exc:
        fallback_used = True
        fallback_reason = f"{type(exc).__name__}: {exc}"
        warnings.append(f"llm_fallback:{type(exc).__name__}")
        raw = build_extractive_response(
            question,
            context,
            provider_name=f"{active.name}->extractive-fallback",
            note="Live LLM failed or timed out; fell back to deterministic extractive answer.",
        )

    valid_citations, cite_warnings = validate_citations(raw.citations, context)
    warnings.extend(cite_warnings)

    insufficient = raw.insufficient_evidence
    confidence = raw.confidence
    answer_text = raw.answer

    # If the model claimed an answer but every citation was invalid/fabricated, refuse to present it as supported!
    if not insufficient and not valid_citations:
        warnings.append("all_citations_rejected_downgraded_to_insufficient")
        insufficient = True
        confidence = "insufficient"
        answer_text = (
            "Insufficient verifiable evidence: generated citations could not be matched to stored "
            "source passages. Please inspect the retrieved documents directly."
        )

    if insufficient:
        confidence = "insufficient"

    return GroundedAnswer(
        answer=answer_text,
        confidence=confidence,  # type: ignore[arg-type]
        insufficient_evidence=insufficient,
        citations=valid_citations,
        follow_up_suggestions=raw.follow_up_suggestions,
        provider=ProviderInfo(
            name=raw.provider_name,
            mode="live" if (raw.mode == "live" and not fallback_used) else "mock",
            model=raw.model or configured_model,
            target_type=(
                raw.target_type
                if (raw.target_type and not fallback_used)
                else ("mock" if fallback_used else configured_target)  # type: ignore[arg-type]
            ),
            note=raw.note,
            fallback_used=fallback_used,
            fallback_reason=fallback_reason,
            usage=raw.usage,
        ),
        warnings=warnings,
    )


def _deterministic_anomaly_summary(
    anomaly: AnomalyResult,
    evidence: list[ContextItem],
    *,
    project_name: str | None = None,
) -> tuple[str, list[dict]]:
    label = project_name or str(anomaly.project_id)
    if anomaly.primary_predictor == "isolation_forest" and anomaly.calibrated_percentile is not None:
        pct_text = f"{anomaly.calibrated_percentile * 100:.1f}th calibrated anomaly percentile (not a probability)"
        thr_text = (
            f"threshold {anomaly.percentile_threshold * 100:.1f}th pct / raw >= {anomaly.raw_threshold:.4f}"
            if anomaly.percentile_threshold is not None and anomaly.raw_threshold is not None
            else "stored threshold"
        )
        status_phrase = "flagged an anomaly" if anomaly.is_anomaly else "remained within normal activity"
        lead = (
            f"Primary Isolation Forest ({anomaly.model_version}) {status_phrase} for {label} "
            f"over the {anomaly.feature_window} window at the {pct_text} ({thr_text}; severity={anomaly.severity})."
        )
    else:
        lead = (
            f"Rules-baseline diagnostic ({anomaly.model_version}, status={anomaly.model_status}) "
            f"evaluated {label} over the {anomaly.feature_window} window with score={anomaly.anomaly_score:.2f} "
            f"(severity={anomaly.severity})."
        )
    if anomaly.reason_codes:
        lead += f" Active signals: {', '.join(anomaly.reason_codes)}."

    ext = build_extractive_response(
        f"Explain anomaly factors for {label}: {' '.join(anomaly.reason_codes)}",
        evidence,
    )
    if ext.citations:
        return f"{lead} {ext.answer}", ext.citations
    return lead, []


def explain_anomaly(
    anomaly: AnomalyResult,
    evidence: list[ContextItem],
    *,
    project_name: str | None = None,
    settings: EngineSettings | None = None,
    provider: LLMProvider | None = None,
) -> AnomalyExplanation:
    """Generate a read-only, evidence-grounded LLM explanation of an authoritative Isolation Forest prediction.

    The Isolation Forest `anomaly` input is strictly read-only: the LLM explains the numbers and
    supporting passages but NEVER recalculates or overrides the prediction.
    """
    cfg = settings or get_settings()
    warnings: list[str] = []

    active = provider or resolve_provider(cfg)
    configured_model, configured_target = _active_model_label(active, cfg)

    if any(contains_prompt_injection(item.content) for item in evidence):
        warnings.append("prompt_injection_pattern_detected_in_source_and_isolated")

    grounded_prompt = build_anomaly_explanation_prompt(anomaly, evidence, project_name=project_name)
    question_summary = (
        f"Explain the {anomaly.feature_window} anomaly prediction (severity={anomaly.severity}, "
        f"is_anomaly={anomaly.is_anomaly}) for {project_name or anomaly.project_id}."
    )

    fallback_used = False
    fallback_reason: str | None = None

    if active.mode == "mock":
        summary_text, raw_cites = _deterministic_anomaly_summary(anomaly, evidence, project_name=project_name)
        valid_cites, cite_warnings = validate_citations(raw_cites, evidence)
        warnings.extend(cite_warnings)
        return AnomalyExplanation(
            summary=summary_text,
            confidence="supported" if valid_cites else ("partial" if evidence else "insufficient"),
            insufficient_evidence=not bool(evidence),
            citations=valid_cites,
            follow_up_suggestions=[
                "Inspect the cited incident reports and recent decision reversals",
                "Confirm whether prior mitigation patterns apply to this window",
            ],
            provider=ProviderInfo(
                name=active.name,
                mode="mock",
                model=None,
                target_type="mock",
                note="Deterministic extractive anomaly explanation (LLM_PROVIDER=mock).",
            ),
            warnings=warnings,
        )

    try:
        raw = active.synthesize_prompt(
            instructions=ANOMALY_EXPLANATION_SYSTEM_PROMPT,
            grounded_prompt=grounded_prompt,
            question=question_summary,
            context=evidence,
        )
    except LLMConfigurationError:
        raise
    except LLMError as exc:
        fallback_used = True
        fallback_reason = f"{type(exc).__name__}: {exc}"
        warnings.append(f"llm_fallback:{type(exc).__name__}")
        summary_text, raw_cites = _deterministic_anomaly_summary(anomaly, evidence, project_name=project_name)
        valid_cites, cite_warnings = validate_citations(raw_cites, evidence)
        warnings.extend(cite_warnings)
        return AnomalyExplanation(
            summary=summary_text,
            confidence="partial" if valid_cites else "insufficient",
            insufficient_evidence=not bool(valid_cites),
            citations=valid_cites,
            follow_up_suggestions=[
                "Inspect the cited incident reports directly",
                "Retry live Adaption explanation when service is available",
            ],
            provider=ProviderInfo(
                name=f"{active.name}->extractive-fallback",
                mode="mock",
                model=configured_model,
                target_type="mock",
                note="Live LLM failed or timed out; fell back to deterministic anomaly summary.",
                fallback_used=True,
                fallback_reason=fallback_reason,
            ),
            warnings=warnings,
        )

    valid_citations, cite_warnings = validate_citations(raw.citations, evidence)
    warnings.extend(cite_warnings)

    insufficient = raw.insufficient_evidence
    confidence = raw.confidence
    summary_out = raw.answer

    if evidence and not insufficient and not valid_citations:
        warnings.append("all_citations_rejected_downgraded_to_insufficient")
        insufficient = True
        confidence = "insufficient"
    if insufficient:
        confidence = "insufficient"

    return AnomalyExplanation(
        summary=summary_out,
        confidence=confidence,  # type: ignore[arg-type]
        insufficient_evidence=insufficient,
        citations=valid_citations,
        follow_up_suggestions=raw.follow_up_suggestions,
        provider=ProviderInfo(
            name=raw.provider_name,
            mode="live",
            model=raw.model or configured_model,
            target_type=raw.target_type or configured_target,  # type: ignore[arg-type]
            note=raw.note,
            fallback_used=fallback_used,
            fallback_reason=fallback_reason,
            usage=raw.usage,
        ),
        warnings=warnings,
    )
