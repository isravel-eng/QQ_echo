"""LLMProvider abstraction: mandatory AdaptionProvider + backward-compatible Mock & Gemini providers.

- `AdaptionProvider` (`LLM_PROVIDER=adaption`) is Project Echo's mandatory live inference provider,
  calling the official Adaption Labs Python SDK (`from adaption import Adaption`) Responses API
  (`client.responses.create(..., store=False)`) with hosted models or active Inference Stacks
  (`stack:<slug>` / `stack/<slug>`).
- Authentication separation: `AdaptionProvider` uses ONLY `ADAPTION_API_KEY`. It NEVER accepts or
  sends MCP OAuth tokens to the Responses API, and never requests/stores GitHub tokens directly.
- When `LLM_PROVIDER=adaption` is selected, missing `ADAPTION_API_KEY` or missing/invalid
  `ADAPTION_MODEL` raises `LLMConfigurationError` explicitly — never silently returning
  `MockLLMProvider`.
- `MockLLMProvider` (`LLM_PROVIDER=mock`) remains for automated tests and explicitly configured
  offline development; `GeminiDeveloperAPIProvider` (`LLM_PROVIDER=gemini`) remains for backward
  compatibility.
"""

from __future__ import annotations

import json
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Literal

from ai_engine.config import EngineSettings, get_settings
from ai_engine.exceptions import (
    LLMConfigurationError,
    LLMMalformedResponseError,
    LLMQuotaError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from ai_engine.reasoning.prompts import SYSTEM_PROMPT, build_grounded_prompt, strip_injection_sentences
from ai_engine.retrieval.keyword import tokenize
from ai_engine.schemas.contracts import ContextItem, ConversationState

_STACK_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_HOSTED_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")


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
    target_type: Literal["stack", "hosted_model", "mock"] | None = None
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

    def synthesize_prompt(
        self,
        *,
        instructions: str,
        grounded_prompt: str,
        question: str,
        context: list[ContextItem],
    ) -> RawLLMResponse:
        """Synthesize using explicit system instructions and grounded prompt (defaults to synthesize())."""
        return self.synthesize(question, context)


def validate_adaption_model_id(model: str) -> tuple[str, Literal["stack", "hosted_model"]]:
    """Validate an Adaption hosted model ID or Inference Stack identifier (`stack:<slug>` or `stack/<slug>`)."""
    cleaned = (model or "").strip()
    if not cleaned:
        raise LLMConfigurationError(
            "ADAPTION_MODEL is required when LLM_PROVIDER=adaption. "
            "Configure a verified hosted model ID or active stack (`stack:<slug>` or `stack/<slug>`)."
        )
    if any(ch.isspace() for ch in cleaned):
        raise LLMConfigurationError(
            f"ADAPTION_MODEL contains whitespace ('{cleaned}'); configure an exact model ID or stack slug."
        )
    if cleaned.startswith("stack:") or cleaned.startswith("stack/"):
        slug = cleaned[6:]
        if not slug or not _STACK_SLUG_RE.fullmatch(slug):
            raise LLMConfigurationError(
                f"Invalid Adaption Inference Stack identifier '{cleaned}'. "
                "Expected 'stack:<slug>' or 'stack/<slug>' with a valid non-empty slug."
            )
        return cleaned, "stack"
    if not _HOSTED_MODEL_RE.fullmatch(cleaned):
        raise LLMConfigurationError(
            f"Invalid Adaption hosted model identifier '{cleaned}'."
        )
    return cleaned, "hosted_model"


def _parse_structured_json_text(text: str) -> dict[str, Any]:
    """Extract a grounded-answer JSON object from plain, fenced, or prose-wrapped model output.

    Adaption stacks may return a normal text response even when asked for JSON. We therefore
    accept a strict JSON object first, then a single unambiguous JSON object embedded in prose,
    and finally a safe plain-text answer. Plain text is treated as untrusted answer content:
    it receives no model-authored citations and must be grounded by Echo's own citation
    validation before it can be marked supported.
    """
    cleaned = (text or "").strip()
    if not cleaned:
        raise LLMMalformedResponseError("Adaption returned empty output text.")

    # Strip common Markdown fences without changing the response body.
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^\s*```(?:json|javascript|text)?\s*|\s*```\s*$", "", cleaned, flags=re.I | re.S).strip()

    data: Any = None
    try:
        data = json.loads(cleaned)
    except (json.JSONDecodeError, TypeError):
        # Only accept one complete JSON object. Do not guess across multiple brace groups.
        decoder = json.JSONDecoder()
        candidates: list[dict[str, Any]] = []
        for match in re.finditer(r"\{", cleaned):
            try:
                obj, end = decoder.raw_decode(cleaned[match.start():])
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict) and isinstance(obj.get("answer"), str):
                candidates.append(obj)
        if len(candidates) == 1:
            data = candidates[0]

    if isinstance(data, dict) and isinstance(data.get("answer"), str):
        data.setdefault("confidence", "partial")
        data.setdefault("insufficient_evidence", False)
        data.setdefault("citations", [])
        data.setdefault("follow_up_suggestions", [])
        return data

    # Some hosted stacks emit natural language despite an explicit JSON-only instruction.
    # Do not fail the whole request: return the text as a claim with no citations. The
    # orchestrator's existing citation validator will downgrade it to insufficient evidence
    # unless Echo can independently attach valid source citations.
    if cleaned:
        return {
            "answer": cleaned,
            "confidence": "partial",
            "insufficient_evidence": False,
            "citations": [],
            "follow_up_suggestions": [],
        }

    raise LLMMalformedResponseError("Adaption returned no usable text response.")


def _extract_adaption_usage(response: Any) -> dict[str, int] | None:
    usage_obj = getattr(response, "usage", None)
    if usage_obj is None:
        return None
    out: dict[str, int] = {}
    in_tok = getattr(usage_obj, "input_tokens", None)
    out_tok = getattr(usage_obj, "output_tokens", None)
    tot_tok = getattr(usage_obj, "total_tokens", None)
    if in_tok is not None:
        out["input_tokens"] = int(in_tok)
        out["prompt_tokens"] = int(in_tok)
    if out_tok is not None:
        out["output_tokens"] = int(out_tok)
    if tot_tok is not None:
        out["total_tokens"] = int(tot_tok)
    return out or None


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
            target_type="mock",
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
            target_type="mock",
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
        target_type="mock",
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
            note="Mock/extractive mode active (LLM_PROVIDER=mock). Live LLM reasoning is disabled.",
        )


class AdaptionProvider(LLMProvider):
    """Mandatory live Adaption Labs LLM provider using the official Responses API.

    Authenticates strictly with `ADAPTION_API_KEY` (never with MCP OAuth tokens).
    Supports both hosted model IDs (e.g. `gemma-4-26b-a4b-it`) and active Inference Stacks
    (`stack:<slug>` or `stack/<slug>`).
    """

    name = "adaption"
    mode = "live"

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        timeout_seconds: float = 20.0,
        max_output_tokens: int = 600,
        max_retries: int = 1,
        client_override: Any | None = None,
    ) -> None:
        cleaned_key = (api_key or "").strip()
        if not cleaned_key:
            raise LLMConfigurationError(
                "ADAPTION_API_KEY is required when LLM_PROVIDER=adaption. "
                "Set ADAPTION_API_KEY in the server environment (never via VITE_*)."
            )
        validated_model, target_type = validate_adaption_model_id(model)

        self._api_key = cleaned_key
        self._model = validated_model
        self._target_type: Literal["stack", "hosted_model"] = target_type
        self._timeout = float(timeout_seconds)
        self._max_output_tokens = int(max_output_tokens)
        self._max_retries = max(0, int(max_retries))
        self._client_override = client_override

    @property
    def model(self) -> str:
        return self._model

    @property
    def target_type(self) -> Literal["stack", "hosted_model"]:
        return self._target_type

    @property
    def is_stack(self) -> bool:
        return self._target_type == "stack"

    def _get_client(self) -> Any:
        if self._client_override is not None:
            return self._client_override
        try:
            from adaption import Adaption
        except ImportError as exc:
            raise LLMUnavailableError(
                "Official 'adaption' SDK is not installed. Install with: pip install adaption"
            ) from exc
        return Adaption(api_key=self._api_key, timeout=self._timeout, max_retries=0)

    @staticmethod
    def _citations_from_evidence_indices(
        answer: str,
        evidence_indices: Any,
        context: list[ContextItem],
    ) -> list[dict[str, Any]]:
        """Resolve model-selected 1-based evidence indices to exact Echo-owned citations.

        Adaption never has to copy UUIDs or source quotations. The model can only select from
        the already-authorized context supplied in this request; Echo constructs citation IDs
        and exact source quotes from those same immutable context objects.
        """
        if not isinstance(evidence_indices, list):
            return []

        citations: list[dict[str, Any]] = []
        seen: set[int] = set()
        for raw_index in evidence_indices[:3]:
            # bool is a subclass of int in Python, so require the exact int type.
            if not isinstance(raw_index, int) or isinstance(raw_index, bool) or raw_index < 1 or raw_index > len(context):
                continue
            if raw_index in seen:
                continue
            seen.add(raw_index)

            item = context[raw_index - 1]
            quote = _best_quote(answer, item.content, max_len=220)
            if not quote or len(quote.strip()) < 8:
                continue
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
        return citations

    def _call_responses_api(
        self,
        *,
        instructions: str,
        grounded_prompt: str,
        context: list[ContextItem],
    ) -> RawLLMResponse:
        client = self._get_client()

        # Ask Adaption to select short, numbered evidence references instead of copying long
        # UUIDs and exact quotations. Echo resolves these references against its authorized
        # context and constructs exact citations locally.
        structured_instructions = (
            instructions.rstrip()
            + "\n\nOUTPUT CONTRACT: Return exactly one JSON object and no Markdown outside it. "
            + "Required keys: answer (string, maximum 120 words), confidence "
            + "(supported|partial|insufficient), insufficient_evidence (boolean), "
            + "evidence_indices (array of 1-based integer indexes), and follow_up_suggestions "
            + "(array of up to 3 short strings). Select at most 3 evidence indexes from the numbered "
            + "Evidence items supplied in the user input. Never return citation UUIDs or copied quotes; "
            + "Echo will construct exact citations from the selected source records. "
            + "Use an empty evidence_indices array and insufficient_evidence=true if the records "
            + "do not support the answer."
        )
        create_kwargs: dict[str, Any] = {
            "model": self._model,
            "instructions": structured_instructions,
            "input": grounded_prompt,
            "temperature": 0.1,
            "max_output_tokens": self._max_output_tokens,
            "store": False,
        }
        # Ask Memory and anomaly explanations remain grounded in Project Echo's existing
        # authorized context. GitHub tool access is a separate, explicitly read-only operation.
        if self.is_stack:
            create_kwargs["tools"] = []

        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                response = client.responses.create(**create_kwargs)
                # build_grounded_prompt exposes at most the first six context items; citation
                # indexes must be restricted to that exact same visible, authorized slice.
                return self._parse_response(response, context=context[:6])
            except LLMMalformedResponseError:
                raise
            except TimeoutError as exc:
                last_exc = LLMTimeoutError(f"Adaption Responses API timed out: {exc}")
            except Exception as exc:
                exc_name = type(exc).__name__.lower()
                msg = str(exc)
                safe_msg = msg.replace(self._api_key, "[REDACTED]")
                msg_low = safe_msg.lower()
                status_code = getattr(exc, "status_code", None)

                if status_code == 429 or "ratelimit" in exc_name or "429" in msg_low or "quota" in msg_low:
                    raise LLMQuotaError(f"Adaption API quota or rate limit reached: {safe_msg}") from exc
                if "timeout" in exc_name or "timeout" in msg_low or "deadline" in msg_low:
                    last_exc = LLMTimeoutError(f"Adaption Responses API timed out: {safe_msg}")
                elif status_code in {401, 403} or "authentication" in exc_name or "permission" in exc_name:
                    raise LLMUnavailableError(
                        f"Adaption API authentication/authorization failed (status={status_code}): {safe_msg}"
                    ) from exc
                elif status_code in {400, 404, 422} or "notfound" in exc_name or "badrequest" in exc_name:
                    raise LLMUnavailableError(
                        f"Adaption model or Inference Stack '{self._model}' rejected request "
                        f"(status={status_code}): {safe_msg}"
                    ) from exc
                elif (
                    (isinstance(status_code, int) and status_code >= 500)
                    or "connection" in exc_name
                    or "internalserver" in exc_name
                    or any(tok in msg_low for tok in ("500", "502", "503", "504", "unavailable", "connection"))
                ):
                    last_exc = LLMUnavailableError(f"Transient Adaption API error: {safe_msg}")
                else:
                    raise LLMUnavailableError(f"Adaption Responses API error: {safe_msg}") from exc

            if attempt < self._max_retries:
                time.sleep(0.5 * (attempt + 1))

        assert last_exc is not None
        raise last_exc

    def synthesize(
        self,
        question: str,
        context: list[ContextItem],
        conversation_state: ConversationState | None = None,
    ) -> RawLLMResponse:
        prompt = build_grounded_prompt(question, context, conversation_state)
        return self._call_responses_api(
            instructions=SYSTEM_PROMPT,
            grounded_prompt=prompt,
            context=context,
        )

    def synthesize_prompt(
        self,
        *,
        instructions: str,
        grounded_prompt: str,
        question: str,
        context: list[ContextItem],
    ) -> RawLLMResponse:
        return self._call_responses_api(
            instructions=instructions,
            grounded_prompt=grounded_prompt,
            context=context,
        )

    def _parse_response(self, response: Any, *, context: list[ContextItem]) -> RawLLMResponse:
        resp_error = getattr(response, "error", None)
        if resp_error is not None:
            raise LLMUnavailableError(f"Adaption response reported error: {resp_error}")

        output_text = getattr(response, "output_text", None)
        if not isinstance(output_text, str):
            output_text = ""
        data = _parse_structured_json_text(output_text)
        usage = _extract_adaption_usage(response)
        resolved_model = getattr(response, "model", None)

        conf = str(data.get("confidence", "partial")).lower()
        if conf not in {"supported", "partial", "insufficient"}:
            conf = "partial"

        evidence_indices = data.get("evidence_indices")
        if isinstance(evidence_indices, list):
            citations = self._citations_from_evidence_indices(
                answer=data["answer"].strip(),
                evidence_indices=evidence_indices,
                context=context,
            )
        else:
            # Backward compatibility for responses generated by a pre-index Stack prompt.
            citations = data.get("citations") if isinstance(data.get("citations"), list) else []

        target_desc = (
            f"Adaption Inference Stack ({self._model}"
            + (f" -> {resolved_model}" if resolved_model and resolved_model != self._model else "")
            + ")"
            if self.is_stack
            else f"Adaption hosted model ({self._model})"
        )
        return RawLLMResponse(
            answer=data["answer"].strip(),
            confidence=conf,
            insufficient_evidence=bool(data.get("insufficient_evidence", conf == "insufficient")),
            citations=citations,
            follow_up_suggestions=[
                str(s) for s in (data.get("follow_up_suggestions") or [])[:3] if isinstance(s, str)
            ],
            provider_name=self.name,
            mode="live",
            model=self._model,
            target_type=self._target_type,
            note=f"Live inference via {target_desc}. Grounded strictly in authorized Project Echo records.",
            usage=usage,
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
    """Optional Gemini Developer API / AI Studio provider (retained for backward compatibility)."""

    name = "gemini-developer-api"
    mode = "live"

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout_seconds: float = 20.0,
        max_output_tokens: int = 600,
        max_retries: int = 1,
    ) -> None:
        if not api_key:
            raise LLMUnavailableError("GEMINI_API_KEY is not configured.")
        if not model:
            raise LLMUnavailableError("GEMINI_MODEL is not configured. Verify available models via the Gemini API first.")
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds
        self._max_output_tokens = max_output_tokens
        self._max_retries = max(0, max_retries)

    def _call_gemini(self, *, instructions: str, grounded_prompt: str) -> RawLLMResponse:
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise LLMUnavailableError(
                "Optional 'google-genai' SDK is not installed. Install with: pip install -c constraints.txt -r requirements-gemini.txt"
            ) from exc

        client = genai.Client(api_key=self._api_key)
        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                response = client.models.generate_content(
                    model=self._model,
                    contents=grounded_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=instructions,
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

    def synthesize(
        self,
        question: str,
        context: list[ContextItem],
        conversation_state: ConversationState | None = None,
    ) -> RawLLMResponse:
        prompt = build_grounded_prompt(question, context, conversation_state)
        return self._call_gemini(instructions=SYSTEM_PROMPT, grounded_prompt=prompt)

    def synthesize_prompt(
        self,
        *,
        instructions: str,
        grounded_prompt: str,
        question: str,
        context: list[ContextItem],
    ) -> RawLLMResponse:
        return self._call_gemini(instructions=instructions, grounded_prompt=grounded_prompt)

    def _parse_response(self, response: Any) -> RawLLMResponse:
        text = getattr(response, "text", None) or ""
        data = _parse_structured_json_text(text)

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
            target_type="hosted_model",
            note="Live Gemini Developer API response (synthetic demo data only on free tier).",
            usage=usage,
        )


def resolve_provider(settings: EngineSettings | None = None) -> LLMProvider:
    """Resolve the active LLMProvider from settings.

    When `llm_provider == 'adaption'`, missing `ADAPTION_API_KEY` or invalid `ADAPTION_MODEL`
    raises `LLMConfigurationError` explicitly — never silently substituting `MockLLMProvider`.
    """
    cfg = settings or get_settings()
    provider_id = (cfg.llm_provider or "mock").strip().lower()

    if provider_id == "adaption":
        return AdaptionProvider(
            api_key=cfg.adaption_api_key,
            model=cfg.adaption_model,
            timeout_seconds=cfg.llm_timeout_seconds,
            max_output_tokens=cfg.llm_max_output_tokens,
            max_retries=cfg.llm_max_retries,
        )
    if provider_id == "gemini" and cfg.gemini_api_key and cfg.gemini_model:
        return GeminiDeveloperAPIProvider(
            api_key=cfg.gemini_api_key,
            model=cfg.gemini_model,
            timeout_seconds=cfg.llm_timeout_seconds,
            max_output_tokens=cfg.llm_max_output_tokens,
            max_retries=cfg.llm_max_retries,
        )
    if provider_id == "mock":
        return MockLLMProvider()
    if provider_id == "gemini":
        raise LLMConfigurationError("LLM_PROVIDER=gemini requires both GEMINI_API_KEY and GEMINI_MODEL.")
    raise LLMConfigurationError(
        f"Unsupported LLM_PROVIDER='{cfg.llm_provider}'. Expected 'adaption', 'mock', or 'gemini'."
    )
