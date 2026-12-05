"""Comprehensive Backend API & Database integration tests against PostgreSQL 17 + pgvector.

Covers every Backend acceptance requirement in Section 15 of the Master Build Prompt.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from ai_engine.reasoning.llm_provider import LLMProvider, RawLLMResponse
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.config import Settings, get_settings
from backend.app.database.models import (
    DocumentBlob,
    IngestionJob,
    Membership,
    Organization,
    SourceDocument,
    User,
)
from backend.app.database.session import session_scope
from backend.app.main import create_app
from backend.app.security import AUTH_RATE_LIMITER, INGESTION_RATE_LIMITER, create_access_token, hash_password
from backend.app.services.ask import ask_memory
from backend.app.workers import drain_pending_jobs, recover_interrupted_jobs
from backend.scripts.seed_demo import DEMO_PASSWORD, seed_demo


def _test_settings() -> Settings:
    # Uses the real local PostgreSQL 17 + pgvector database; disables background loop so tests
    # deterministically control job draining, and uses fastembed (real 384-d MiniLM ONNX).
    return Settings(
        job_worker_enabled=False,
        embedding_provider="fastembed",
        llm_provider="mock",
    )


@pytest.fixture(scope="module")
def seeded_app():
    cfg = _test_settings()
    with session_scope(cfg) as db:
        seed_demo(db, settings=cfg)
    app = create_app(cfg)
    app.dependency_overrides[get_settings] = lambda: cfg
    with TestClient(app) as client:
        yield client, cfg


def _login(client: TestClient, email: str, password: str = DEMO_PASSWORD) -> str:
    AUTH_RATE_LIMITER.reset()
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["success"] is True
    return body["data"]["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------- 1. Health & Readiness
def test_health_and_ready_no_llm_call(seeded_app, monkeypatch) -> None:
    client, _ = seeded_app

    def _boom(*_a, **_kw):
        raise AssertionError("LLM must NEVER be called during health/ready probes!")

    monkeypatch.setattr("ai_engine.reasoning.orchestrator.generate_answer", _boom)

    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "healthy"

    r_ready = client.get("/api/v1/ready")
    assert r_ready.status_code == 200
    body = r_ready.json()
    assert body["status"] == "ready"
    assert body["database"] is True
    assert body["pgvector"] is True
    assert body["migrations"] is True


# ---------------------------------------------------------------- 2. Auth, Envelopes & RBAC
def test_auth_envelopes_and_role_guards(seeded_app) -> None:
    client, _ = seeded_app
    # Missing token -> 401 standard error envelope
    r_unauth = client.get("/api/v1/auth/me")
    assert r_unauth.status_code == 401
    err_body = r_unauth.json()
    assert err_body["success"] is False
    assert err_body["error"]["code"] == "UNAUTHENTICATED"
    assert err_body["meta"]["request_id"]

    # Demo users list returns exact loginable password_hint and authenticates every demo user
    r_demo = client.get("/api/v1/auth/demo-users")
    assert r_demo.status_code == 200
    demo_items = r_demo.json()["data"]["items"]
    emails = {u["email"] for u in demo_items}
    assert emails == {"admin@echo.demo", "analyst@echo.demo", "viewer@echo.demo"}
    for item in demo_items:
        assert item["password_hint"] == DEMO_PASSWORD
        r_quick = client.post("/api/v1/auth/login", json={"email": item["email"], "password": item["password_hint"]})
        assert r_quick.status_code == 200, f"Quick-fill login failed for {item['email']}: {r_quick.text}"
        assert r_quick.json()["data"]["user"]["role"] == item["role"]

    # Wrong password -> 401
    assert client.post("/api/v1/auth/login", json={"email": "admin@echo.demo", "password": "wrong"}).status_code == 401

    # Validation error -> 422 envelope
    r_422 = client.post("/api/v1/auth/login", json={"email": "a"})
    assert r_422.status_code == 422
    assert r_422.json()["error"]["code"] == "VALIDATION_ERROR"

    # Admin vs Viewer on audit logs
    admin_tok = _login(client, "admin@echo.demo")
    viewer_tok = _login(client, "viewer@echo.demo")
    assert client.get("/api/v1/audit-logs", headers=_headers(viewer_tok)).status_code == 403
    r_audit = client.get("/api/v1/audit-logs", headers=_headers(admin_tok))
    assert r_audit.status_code == 200
    assert r_audit.json()["success"] is True


# ---------------------------------------------------------------- 3. Orion / Atlas / Nova Discovery Vertical Slice
def test_discovery_vertical_slice_and_feedback_transitions(seeded_app) -> None:
    client, _ = seeded_app
    analyst_tok = _login(client, "analyst@echo.demo")

    r_feed = client.get("/api/v1/discoveries", headers=_headers(analyst_tok))
    assert r_feed.status_code == 200
    items = r_feed.json()["data"]["items"]
    assert len(items) >= 1

    # Find Atlas -> Orion discovery
    orion_matches = [
        d for d in items if d["historical_project"] == "Project Orion" and d["trigger"]["project"] == "Project Atlas"
    ]
    assert len(orion_matches) >= 1, f"Expected Atlas->Orion match in {items}"
    disc = orion_matches[0]
    assert disc["relevance_score"] > 0.40
    assert disc["overlooked_score"] > 0.0
    assert disc["relevance_score"] != disc["overlooked_score"]
    assert disc["historical_outcome"] == "resolved"
    assert len(disc["discovery_reason"]) >= 2

    # Unrelated Nova must NOT appear as an Atlas discovery
    nova_for_atlas = [
        d for d in items if d["historical_project"] == "Project Nova" and d["trigger"]["project"] == "Project Atlas"
    ]
    assert nova_for_atlas == []

    # Detail endpoint returns side-by-side content & scoring metadata
    disc_id = disc["discovery_id"]
    r_detail = client.get(f"/api/v1/discoveries/{disc_id}", headers=_headers(analyst_tok))
    assert r_detail.status_code == 200
    detail = r_detail.json()["data"]
    assert "PgBouncer" in detail["historical_content"] or "connection pool" in detail["historical_content"].lower()
    assert detail["scoring"]["weights"]["semantic_similarity"] == 0.45

    # Submit feedback: confirmed_useful
    r_fb = client.patch(
        f"/api/v1/discoveries/{disc_id}/feedback",
        headers=_headers(analyst_tok),
        json={"status": "confirmed_useful", "feedback": "PgBouncer pooling directly solves our Atlas rollout issue."},
    )
    assert r_fb.status_code == 200
    fb_data = r_fb.json()["data"]
    assert fb_data["status"] == "confirmed_useful"
    assert fb_data["reviewer_id"] is not None
    assert fb_data["feedback_at"] is not None

    # Invalid transition: confirmed_useful -> surfaced must return 409 CONFLICT
    r_bad = client.patch(
        f"/api/v1/discoveries/{disc_id}/feedback",
        headers=_headers(analyst_tok),
        json={"status": "surfaced"},
    )
    assert r_bad.status_code == 409
    assert r_bad.json()["error"]["code"] == "CONFLICT"


# ---------------------------------------------------------------- 4. ACL & Cross-Org Isolation
def test_document_acl_and_cross_organization_isolation(seeded_app) -> None:
    client, cfg = seeded_app
    admin_tok = _login(client, "admin@echo.demo")
    viewer_tok = _login(client, "viewer@echo.demo")

    # Search for restricted addendum content ("SLA credit calculation")
    q = {"query": "Restricted SLA credit calculation enterprise tier accounts", "limit": 10}
    r_admin = client.post("/api/v1/search", headers=_headers(admin_tok), json=q)
    r_viewer = client.post("/api/v1/search", headers=_headers(viewer_tok), json=q)
    assert r_admin.status_code == 200 and r_viewer.status_code == 200

    admin_docs = [r["title"] for r in r_admin.json()["data"]["results"]]
    viewer_docs = [r["title"] for r in r_viewer.json()["data"]["results"]]
    assert any("Restricted Audit Addendum" in t for t in admin_docs)
    assert not any("Restricted Audit Addendum" in t for t in viewer_docs)

    # Direct document & knowledge read denied (404 concealment) for viewer
    restricted_hit = next(r for r in r_admin.json()["data"]["results"] if "Restricted Audit Addendum" in r["title"])
    assert client.get(f"/api/v1/documents/{restricted_hit['document_id']}", headers=_headers(viewer_tok)).status_code == 404
    assert client.get(f"/api/v1/documents/{restricted_hit['document_id']}/content", headers=_headers(viewer_tok)).status_code == 404
    assert client.get(f"/api/v1/knowledge/{restricted_hit['knowledge_id']}", headers=_headers(viewer_tok)).status_code == 404

    # Timeline also excludes restricted doc for viewer
    r_tl = client.get("/api/v1/timeline", headers=_headers(viewer_tok))
    assert all("Restricted Audit Addendum" not in ev["title"] for ev in r_tl.json()["data"]["items"])

    # Cross-organization isolation: create a second org & user, verify zero data leak
    with session_scope(cfg) as db:
        other_org = Organization(name="External Competitor Org")
        other_user = User(email=f"other-{uuid4().hex[:8]}@external.test", name="Other User", password_hash=hash_password("pw"))
        db.add_all([other_org, other_user])
        db.flush()
        db.add(Membership(organization_id=other_org.id, user_id=other_user.id, role="admin"))
        db.flush()
        other_tok, _ = create_access_token(
            user_id=other_user.id, organization_id=other_org.id, role="admin", email=other_user.email, settings=cfg
        )

    assert client.get("/api/v1/projects", headers=_headers(other_tok)).json()["data"]["items"] == []
    assert client.get("/api/v1/discoveries", headers=_headers(other_tok)).json()["data"]["items"] == []
    assert client.post("/api/v1/search", headers=_headers(other_tok), json={"query": "connection pool"}).json()["data"]["results"] == []


# ---------------------------------------------------------------- 5. Webhook Auth, Idempotency & Versioning
def test_webhook_auth_idempotency_and_versioning(seeded_app) -> None:
    client, cfg = seeded_app
    INGESTION_RATE_LIMITER.reset()

    ext_id = f"webhook-test-{uuid4().hex[:8]}"
    payload = {
        "event_id": str(uuid4()),
        "source_type": "webhook",
        "document": {
            "external_id": ext_id,
            "title": "Webhook Sync Note v1",
            "content": "Initial incident note about connection pool monitoring on staging cluster.",
            "mime_type": "text/plain",
            "author": "bot@echo.demo",
            "event_date": "2026-12-05T10:00:00Z",
        },
        "access": {"visibility": "organization", "allowed_user_ids": []},
    }
    raw = json.dumps(payload).encode("utf-8")

    # Reject missing / invalid webhook secret or bad HMAC signature
    assert client.post("/api/v1/ingestion/events", content=raw, headers={"Content-Type": "application/json"}).status_code == 401
    assert (
        client.post(
            "/api/v1/ingestion/events",
            content=raw,
            headers={"Content-Type": "application/json", "X-Echo-Signature": "sha256=deadbeef"},
        ).status_code
        == 401
    )

    # Valid HMAC-SHA256 signature succeeds (202)
    sig = "sha256=" + hmac.new(cfg.webhook_secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    idem = f"idem-{ext_id}"
    r1 = client.post(
        "/api/v1/ingestion/events",
        content=raw,
        headers={"Content-Type": "application/json", "X-Echo-Signature": sig, "Idempotency-Key": idem},
    )
    assert r1.status_code == 202
    d1 = r1.json()["data"]
    assert d1["deduplicated"] is False

    with session_scope(cfg) as db:
        drain_pending_jobs(db, settings=cfg)

    # Exact replay with same Idempotency-Key -> deduplicated=True, same doc & job IDs, zero duplicates
    r2 = client.post(
        "/api/v1/ingestion/events",
        content=raw,
        headers={"Content-Type": "application/json", "X-Echo-Signature": sig, "Idempotency-Key": idem},
    )
    assert r2.status_code == 202
    d2 = r2.json()["data"]
    assert d2["deduplicated"] is True
    assert d2["document_id"] == d1["document_id"]
    assert d2["job_id"] == d1["job_id"]

    # Changed content hash for SAME external_id -> creates NEW version=2 superseding v1!
    payload_v2 = dict(payload)
    payload_v2["document"] = {
        **payload["document"],
        "title": "Webhook Sync Note v2",
        "content": "Updated incident note: resolved connection pool monitoring alert by tuning PgBouncer pool_size.",
    }
    raw2 = json.dumps(payload_v2).encode("utf-8")
    sig2 = "sha256=" + hmac.new(cfg.webhook_secret.encode("utf-8"), raw2, hashlib.sha256).hexdigest()
    r3 = client.post(
        "/api/v1/ingestion/events",
        content=raw2,
        headers={"Content-Type": "application/json", "X-Echo-Signature": sig2, "Idempotency-Key": idem + "-v2"},
    )
    assert r3.status_code == 202
    d3 = r3.json()["data"]
    assert d3["deduplicated"] is False
    assert d3["document_id"] != d1["document_id"]

    with session_scope(cfg) as db:
        drain_pending_jobs(db, settings=cfg)
        doc2 = db.get(SourceDocument, UUID(d3["document_id"]))
        assert doc2 is not None
        assert doc2.version == 2
        assert str(doc2.supersedes_document_id) == d1["document_id"]


# ---------------------------------------------------------------- 6. Upload Validation & BYTEA Durability
def test_upload_validation_and_bytea_persistence(seeded_app) -> None:
    client, cfg = seeded_app
    INGESTION_RATE_LIMITER.reset()
    admin_tok = _login(client, "admin@echo.demo")

    # Reject disallowed extension & fake PDF signature
    r_bad_ext = client.post(
        "/api/v1/documents/upload",
        headers=_headers(admin_tok),
        files={"file": ("script.exe", b"MZ-not-allowed", "application/octet-stream")},
    )
    assert r_bad_ext.status_code == 422

    r_fake_pdf = client.post(
        "/api/v1/documents/upload",
        headers=_headers(admin_tok),
        files={"file": ("fake.pdf", b"not actually a pdf", "application/pdf")},
    )
    assert r_fake_pdf.status_code == 422

    # Valid Markdown upload persists bytes in PostgreSQL document_blobs (survives ephemeral FS restart)
    md_bytes = f"# Upload Test {uuid4().hex[:8]}\n\nDatabase connection pool review note with PgBouncer.\n".encode("utf-8")
    r_up = client.post(
        "/api/v1/documents/upload",
        headers=_headers(admin_tok),
        files={"file": ("capacity_review.md", md_bytes, "text/markdown")},
        data={"visibility": "organization"},
    )
    assert r_up.status_code == 202
    up_data = r_up.json()["data"]
    doc_id = UUID(up_data["document_id"])
    job_id = up_data["job_id"]

    with session_scope(cfg) as db:
        blob = db.scalar(select(DocumentBlob).where(DocumentBlob.document_id == doc_id))
        assert blob is not None
        assert bytes(blob.data) == md_bytes
        drain_pending_jobs(db, settings=cfg)

    r_job = client.get(f"/api/v1/ingestion/jobs/{job_id}", headers=_headers(admin_tok))
    assert r_job.status_code == 200
    assert r_job.json()["data"]["status"] == "completed"
    assert r_job.json()["data"]["knowledge_units_count"] >= 1


# ---------------------------------------------------------------- 7. Worker Crash Recovery & Bounded Retries
def test_worker_crash_recovery_and_bounded_retries(seeded_app) -> None:
    _, cfg = seeded_app
    with session_scope(cfg) as db:
        org_id = UUID("11111111-1111-4111-8111-111111111111")
        # Simulate a job stranded in `processing` with attempts=1 (recoverable) and one at max_attempts (terminal failed)
        j_rec = IngestionJob(
            organization_id=org_id,
            document_id=None,
            idempotency_key=f"recover-{uuid4().hex}",
            status="processing",
            stage="embedding",
            attempts=1,
            max_attempts=3,
            next_run_at=datetime.now(timezone.utc),
        )
        j_max = IngestionJob(
            organization_id=org_id,
            document_id=None,
            idempotency_key=f"maxed-{uuid4().hex}",
            status="processing",
            stage="embedding",
            attempts=3,
            max_attempts=3,
            next_run_at=datetime.now(timezone.utc),
        )
        db.add_all([j_rec, j_max])
        db.flush()
        recovered = recover_interrupted_jobs(db)
        assert recovered >= 2
        assert j_rec.status == "queued"
        assert j_max.status == "failed"
        # Clean up synthetic test jobs so they don't pollute other runs
        db.delete(j_rec)
        db.delete(j_max)


# ---------------------------------------------------------------- 8. Ask Memory, Citations, Timeline, Decisions, Dashboard, Sources
class _FabricatingProvider(LLMProvider):
    name = "test-fabricator"
    mode = "live"

    def synthesize(self, question, context, conversation_state=None):
        return RawLLMResponse(
            answer="Hallucinated fix.",
            confidence="supported",
            insufficient_evidence=False,
            citations=[{"knowledge_id": str(uuid4()), "document_id": str(uuid4()), "quote": "Fake quote", "page": 99}],
            follow_up_suggestions=[],
            provider_name=self.name,
            mode="live",
            model="fake",
        )


def test_ask_citations_timeline_decisions_dashboard_and_sources(seeded_app) -> None:
    client, cfg = seeded_app
    admin_tok = _login(client, "admin@echo.demo")

    # Ask Memory real grounded query
    r_ask = client.post(
        "/api/v1/ask",
        headers=_headers(admin_tok),
        json={"conversation_id": None, "question": "How did Project Orion resolve the database connection pool exhaustion?"},
    )
    assert r_ask.status_code == 200
    ask_data = r_ask.json()["data"]
    assert ask_data["insufficient_evidence"] is False
    assert ask_data["provider"]["mode"] == "mock"
    assert len(ask_data["citations"]) >= 1
    first_cite = ask_data["citations"][0]
    assert first_cite["snippet"]

    # Conversation persistence check
    r_conv = client.get(f"/api/v1/conversations/{ask_data['conversation_id']}", headers=_headers(admin_tok))
    assert r_conv.status_code == 200
    assert len(r_conv.json()["data"]["messages"]) == 2

    # Backend citation validation rejects fabricated citations
    from backend.app.security.auth import AuthContext

    with session_scope(cfg) as db:
        auth = AuthContext(
            user_id=UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1"),
            email="admin@echo.demo",
            name="Admin",
            organization_id=UUID("11111111-1111-4111-8111-111111111111"),
            organization_name="Trivora Synthetic Labs",
            role="admin",
            permissions=["ask:query"],
        )
        res_bad = ask_memory(
            db,
            auth=auth,
            question="How was connection pool solved?",
            settings=cfg,
            provider_override=_FabricatingProvider(),
        )
        assert res_bad["citations"] == []
        assert res_bad["insufficient_evidence"] is True
        assert res_bad["confidence"] == "insufficient"

    # Decisions: ADR-029 supersedes ADR-014, ADR-031 contradicts ADR-029
    r_decs = client.get("/api/v1/decisions", headers=_headers(admin_tok))
    assert r_decs.status_code == 200
    decs = r_decs.json()["data"]["items"]
    adr29 = next((d for d in decs if "ADR-029" in d["title"]), None)
    assert adr29 is not None
    assert adr29["supersedes_id"] is not None
    r_dec_detail = client.get(f"/api/v1/decisions/{adr29['decision_id']}", headers=_headers(admin_tok))
    assert r_dec_detail.status_code == 200
    dec_detail = r_dec_detail.json()["data"]
    assert dec_detail["previous_decision"] is not None
    assert "ADR-014" in dec_detail["previous_decision"]["title"]
    assert any(c["relationship_type"] == "contradicts" and c["requires_human_review"] for c in dec_detail["conflicts"])

    # Dashboard & Sources honesty check
    r_dash = client.get("/api/v1/dashboard/summary", headers=_headers(admin_tok))
    assert r_dash.status_code == 200
    dash = r_dash.json()["data"]
    assert dash["documents_processed"] >= 7
    assert dash["knowledge_units"] >= 7

    r_sources = client.get("/api/v1/sources", headers=_headers(admin_tok))
    assert r_sources.status_code == 200
    src_map = {s["source_type"]: s for s in r_sources.json()["data"]["items"]}
    # External OAuth connectors must be honestly `not_configured`
    for ext_platform in ("gmail", "outlook", "teams", "drive", "onedrive", "sharepoint"):
        assert src_map[ext_platform]["status"] == "not_configured"
    assert src_map["upload"]["status"] == "connected"


# ---------------------------------------------------------------- 9. Demo Seed Repair & Cross-Org Membership Regression
def test_seed_repairs_corrupted_demo_passwords_roles_and_cross_org_memberships(seeded_app) -> None:
    client, cfg = seeded_app
    AUTH_RATE_LIMITER.reset()

    demo_org_id = UUID("11111111-1111-4111-8111-111111111111")
    expected_roles = {
        "admin@echo.demo": "admin",
        "analyst@echo.demo": "analyst",
        "viewer@echo.demo": "viewer",
    }

    with session_scope(cfg) as db:
        stray_org = Organization(name=f"Stray Org {uuid4().hex[:6]}")
        db.add(stray_org)
        db.flush()

        for email in expected_roles:
            user = db.scalar(select(User).where(User.email == email))
            assert user is not None
            # Deliberately corrupt password hash, deactivate user, flip role, and add duplicate cross-org membership
            user.password_hash = hash_password("stale-wrong-old-password")
            user.is_active = False
            mem = db.scalar(
                select(Membership).where(Membership.organization_id == demo_org_id, Membership.user_id == user.id)
            )
            assert mem is not None
            mem.role = "viewer"
            db.add(Membership(organization_id=stray_org.id, user_id=user.id, role="admin"))
        db.flush()

    # Before reseed, login with documented password must fail
    r_before = client.post("/api/v1/auth/login", json={"email": "admin@echo.demo", "password": DEMO_PASSWORD})
    assert r_before.status_code == 401

    # Re-run idempotent seed -> repairs hashes, reactivates, restores roles, removes stray cross-org memberships
    with session_scope(cfg) as db:
        seed_demo(db, settings=cfg)

    for email, expected_role in expected_roles.items():
        AUTH_RATE_LIMITER.reset()
        # Wrong password rejected
        assert (
            client.post("/api/v1/auth/login", json={"email": email, "password": "stale-wrong-old-password"}).status_code
            == 401
        )
        # Documented password succeeds with exact role in demo org
        r_ok = client.post("/api/v1/auth/login", json={"email": email, "password": DEMO_PASSWORD})
        assert r_ok.status_code == 200, r_ok.text
        data = r_ok.json()["data"]
        assert data["user"]["role"] == expected_role

        me = client.get("/api/v1/auth/me", headers=_headers(data["access_token"])).json()["data"]
        assert me["organization"]["id"] == str(demo_org_id)

        with session_scope(cfg) as db:
            user = db.scalar(select(User).where(User.email == email))
            assert user is not None
            mems = db.scalars(select(Membership).where(Membership.user_id == user.id)).all()
            assert len(mems) == 1
            assert mems[0].organization_id == demo_org_id
            assert mems[0].role == expected_role

