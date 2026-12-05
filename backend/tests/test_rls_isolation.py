"""Fail-closed PostgreSQL Row-Level Security (RLS) & connection-pool isolation tests (Priority 3).

Uses a dedicated non-superuser, non-owner PostgreSQL role (`echo_rls_app`, `NOSUPERUSER NOBYPASSRLS`)
so PostgreSQL actually enforces RLS policies (remember superusers ALWAYS bypass RLS).
"""

from __future__ import annotations

from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import ProgrammingError

from backend.app.config import Settings, get_settings
from backend.app.database.models import (
    Conversation,
    Decision,
    DiscoveryCandidateRecord,
    Event,
    IngestionJob,
    KnowledgeEntity,
    KnowledgeUnit,
    Membership,
    Message,
    Organization,
    Project,
    SourceDocument,
    User,
)
from backend.app.database.session import get_db, get_engine, get_sessionmaker, session_scope, set_tenant_context
from backend.app.main import create_app
from backend.app.security import AUTH_RATE_LIMITER, hash_password
from backend.scripts.seed_demo import DEMO_ORG_ID, DEMO_PASSWORD, seed_demo

RLS_APP_ROLE = "echo_rls_app"
RLS_APP_PASS = "echo_rls_test_pw_local"

ALL_RLS_TABLES = (
    "projects",
    "sources",
    "source_documents",
    "document_blobs",
    "document_acl",
    "knowledge_units",
    "entities",
    "relationships",
    "decisions",
    "events",
    "discovery_runs",
    "discovery_candidates",
    "anomaly_events",
    "ingestion_jobs",
    "conversations",
    "audit_logs",
    "knowledge_entities",
    "messages",
)


def _with_role_credentials(url: str, username: str, password: str) -> str:
    parts = urlsplit(url)
    host_part = parts.hostname or "127.0.0.1"
    port_part = f":{parts.port}" if parts.port else ""
    netloc = f"{username}:{password}@{host_part}{port_part}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


@pytest.fixture(scope="module")
def rls_env():
    admin_cfg = Settings(job_worker_enabled=False, embedding_provider="fastembed", llm_provider="mock")
    with session_scope(admin_cfg) as db:
        seed_demo(db, settings=admin_cfg)

        # Ensure non-superuser, non-owner application role exists with DML grants only
        exists = db.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": RLS_APP_ROLE}).scalar()
        if not exists:
            db.execute(
                text(
                    f"CREATE ROLE {RLS_APP_ROLE} LOGIN PASSWORD '{RLS_APP_PASS}' "
                    f"NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS"
                )
            )
        else:
            db.execute(
                text(
                    f"ALTER ROLE {RLS_APP_ROLE} LOGIN PASSWORD '{RLS_APP_PASS}' "
                    f"NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS"
                )
            )
        db.execute(text(f"GRANT USAGE ON SCHEMA public TO {RLS_APP_ROLE}"))
        db.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {RLS_APP_ROLE}"))

        # Create a second organization (Org B) with its own project & conversation to prove strict isolation
        org_b_id = uuid4()
        org_b = Organization(id=org_b_id, name=f"RLS Isolated Org B {uuid4().hex[:6]}")
        user_b = User(
            email=f"rls-org-b-{uuid4().hex[:8]}@isolated.test",
            name="Org B Admin",
            password_hash=hash_password(DEMO_PASSWORD),
            is_active=True,
        )
        db.add_all([org_b, user_b])
        db.flush()
        db.add(Membership(organization_id=org_b_id, user_id=user_b.id, role="admin"))
        set_tenant_context(db, org_b_id)
        proj_b = Project(organization_id=org_b_id, name="Org B Secret Project", status="active")
        conv_b = Conversation(organization_id=org_b_id, user_id=user_b.id)
        db.add_all([proj_b, conv_b])
        db.flush()
        db.add(Message(conversation_id=conv_b.id, role="user", content="Org B private question", citations=[]))
        db.flush()

        # Also seed one conversation/message in Demo Org A so messages RLS can be verified both ways
        set_tenant_context(db, DEMO_ORG_ID)
        demo_admin = db.scalar(select(User).where(User.email == "admin@echo.demo"))
        assert demo_admin is not None
        conv_a = Conversation(organization_id=DEMO_ORG_ID, user_id=demo_admin.id)
        db.add(conv_a)
        db.flush()
        db.add(Message(conversation_id=conv_a.id, role="user", content="Org A demo question", citations=[]))

    app_db_url = _with_role_credentials(admin_cfg.normalized_database_url, RLS_APP_ROLE, RLS_APP_PASS)
    # Single-connection pool (`pool_size=1, max_overflow=0`) makes pooled reuse 100% deterministic!
    rls_cfg = Settings(
        database_url=app_db_url,
        db_pool_size=1,
        db_max_overflow=0,
        job_worker_enabled=False,
        embedding_provider="fastembed",
        llm_provider="mock",
    )
    return admin_cfg, rls_cfg, org_b_id, user_b.email


def test_force_row_level_security_enabled_on_all_tenant_tables(rls_env) -> None:
    admin_cfg, *_ = rls_env
    with session_scope(admin_cfg) as db:
        rows = db.execute(
            text(
                "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity "
                "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public' AND c.relname = ANY(:tables)"
            ),
            {"tables": list(ALL_RLS_TABLES)},
        ).all()
        found = {name: (bool(rls), bool(force)) for name, rls, force in rows}
        for tbl in ALL_RLS_TABLES:
            assert tbl in found, f"Missing table {tbl}"
            assert found[tbl] == (True, True), f"Expected ENABLE+FORCE RLS on {tbl}, got {found[tbl]}"


def test_missing_tenant_context_fails_closed_for_app_role(rls_env) -> None:
    """With no `app.current_organization_id` set, the non-superuser app role reads 0 rows and cannot write."""
    _, rls_cfg, _, _ = rls_env
    with session_scope(rls_cfg) as db:
        role_info = db.execute(
            text("SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        ).first()
        assert role_info == (RLS_APP_ROLE, False, False)

        # Every tenant table MUST return 0 rows when tenant context is absent
        assert db.scalar(select(func.count(Project.id))) == 0
        assert db.scalar(select(func.count(SourceDocument.id))) == 0
        assert db.scalar(select(func.count(KnowledgeUnit.id))) == 0
        assert db.scalar(select(func.count(KnowledgeEntity.id))) == 0
        assert db.scalar(select(func.count(Decision.id))) == 0
        assert db.scalar(select(func.count(Event.id))) == 0
        assert db.scalar(select(func.count(DiscoveryCandidateRecord.id))) == 0
        assert db.scalar(select(func.count(IngestionJob.id))) == 0
        assert db.scalar(select(func.count(Conversation.id))) == 0
        assert db.scalar(select(func.count(Message.id))) == 0

    # Attempting INSERT without tenant context must be rejected by RLS WITH CHECK
    with pytest.raises(ProgrammingError):
        with session_scope(rls_cfg) as db:
            db.add(Project(organization_id=DEMO_ORG_ID, name="Should Fail Without Context"))
            db.flush()


def test_cross_organization_rls_isolation_read_and_write(rls_env) -> None:
    """Org A context reads/writes only Org A; Org B context reads/writes only Org B (including child tables)."""
    _, rls_cfg, org_b_id, _ = rls_env

    with session_scope(rls_cfg) as db:
        set_tenant_context(db, DEMO_ORG_ID)
        org_a_projects = {p.name for p in db.scalars(select(Project)).all()}
        assert "Project Orion" in org_a_projects
        assert "Org B Secret Project" not in org_a_projects
        assert db.scalar(select(func.count(KnowledgeEntity.id))) >= 1
        msgs_a = [m.content for m in db.scalars(select(Message)).all()]
        assert "Org A demo question" in msgs_a
        assert "Org B private question" not in msgs_a

    with session_scope(rls_cfg) as db:
        set_tenant_context(db, org_b_id)
        org_b_projects = {p.name for p in db.scalars(select(Project)).all()}
        assert org_b_projects == {"Org B Secret Project"}
        assert db.scalar(select(func.count(KnowledgeUnit.id))) == 0
        assert db.scalar(select(func.count(KnowledgeEntity.id))) == 0
        msgs_b = [m.content for m in db.scalars(select(Message)).all()]
        assert msgs_b == ["Org B private question"]

    # Attempting to write an Org B row while scoped to Org A must fail RLS WITH CHECK!
    with pytest.raises(ProgrammingError):
        with session_scope(rls_cfg) as db:
            set_tenant_context(db, DEMO_ORG_ID)
            db.add(Project(organization_id=org_b_id, name="Cross-tenant injection attempt"))
            db.flush()


def test_pooled_connection_reuse_never_leaks_tenant_context(rls_env) -> None:
    """With pool_size=1, max_overflow=0, the exact same PG backend PID is reused without leaking tenant GUC."""
    _, rls_cfg, _, _ = rls_env
    # Force engine creation with 1-slot pool
    _ = get_engine(rls_cfg)

    with session_scope(rls_cfg) as db1:
        pid1 = db1.execute(text("SELECT pg_backend_pid()")).scalar()
        set_tenant_context(db1, DEMO_ORG_ID)
        assert db1.scalar(select(func.count(Project.id))) >= 3

    # Next checkout MUST reuse the same physical backend connection and MUST fail closed!
    with session_scope(rls_cfg) as db2:
        pid2 = db2.execute(text("SELECT pg_backend_pid()")).scalar()
        assert pid2 == pid1, "Expected 1-slot pool to reuse the same PostgreSQL backend PID"
        guc_val = db2.execute(text("SELECT current_setting('app.current_organization_id', true)")).scalar()
        assert guc_val in (None, "")
        assert db2.scalar(select(func.count(Project.id))) == 0
        assert db2.scalar(select(func.count(KnowledgeUnit.id))) == 0


def test_full_api_and_acl_work_under_non_superuser_fail_closed_rls(rls_env) -> None:
    """Prove the entire FastAPI app (login, search, Ask, discoveries, ACL concealment) works under `echo_rls_app`."""
    _, rls_cfg, _, org_b_email = rls_env
    factory = get_sessionmaker(rls_cfg)

    def _override_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app = create_app(rls_cfg)
    app.dependency_overrides[get_settings] = lambda: rls_cfg
    app.dependency_overrides[get_db] = _override_db

    with TestClient(app) as client:
        AUTH_RATE_LIMITER.reset()
        r_admin = client.post("/api/v1/auth/login", json={"email": "admin@echo.demo", "password": DEMO_PASSWORD})
        assert r_admin.status_code == 200, r_admin.text
        admin_tok = r_admin.json()["data"]["access_token"]

        r_viewer = client.post("/api/v1/auth/login", json={"email": "viewer@echo.demo", "password": DEMO_PASSWORD})
        assert r_viewer.status_code == 200, r_viewer.text
        viewer_tok = r_viewer.json()["data"]["access_token"]

        r_org_b = client.post("/api/v1/auth/login", json={"email": org_b_email, "password": DEMO_PASSWORD})
        assert r_org_b.status_code == 200, r_org_b.text
        org_b_tok = r_org_b.json()["data"]["access_token"]

        # Admin sees restricted addendum in search; viewer does NOT and gets 404 concealment; Org B sees 0 results
        q = {"query": "Restricted SLA credit calculation IR-204", "limit": 10}
        res_admin = client.post("/api/v1/search", headers={"Authorization": f"Bearer {admin_tok}"}, json=q)
        res_viewer = client.post("/api/v1/search", headers={"Authorization": f"Bearer {viewer_tok}"}, json=q)
        res_org_b = client.post("/api/v1/search", headers={"Authorization": f"Bearer {org_b_tok}"}, json=q)
        assert res_admin.status_code == 200 and res_viewer.status_code == 200 and res_org_b.status_code == 200

        admin_hits = res_admin.json()["data"]["results"]
        restricted = next(h for h in admin_hits if "Restricted Audit Addendum" in h["title"])
        assert all("Restricted Audit Addendum" not in h["title"] for h in res_viewer.json()["data"]["results"])
        assert res_org_b.json()["data"]["results"] == []

        # 404 concealment for restricted evidence read by viewer
        assert (
            client.get(
                f"/api/v1/documents/{restricted['document_id']}",
                headers={"Authorization": f"Bearer {viewer_tok}"},
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/v1/knowledge/{restricted['knowledge_id']}",
                headers={"Authorization": f"Bearer {viewer_tok}"},
            ).status_code
            == 404
        )

        # Ask Memory under non-superuser fail-closed RLS (inserts into conversations + messages!)
        r_ask = client.post(
            "/api/v1/ask",
            headers={"Authorization": f"Bearer {viewer_tok}"},
            json={"conversation_id": None, "question": "How did Project Orion resolve the connection pool outage?"},
        )
        assert r_ask.status_code == 200, r_ask.text
        assert r_ask.json()["data"]["insufficient_evidence"] is False
        assert all("Restricted" not in c["title"] for c in r_ask.json()["data"]["citations"])

        # Discoveries & Org B isolation
        assert len(client.get("/api/v1/discoveries", headers={"Authorization": f"Bearer {viewer_tok}"}).json()["data"]["items"]) >= 1
        assert client.get("/api/v1/discoveries", headers={"Authorization": f"Bearer {org_b_tok}"}).json()["data"]["items"] == []
        org_b_projs = client.get("/api/v1/projects", headers={"Authorization": f"Bearer {org_b_tok}"}).json()["data"]["items"]
        assert [p["name"] for p in org_b_projs] == ["Org B Secret Project"]
