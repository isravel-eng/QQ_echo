"""Single LLM orchestrator for grounded Q&A (no agent swarm)."""

from __future__ import annotations

from ai_engine.config import EngineSettings, get_settings
from ai_engine.exceptions import LLMError
from ai_engine.reasoning.answer import validate_citations
from ai_engine.reasoning.llm_provider import (
    LLMProvider,
    build_extractive_response,
    resolve_provider,
)
from ai_engine.reasoning.prompts import contains_prompt_injection
from ai_engine.schemas.contracts import (
    ContextItem,
    ConversationState,
    GroundedAnswer,
    ProviderInfo,
)


def generate_answer(
    question: str,
    context: list[ContextItem],
    conversation_state: ConversationState | None = None,
    settings: EngineSettings | None = None,
    provider: LLMProvider | None = None,
) -> GroundedAnswer:
    """Generate a strictly grounded answer with validated citations and safe fallback."""
    cfg = settings or get_settings()
    warnings: list[str] = []

    if not question or not question.strip():
        return GroundedAnswer(
            answer="Please provide a question to search organizational memory.",
            confidence="insufficient",
            insufficient_evidence=True,
            citations=[],
            follow_up_suggestions=[],
            provider=ProviderInfo(name="none", mode="mock", note="Empty question."),
            warnings=["empty_question"],
        )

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
                name=provider.name if provider else resolve_provider(cfg).name,
                mode="mock" if (provider.mode if provider else resolve_provider(cfg).mode) == "mock" else "live",
                model=cfg.gemini_model or None,
                note="No authorized evidence retrieved; model call skipped.",
            ),
            warnings=[*warnings, "no_context"],
        )

    active = provider or resolve_provider(cfg)
    fallback_used = False
    fallback_reason: str | None = None

    try:
        raw = active.synthesize(question, context, conversation_state)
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
            model=raw.model,
            note=raw.note,
            fallback_used=fallback_used,
            fallback_reason=fallback_reason,
            usage=raw.usage,
        ),
        warnings=warnings,
    )
