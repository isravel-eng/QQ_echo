"""End-to-end PostgreSQL + FastAPI integration tests for Adaption LLM + Isolation Forest + ACL + RLS.

Verifies the complete vertical slice:
  Document ingestion -> Historical retrieval -> Supplied Isolation Forest prediction ->
  Backend persistence -> Adaption explanation -> Backend citation validation ->
  Dashboard / Ask / Auth mode APIs -> Strict ACL & Tenant RLS isolation.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from ai_engine.anomaly import DEFAULT_ANOMALY_MODEL_DIR, DEFAULT_ANOMALY_MODEL_FILENAME
from ai_engine.reasoning.llm_provider import AdaptionProvider
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.config import Settings, get_settings
from backend.app.database.models import AnomalyEvent, Membership, Organization, Project, User
from backend.app.database.session import session_scope, set_tenant_context
from backend.app.integrations.connectors import ensure_default_sources
from backend.app.main import create_app
from backend.app.security import hash_password
from backend.app.services import dashboard as dashboard_service
from backend.app.workers import PostgresJobDispatcher, drain_pending_jobs


def _cfg(**overrides) -> Settings:
    defaults = dict(
        job_worker_enabled=False,
        embedding_provider="hash",
        llm_provider="adaption",
        adaption_api_key="test-adaption-key",
        adaption_model="stack/project-echo-memory",
        adaption_github_connector_enabled=True,
        adaption_mcp_oauth_enabled=False,
    )
    defaults.update(overrides)
    return Settings(**defaults)


def _create_tenant(cfg: Settings, *, name: str, project_name: str) -> dict[str, object]:
    with session_scope(cfg) as db:
        org = Organization(name=name)
        db.add(org)
        db.flush()
        set_tenant_context(db, org.id)

        proj = Project(organization_id=org.id, name=project_name, status="active")
        db.add(proj)
        db.flush()

        admin_email = f"admin-{uuid4().hex[:8]}@adaption.test"
        viewer_email = f"viewer-{uuid4().hex[:8]}@adaption.test"
        admin = User(email=admin_email, name="Admin", password_hash=hash_password("pass-123"), is_active=True)
        viewer = User(email=viewer_email, name="Viewer", password_hash=hash_password("pass-123"), is_active=True)
        db.add_all([admin, viewer])
        db.flush()
        db.add_all(
            [
                Membership(organization_id=org.id, user_id=admin.id, role="admin"),
                Membership(organization_id=org.id, user_id=viewer.id, role="viewer"),
            ]
        )
        sources = ensure_default_sources(db, org.id)
        db.flush()
        return {
            "org_id": org.id,
            "project_id": proj.id,
            "admin_id": admin.id,
            "admin_email": admin_email,
            "viewer_id": viewer.id,
            "viewer_email": viewer_email,
            "source_id": sources["webhook"].id,
        }


def _ingest(
    cfg: Settings,
    *,
    org_id: UUID,
    project_id: UUID,
    source_id: UUID,
    title: str,
    content: str,
    event_date: datetime,
    visibility: str = "organization",
    allowed_user_ids: list[UUID] | None = None,
    allowed_roles: list[str] | None = None,
) -> UUID:
    dispatcher = PostgresJobDispatcher()
    with session_scope(cfg) as db:
        set_tenant_context(db, org_id)
        ext = f"adp-int-{uuid4().hex[:10]}"
        res = dispatcher.enqueue_document(
            db,
            organization_id=org_id,
            source_id=source_id,
            idempotency_key=f"idem:{ext}",
            title=title,
            content=content,
            mime_type="text/plain",
            external_id=ext,
            author="ops@adaption.test",
            event_date=event_date,
            project_id=project_id,
            visibility=visibility,
            allowed_user_ids=allowed_user_ids,
            allowed_roles=allowed_roles,
            hinted_type="incident",
        )
        doc_id = res.document.id
        db.commit()
        drain_pending_jobs(db, settings=cfg, limit=10)
    return doc_id


@pytest.mark.skipif(
    not (DEFAULT_ANOMALY_MODEL_DIR / DEFAULT_ANOMALY_MODEL_FILENAME).is_file(),
    reason="Supplied isolation_forest_pipeline.joblib not provisioned locally.",
)
def test_complete_pipeline_isolation_forest_adaption_explanation_citations_and_tenant_acl(monkeypatch) -> None:
    cfg = _cfg()
    org_a = _create_tenant(cfg, name=f"Adaption Org A {uuid4().hex[:6]}", project_name="Project Vega")
    org_b = _create_tenant(cfg, name=f"Adaption Org B {uuid4().hex[:6]}", project_name="Project Lyra")

    base_now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    # Two prior 30-day windows -> previous_incident_average == 1.0
    for days_ago in (75, 45):
        _ingest(
            cfg,
            org_id=org_a["org_id"],
            project_id=org_a["project_id"],
            source_id=org_a["source_id"],
            title=f"Vega Historical Incident -{days_ago}d",
            content="Incident report: minor PostgreSQL connection alert resolved after restart.",
            event_date=base_now - timedelta(days=days_ago),
        )

    # Six current-window incidents (last one restricted to admin)
    org_visible_quote = (
        "Incident report: PostgreSQL connection pool exhaustion and SQLAlchemy QueuePool timeout "
        "caused HTTP 503 outages during Project Vega rollout. Currently unresolved."
    )
    restricted_quote = (
        "RESTRICTED ADDENDUM: Customer SLA penalty threshold breached during Project Vega pool failure."
    )
    for idx, days_ago in enumerate((12, 10, 8, 6, 4, 1)):
        is_restricted = idx == 5
        _ingest(
            cfg,
            org_id=org_a["org_id"],
            project_id=org_a["project_id"],
            source_id=org_a["source_id"],
            title="Vega Restricted SLA Addendum" if is_restricted else f"Vega Pool Failure #{idx + 1}",
            content=restricted_quote if is_restricted else org_visible_quote,
            event_date=base_now - timedelta(days=days_ago),
            visibility="restricted" if is_restricted else "organization",
            allowed_user_ids=[org_a["admin_id"]] if is_restricted else None,
            allowed_roles=["admin"] if is_restricted else None,
        )

    # Confirm persisted Isolation Forest prediction
    with session_scope(cfg) as db:
        set_tenant_context(db, org_a["org_id"])
        anom = db.scalar(
            select(AnomalyEvent)
            .where(AnomalyEvent.organization_id == org_a["org_id"], AnomalyEvent.project_id == org_a["project_id"])
            .order_by(AnomalyEvent.created_at.desc())
            .limit(1)
        )
        assert anom is not None
        anom_id = anom.id
        orig_score = anom.anomaly_score
        orig_sev = anom.severity
        orig_is_anom = anom.feature_snapshot["is_anomaly"]
        assert anom.method == "isolation_forest_primary"
        assert anom.model_version == "echo-isolation-forest-synthetic-v1.0.0"
        assert orig_is_anom is True

    # Mock the Adaption SDK client inside AdaptionProvider so we verify exact Responses API integration
    # including grounded verbatim citations + token usage!
    def _mock_adaption_create(self, *, instructions: str, grounded_prompt: str):
        # Extract first knowledge_id, document_id, and passage directly from the authorized <untrusted_evidence>
        import re

        m = re.search(r"\[knowledge_id=([0-9a-f-]+)\s+document_id=([0-9a-f-]+)", grounded_prompt)
        assert m is not None
        kid, did = m.group(1), m.group(2)
        quote = restricted_quote if restricted_quote in grounded_prompt else org_visible_quote
        fake_resp = SimpleNamespace(
            output_text=json.dumps(
                {
                    "answer": (
                        "Primary Isolation Forest flagged Project Vega above the 97th calibrated anomaly percentile "
                        "following repeated PostgreSQL connection pool exhaustion incidents."
                    ),
                    "confidence": "supported",
                    "insufficient_evidence": False,
                    "citations": [{"knowledge_id": kid, "document_id": did, "quote": quote, "page": 1}],
                    "follow_up_suggestions": ["Inspect PgBouncer pooling policy"],
                }
            ),
            error=None,
            model="gemma-4-26b-a4b-it",
            usage=SimpleNamespace(input_tokens=512, output_tokens=128, total_tokens=640),
        )
        return self._parse_response(fake_resp)

    monkeypatch.setattr(AdaptionProvider, "_call_responses_api", _mock_adaption_create)

    app = create_app(cfg)
    app.dependency_overrides[get_settings] = lambda: cfg

    with TestClient(app) as client:
        def _login(email: str) -> str:
            r = client.post("/api/v1/auth/login", json={"email": email, "password": "pass-123"})
            assert r.status_code == 200, r.text
            return r.json()["data"]["access_token"]

        admin_a_tok = _login(str(org_a["admin_email"]))
        viewer_a_tok = _login(str(org_a["viewer_email"]))
        admin_b_tok = _login(str(org_b["admin_email"]))

        # 1. /auth/me accurately exposes live Adaption Stack mode without leaking API key
        me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {admin_a_tok}"})
        assert me.status_code == 200
        mode = me.json()["data"]["mode"]
        assert mode["llm_provider"] == "adaption"
        assert mode["llm_live"] is True
        assert mode["llm_model"] == "stack/project-echo-memory"
        assert mode["llm_target_type"] == "stack"
        assert mode["adaption_github_connector_enabled"] is True
        assert mode["adaption_mcp_oauth_enabled"] is False
        assert "test-adaption-key" not in me.text

        # 2. /ask uses AdaptionProvider + validates citations + returns usage
        ask_resp = client.post(
            "/api/v1/ask",
            headers={"Authorization": f"Bearer {viewer_a_tok}"},
            json={"conversation_id": None, "question": "What caused Project Vega outages?"},
        )
        assert ask_resp.status_code == 200, ask_resp.text
        ask_data = ask_resp.json()["data"]
        assert ask_data["provider"]["name"] == "adaption"
        assert ask_data["provider"]["mode"] == "live"
        assert ask_data["provider"]["model"] == "stack/project-echo-memory"
        assert ask_data["provider"]["fallback_used"] is False
        assert ask_data["provider"]["usage"]["total_tokens"] == 640
        assert len(ask_data["citations"]) == 1
        # Viewer never receives restricted addendum quote
        assert restricted_quote not in ask_resp.text

        # 3. POST /dashboard/anomalies/{id}/explain for Viewer -> generates org-visible Adaption explanation + caches safely
        exp_viewer = client.post(
            f"/api/v1/dashboard/anomalies/{anom_id}/explain",
            headers={"Authorization": f"Bearer {viewer_a_tok}"},
        )
        assert exp_viewer.status_code == 200, exp_viewer.text
        exp_data = exp_viewer.json()["data"]
        assert exp_data["provider"]["name"] == "adaption"
        assert exp_data["provider"]["mode"] == "live"
        assert exp_data["provider"]["usage"]["total_tokens"] == 640
        assert len(exp_data["citations"]) == 1
        assert restricted_quote not in exp_viewer.text

        # 4. Verify persisted Isolation Forest prediction was NOT modified by LLM explanation!
        with session_scope(cfg) as db:
            set_tenant_context(db, org_a["org_id"])
            refetched = db.get(AnomalyEvent, anom_id)
            assert refetched is not None
            assert refetched.anomaly_score == orig_score
            assert refetched.severity == orig_sev
            assert refetched.feature_snapshot["is_anomaly"] == orig_is_anom
            assert refetched.feature_snapshot["llm_explanation"]["provider"]["name"] == "adaption"

        # 5. Dashboard summary returns both authoritative Isolation Forest prediction AND cached Adaption explanation
        dash = client.get(
            f"/api/v1/dashboard/summary?project_id={org_a['project_id']}",
            headers={"Authorization": f"Bearer {viewer_a_tok}"},
        )
        assert dash.status_code == 200
        top_anom = dash.json()["data"]["anomalies"][0]
        assert top_anom["method"] == "isolation_forest_primary"
        assert top_anom["llm_explanation"]["provider"]["name"] == "adaption"
        assert top_anom["llm_explanation"]["provider"]["mode"] == "live"

        # 6. Tenant B MUST get 404 on Org A's anomaly explain endpoint (strict tenant isolation)
        cross_tenant = client.post(
            f"/api/v1/dashboard/anomalies/{anom_id}/explain",
            headers={"Authorization": f"Bearer {admin_b_tok}"},
        )
        assert cross_tenant.status_code == 404

        # 7. MCP OAuth endpoints report disabled by default and refuse authorize with 403
        mcp_st = client.get(
            "/api/v1/integrations/adaption-mcp/status",
            headers={"Authorization": f"Bearer {admin_a_tok}"},
        )
        assert mcp_st.status_code == 200
        assert mcp_st.json()["data"]["enabled"] is False
        mcp_auth = client.post(
            "/api/v1/integrations/adaption-mcp/authorize",
            headers={"Authorization": f"Bearer {admin_a_tok}"},
            json={"request_write_scope": False},
        )
        assert mcp_auth.status_code == 403


def test_ask_returns_503_configuration_error_when_adaption_credentials_missing() -> None:
    bad_cfg = _cfg(adaption_api_key="", adaption_model="")
    tenant = _create_tenant(bad_cfg, name=f"Misconf Org {uuid4().hex[:6]}", project_name="Project Misconf")

    app = create_app(bad_cfg)
    app.dependency_overrides[get_settings] = lambda: bad_cfg

    with TestClient(app) as client:
        r_login = client.post(
            "/api/v1/auth/login",
            json={"email": str(tenant["admin_email"]), "password": "pass-123"},
        )
        assert r_login.status_code == 200
        tok = r_login.json()["data"]["access_token"]

        resp = client.post(
            "/api/v1/ask",
            headers={"Authorization": f"Bearer {tok}"},
            json={"conversation_id": None, "question": "Any prior outages?"},
        )
        assert resp.status_code == 503
        body = resp.json()
        assert body["success"] is False
        assert body["error"]["code"] == "LLM_CONFIGURATION_ERROR"
        assert "ADAPTION_API_KEY" in body["error"]["message"]
        assert dashboard_service is not None
