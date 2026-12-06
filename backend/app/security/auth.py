"""Authentication, dual-mode JWT verification (Demo HS256 & Neon EdDSA), identity mapping, and RBAC.

Supported modes:
- `AUTH_MODE=demo`: local/development PBKDF2 login + HS256 JWTs.
- `AUTH_MODE=neon`: production Neon Managed Better Auth EdDSA JWT verification via JWKS
  with strict database-backed identity mapping (`sub -> users.external_subject -> memberships -> organization`).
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
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.database.models import Membership, Organization, User
from backend.app.database.session import get_db, set_tenant_context
from backend.app.envelope import AppError
from backend.app.security.neon_auth import NeonIdentity, verify_neon_jwt
from backend.app.services.audit import record_audit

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
        "iss": "project-echo-demo" if cfg.normalized_auth_mode == "demo" else "project-echo",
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


def _resolve_demo_user(db: Session, token: str, settings: Settings) -> AuthContext:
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


def _resolve_neon_user(db: Session, identity: NeonIdentity) -> AuthContext:
    """Resolve a verified Neon identity against PostgreSQL users and memberships.

    Rules enforced:
    1. Match by `users.external_subject == identity.subject` first.
    2. If not linked yet, allow safe transactional first-time linking to an existing active user
       with exact normalized email (ONLY when `identity.email_verified is True` and `external_subject IS NULL`).
    3. Never overwrite an existing `external_subject` (prevents account takeover).
    4. Never auto-create organizations or memberships; missing memberships receive `403 ACCESS_PENDING`.
    5. Roles and organizations are loaded exclusively from `public.memberships` + `public.organizations`.
    """
    linked_now = False
    user = db.scalar(select(User).where(User.external_subject == identity.subject))

    if user is None:
        # Lock candidate row by normalized email to perform race-safe first-time linking
        stmt = select(User).where(func.lower(User.email) == identity.email)
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        email_user = db.scalar(stmt)

        if email_user is None:
            raise AppError(
                403,
                "ACCESS_PENDING",
                "Your email is verified, but organization access is pending administrator approval.",
            )

        if not email_user.is_active:
            raise AppError(
                403,
                "ACCOUNT_INACTIVE",
                "Your Project Echo account is inactive. Contact an organization administrator.",
            )

        if email_user.external_subject is not None and email_user.external_subject != identity.subject:
            raise AppError(
                403,
                "IDENTITY_CONFLICT",
                "This email address is already linked to a different external identity. Contact an administrator.",
            )

        if not identity.email_verified:
            raise AppError(
                403,
                "EMAIL_NOT_VERIFIED",
                "Email verification is required before linking your account.",
            )

        # Ensure membership exists before committing identity link so unapproved accounts never mutate state
        membership_row = db.execute(
            select(Membership, Organization)
            .join(Organization, Organization.id == Membership.organization_id)
            .where(Membership.user_id == email_user.id)
            .order_by(Membership.created_at.asc(), Membership.id.asc())
        ).first()
        if membership_row is None:
            raise AppError(
                403,
                "ACCESS_PENDING",
                "Your account is verified, but no organization membership has been assigned yet.",
            )

        # Double-check uniqueness of external_subject inside the transaction
        existing_sub_user = db.scalar(select(User).where(User.external_subject == identity.subject))
        if existing_sub_user is not None and existing_sub_user.id != email_user.id:
            raise AppError(
                403,
                "IDENTITY_CONFLICT",
                "This external identity is already bound to another user account.",
            )

        try:
            email_user.external_subject = identity.subject
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise AppError(
                403,
                "IDENTITY_CONFLICT",
                "Unable to link external identity due to a uniqueness conflict.",
            ) from exc

        user = email_user
        membership, org = membership_row
        linked_now = True
    else:
        if not user.is_active:
            raise AppError(
                403,
                "ACCOUNT_INACTIVE",
                "Your Project Echo account is inactive. Contact an organization administrator.",
            )

        membership_row = db.execute(
            select(Membership, Organization)
            .join(Organization, Organization.id == Membership.organization_id)
            .where(Membership.user_id == user.id)
            .order_by(Membership.created_at.asc(), Membership.id.asc())
        ).first()
        if membership_row is None:
            raise AppError(
                403,
                "ACCESS_PENDING",
                "Your account is verified, but no organization membership has been assigned yet.",
            )
        membership, org = membership_row

    # Set fail-closed tenant GUC for RLS
    set_tenant_context(db, org.id)

    if linked_now:
        record_audit(
            db,
            organization_id=org.id,
            actor_id=user.id,
            action="auth_identity_linked",
            resource_type="user",
            resource_id=user.id,
            metadata={"auth_mode": "neon", "linked_by": "verified_email"},
        )
        db.commit()
        # Re-establish transaction-local tenant GUC (`is_local=true`) for the remainder of the request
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

    mode = settings.normalized_auth_mode
    if mode == "demo":
        return _resolve_demo_user(db, token, settings)
    if mode == "neon":
        identity = verify_neon_jwt(token, settings)
        return _resolve_neon_user(db, identity)

    raise AppError(401, "UNAUTHENTICATED", "Unsupported authentication mode configured.")


def require_permission(permission: str):
    def _dep(auth: AuthContext = Depends(get_current_user)) -> AuthContext:
        if permission not in auth.permissions:
            raise AppError(403, "FORBIDDEN", f"Missing required permission: {permission}.")
        return auth

    return _dep
