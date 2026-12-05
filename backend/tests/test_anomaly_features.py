"""Comprehensive tests for Priority 4: windowed anomaly feature engineering & rules baseline.

Covers: sparse history (insufficient_history), zero incidents, single incident (no false repeat
from discovery candidates), repeated same issue, unrelated incidents, prior-period baseline,
multi-chunk deduplication, unresolved backlog, and decision reversals.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from ai_engine.anomaly import (
    RULES_VERSION,
    build_incident_signature,
    compute_repeated_issue_ratio,
)
from ai_engine.schemas.contracts import AnomalyFeatures, AnomalyInput

from ai_engine import detect_anomaly
from backend.app.config import Settings
from backend.app.database.models import (
    EntityRecord,
    KnowledgeEntity,
    KnowledgeUnit,
    Organization,
    Project,
    Relationship,
    SourceDocument,
)
from backend.app.database.session import session_scope, set_tenant_context
from backend.app.integrations.connectors import ensure_default_sources
from backend.app.workers.processor import derive_project_anomaly_features


def _cfg() -> Settings:
    return Settings(job_worker_enabled=False, embedding_provider="hash", llm_provider="mock")


def _new_org_and_project(db) -> tuple[UUID, UUID, UUID]:
    org = Organization(name=f"Anom Test Org {uuid4().hex[:6]}")
    db.add(org)
    db.flush()
    set_tenant_context(db, org.id)
    proj = Project(organization_id=org.id, name=f"Proj {uuid4().hex[:6]}", status="active")
    db.add(proj)
    db.flush()
    sources = ensure_default_sources(db, org.id)
    return org.id, proj.id, sources["manual"].id


def _add_unit(
    db,
    *,
    org_id: UUID,
    proj_id: UUID,
    source_id: UUID,
    title: str,
    content: str,
    event_date: datetime,
    knowledge_type: str = "incident",
    outcome: str = "unresolved",
    entities: list[tuple[str, str]] | None = None,
    chunks: int = 1,
) -> list[KnowledgeUnit]:
    doc = SourceDocument(
        organization_id=org_id,
        source_id=source_id,
        project_id=proj_id,
        title=title,
        content_hash=uuid4().hex,
        raw_text=content,
        event_date=event_date,
        processing_status="completed",
    )
    db.add(doc)
    db.flush()

    created: list[KnowledgeUnit] = []
    for idx in range(chunks):
        ku = KnowledgeUnit(
            organization_id=org_id,
            document_id=doc.id,
            project_id=proj_id,
            knowledge_type=knowledge_type,
            content=f"{content} (chunk {idx})",
            chunk_index=idx,
            embedding_model="hash-test-encoder",
            embedding_revision="hash-test-encoder@1",
            content_hash=doc.content_hash,
            event_date=event_date,
            status="current",
            outcome=outcome,
        )
        db.add(ku)
        db.flush()
        created.append(ku)

        for etype, norm in entities or []:
            er = db.query(EntityRecord).filter_by(organization_id=org_id, entity_type=etype, normalized_name=norm).first()
            if er is None:
                er = EntityRecord(organization_id=org_id, name=norm, normalized_name=norm, entity_type=etype)
                db.add(er)
                db.flush()
            db.add(KnowledgeEntity(knowledge_id=ku.id, entity_id=er.id, extraction_confidence=0.9))
    db.flush()
    return created


def test_detector_sparse_history_does_not_fabricate_baseline_or_spike() -> None:
    res = detect_anomaly(
        AnomalyInput(
            organization_id=uuid4(),
            project_id=uuid4(),
            window_days=30,
            features=AnomalyFeatures(
                incident_count=5,
                previous_incident_average=None,
                prior_windows_observed=0,
                repeated_issue_ratio=0.0,
                unresolved_incidents=0,
                decision_reversal_count=0,
            ),
        )
    )
    assert res.baseline_status == "insufficient_history"
    assert "incident_frequency_spike" not in res.reason_codes
    assert res.model_version == RULES_VERSION
    assert res.method == "rules_baseline"
    assert res.is_anomaly is False


def test_deterministic_repeat_signatures_same_vs_unrelated() -> None:
    same = [
        build_incident_signature(["concept:database connection pool", "technology:postgresql"], "pool exhausted"),
        build_incident_signature(["concept:database connection pool", "technology:sqlalchemy"], "queuepool timeout"),
        build_incident_signature(["concept:frontend rendering", "technology:react"], "safari flicker"),
    ]
    assert compute_repeated_issue_ratio(same) == round(2 / 3, 4)

    unrelated = [
        build_incident_signature(["concept:frontend rendering", "technology:react"], "safari chart layout shift"),
        build_incident_signature(["technology:nginx"], "tls certificate renewal warning on edge proxy"),
        build_incident_signature([], "invoice pdf formatting alignment mismatch in footer"),
    ]
    assert compute_repeated_issue_ratio(unrelated) == 0.0
    assert compute_repeated_issue_ratio([same[0]]) == 0.0
    assert compute_repeated_issue_ratio([]) == 0.0


def test_db_no_incidents_and_single_incident_sparse_history() -> None:
    cfg = _cfg()
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    with session_scope(cfg) as db:
        org_id, proj_id, src_id = _new_org_and_project(db)

        # 1. No incidents at all
        f0, m0 = derive_project_anomaly_features(db, organization_id=org_id, project_id=proj_id, reference_date=now)
        assert f0.incident_count == 0.0
        assert f0.previous_incident_average is None
        assert m0["baseline_status"] == "insufficient_history"
        r0 = detect_anomaly(AnomalyInput(organization_id=org_id, project_id=proj_id, features=f0))
        assert r0.anomaly_score == 0.0 and r0.is_anomaly is False

        # 2. One multi-chunk incident (3 chunks -> still 1 incident, repeat ratio 0.0, no fake baseline!)
        _add_unit(
            db,
            org_id=org_id,
            proj_id=proj_id,
            source_id=src_id,
            title="Single Multi-Chunk Pool Incident",
            content="PostgreSQL connection pool exhausted during rollout.",
            event_date=now - timedelta(days=2),
            outcome="unresolved",
            entities=[("concept", "database connection pool"), ("technology", "postgresql")],
            chunks=3,
        )
        f1, m1 = derive_project_anomaly_features(db, organization_id=org_id, project_id=proj_id, reference_date=now)
        assert f1.incident_count == 1.0  # NOT 3!
        assert f1.unresolved_incidents == 1.0
        assert f1.repeated_issue_ratio == 0.0
        assert f1.previous_incident_average is None
        assert m1["baseline_status"] == "insufficient_history"


def test_db_repeated_same_issue_vs_unrelated_incidents_in_window() -> None:
    cfg = _cfg()
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    with session_scope(cfg) as db:
        # Project with 3 repeated connection-pool incidents
        org_a, proj_a, src_a = _new_org_and_project(db)
        for day in (1, 5, 10):
            _add_unit(
                db,
                org_id=org_a,
                proj_id=proj_a,
                source_id=src_a,
                title=f"Pool failure #{day}",
                content="PostgreSQL connection pool saturation caused 503 timeouts.",
                event_date=now - timedelta(days=day),
                outcome="unresolved",
                entities=[("concept", "database connection pool"), ("technology", "postgresql")],
            )
        fa, _ = derive_project_anomaly_features(db, organization_id=org_a, project_id=proj_a, reference_date=now)
        assert fa.incident_count == 3.0
        assert fa.repeated_issue_ratio == 1.0
        assert fa.unresolved_incidents == 3.0
        ra = detect_anomaly(AnomalyInput(organization_id=org_a, project_id=proj_a, features=fa))
        assert "high_repeated_issue_ratio" in ra.reason_codes
        assert "elevated_unresolved_ratio" in ra.reason_codes

        # Project with 3 unrelated incidents -> repeated_issue_ratio == 0.0!
        org_b, proj_b, src_b = _new_org_and_project(db)
        _add_unit(
            db,
            org_id=org_b,
            proj_id=proj_b,
            source_id=src_b,
            title="Safari chart bug",
            content="Safari SVG flickering on quarterly dashboard.",
            event_date=now - timedelta(days=2),
            outcome="resolved",
            entities=[("concept", "frontend rendering"), ("technology", "react")],
        )
        _add_unit(
            db,
            org_id=org_b,
            proj_id=proj_b,
            source_id=src_b,
            title="TLS cert expiry",
            content="Edge proxy certificate renewal notification.",
            event_date=now - timedelta(days=6),
            outcome="resolved",
            entities=[("technology", "nginx")],
        )
        _add_unit(
            db,
            org_id=org_b,
            proj_id=proj_b,
            source_id=src_b,
            title="Billing CSV export encoding",
            content="UTF-8 BOM missing in finance spreadsheet download.",
            event_date=now - timedelta(days=9),
            outcome="resolved",
            entities=[],
        )
        fb, _ = derive_project_anomaly_features(db, organization_id=org_b, project_id=proj_b, reference_date=now)
        assert fb.incident_count == 3.0
        assert fb.repeated_issue_ratio == 0.0
        assert fb.unresolved_incidents == 0.0
        rb = detect_anomaly(AnomalyInput(organization_id=org_b, project_id=proj_b, features=fb))
        assert "high_repeated_issue_ratio" not in rb.reason_codes


def test_db_previous_period_baseline_unresolved_backlog_and_decision_reversals() -> None:
    cfg = _cfg()
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    with session_scope(cfg) as db:
        org_id, proj_id, src_id = _new_org_and_project(db)

        # Two prior 30-day windows: 1 incident in window -1 (45d ago), 1 incident in window -2 (75d ago) -> avg = 1.0
        _add_unit(
            db,
            org_id=org_id,
            proj_id=proj_id,
            source_id=src_id,
            title="Historical incident -45d",
            content="Minor timeout resolved quickly.",
            event_date=now - timedelta(days=45),
            outcome="resolved",
        )
        _add_unit(
            db,
            org_id=org_id,
            proj_id=proj_id,
            source_id=src_id,
            title="Historical incident -75d",
            content="Minor retry alert resolved.",
            event_date=now - timedelta(days=75),
            outcome="resolved",
        )

        # Current 30-day window: 5 incidents (4 unresolved, all connection pool) -> spike 5/1 = 5.0!
        for d in (1, 3, 6, 9, 12):
            _add_unit(
                db,
                org_id=org_id,
                proj_id=proj_id,
                source_id=src_id,
                title=f"Current incident -{d}d",
                content="PostgreSQL connection pool exhaustion during deploy.",
                event_date=now - timedelta(days=d),
                outcome="resolved" if d == 12 else "unresolved",
                entities=[("concept", "database connection pool"), ("technology", "postgresql")],
            )

        # Decision reversals inside current window (2 supersedes/contradicts edges)
        d1 = _add_unit(
            db,
            org_id=org_id,
            proj_id=proj_id,
            source_id=src_id,
            title="Decision v1",
            content="Use pool size 20",
            event_date=now - timedelta(days=20),
            knowledge_type="decision",
            outcome="unknown",
        )[0]
        d2 = _add_unit(
            db,
            org_id=org_id,
            proj_id=proj_id,
            source_id=src_id,
            title="Decision v2",
            content="Supersedes v1: cap pool size at 5",
            event_date=now - timedelta(days=10),
            knowledge_type="decision",
            outcome="unknown",
        )[0]
        d3 = _add_unit(
            db,
            org_id=org_id,
            proj_id=proj_id,
            source_id=src_id,
            title="Decision v3",
            content="Bypass PgBouncer and increase pool size to 40",
            event_date=now - timedelta(days=4),
            knowledge_type="decision",
            outcome="unknown",
        )[0]
        db.add(
            Relationship(
                organization_id=org_id,
                source_knowledge_id=d2.id,
                target_knowledge_id=d1.id,
                relationship_type="supersedes",
                confidence=0.9,
            )
        )
        db.add(
            Relationship(
                organization_id=org_id,
                source_knowledge_id=d3.id,
                target_knowledge_id=d2.id,
                relationship_type="contradicts",
                confidence=0.85,
                requires_human_review=True,
            )
        )
        db.flush()

        features, meta = derive_project_anomaly_features(
            db, organization_id=org_id, project_id=proj_id, window_days=30, reference_date=now
        )
        assert features.incident_count == 5.0
        assert features.prior_windows_observed == 2
        assert features.previous_incident_average == 1.0
        assert features.unresolved_incidents == 4.0
        assert features.repeated_issue_ratio == 1.0
        assert features.decision_reversal_count == 2.0
        assert meta["baseline_status"] == "sufficient_history"

        res = detect_anomaly(AnomalyInput(organization_id=org_id, project_id=proj_id, features=features))
        assert res.is_anomaly is True
        assert res.severity == "high"
        assert res.baseline_status == "sufficient_history"
        assert "incident_frequency_spike" in res.reason_codes
        assert "high_repeated_issue_ratio" in res.reason_codes
        assert "high_unresolved_incident_backlog" in res.reason_codes
        assert "repeated_decision_reversals" in res.reason_codes
