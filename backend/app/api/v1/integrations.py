"""Adaption integrations routes: read-only GitHub connector inspection + optional MCP OAuth 2.1."""

from __future__ import annotations

from ai_engine.exceptions import LLMConfigurationError, LLMError, LLMQuotaError, LLMTimeoutError
from ai_engine.reasoning.adaption_stack import inspect_github_readonly, verify_adaption_target
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.database.session import get_db
from backend.app.envelope import AppError, ok
from backend.app.security import AuthContext, get_current_user, require_permission
from backend.app.security.adaption_mcp_oauth import (
    MCPOAuthConfigError,
    MCPOAuthDisabledError,
    MCPOAuthError,
    MCPOAuthSecurityError,
    get_mcp_oauth_client,
)
from backend.app.services.audit import record_audit

router = APIRouter(prefix="/integrations", tags=["integrations"])


class GitHubInspectRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1500)


class MCPOAuthAuthorizeRequest(BaseModel):
    request_write_scope: bool = False


@router.get("/adaption/status")
def adaption_status(
    verify_live: bool = Query(default=False),
    auth: AuthContext = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
):
    """Non-secret runtime status of Adaption LLM, Inference Stack, GitHub connector, and optional MCP OAuth."""
    model = (settings.adaption_model or "").strip()
    is_stack = model.startswith("stack:") or model.startswith("stack/")
    mcp_status = get_mcp_oauth_client(settings).get_status(
        organization_id=auth.organization_id,
        user_id=auth.user_id,
    )
    payload: dict = {
        "llm_provider": settings.llm_provider,
        "adaption_configured": bool(settings.adaption_api_key and model),
        "adaption_model": model or None,
        "target_type": ("stack" if is_stack else "hosted_model") if model else None,
        "github_connector_enabled": bool(settings.adaption_github_connector_enabled),
        "github_connector_auth": "adaption_managed_oauth",
        "github_server_label": "github",
        "mcp_oauth": mcp_status,
    }
    if verify_live and settings.llm_provider == "adaption" and settings.adaption_api_key and model:
        try:
            ver = verify_adaption_target(
                api_key=settings.adaption_api_key,
                model_or_stack=model,
                require_github_connector=bool(settings.adaption_github_connector_enabled and is_stack),
            )
            payload["verification"] = {
                "valid": ver.valid,
                "active": ver.active,
                "underlying_model": ver.underlying_model,
                "github_stack_status": ver.github_stack_status,
                "issues": ver.issues,
            }
        except LLMError as exc:
            payload["verification"] = {"valid": False, "active": False, "issues": [str(exc)]}
    return ok(payload)


@router.post("/github/inspect")
def github_readonly_inspect(
    payload: GitHubInspectRequest,
    auth: AuthContext = Depends(require_permission("ask:query")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Execute a strictly read-only GitHub query via Adaption's existing connected GitHub OAuth connector."""
    if settings.llm_provider != "adaption":
        raise AppError(400, "BAD_REQUEST", "GitHub connector inspection requires LLM_PROVIDER=adaption.")
    if not settings.adaption_github_connector_enabled:
        raise AppError(403, "FORBIDDEN", "Adaption GitHub connector is disabled (ADAPTION_GITHUB_CONNECTOR_ENABLED=false).")

    try:
        result = inspect_github_readonly(
            payload.question,
            api_key=settings.adaption_api_key,
            stack_model=settings.adaption_model,
            timeout_seconds=max(settings.llm_timeout_seconds, 30.0),
            max_output_tokens=settings.llm_max_output_tokens,
        )
    except LLMConfigurationError as exc:
        raise AppError(422, "VALIDATION_ERROR", str(exc)) from exc
    except LLMQuotaError as exc:
        raise AppError(429, "RATE_LIMITED", str(exc)) from exc
    except LLMTimeoutError as exc:
        raise AppError(504, "UPSTREAM_TIMEOUT", str(exc)) from exc
    except LLMError as exc:
        raise AppError(502, "UPSTREAM_ERROR", str(exc)) from exc

    record_audit(
        db,
        organization_id=auth.organization_id,
        actor_id=auth.user_id,
        action="github_readonly_inspect",
        resource_type="integration",
        metadata={
            "server_label": result.server_label,
            "model": result.model,
            "tool_calls": result.tool_calls_observed,
            "read_only_enforced": result.read_only_enforced,
        },
    )
    db.commit()
    return ok(
        {
            "answer": result.answer,
            "model": result.model,
            "resolved_model": result.resolved_model,
            "server_label": result.server_label,
            "read_only_enforced": result.read_only_enforced,
            "tool_calls_observed": result.tool_calls_observed,
            "usage": result.usage,
            "note": result.note,
        }
    )


@router.get("/adaption-mcp/status")
def mcp_oauth_status(
    auth: AuthContext = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
):
    client = get_mcp_oauth_client(settings)
    return ok(client.get_status(organization_id=auth.organization_id, user_id=auth.user_id))


@router.post("/adaption-mcp/authorize")
def mcp_oauth_authorize(
    payload: MCPOAuthAuthorizeRequest,
    auth: AuthContext = Depends(require_permission("audit:read")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    client = get_mcp_oauth_client(settings)
    try:
        data = client.start_authorization(
            organization_id=auth.organization_id,
            user_id=auth.user_id,
            request_write_scope=payload.request_write_scope,
        )
    except MCPOAuthDisabledError as exc:
        raise AppError(403, "FORBIDDEN", str(exc)) from exc
    except (MCPOAuthConfigError, MCPOAuthSecurityError) as exc:
        raise AppError(422, "VALIDATION_ERROR", str(exc)) from exc
    except MCPOAuthError as exc:
        raise AppError(502, "UPSTREAM_ERROR", str(exc)) from exc

    record_audit(
        db,
        organization_id=auth.organization_id,
        actor_id=auth.user_id,
        action="adaption_mcp_oauth_authorize_started",
        resource_type="integration",
        metadata={"scope": data["scope"], "resource": data["resource"]},
    )
    db.commit()
    return ok(data)


@router.get("/adaption-mcp/callback")
def mcp_oauth_callback(
    code: str = Query(...),
    state: str = Query(...),
    iss: str | None = Query(default=None),
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    client = get_mcp_oauth_client(settings)
    try:
        status = client.handle_callback(
            organization_id=auth.organization_id,
            user_id=auth.user_id,
            code=code,
            state=state,
            iss=iss,
        )
    except MCPOAuthDisabledError as exc:
        raise AppError(403, "FORBIDDEN", str(exc)) from exc
    except MCPOAuthSecurityError as exc:
        raise AppError(400, "BAD_REQUEST", str(exc)) from exc
    except MCPOAuthError as exc:
        raise AppError(502, "UPSTREAM_ERROR", str(exc)) from exc

    record_audit(
        db,
        organization_id=auth.organization_id,
        actor_id=auth.user_id,
        action="adaption_mcp_oauth_connected",
        resource_type="integration",
        metadata={"scope": status.get("scope"), "server_url": status.get("server_url")},
    )
    db.commit()
    return ok(status)


@router.post("/adaption-mcp/revoke")
def mcp_oauth_revoke(
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    client = get_mcp_oauth_client(settings)
    try:
        res = client.revoke_and_logout(organization_id=auth.organization_id, user_id=auth.user_id)
    except MCPOAuthDisabledError as exc:
        raise AppError(403, "FORBIDDEN", str(exc)) from exc
    except MCPOAuthError as exc:
        raise AppError(502, "UPSTREAM_ERROR", str(exc)) from exc

    record_audit(
        db,
        organization_id=auth.organization_id,
        actor_id=auth.user_id,
        action="adaption_mcp_oauth_revoked",
        resource_type="integration",
        metadata={"revoked_remote": res["revoked_remote"]},
    )
    db.commit()
    return ok(res)
