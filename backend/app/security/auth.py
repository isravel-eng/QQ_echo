"""Authentication, PBKDF2 password hashing, JWT tokens, and RBAC permission mapping.

Demo mode (`AUTH_MODE=demo`) is explicitly labelled and never presented as production OIDC.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt
from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.database.models import Membership, Organization, User
from backend.app.database.session import get_db, set_tenant_context
from backend.app.envelope import AppError

ROLE_PERMISSIONS: dict[str, list[str]] = {
    "admin": [
        "knowledge:read",
        "documents:upload",
        "documents:restrict",
        "discoveries:read",
        "discoveries:feedback",
        "search:query",
        "ask:query",
        "timeline:read",
        "decisions:read",
        "dashboard:read",
        "sources:read",
        "audit:read",
    ],
    "analyst": [
        "knowledge:read",
        "documents:upload",
        "documents:restrict",
        "discoveries:read",
        "discoveries:feedback",
        "search:query",
        "ask:query",
        "timeline:read",
        "decisions:read",
        "dashboard:read",
        "sources:read",
    ],
    "viewer": [
        "knowledge:read",
        "discoveries:read",
        "discoveries:feedback",
        "search:query",
        "ask:query",
        "timeline:read",
        "decisions:read",
        "dashboard:read",
        "sources:read",
    ],
}


@dataclass(frozen=True)
class AuthContext:
    user_id: UUID
    email: str
    name: str
    organization_id: UUID
    organization_name: str
    role: str
    permissions: list[str]


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt_bytes = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, 120_000)
    return f"pbkdf2_sha256$120000${salt_bytes.hex()}${dk.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored or not stored.startswith("pbkdf2_sha256$"):
        return False
    try:
        _, iters_s, salt_hex, dk_hex = stored.split("$", 3)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iters_s))
        return hmac.compare_digest(dk.hex(), dk_hex)
    except Exception:
        return False


def create_access_token(
    *,
    user_id: UUID,
    organization_id: UUID,
    role: str,
    email: str,
    settings: Settings | None = None,
) -> tuple[str, int]:
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=cfg.jwt_expire_minutes)
    payload = {
        "sub": str(user_id),
        "org": str(organization_id),
        "role": role,
        "email": email,
        "iss": "project-echo-demo" if cfg.auth_mode == "demo" else "project-echo",
        "aud": "project-echo-api",
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
    }
    token = jwt.encode(payload, cfg.jwt_secret_key, algorithm="HS256")
    return token, cfg.jwt_expire_minutes * 60


def decode_access_token(token: str, settings: Settings | None = None) -> dict:
    cfg = settings or get_settings()
    try:
        return jwt.decode(
            token,
            cfg.jwt_secret_key,
            algorithms=["HS256"],
            audience="project-echo-api",
        )
    except jwt.ExpiredSignatureError as exc:
        raise AppError(401, "UNAUTHENTICATED", "Access token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise AppError(401, "UNAUTHENTICATED", "Invalid access token.") from exc


def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthContext:
    if not authorization or not authorization.startswith("Bearer "):
        raise AppError(401, "UNAUTHENTICATED", "Missing or malformed Authorization header.")
    token = authorization[len("Bearer ") :].strip()
    if not token:
        raise AppError(401, "UNAUTHENTICATED", "Empty bearer token.")
    claims = decode_access_token(token, settings)
    try:
        user_id = UUID(str(claims["sub"]))
        org_id = UUID(str(claims["org"]))
    except Exception as exc:
        raise AppError(401, "UNAUTHENTICATED", "Token contains invalid identity claims.") from exc

    row = db.execute(
        select(User, Membership, Organization)
        .join(Membership, Membership.user_id == User.id)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(
            User.id == user_id,
            User.is_active.is_(True),
            Membership.organization_id == org_id,
        )
    ).first()
    if row is None:
        raise AppError(401, "UNAUTHENTICATED", "User membership is inactive or not found.")

    user, membership, org = row
    set_tenant_context(db, org.id)
    perms = ROLE_PERMISSIONS.get(membership.role, ROLE_PERMISSIONS["viewer"])
    return AuthContext(
        user_id=user.id,
        email=user.email,
        name=user.name,
        organization_id=org.id,
        organization_name=org.name,
        role=membership.role,
        permissions=list(perms),
    )


def require_permission(permission: str):
    def _dep(auth: AuthContext = Depends(get_current_user)) -> AuthContext:
        if permission not in auth.permissions:
            raise AppError(403, "FORBIDDEN", f"Missing required permission: {permission}.")
        return auth

    return _dep
