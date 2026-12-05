"""End-to-end integration tests for supplied Isolation Forest anomaly persistence, API, ACL, and RLS.

Covers:
1. Document ingestion -> worker -> supplied Isolation Forest inference -> AnomalyEvent persistence.
2. Safe duplicate event window handling (in-place upsert, zero duplicate rows for identical windows).
3. GET /api/v1/dashboard/summary response contract (primary prediction, calibrated percentile,
   stored threshold, rules baseline, model version, feature window, reason codes, review status,
   related_documents) with zero leaked model file paths or raw embeddings.
4. ACL filtering of related_documents (restricted incident visible to admin, hidden from viewer).
5. Strict multi-tenant isolation enforced by SQL + fail-closed PostgreSQL RLS.
6. Explicit unavailable-model fallback persisted cleanly without breaking document ingestion.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from ai_engine.anomaly import DEFAULT_ANOMALY_MODEL_DIR, DEFAULT_ANOMALY_MODEL_FILENAME
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from backend.app.config import Settings
from backend.app.database.models import (
    AnomalyEvent,
    Membership,
    Organization,
    Project,
    User,
)
from backend.app.database.session import session_scope, set_tenant_context
from backend.app.integrations.connectors import ensure_default_sources
from backend.app.main import create_app
from backend.app.security import hash_password
from backend.app.workers import PostgresJobDispatcher, drain_pending_jobs
from backend.app.workers.processor import _update_project_anomaly


def _cfg(*, anomaly_model_path: str = "") -> Settings:
    return Settings(
        job_worker_enabled=False,
        embedding_provider="hash",
        llm_provider="mock",
        echo_anomaly_model_path=anomaly_model_path,
    )


def _create_tenant_fixture(
    cfg: Settings,
    *,
    org_name: str,
    project_name: str,
) -> dict[str, object]:
    with session_scope(cfg) as db:
        org = Organization(name=org_name)
        db.add(org)
        db.flush()
        set_tenant_context(db, org.id)

        proj = Project(organization_id=org.id, name=project_name, status="active")
        db.add(proj)
        db.flush()

        admin_email = f"admin-{uuid4().hex[:8]}@anom.test"
        viewer_email = f"viewer-{uuid4().hex[:8]}@anom.test"
        admin = User(
            email=admin_email,
            name="Tenant Admin",
            password_hash=hash_password("test-pass-123"),
            is_active=True,
        )
        viewer = User(
            email=viewer_email,
            name="Tenant Viewer",
            password_hash=hash_password("test-pass-123"),
            is_active=True,
        )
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


def _enqueue_and_process(
    cfg: Settings,
    *,
    org_id: UUID,
    project_id: UUID,
    source_id: UUID,
    title: str,
    content: str,
    event_date: datetime,
    hinted_type: str = "incident",
    visibility: str = "organization",
    allowed_user_ids: list[UUID] | None = None,
    allowed_roles: list[str] | None = None,
) -> UUID:
    dispatcher = PostgresJobDispatcher()
    with session_scope(cfg) as db:
        set_tenant_context(db, org_id)
        ext = f"iforest-int-{uuid4().hex[:10]}"
        res = dispatcher.enqueue_document(
            db,
            organization_id=org_id,
            source_id=source_id,
            idempotency_key=f"idem:{ext}",
            title=title,
            content=content,
            mime_type="text/plain",
            external_id=ext,
            author="ops@anom.test",
            event_date=event_date,
            project_id=project_id,
            visibility=visibility,
            allowed_user_ids=allowed_user_ids,
            allowed_roles=allowed_roles,
            hinted_type=hinted_type,
        )
        doc_id = res.document.id
        db.commit()
        drain_pending_jobs(db, settings=cfg, limit=10)
    return doc_id


@pytest.mark.skipif(
    not (DEFAULT_ANOMALY_MODEL_DIR / DEFAULT_ANOMALY_MODEL_FILENAME).is_file(),
    reason="Supplied isolation_forest_pipeline.joblib not provisioned locally; run scripts/provision_anomaly_model.py.",
)
def test_end_to_end_ingestion_to_isolation_forest_persistence_dashboard_acl_and_rls() -> None:
    cfg = _cfg()
    org_a = _create_tenant_fixture(cfg, org_name=f"IForest Org A {uuid4().hex[:6]}", project_name="Project Aurora")
    org_b = _create_tenant_fixture(cfg, org_name=f"IForest Org B {uuid4().hex[:6]}", project_name="Project Borealis")

    base_now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)

    # 1. Seed two prior 30-day windows in Org A (1 resolved incident each -> previous_incident_average == 1.0)
    for days_ago in (75, 45):
        _enqueue_and_process(
            cfg,
            org_id=org_a["org_id"],
            project_id=org_a["project_id"],
            source_id=org_a["source_id"],
            title=f"Aurora Historical Incident -{days_ago}d",
            content="Incident report: minor PostgreSQL connection pool alert, resolved quickly after restart.",
            event_date=base_now - timedelta(days=days_ago),
        )

    # 2. Ingest 6 unresolved repeated connection-pool incidents inside current 30-day window
    #    Make the final incident RESTRICTED to admin only so we verify ACL filtering on related_documents!
    current_doc_ids: list[UUID] = []
    restricted_doc_id: UUID | None = None
    for idx, days_ago in enumerate((12, 10, 8, 6, 4, 1)):
        is_restricted = idx == 5
        doc_id = _enqueue_and_process(
            cfg,
            org_id=org_a["org_id"],
            project_id=org_a["project_id"],
            source_id=org_a["source_id"],
            title=(
                "Aurora Restricted Incident Addendum"
                if is_restricted
                else f"Aurora Pool Exhaustion Incident #{idx + 1}"
            ),
            content=(
                "Incident report: PostgreSQL connection pool exhaustion and SQLAlchemy QueuePool timeout "
                "causing HTTP 503 failures during rollout. Currently unresolved and under investigation."
            ),
            event_date=base_now - timedelta(days=days_ago),
            visibility="restricted" if is_restricted else "organization",
            allowed_user_ids=[org_a["admin_id"]] if is_restricted else None,
            allowed_roles=["admin"] if is_restricted else None,
        )
        current_doc_ids.append(doc_id)
        if is_restricted:
            restricted_doc_id = doc_id

    assert restricted_doc_id is not None

    # 3. Verify persisted AnomalyEvent uses the real supplied Isolation Forest model
    with session_scope(cfg) as db:
        set_tenant_context(db, org_a["org_id"])
        latest = db.scalar(
            select(AnomalyEvent)
            .where(
                AnomalyEvent.organization_id == org_a["org_id"],
                AnomalyEvent.project_id == org_a["project_id"],
            )
            .order_by(AnomalyEvent.created_at.desc())
            .limit(1)
        )
        assert latest is not None
        assert latest.method == "isolation_forest_primary"
        assert latest.model_version == "echo-isolation-forest-synthetic-v1.0.0"
        assert latest.severity in {"medium", "high"}
        snap = latest.feature_snapshot
        assert snap["is_anomaly"] is True
        assert snap["primary_predictor"] == "isolation_forest"
        assert snap["model_status"] == "loaded"
        assert snap["calibrated_percentile"] >= 0.97
        assert snap["raw_anomaly_score"] >= snap["raw_threshold"]
        assert snap["input_features"]["incident_count"] == 6.0
        assert snap["input_features"]["previous_incident_average"] == 1.0
        assert snap["rules_baseline"]["model_version"] == "rules-baseline-v1.1"
        assert str(restricted_doc_id) in snap["related_document_ids"]

        # 4. Duplicate event window handling: re-evaluating the identical window updates in place (no duplicates!)
        win_start = snap["window_start"]
        win_end = snap["window_end"]
        before_window_count = int(
            db.scalar(
                select(func.count(AnomalyEvent.id)).where(
                    AnomalyEvent.organization_id == org_a["org_id"],
                    AnomalyEvent.project_id == org_a["project_id"],
                    AnomalyEvent.feature_snapshot["window_start"].astext == win_start,
                    AnomalyEvent.feature_snapshot["window_end"].astext == win_end,
                )
            )
            or 0
        )
        assert before_window_count == 1
        updated = _update_project_anomaly(
            db,
            organization_id=org_a["org_id"],
            project_id=org_a["project_id"],
            settings=cfg,
        )
        assert updated is not None and updated.id == latest.id
        after_window_count = int(
            db.scalar(
                select(func.count(AnomalyEvent.id)).where(
                    AnomalyEvent.organization_id == org_a["org_id"],
                    AnomalyEvent.project_id == org_a["project_id"],
                    AnomalyEvent.feature_snapshot["window_start"].astext == win_start,
                    AnomalyEvent.feature_snapshot["window_end"].astext == win_end,
                )
            )
            or 0
        )
        assert after_window_count == 1

    # 5. Verify Dashboard API response, ACL filtering on related_documents, and strict tenant isolation
    app = create_app(cfg)

    def _login(client: TestClient, email: str) -> str:
        r = client.post("/api/v1/auth/login", json={"email": email, "password": "test-pass-123"})
        assert r.status_code == 200, r.text
        return r.json()["data"]["access_token"]

    with TestClient(app) as client:
        admin_a_token = _login(client, str(org_a["admin_email"]))
        viewer_a_token = _login(client, str(org_a["viewer_email"]))
        admin_b_token = _login(client, str(org_b["admin_email"]))
        # Admin A sees Isolation Forest prediction + restricted related source document
        resp_admin = client.get(
            f"/api/v1/dashboard/summary?project_id={org_a['project_id']}",
            headers={"Authorization": f"Bearer {admin_a_token}"},
        )
        assert resp_admin.status_code == 200
        body_admin = resp_admin.json()
        assert body_admin["success"] is True
        anomalies = body_admin["data"]["anomalies"]
        assert len(anomalies) >= 1
        top = anomalies[0]
        assert top["project"] == "Project Aurora"
        assert top["is_anomaly"] is True
        assert top["primary_predictor"] == "isolation_forest"
        assert top["method"] == "isolation_forest_primary"
        assert top["model_version"] == "echo-isolation-forest-synthetic-v1.0.0"
        assert top["calibrated_percentile"] >= 0.97
        assert top["percentile_threshold"] == 0.97
        assert top["raw_threshold"] is not None
        assert top["feature_window"] == "30d"
        assert top["rules_baseline"]["model_version"] == "rules-baseline-v1.1"
        assert top["requires_human_review"] is True
        assert top["review_status"] == "pending_review"
        assert "not a probability" in top["score_note"].lower()
        assert "isolation_forest_threshold_exceeded" in top["reason_codes"]

        admin_rel_ids = {d["document_id"] for d in top["related_documents"]}
        assert str(restricted_doc_id) in admin_rel_ids
        assert len(admin_rel_ids) == 6

        # Never expose model binaries/paths or raw embeddings in API responses
        serialized = resp_admin.text.lower()
        assert ".joblib" not in serialized
        assert "embedding" not in str(top).lower()

        # Viewer A receives the anomaly signal, but restricted document is strictly filtered out by SQL ACL!
        resp_viewer = client.get(
            f"/api/v1/dashboard/summary?project_id={org_a['project_id']}",
            headers={"Authorization": f"Bearer {viewer_a_token}"},
        )
        assert resp_viewer.status_code == 200
        viewer_top = resp_viewer.json()["data"]["anomalies"][0]
        viewer_rel_ids = {d["document_id"] for d in viewer_top["related_documents"]}
        assert str(restricted_doc_id) not in viewer_rel_ids
        assert len(viewer_rel_ids) == 5

        # Tenant B (separate org) MUST see zero Org A anomaly events (SQL + PostgreSQL RLS)
        resp_b = client.get(
            "/api/v1/dashboard/summary",
            headers={"Authorization": f"Bearer {admin_b_token}"},
        )
        assert resp_b.status_code == 200
        b_anomalies = resp_b.json()["data"]["anomalies"]
        assert all(a["project_id"] != str(org_a["project_id"]) for a in b_anomalies)
        assert b_anomalies == []

    # Direct fail-closed PostgreSQL RLS verification on anomaly_events under non-superuser role
    with session_scope(cfg) as db:
        role_exists = db.execute(text("SELECT 1 FROM pg_roles WHERE rolname = 'echo_rls_app'")).scalar()
        if not role_exists:
            db.execute(text("CREATE ROLE echo_rls_app LOGIN PASSWORD 'echo_rls_test_pw_local' NOSUPERUSER NOBYPASSRLS"))
        db.execute(text("GRANT USAGE ON SCHEMA public TO echo_rls_app"))
        db.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO echo_rls_app"))
        db.execute(text("SET LOCAL ROLE echo_rls_app"))
        # 1. Missing tenant context fails closed
        no_ctx_rows = db.scalars(select(AnomalyEvent).where(AnomalyEvent.project_id == org_a["project_id"])).all()
        assert no_ctx_rows == []
        # 2. Org B tenant context sees zero Org A rows
        set_tenant_context(db, org_b["org_id"])
        leaked = db.scalars(select(AnomalyEvent).where(AnomalyEvent.project_id == org_a["project_id"])).all()
        assert leaked == []
        # 3. Org A tenant context sees its own persisted Isolation Forest events
        set_tenant_context(db, org_a["org_id"])
        own_rows = db.scalars(select(AnomalyEvent).where(AnomalyEvent.project_id == org_a["project_id"])).all()
        assert len(own_rows) >= 1


def test_backend_persists_explicit_fallback_when_model_artifact_unavailable(tmp_path: Path) -> None:
    missing_model = tmp_path / "missing" / "isolation_forest_pipeline.joblib"
    cfg = _cfg(anomaly_model_path=str(missing_model))
    tenant = _create_tenant_fixture(cfg, org_name=f"Fallback Org {uuid4().hex[:6]}", project_name="Project Fallback")

    base_now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    _enqueue_and_process(
        cfg,
        org_id=tenant["org_id"],
        project_id=tenant["project_id"],
        source_id=tenant["source_id"],
        title="Fallback Historical Incident",
        content="Incident report: resolved database pool alert.",
        event_date=base_now - timedelta(days=50),
    )
    for idx, days_ago in enumerate((6, 4, 2, 1)):
        _enqueue_and_process(
            cfg,
            org_id=tenant["org_id"],
            project_id=tenant["project_id"],
            source_id=tenant["source_id"],
            title=f"Fallback Current Incident #{idx + 1}",
            content="Incident report: PostgreSQL connection pool exhaustion unresolved.",
            event_date=base_now - timedelta(days=days_ago),
        )

    app = create_app(cfg)
    with TestClient(app) as client:
        r_login = client.post(
            "/api/v1/auth/login",
            json={"email": str(tenant["admin_email"]), "password": "test-pass-123"},
        )
        assert r_login.status_code == 200, r_login.text
        token = r_login.json()["data"]["access_token"]
        resp = client.get(
            f"/api/v1/dashboard/summary?project_id={tenant['project_id']}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200
        anomalies = resp.json()["data"]["anomalies"]
        assert len(anomalies) >= 1
        top = anomalies[0]
        assert top["method"] == "rules_baseline_fallback"
        assert top["primary_predictor"] == "rules_baseline"
        assert top["model_status"] == "unavailable"
        assert top["model_version"] == "rules-baseline-v1.1"
        assert top["calibrated_percentile"] is None
        assert top["model_unavailable_reason"] and "AnomalyModelNotFoundError" in top["model_unavailable_reason"]
        # Ensure host temporary directory path is not leaked to API clients
        assert str(tmp_path) not in top["model_unavailable_reason"]
