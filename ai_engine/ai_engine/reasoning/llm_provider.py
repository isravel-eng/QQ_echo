"""LLMProvider abstraction: deterministic MockLLMProvider + optional GeminiDeveloperAPIProvider.

- Uses Google's Gemini Developer API (AI Studio) via `google-genai`, NOT Vertex AI / GCP billing.
- Default is `MockLLMProvider` (`LLM_PROVIDER=mock`), clearly marked `mode="mock"` in every response.
- Never hardcodes an unverified Gemini model ID; requires `GEMINI_MODEL` to be configured or selected
  from `list_available_gemini_models()`.
"""

from __future__ import annotations

import json
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from ai_engine.config import EngineSettings, get_settings
from ai_engine.exceptions import (
    LLMMalformedResponseError,
    LLMQuotaError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from ai_engine.reasoning.prompts import SYSTEM_PROMPT, build_grounded_prompt, strip_injection_sentences
from ai_engine.retrieval.keyword import tokenize
from ai_engine.schemas.contracts import ContextItem, ConversationState


@dataclass
class RawLLMResponse:
    answer: str
    confidence: str
    insufficient_evidence: bool
    citations: list[dict[str, Any]]
    follow_up_suggestions: list[str]
    provider_name: str
    mode: str  # "mock" | "live"
    model: str | None = None
    note: str | None = None
    usage: dict[str, int] | None = None


class LLMProvider(ABC):
    name: str
    mode: str  # "mock" | "live"

    @abstractmethod
    def synthesize(
        self,
        question: str,
        context: list[ContextItem],
        conversation_state: ConversationState | None = None,
    ) -> RawLLMResponse:
        ...


def _best_quote(question: str, content: str, max_len: int = 260) -> str:
    """Pick the sentence in `content` with highest token overlap with `question` (ignoring injections)."""
    clean_content, _ = strip_injection_sentences(content)
    if not clean_content:
        return ""
    q_toks = set(tokenize(question))
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", clean_content) if len(s.strip()) >= 15]
    if not sentences:
        return clean_content[:max_len]
    scored = sorted(
        sentences,
        key=lambda s: (len(q_toks & set(tokenize(s))), len(s) <= max_len),
        reverse=True,
    )
    chosen = scored[0]
    if len(chosen) > max_len:
        # Must remain an exact substring of content for strict backend citation validation!
        return chosen[:max_len].rstrip()
    return chosen


def build_extractive_response(
    question: str,
    context: list[ContextItem],
    provider_name: str = "mock-extractive",
    note: str = "Deterministic extractive mode (live LLM reasoning is disabled).",
) -> RawLLMResponse:
    """Deterministic grounded extractive synthesis — used by MockLLMProvider and as live fallback."""
    if not context:
        return RawLLMResponse(
            answer="Insufficient evidence in authorized organizational memory to answer this question.",
            confidence="insufficient",
            insufficient_evidence=True,
            citations=[],
            follow_up_suggestions=[
                "Broaden project or date filters",
                "Upload relevant incident reports or meeting notes",
            ],
            provider_name=provider_name,
            mode="mock",
            model=None,
            note=note,
        )

    q_toks = set(tokenize(question))
    scored_items: list[tuple[float, ContextItem, str]] = []
    for item in context:
        clean_text, _ = strip_injection_sentences(item.content)
        if not clean_text:
            continue
        item_toks = set(tokenize(f"{item.title or ''} {clean_text}"))
        overlap = (len(q_toks & item_toks) / max(1, len(q_toks))) if q_toks else 0.0
        combined = max(overlap, item.rank_score)
        quote = _best_quote(question, item.content)
        if quote:
            scored_items.append((combined, item, quote))

    scored_items.sort(key=lambda x: -x[0])
    if not scored_items or scored_items[0][0] < 0.20:
        return RawLLMResponse(
            answer=(
                "Insufficient evidence in the retrieved records to answer this question reliably. "
                "No authorized knowledge units matched the question with enough supporting detail."
            ),
            confidence="insufficient",
            insufficient_evidence=True,
            citations=[],
            follow_up_suggestions=[
                "Try rephrasing with specific system or project names",
                "Check whether the relevant documents have been uploaded",
            ],
            provider_name=provider_name,
            mode="mock",
            model=None,
            note=note,
        )

    top_items = [x for x in scored_items[:3] if x[0] >= 0.20]
    best_score = top_items[0][0]
    confidence = "supported" if best_score >= 0.45 else "partial"

    parts: list[str] = []
    citations: list[dict[str, Any]] = []
    follow_ups: list[str] = []
    for idx, (_, item, quote) in enumerate(top_items):
        proj = item.project_name or "an organizational record"
        date_str = f" ({item.event_date.strftime('%Y-%m-%d')})" if item.event_date else ""
        title_str = item.title or "Untitled record"
        if idx == 0:
            parts.append(f"Based on {title_str} from {proj}{date_str}: {quote}")
        else:
            parts.append(f"Additional evidence in {title_str} ({proj}{date_str}): {quote}")
        citations.append(
            {
                "knowledge_id": str(item.knowledge_id),
                "document_id": str(item.document_id),
                "quote": quote,
                "page": item.page,
                "section": item.section,
                "title": item.title,
            }
        )
    if top_items[0][1].project_name:
        follow_ups.append(f"Show the full source document from {top_items[0][1].project_name}")
    follow_ups.append("What resolution steps were recorded for this issue?")
    follow_ups.append("Are there any superseded or conflicting decisions on this topic?")

    return RawLLMResponse(
        answer=" ".join(parts),
        confidence=confidence,
        insufficient_evidence=False,
        citations=citations,
        follow_up_suggestions=follow_ups[:3],
        provider_name=provider_name,
        mode="mock",
        model=None,
        note=note,
    )


class MockLLMProvider(LLMProvider):
    name = "mock-extractive"
    mode = "mock"

    def synthesize(
        self,
        question: str,
        context: list[ContextItem],
        conversation_state: ConversationState | None = None,
    ) -> RawLLMResponse:
        return build_extractive_response(
            question,
            context,
            provider_name=self.name,
            note="Mock/extractive mode active (LLM_PROVIDER=mock). Live Gemini reasoning is disabled.",
        )


def list_available_gemini_models(api_key: str) -> list[str]:
    """Query the live Gemini Developer API for available generateContent models (never hardcodes)."""
    if not api_key:
        raise LLMUnavailableError("GEMINI_API_KEY is not configured.")
    try:
        from google import genai
    except ImportError as exc:
        raise LLMUnavailableError(
            "Optional 'google-genai' SDK is not installed. Install with: pip install -c constraints.txt -r requirements-gemini.txt"
        ) from exc

    client = genai.Client(api_key=api_key)
    names: list[str] = []
    for m in client.models.list():
        actions = getattr(m, "supported_actions", None) or []
        if not actions or "generateContent" in actions:
            if getattr(m, "name", None):
                names.append(str(m.name))
    return names


class GeminiDeveloperAPIProvider(LLMProvider):
    """Optional Gemini Developer API / AI Studio provider (no GCP/Vertex billing)."""

    name = "gemini-developer-api"
    mode = "live"

    def __init__(self, api_key: str, model: str, timeout_seconds: float = 20.0, max_output_tokens: int = 600, max_retries: int = 1) -> None:
        if not api_key:
            raise LLMUnavailableError("GEMINI_API_KEY is not configured.")
        if not model:
            raise LLMUnavailableError("GEMINI_MODEL is not configured. Verify available models via the Gemini API first.")
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds
        self._max_output_tokens = max_output_tokens
        self._max_retries = max(0, max_retries)

    def synthesize(
        self,
        question: str,
        context: list[ContextItem],
        conversation_state: ConversationState | None = None,
    ) -> RawLLMResponse:
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise LLMUnavailableError(
                "Optional 'google-genai' SDK is not installed. Install with: pip install -c constraints.txt -r requirements-gemini.txt"
            ) from exc

        prompt = build_grounded_prompt(question, context, conversation_state)
        client = genai.Client(api_key=self._api_key)

        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                response = client.models.generate_content(
                    model=self._model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_PROMPT,
                        temperature=0.1,
                        max_output_tokens=self._max_output_tokens,
                        response_mime_type="application/json",
                    ),
                )
                return self._parse_response(response)
            except LLMMalformedResponseError:
                raise
            except TimeoutError as exc:
                last_exc = LLMTimeoutError(f"Gemini request timed out: {exc}")
            except Exception as exc:
                msg = str(exc).lower()
                if "429" in msg or "quota" in msg or "resource_exhausted" in msg or "rate" in msg:
                    raise LLMQuotaError(f"Gemini quota/rate limit reached: {exc}") from exc
                if "timeout" in msg or "deadline" in msg:
                    last_exc = LLMTimeoutError(f"Gemini request timed out: {exc}")
                elif any(tok in msg for tok in ("503", "500", "502", "504", "unavailable", "connection")):
                    last_exc = LLMUnavailableError(f"Transient Gemini error: {exc}")
                else:
                    raise LLMUnavailableError(f"Gemini error: {exc}") from exc
            if attempt < self._max_retries:
                time.sleep(0.5 * (attempt + 1))

        assert last_exc is not None
        raise last_exc

    def _parse_response(self, response: Any) -> RawLLMResponse:
        text = getattr(response, "text", None) or ""
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.S).strip()
        try:
            data = json.loads(cleaned)
        except Exception as exc:
            raise LLMMalformedResponseError(f"Model returned non-JSON output: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("answer"), str):
            raise LLMMalformedResponseError("Model JSON missing required 'answer' string.")

        usage_meta = getattr(response, "usage_metadata", None)
        usage: dict[str, int] | None = None
        if usage_meta is not None:
            usage = {
                k: int(getattr(usage_meta, attr))
                for k, attr in (
                    ("prompt_tokens", "prompt_token_count"),
                    ("output_tokens", "candidates_token_count"),
                    ("total_tokens", "total_token_count"),
                )
                if getattr(usage_meta, attr, None) is not None
            }

        conf = str(data.get("confidence", "partial")).lower()
        if conf not in {"supported", "partial", "insufficient"}:
            conf = "partial"
        return RawLLMResponse(
            answer=data["answer"].strip(),
            confidence=conf,
            insufficient_evidence=bool(data.get("insufficient_evidence", conf == "insufficient")),
            citations=data.get("citations") if isinstance(data.get("citations"), list) else [],
            follow_up_suggestions=[
                str(s) for s in (data.get("follow_up_suggestions") or [])[:3] if isinstance(s, str)
            ],
            provider_name=self.name,
            mode="live",
            model=self._model,
            note="Live Gemini Developer API response (synthetic demo data only on free tier).",
            usage=usage,
        )


def resolve_provider(settings: EngineSettings | None = None) -> LLMProvider:
    cfg = settings or get_settings()
    if cfg.llm_provider == "gemini" and cfg.gemini_api_key and cfg.gemini_model:
        return GeminiDeveloperAPIProvider(
            api_key=cfg.gemini_api_key,
            model=cfg.gemini_model,
            timeout_seconds=cfg.llm_timeout_seconds,
            max_output_tokens=cfg.llm_max_output_tokens,
            max_retries=cfg.llm_max_retries,
        )
    return MockLLMProvider()
