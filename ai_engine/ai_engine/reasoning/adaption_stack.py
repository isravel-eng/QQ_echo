"""Adaption Inference Stack verification and read-only GitHub OAuth connector boundary.

- Reuses the existing GitHub OAuth connection managed inside Adaption (Settings -> Connectors -> GitHub).
- NEVER requests, accepts, logs, or stores GitHub OAuth tokens inside Project Echo.
- Restricts GitHub MCP operations strictly to `allowed_tools={"read_only": True}` (search repositories,
  read repository files, search issues, inspect pull requests) and blocks destructive intents upfront.
- Pure callable AI-engine helper — never writes to PostgreSQL.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

from ai_engine.exceptions import (
    LLMConfigurationError,
    LLMQuotaError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from ai_engine.reasoning.llm_provider import _extract_adaption_usage, validate_adaption_model_id

ADAPTION_GITHUB_SERVER_LABEL = "github"

_DESTRUCTIVE_GITHUB_RE = re.compile(
    r"\b("
    r"delete|remove|close\s+(?:issue|pr|pull\s+request)|merge\s+(?:pr|pull\s+request)|"
    r"create\s+(?:issue|pr|pull\s+request|repo|branch|commit|release|comment)|"
    r"push\s+(?:to|commit|branch)|force[- ]push|edit\s+file|write\s+file|update\s+file|"
    r"approve\s+(?:pr|pull\s+request)|reopen\s+(?:issue|pr)"
    r")\b",
    re.I,
)

GITHUB_READONLY_INSTRUCTIONS = """You are Project Echo's read-only GitHub context inspector.
Rules you MUST obey:
1. Use ONLY read-only GitHub operations (search repositories, read repository files, search issues, inspect pull requests).
2. NEVER create, modify, comment on, merge, close, push, or delete any GitHub resource.
3. Answer concisely based strictly on observed GitHub repository content, issues, or pull requests.
4. If the GitHub connector returns a permission or authentication error, state it clearly without inventing repository facts.
"""


@dataclass(frozen=True)
class StackVerificationResult:
    configured_target: str
    target_type: Literal["stack", "hosted_model"]
    valid: bool
    active: bool
    underlying_model: str | None = None
    stack_id: str | None = None
    stack_name: str | None = None
    agentic_memory: bool | None = None
    github_catalog_available: bool = False
    github_server_label: str | None = None
    github_connector_auth: str | None = None
    github_stack_status: str | None = None  # "enabled" | "needs_connection" | "unavailable" | None
    issues: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class GitHubInspectionResult:
    answer: str
    model: str
    resolved_model: str | None
    server_label: str
    read_only_enforced: bool
    tool_calls_observed: list[str]
    usage: dict[str, int] | None = None
    note: str = (
        "Read-only GitHub inspection executed via Adaption-managed GitHub OAuth connector "
        "(zero GitHub tokens stored in Project Echo)."
    )


def _normalize_stack_slug(model_or_stack: str) -> str | None:
    cleaned = model_or_stack.strip()
    if cleaned.startswith("stack:") or cleaned.startswith("stack/"):
        return cleaned[6:]
    return None


def _get_adaption_client(api_key: str, *, timeout_seconds: float = 20.0, client_override: Any | None = None) -> Any:
    if client_override is not None:
        return client_override
    cleaned_key = (api_key or "").strip()
    if not cleaned_key:
        raise LLMConfigurationError("ADAPTION_API_KEY is required.")
    try:
        from adaption import Adaption
    except ImportError as exc:
        raise LLMUnavailableError("Official 'adaption' SDK is not installed.") from exc
    return Adaption(api_key=cleaned_key, timeout=timeout_seconds, max_retries=0)


def verify_adaption_target(
    api_key: str,
    model_or_stack: str,
    *,
    require_github_connector: bool = False,
    client_override: Any | None = None,
) -> StackVerificationResult:
    """Verify a hosted model ID or active Adaption Inference Stack and its GitHub connector status."""
    cleaned_key = (api_key or "").strip()
    if not cleaned_key and client_override is None:
        raise LLMConfigurationError("ADAPTION_API_KEY is required.")
    validated, target_type = validate_adaption_model_id(model_or_stack)
    client = _get_adaption_client(cleaned_key, client_override=client_override)

    issues: list[str] = []

    # 1. Inspect tools catalog for exact GitHub connector entry
    github_catalog_available = False
    github_server_label: str | None = None
    github_auth: str | None = None
    try:
        tools_resp = client.tools.list()
        tool_items = getattr(tools_resp, "data", None) or []
        for item in tool_items:
            if getattr(item, "server_label", None) == ADAPTION_GITHUB_SERVER_LABEL:
                github_server_label = ADAPTION_GITHUB_SERVER_LABEL
                github_catalog_available = bool(getattr(item, "available", False))
                github_auth = str(getattr(item, "connect", None) or getattr(item, "auth", None) or "")
                break
    except Exception as exc:
        issues.append(f"Could not list Adaption tools catalog: {type(exc).__name__}")

    if target_type == "hosted_model":
        hosted_ids: list[str] = []
        try:
            models_resp = client.models.list()
            hosted_ids = [str(getattr(m, "id", "")) for m in (getattr(models_resp, "data", None) or [])]
        except Exception as exc:
            raise LLMUnavailableError(f"Failed to list Adaption models: {exc}") from exc
        found = validated in hosted_ids
        if not found:
            issues.append(f"Hosted model '{validated}' not found in Adaption organization catalog.")
        if require_github_connector:
            issues.append(
                "GitHub OAuth connector requires an active Adaption Inference Stack (`stack/<slug>`), "
                "not a bare hosted model."
            )
        return StackVerificationResult(
            configured_target=validated,
            target_type="hosted_model",
            valid=found and not require_github_connector,
            active=found,
            underlying_model=validated if found else None,
            github_catalog_available=github_catalog_available,
            github_server_label=github_server_label,
            github_connector_auth=github_auth,
            github_stack_status=None,
            issues=issues,
        )

    # 2. Verify Stack exists, is active, has a model configured, and check GitHub tool status
    wanted_slug = _normalize_stack_slug(validated)
    try:
        stacks_resp = client.stacks.list()
        stacks = getattr(stacks_resp, "data", None) or []
    except Exception as exc:
        raise LLMUnavailableError(f"Failed to list Adaption Inference Stacks: {exc}") from exc

    matched: Any | None = None
    for st in stacks:
        api_id = str(getattr(st, "api_model_id", "") or getattr(st, "model_id", "") or "")
        st_name = str(getattr(st, "name", "") or "")
        st_slug = _normalize_stack_slug(api_id) or st_name
        if api_id == validated or st_slug == wanted_slug or st_name == wanted_slug:
            matched = st
            break

    if matched is None:
        issues.append(f"Inference Stack '{validated}' was not found in the API key's Adaption organization.")
        return StackVerificationResult(
            configured_target=validated,
            target_type="stack",
            valid=False,
            active=False,
            github_catalog_available=github_catalog_available,
            github_server_label=github_server_label,
            github_connector_auth=github_auth,
            issues=issues,
        )

    status = str(getattr(matched, "status", ""))
    is_active = status == "active"
    if not is_active:
        issues.append(f"Inference Stack '{validated}' has status='{status}' (must be 'active').")

    underlying_model = getattr(matched, "model", None)
    if not underlying_model:
        issues.append(f"Inference Stack '{validated}' has no hosted model configured.")

    github_stack_status: str | None = None
    for tool in getattr(matched, "tools", None) or []:
        if getattr(tool, "server_label", None) == ADAPTION_GITHUB_SERVER_LABEL:
            github_stack_status = str(getattr(tool, "status", ""))
            break

    if require_github_connector:
        if github_stack_status is None:
            issues.append(
                f"GitHub connector (server_label='{ADAPTION_GITHUB_SERVER_LABEL}') is not enabled on Stack '{validated}'."
            )
        elif github_stack_status != "enabled":
            issues.append(
                f"GitHub connector on Stack '{validated}' has status='{github_stack_status}' "
                "(connect GitHub in Adaption -> Settings -> Connectors -> GitHub)."
            )

    return StackVerificationResult(
        configured_target=validated,
        target_type="stack",
        valid=is_active and bool(underlying_model) and not issues,
        active=is_active,
        underlying_model=str(underlying_model) if underlying_model else None,
        stack_id=str(getattr(matched, "id", "")) or None,
        stack_name=str(getattr(matched, "name", "")) or None,
        agentic_memory=bool(getattr(matched, "agentic_memory", False)),
        github_catalog_available=github_catalog_available,
        github_server_label=github_server_label,
        github_connector_auth=github_auth,
        github_stack_status=github_stack_status,
        issues=issues,
    )


def inspect_github_readonly(
    question: str,
    *,
    api_key: str,
    stack_model: str,
    timeout_seconds: float = 30.0,
    max_output_tokens: int = 500,
    max_tool_calls: int = 3,
    client_override: Any | None = None,
) -> GitHubInspectionResult:
    """Run an authorized, strictly read-only GitHub query via Adaption's existing GitHub OAuth connector."""
    prompt_text = (question or "").strip()
    if len(prompt_text) < 3:
        raise ValueError("GitHub inspection query must be at least 3 characters.")

    if _DESTRUCTIVE_GITHUB_RE.search(prompt_text):
        raise LLMConfigurationError(
            "Project Echo permits only read-only GitHub inspection (search repos, read files, "
            "search issues, inspect PRs). Destructive or mutating GitHub operations are blocked."
        )

    validated, target_type = validate_adaption_model_id(stack_model)
    if target_type != "stack":
        raise LLMConfigurationError(
            f"GitHub OAuth connector requires an active Adaption Inference Stack (`stack/<slug>`), "
            f"got hosted model '{validated}'."
        )

    client = _get_adaption_client(api_key, timeout_seconds=timeout_seconds, client_override=client_override)
    safe_key = (api_key or "").strip()

    try:
        response = client.responses.create(
            model=validated,
            instructions=GITHUB_READONLY_INSTRUCTIONS,
            input=prompt_text,
            temperature=0.1,
            max_output_tokens=max_output_tokens,
            store=False,
            agentic_memory=False,
            tools=[
                {
                    "type": "mcp",
                    "server_label": ADAPTION_GITHUB_SERVER_LABEL,
                    "allowed_tools": {"read_only": True},
                }
            ],
            max_tool_calls=max(1, min(5, int(max_tool_calls))),
        )
    except TimeoutError as exc:
        raise LLMTimeoutError(f"Adaption GitHub connector timed out: {exc}") from exc
    except Exception as exc:
        safe_msg = str(exc).replace(safe_key, "[REDACTED]") if safe_key else str(exc)
        status_code = getattr(exc, "status_code", None)
        exc_name = type(exc).__name__.lower()
        if status_code == 429 or "ratelimit" in exc_name or "429" in safe_msg.lower():
            raise LLMQuotaError(f"Adaption API rate limit reached during GitHub inspection: {safe_msg}") from exc
        if "timeout" in exc_name or "timeout" in safe_msg.lower():
            raise LLMTimeoutError(f"Adaption GitHub connector timed out: {safe_msg}") from exc
        raise LLMUnavailableError(f"Adaption GitHub connector error (status={status_code}): {safe_msg}") from exc

    resp_error = getattr(response, "error", None)
    if resp_error is not None:
        raise LLMUnavailableError(f"Adaption GitHub connector reported error: {resp_error}")

    tool_calls: list[str] = []
    for item in getattr(response, "output", None) or []:
        itype = getattr(item, "type", None)
        if itype in {"mcp_call", "mcp_list_tools"}:
            tname = getattr(item, "name", None) or itype
            server = getattr(item, "server_label", None) or ADAPTION_GITHUB_SERVER_LABEL
            tool_calls.append(f"{server}:{tname}")

    answer_text = (getattr(response, "output_text", None) or "").strip()
    if not answer_text:
        raise LLMUnavailableError("Adaption GitHub connector returned an empty response.")

    return GitHubInspectionResult(
        answer=answer_text,
        model=validated,
        resolved_model=str(getattr(response, "model", "")) or None,
        server_label=ADAPTION_GITHUB_SERVER_LABEL,
        read_only_enforced=True,
        tool_calls_observed=tool_calls,
        usage=_extract_adaption_usage(response),
    )
