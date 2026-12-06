"""Auth routes: demo login, demo-users discovery, /auth/me, /auth/permissions."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.database.models import Membership, Organization, User
from backend.app.database.session import get_db, set_tenant_context
from backend.app.envelope import AppError, ok
from backend.app.schemas.api import LoginRequest
from backend.app.security import (
    AUTH_RATE_LIMITER,
    AuthContext,
    client_key,
    create_access_token,
    get_current_user,
    verify_password,
)
from backend.app.services.audit import record_audit

router = APIRouter(prefix="/auth", tags=["auth"])

DEMO_ORG_ID = UUID("11111111-1111-4111-8111-111111111111")
DEMO_PASSWORD = "echo-demo-2026"
DEMO_EMAILS = ("admin@echo.demo", "analyst@echo.demo", "viewer@echo.demo")


@router.get("/demo-users")
def list_demo_users(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    if not settings.demo_mode or settings.normalized_auth_mode != "demo":
        raise AppError(404, "NOT_FOUND", "Demo user directory is disabled outside demo mode.")
    rows = db.execute(
        select(User, Membership)
        .join(Membership, Membership.user_id == User.id)
        .where(
            User.is_active.is_(True),
            Membership.organization_id == DEMO_ORG_ID,
            User.email.in_(DEMO_EMAILS),
        )
        .order_by(Membership.role.asc(), User.email.asc())
    ).all()
    return ok(
        {
            "items": [
                {
                    "email": u.email,
                    "name": u.name,
                    "role": m.role,
                    "password_hint": DEMO_PASSWORD,
                }
                for u, m in rows
            ],
            "notice": "Demo authentication mode is active. Synthetic demo accounts only — not production OIDC.",
        }
    )


@router.post("/login")
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    AUTH_RATE_LIMITER.check(client_key(request, "login"))
    if settings.normalized_auth_mode != "demo":
        raise AppError(400, "BAD_REQUEST", "Password demo login is disabled when AUTH_MODE != demo.")
    row = db.execute(
        select(User, Membership, Organization)
        .join(Membership, Membership.user_id == User.id)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(User.email == payload.email.strip().lower(), User.is_active.is_(True))
        .order_by((Membership.organization_id == DEMO_ORG_ID).desc(), Membership.created_at.asc())
    ).first()
    if row is None or not verify_password(payload.password, row[0].password_hash):
        raise AppError(401, "UNAUTHENTICATED", "Invalid email or password.")
    user, membership, org = row
    set_tenant_context(db, org.id)
    token, expires_in = create_access_token(
        user_id=user.id,
        organization_id=org.id,
        role=membership.role,
        email=user.email,
        settings=settings,
    )
    record_audit(
        db,
        organization_id=org.id,
        actor_id=user.id,
        action="auth_login",
        resource_type="user",
        resource_id=user.id,
        metadata={"auth_mode": settings.auth_mode, "role": membership.role},
    )
    db.commit()
    return ok(
        {
            "access_token": token,
            "token_type": "bearer",
            "expires_in": expires_in,
            "user": {
                "id": str(user.id),
                "email": user.email,
                "name": user.name,
                "role": membership.role,
            },
        }
    )


@router.get("/me")
def get_me(
    auth: AuthContext = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
):
    provider = (settings.llm_provider or "mock").strip().lower()
    if provider == "adaption":
        model_val = (settings.adaption_model or "").strip() or None
        llm_live = bool(settings.adaption_api_key and model_val)
        target_type = (
            "stack"
            if (model_val and (model_val.startswith("stack:") or model_val.startswith("stack/")))
            else ("hosted_model" if model_val else None)
        )
    elif provider == "gemini":
        model_val = (settings.gemini_model or "").strip() or None
        llm_live = bool(settings.gemini_api_key and model_val)
        target_type = "hosted_model" if llm_live else None
    else:
        model_val = None
        llm_live = False
        target_type = "mock"

    return ok(
        {
            "user": {
                "id": str(auth.user_id),
                "email": auth.email,
                "name": auth.name,
                "role": auth.role,
            },
            "organization": {
                "id": str(auth.organization_id),
                "name": auth.organization_name,
            },
            "mode": {
                "auth_mode": settings.normalized_auth_mode,
                "demo_mode": settings.demo_mode,
                "llm_provider": provider,
                "llm_live": llm_live,
                "llm_model": model_val if llm_live else None,
                "llm_target_type": target_type,
                "adaption_github_connector_enabled": bool(settings.adaption_github_connector_enabled),
                "adaption_mcp_oauth_enabled": bool(settings.adaption_mcp_oauth_enabled),
                "embedding_provider": settings.embedding_provider,
                "embedding_model": settings.embedding_model,
                "embedding_dimension": settings.embedding_dimension,
            },
        }
    )


@router.get("/permissions")
def get_permissions(auth: AuthContext = Depends(get_current_user)):
    return ok({"role": auth.role, "permissions": auth.permissions})
