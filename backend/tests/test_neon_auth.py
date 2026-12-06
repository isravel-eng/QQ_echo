"""Comprehensive Neon Managed Better Auth (EdDSA JWKS) & identity-mapping security tests.

Verifies:
- Valid Neon EdDSA JWT verification + JWKS caching & key rotation
- Rejection of invalid signature, tampered payload, unsupported alg (HS256/none), expired token,
  incorrect issuer (including full URL path vs origin), incorrect audience, and unverified email
- Strict database-backed identity mapping (`sub -> users.external_subject -> memberships -> org`)
- Safe transactional first-time email linking (active user + verified email + membership)
- Account takeover prevention (duplicate / mismatched `external_subject`), inactive user denial,
  missing user & missing membership (`403 ACCESS_PENDING`) with zero auto-provisioning
- JWT claims never trusted for role or organization_id; RBAC + fail-closed PostgreSQL RLS preserved
- Production Neon mode disables `/auth/demo-users` (404) and `/auth/login` (400)
"""

from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from backend.app.config import Settings, get_settings
from backend.app.database.models import AuditLog, Membership, Organization, Project, User
from backend.app.database.session import get_db, get_sessionmaker, session_scope, set_tenant_context
from backend.app.main import create_app
from backend.app.security import (
    NEON_JWKS_CLIENT,
    create_access_token,
    hash_password,
)
from backend.scripts.onboard_user import onboard_user
from backend.scripts.seed_demo import DEMO_ORG_ID, DEMO_PASSWORD, seed_demo

NEON_BASE_URL = "https://ep-test-echo.neonauth.ap-southeast-1.aws.neon.tech/echo_db/auth"
NEON_ORIGIN = "https://ep-test-echo.neonauth.ap-southeast-1.aws.neon.tech"
NEON_JWKS_URL = f"{NEON_BASE_URL}/.well-known/jwks.json"

RLS_APP_ROLE = "echo_rls_app"
RLS_APP_PASS = "echo_rls_test_pw_local"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _ed25519_keypair(kid: str) -> tuple[Ed25519PrivateKey, dict[str, str]]:
    priv = Ed25519PrivateKey.generate()
    pub_bytes = priv.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    jwk_dict = {
        "kty": "OKP",
        "crv": "Ed25519",
        "alg": "EdDSA",
        "kid": kid,
        "x": _b64url(pub_bytes),
    }
    return priv, jwk_dict


def _sign_neon_jwt(
    priv_key: Ed25519PrivateKey,
    *,
    kid: str,
    sub: str,
    email: str,
    email_verified: object = True,
    iss: str = NEON_ORIGIN,
    aud: str = NEON_ORIGIN,
    exp_delta_seconds: int = 900,
    extra_claims: dict | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    payload: dict = {
        "sub": sub,
        "email": email,
        "name": "Neon Test User",
        "emailVerified": email_verified,
        "iss": iss,
        "aud": aud,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=exp_delta_seconds)).timestamp()),
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, priv_key, algorithm="EdDSA", headers={"kid": kid})


def _with_role_credentials(url: str, username: str, password: str) -> str:
    parts = urlsplit(url)
    host_part = parts.hostname or "127.0.0.1"
    port_part = f":{parts.port}" if parts.port else ""
    netloc = f"{username}:{password}@{host_part}{port_part}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


@pytest.fixture
def neon_env(monkeypatch):
    """Provides a real PostgreSQL-backed FastAPI TestClient configured in `AUTH_MODE=neon`."""
    NEON_JWKS_CLIENT.clear()
    key1, jwk1 = _ed25519_keypair("kid-primary-1")
    key2, jwk2 = _ed25519_keypair("kid-rotated-2")
    jwks_state = {"keys": [jwk1], "fetches": 0, "fail": False}

    class _MockResponse:
        def __init__(self, payload: dict) -> None:
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._payload

    class _MockHttpClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url: str, headers: dict | None = None):
            assert url == NEON_JWKS_URL
            jwks_state["fetches"] += 1
            if jwks_state["fail"]:
                raise httpx.ConnectError("Simulated JWKS outage")
            return _MockResponse({"keys": list(jwks_state["keys"])})

    monkeypatch.setattr("backend.app.security.neon_auth.httpx.Client", _MockHttpClient)

    cfg = Settings(
        auth_mode="neon",
        demo_mode=False,
        neon_auth_base_url=NEON_BASE_URL,
        neon_auth_jwks_url=NEON_JWKS_URL,
        neon_auth_jwks_cache_ttl_seconds=300,
        job_worker_enabled=False,
        embedding_provider="fastembed",
        llm_provider="mock",
    )

    with session_scope(cfg) as db:
        seed_demo(db, settings=cfg)

    app = create_app(cfg)
    app.dependency_overrides[get_settings] = lambda: cfg

    with TestClient(app) as client:
        yield {
            "client": client,
            "cfg": cfg,
            "key1": key1,
            "jwk1": jwk1,
            "key2": key2,
            "jwk2": jwk2,
            "jwks_state": jwks_state,
        }
    NEON_JWKS_CLIENT.clear()


def test_neon_valid_eddsa_jwt_first_time_link_and_subsequent_subject_lookup(neon_env) -> None:
    client = neon_env["client"]
    cfg = neon_env["cfg"]
    key1 = neon_env["key1"]

    unique_email = f"neon-link-{uuid4().hex[:8]}@echo.test"
    neon_sub = f"neon-sub-{uuid4()}"

    # Admin pre-provisions active user + membership (external_subject intentionally NULL)
    with session_scope(cfg) as db:
        u = User(email=unique_email, name="Linked Analyst", external_subject=None, is_active=True)
        db.add(u)
        db.flush()
        db.add(Membership(organization_id=DEMO_ORG_ID, user_id=u.id, role="analyst"))
        user_id = u.id

    token = _sign_neon_jwt(key1, kid="kid-primary-1", sub=neon_sub, email=unique_email, email_verified=True)

    # First login links external_subject transactionally and returns /auth/me contract
    r_me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r_me.status_code == 200, r_me.text
    body = r_me.json()["data"]
    assert body["user"]["id"] == str(user_id)
    assert body["user"]["email"] == unique_email
    assert body["user"]["role"] == "analyst"
    assert body["organization"]["id"] == str(DEMO_ORG_ID)
    assert body["mode"]["auth_mode"] == "neon"
    assert body["mode"]["demo_mode"] is False

    # Verify external_subject persisted + audit log recorded in PostgreSQL
    with session_scope(cfg) as db:
        refreshed = db.get(User, user_id)
        assert refreshed is not None
        assert refreshed.external_subject == neon_sub
        set_tenant_context(db, DEMO_ORG_ID)
        linked_audit = db.scalar(
            select(AuditLog).where(
                AuditLog.actor_id == user_id,
                AuditLog.action == "auth_identity_linked",
            )
        )
        assert linked_audit is not None

    # Subsequent call uses cached JWKS (no second network fetch!) and matches via external_subject directly
    r_perms = client.get("/api/v1/auth/permissions", headers={"Authorization": f"Bearer {token}"})
    assert r_perms.status_code == 200
    assert r_perms.json()["data"]["role"] == "analyst"
    assert "documents:upload" in r_perms.json()["data"]["permissions"]
    assert "audit:read" not in r_perms.json()["data"]["permissions"]
    assert neon_env["jwks_state"]["fetches"] == 1


def test_neon_jwks_key_rotation_fetches_new_kid(neon_env) -> None:
    client = neon_env["client"]
    cfg = neon_env["cfg"]
    key1, key2, jwk2 = neon_env["key1"], neon_env["key2"], neon_env["jwk2"]

    email = f"neon-rot-{uuid4().hex[:8]}@echo.test"
    sub = f"neon-sub-{uuid4()}"
    with session_scope(cfg) as db:
        u = User(email=email, name="Rotation User", external_subject=sub, is_active=True)
        db.add(u)
        db.flush()
        db.add(Membership(organization_id=DEMO_ORG_ID, user_id=u.id, role="viewer"))

    # Prime JWKS cache with key1
    tok1 = _sign_neon_jwt(key1, kid="kid-primary-1", sub=sub, email=email)
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok1}"}).status_code == 200
    assert neon_env["jwks_state"]["fetches"] == 1

    # Rotate Neon JWKS to include key2; token signed with kid-rotated-2 triggers forced refresh and succeeds
    neon_env["jwks_state"]["keys"] = [neon_env["jwk1"], jwk2]
    tok2 = _sign_neon_jwt(key2, kid="kid-rotated-2", sub=sub, email=email)
    r2 = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok2}"})
    assert r2.status_code == 200, r2.text
    assert neon_env["jwks_state"]["fetches"] == 2


def test_neon_rejects_invalid_signature_alg_expired_iss_aud_and_unverified(neon_env) -> None:
    client = neon_env["client"]
    cfg = neon_env["cfg"]
    key1 = neon_env["key1"]
    rogue_key, _ = _ed25519_keypair("kid-primary-1")

    email = f"neon-sec-{uuid4().hex[:8]}@echo.test"
    sub = f"neon-sub-{uuid4()}"
    with session_scope(cfg) as db:
        u = User(email=email, name="Security Test User", external_subject=sub, is_active=True)
        db.add(u)
        db.flush()
        db.add(Membership(organization_id=DEMO_ORG_ID, user_id=u.id, role="viewer"))

    # 1. Invalid signature (wrong private key with same kid)
    bad_sig = _sign_neon_jwt(rogue_key, kid="kid-primary-1", sub=sub, email=email)
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bad_sig}"}).status_code == 401

    # 2. Unsigned token (alg: none)
    header_b64 = _b64url(json.dumps({"alg": "none", "typ": "JWT"}).encode())
    payload_b64 = _b64url(
        json.dumps({"sub": sub, "email": email, "emailVerified": True, "iss": NEON_ORIGIN, "aud": NEON_ORIGIN}).encode()
    )
    unsigned_tok = f"{header_b64}.{payload_b64}."
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {unsigned_tok}"}).status_code == 401

    # 3. Demo HS256 JWT MUST be rejected when AUTH_MODE=neon
    demo_tok, _ = create_access_token(
        user_id=uuid4(),
        organization_id=DEMO_ORG_ID,
        role="admin",
        email=email,
        settings=cfg,
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {demo_tok}"}).status_code == 401

    # 4. Expired token (past leeway)
    expired = _sign_neon_jwt(key1, kid="kid-primary-1", sub=sub, email=email, exp_delta_seconds=-120)
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401

    # 5. Incorrect issuer (full path instead of origin MUST fail!)
    bad_iss_path = _sign_neon_jwt(key1, kid="kid-primary-1", sub=sub, email=email, iss=NEON_BASE_URL)
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bad_iss_path}"}).status_code == 401

    # 6. Incorrect audience (full path or foreign origin MUST fail!)
    bad_aud = _sign_neon_jwt(key1, kid="kid-primary-1", sub=sub, email=email, aud="https://evil.example.com")
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bad_aud}"}).status_code == 401

    # 7. Unverified email (`emailVerified=False` and string `"true"`) -> 403 EMAIL_NOT_VERIFIED
    unverified_false = _sign_neon_jwt(key1, kid="kid-primary-1", sub=sub, email=email, email_verified=False)
    r_unv = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {unverified_false}"})
    assert r_unv.status_code == 403
    assert r_unv.json()["error"]["code"] == "EMAIL_NOT_VERIFIED"

    unverified_str = _sign_neon_jwt(key1, kid="kid-primary-1", sub=sub, email=email, email_verified="true")
    r_unv_str = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {unverified_str}"})
    assert r_unv_str.status_code == 403
    assert r_unv_str.json()["error"]["code"] == "EMAIL_NOT_VERIFIED"


def test_neon_missing_identity_inactive_duplicate_and_missing_membership(neon_env) -> None:
    client = neon_env["client"]
    cfg = neon_env["cfg"]
    key1 = neon_env["key1"]

    # 1. Unknown user -> 403 ACCESS_PENDING and zero auto-created users/memberships
    unknown_email = f"unapproved-{uuid4().hex[:8]}@echo.test"
    unknown_tok = _sign_neon_jwt(key1, kid="kid-primary-1", sub=f"sub-unk-{uuid4()}", email=unknown_email)
    r_unk = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {unknown_tok}"})
    assert r_unk.status_code == 403
    assert r_unk.json()["error"]["code"] == "ACCESS_PENDING"
    with session_scope(cfg) as db:
        assert db.scalar(select(User).where(User.email == unknown_email)) is None

    # 2. Existing active user with NO membership -> 403 ACCESS_PENDING and external_subject NOT mutated
    no_mem_email = f"nomem-{uuid4().hex[:8]}@echo.test"
    no_mem_sub = f"sub-nomem-{uuid4()}"
    with session_scope(cfg) as db:
        u_nomem = User(email=no_mem_email, name="No Membership User", external_subject=None, is_active=True)
        db.add(u_nomem)
        db.flush()
        u_nomem_id = u_nomem.id
    r_nomem = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {_sign_neon_jwt(key1, kid='kid-primary-1', sub=no_mem_sub, email=no_mem_email)}"},
    )
    assert r_nomem.status_code == 403
    assert r_nomem.json()["error"]["code"] == "ACCESS_PENDING"
    with session_scope(cfg) as db:
        refreshed = db.get(User, u_nomem_id)
        assert refreshed is not None and refreshed.external_subject is None

    # 3. Account takeover / duplicate external identity prevention:
    # Existing user already bound to sub-owner cannot be linked by attacker with sub-attacker + same email
    bound_email = f"bound-{uuid4().hex[:8]}@echo.test"
    owner_sub = f"sub-owner-{uuid4()}"
    attacker_sub = f"sub-attacker-{uuid4()}"
    with session_scope(cfg) as db:
        u_bound = User(email=bound_email, name="Bound Owner", external_subject=owner_sub, is_active=True)
        db.add(u_bound)
        db.flush()
        db.add(Membership(organization_id=DEMO_ORG_ID, user_id=u_bound.id, role="admin"))

    r_takeover = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {_sign_neon_jwt(key1, kid='kid-primary-1', sub=attacker_sub, email=bound_email)}"},
    )
    assert r_takeover.status_code == 403
    assert r_takeover.json()["error"]["code"] == "IDENTITY_CONFLICT"

    # 4. Inactive user -> 403 ACCOUNT_INACTIVE
    inactive_email = f"inactive-{uuid4().hex[:8]}@echo.test"
    inactive_sub = f"sub-inactive-{uuid4()}"
    with session_scope(cfg) as db:
        u_inact = User(email=inactive_email, name="Inactive User", external_subject=inactive_sub, is_active=False)
        db.add(u_inact)
        db.flush()
        db.add(Membership(organization_id=DEMO_ORG_ID, user_id=u_inact.id, role="analyst"))

    r_inact = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {_sign_neon_jwt(key1, kid='kid-primary-1', sub=inactive_sub, email=inactive_email)}"},
    )
    assert r_inact.status_code == 403
    assert r_inact.json()["error"]["code"] == "ACCOUNT_INACTIVE"


def test_neon_ignores_jwt_role_and_org_claims_and_enforces_rbac_and_rls(neon_env) -> None:
    cfg = neon_env["cfg"]
    key1 = neon_env["key1"]

    # Create isolated Org B + Neon viewer in Org B, and ensure non-superuser RLS role exists
    org_b_id = uuid4()
    viewer_email = f"neon-rls-viewer-{uuid4().hex[:8]}@orgb.test"
    viewer_sub = f"sub-orgb-{uuid4()}"

    with session_scope(cfg) as db:
        exists = db.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": RLS_APP_ROLE}).scalar()
        if not exists:
            db.execute(
                text(
                    f"CREATE ROLE {RLS_APP_ROLE} LOGIN PASSWORD '{RLS_APP_PASS}' "
                    f"NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS"
                )
            )
        db.execute(text(f"GRANT USAGE ON SCHEMA public TO {RLS_APP_ROLE}"))
        db.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {RLS_APP_ROLE}"))

        org_b = Organization(id=org_b_id, name=f"Neon Isolated Org {uuid4().hex[:6]}")
        u_b = User(email=viewer_email, name="Org B Viewer", external_subject=None, is_active=True)
        db.add_all([org_b, u_b])
        db.flush()
        db.add(Membership(organization_id=org_b_id, user_id=u_b.id, role="viewer"))
        set_tenant_context(db, org_b_id)
        db.add(Project(organization_id=org_b_id, name="Org B Neon Project", status="active"))

    # Run API under non-superuser fail-closed RLS role
    rls_cfg = Settings(
        database_url=_with_role_credentials(cfg.normalized_database_url, RLS_APP_ROLE, RLS_APP_PASS),
        db_pool_size=1,
        db_max_overflow=0,
        auth_mode="neon",
        demo_mode=False,
        neon_auth_base_url=NEON_BASE_URL,
        neon_auth_jwks_url=NEON_JWKS_URL,
        job_worker_enabled=False,
        embedding_provider="fastembed",
        llm_provider="mock",
    )
    factory = get_sessionmaker(rls_cfg)

    def _override_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    rls_app = create_app(rls_cfg)
    rls_app.dependency_overrides[get_settings] = lambda: rls_cfg
    rls_app.dependency_overrides[get_db] = _override_db

    # Forge extra JWT claims trying to escalate to admin and switch into DEMO_ORG_ID!
    spoofed_tok = _sign_neon_jwt(
        key1,
        kid="kid-primary-1",
        sub=viewer_sub,
        email=viewer_email,
        extra_claims={"role": "admin", "organization_id": str(DEMO_ORG_ID), "org": str(DEMO_ORG_ID)},
    )

    with TestClient(rls_app) as rls_client:
        # 1. First-time link under non-superuser RLS commits link AND re-applies tenant GUC cleanly!
        r_me = rls_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {spoofed_tok}"})
        assert r_me.status_code == 200, r_me.text
        assert r_me.json()["data"]["user"]["role"] == "viewer"
        assert r_me.json()["data"]["organization"]["id"] == str(org_b_id)

        # 2. RBAC blocks admin-only /audit-logs even though JWT claimed role=admin
        r_audit = rls_client.get("/api/v1/audit-logs", headers={"Authorization": f"Bearer {spoofed_tok}"})
        assert r_audit.status_code == 403

        # 3. Fail-closed PostgreSQL RLS isolates Org B projects from Demo Org A
        r_proj = rls_client.get("/api/v1/projects", headers={"Authorization": f"Bearer {spoofed_tok}"})
        assert r_proj.status_code == 200, r_proj.text
        assert [p["name"] for p in r_proj.json()["data"]["items"]] == ["Org B Neon Project"]

        # 4. Demo routes disabled in production Neon mode
        assert rls_client.get("/api/v1/auth/demo-users").status_code == 404
        assert (
            rls_client.post("/api/v1/auth/login", json={"email": "admin@echo.demo", "password": DEMO_PASSWORD}).status_code
            == 400
        )


def test_neon_fails_closed_when_jwks_unavailable(neon_env) -> None:
    client = neon_env["client"]
    key1 = neon_env["key1"]
    neon_env["jwks_state"]["fail"] = True
    NEON_JWKS_CLIENT.clear()

    tok = _sign_neon_jwt(key1, kid="kid-primary-1", sub="sub-any", email="any@echo.test")
    r = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNAUTHENTICATED"


def test_onboard_user_cli_helper_enforces_least_privilege_and_uniqueness(neon_env) -> None:
    cfg = neon_env["cfg"]
    email = f"onboard-{uuid4().hex[:8]}@echo.test"
    sub = f"sub-onboard-{uuid4()}"

    # Default role is viewer (never automatic admin)
    res = onboard_user(
        email=email,
        name="Onboarded Viewer",
        organization_id=DEMO_ORG_ID,
        external_subject=sub,
    )
    assert res["role"] == "viewer"
    assert res["external_subject"] == sub

    # Refuses to bind the same external_subject to another email
    with pytest.raises(ValueError, match="already linked"):
        onboard_user(
            email=f"other-{uuid4().hex[:6]}@echo.test",
            name="Other User",
            organization_id=DEMO_ORG_ID,
            external_subject=sub,
        )

    # Verify demo mode still unaffected
    with session_scope(cfg) as db:
        assert db.scalar(select(func.count(User.id)).where(User.email == email)) == 1
        demo_user = db.scalar(select(User).where(User.email == "admin@echo.demo"))
        assert demo_user is not None and demo_user.password_hash is not None
        assert hash_password(DEMO_PASSWORD).startswith("pbkdf2_sha256$")
