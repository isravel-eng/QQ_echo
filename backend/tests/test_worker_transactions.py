"""Fault-injection and crash-recovery tests for worker transaction atomicity (Priority 2)."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from backend.app.config import Settings
from backend.app.database.models import (
    AnomalyEvent,
    Decision,
    DiscoveryCandidateRecord,
    DiscoveryRun,
    Event,
    IngestionJob,
    KnowledgeEntity,
    KnowledgeUnit,
    Relationship,
    SourceDocument,
)
from backend.app.database.session import session_scope, set_tenant_context
from backend.app.integrations.connectors import ensure_default_sources
from backend.app.workers import (
    PostgresJobDispatcher,
    claim_next_job,
    drain_pending_jobs,
    process_job,
    recover_interrupted_jobs,
)
from backend.app.workers import processor as processor_mod
from backend.scripts.seed_demo import DEMO_ORG_ID, seed_demo

ATLAS_PROJECT_ID = UUID("22222222-2222-4222-8222-222222222202")


def _cfg() -> Settings:
    return Settings(
        job_worker_enabled=False,
        embedding_provider="fastembed",
        llm_provider="mock",
    )


@pytest.fixture(scope="module")
def seeded_db():
    cfg = _cfg()
    with session_scope(cfg) as db:
        seed_demo(db, settings=cfg)
    return cfg


def _enqueue_synthetic(
    cfg: Settings,
    *,
    title: str,
    content: str,
    hinted_type: str = "incident",
    max_attempts: int = 3,
) -> tuple[UUID, UUID]:
    dispatcher = PostgresJobDispatcher()
    with session_scope(cfg) as db:
        set_tenant_context(db, DEMO_ORG_ID)
        sources = ensure_default_sources(db, DEMO_ORG_ID)
        ext = f"fault-test-{uuid4().hex[:10]}"
        res = dispatcher.enqueue_document(
            db,
            organization_id=DEMO_ORG_ID,
            source_id=sources["webhook"].id,
            idempotency_key=f"idem:{ext}",
            title=title,
            content=content,
            mime_type="text/plain",
            external_id=ext,
            author="arjun.das@echo.demo",
            event_date=datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc),
            project_id=ATLAS_PROJECT_ID,
            hinted_type=hinted_type,
            max_attempts=max_attempts,
        )
        return res.job.id, res.document.id


def _count_doc_artifacts(cfg: Settings, doc_id: UUID) -> dict[str, int]:
    with session_scope(cfg) as db:
        set_tenant_context(db, DEMO_ORG_ID)
        ku_ids = db.scalars(
            select(KnowledgeUnit.id).where(
                KnowledgeUnit.organization_id == DEMO_ORG_ID,
                KnowledgeUnit.document_id == doc_id,
            )
        ).all()
        ke_count = (
            int(db.scalar(select(func.count(KnowledgeEntity.id)).where(KnowledgeEntity.knowledge_id.in_(ku_ids))) or 0)
            if ku_ids
            else 0
        )
        rel_count = (
            int(
                db.scalar(
                    select(func.count(Relationship.id)).where(
                        Relationship.organization_id == DEMO_ORG_ID,
                        (Relationship.source_knowledge_id.in_(ku_ids))
                        | (Relationship.target_knowledge_id.in_(ku_ids)),
                    )
                )
                or 0
            )
            if ku_ids
            else 0
        )
        dec_count = (
            int(
                db.scalar(
                    select(func.count(Decision.id)).where(
                        Decision.organization_id == DEMO_ORG_ID,
                        Decision.knowledge_id.in_(ku_ids),
                    )
                )
                or 0
            )
            if ku_ids
            else 0
        )
        ev_count = int(
            db.scalar(
                select(func.count(Event.id)).where(
                    Event.organization_id == DEMO_ORG_ID,
                    Event.document_id == doc_id,
                )
            )
            or 0
        )
        run_count = (
            int(
                db.scalar(
                    select(func.count(DiscoveryRun.id)).where(
                        DiscoveryRun.organization_id == DEMO_ORG_ID,
                        DiscoveryRun.trigger_knowledge_id.in_(ku_ids),
                    )
                )
                or 0
            )
            if ku_ids
            else 0
        )
        cand_count = (
            int(
                db.scalar(
                    select(func.count(DiscoveryCandidateRecord.id)).where(
                        DiscoveryCandidateRecord.organization_id == DEMO_ORG_ID,
                        DiscoveryCandidateRecord.trigger_knowledge_id.in_(ku_ids),
                    )
                )
                or 0
            )
            if ku_ids
            else 0
        )
        return {
            "knowledge_units": len(ku_ids),
            "knowledge_entities": ke_count,
            "relationships": rel_count,
            "decisions": dec_count,
            "events": ev_count,
            "discovery_runs": run_count,
            "discovery_candidates": cand_count,
        }


def _run_one_attempt(cfg: Settings, job_id: UUID) -> tuple[str, int, str | None, datetime]:
    with session_scope(cfg) as db:
        job = claim_next_job(db)
        assert job is not None and job.id == job_id

    with session_scope(cfg) as db:
        set_tenant_context(db, DEMO_ORG_ID)
        claimed = db.scalar(
            select(IngestionJob).where(IngestionJob.id == job_id, IngestionJob.organization_id == DEMO_ORG_ID)
        )
        assert claimed is not None
        out = process_job(db, claimed, settings=cfg)
        return out.status, out.attempts, out.error, out.next_run_at


def _make_due_now(cfg: Settings, job_id: UUID) -> None:
    with session_scope(cfg) as db:
        set_tenant_context(db, DEMO_ORG_ID)
        job = db.scalar(
            select(IngestionJob).where(IngestionJob.id == job_id, IngestionJob.organization_id == DEMO_ORG_ID)
        )
        assert job is not None
        job.next_run_at = datetime.now(timezone.utc)


def test_fault_after_knowledge_unit_insertion_rolls_back_and_retry_completes_fully(seeded_db, monkeypatch) -> None:
    """Inject failure right after KnowledgeUnit/Event insertion (entering discovery).

    Verifies zero partial rows survive, job is queued with backoff & attempts=1, and a clean
    retry produces one complete set of KnowledgeUnit + Event + Discovery rows.
    """
    cfg = seeded_db
    job_id, doc_id = _enqueue_synthetic(
        cfg,
        title=f"Atlas Connection Pool Rollout Fault Test {uuid4().hex[:6]}",
        content=(
            "Project Atlas deployment failed with PostgreSQL connection pool exhaustion and SQLAlchemy "
            "QueuePool limit timeouts waiting to acquire a database connection. Currently investigating."
        ),
        hinted_type="incident",
    )

    real_run_evo_disc = processor_mod._run_evolution_and_discovery

    def _boom_after_ku(*args, **kwargs):
        # Confirm KnowledgeUnit was flushed inside SAVEPOINT before raising!
        db = args[0]
        flushed = db.scalar(
            select(func.count(KnowledgeUnit.id)).where(
                KnowledgeUnit.organization_id == DEMO_ORG_ID,
                KnowledgeUnit.document_id == doc_id,
            )
        )
        assert flushed >= 1
        raise RuntimeError("Simulated crash right after KnowledgeUnit insertion")

    monkeypatch.setattr(processor_mod, "_run_evolution_and_discovery", _boom_after_ku)
    status, attempts, err_msg, next_run = _run_one_attempt(cfg, job_id)
    assert status == "queued"
    assert attempts == 1
    assert err_msg and "Simulated crash right after KnowledgeUnit insertion" in err_msg
    assert next_run > datetime.now(timezone.utc)

    # ZERO partial artifacts may survive after rollback!
    counts_after_fail = _count_doc_artifacts(cfg, doc_id)
    assert all(v == 0 for v in counts_after_fail.values()), counts_after_fail

    # Restore real function and retry -> must produce full KnowledgeUnit + Event + Orion discovery!
    monkeypatch.setattr(processor_mod, "_run_evolution_and_discovery", real_run_evo_disc)
    _make_due_now(cfg, job_id)
    status2, attempts2, err2, _ = _run_one_attempt(cfg, job_id)
    assert status2 == "completed"
    assert attempts2 == 2
    assert err2 is None

    counts_after_retry = _count_doc_artifacts(cfg, doc_id)
    assert counts_after_retry["knowledge_units"] == 1
    assert counts_after_retry["events"] == 1
    assert counts_after_retry["discovery_runs"] == 1
    assert counts_after_retry["discovery_candidates"] >= 1


def test_fault_during_discovery_persistence_rolls_back_all_side_effects(seeded_db, monkeypatch) -> None:
    """Inject failure mid-discovery AFTER KnowledgeUnit, Event, Decision, and Relationship writes."""
    cfg = seeded_db
    job_id, doc_id = _enqueue_synthetic(
        cfg,
        title=f"Decision ADR-099: Bypass PgBouncer Fault Test {uuid4().hex[:6]}",
        content=(
            "Decision: Project Atlas will bypass PgBouncer and connect directly to PostgreSQL with "
            "SQLAlchemy pool_size=45 during batch sync.\n"
            "Rationale: Synthetic fault-injection test for transactional rollback."
        ),
        hinted_type="decision",
    )

    real_discover = processor_mod.discover

    def _boom_during_discovery(*args, **kwargs):
        raise RuntimeError("Simulated discovery failure after Decision and Relationship writes")

    monkeypatch.setattr(processor_mod, "discover", _boom_during_discovery)
    status, attempts, err_msg, _ = _run_one_attempt(cfg, job_id)
    assert status == "queued"
    assert attempts == 1
    assert err_msg and "Simulated discovery failure" in err_msg

    # Verify KnowledgeUnit, Decision, Event, Relationship, DiscoveryRun, DiscoveryCandidate are ALL rolled back!
    counts_after_fail = _count_doc_artifacts(cfg, doc_id)
    assert all(v == 0 for v in counts_after_fail.values()), counts_after_fail

    # Clean retry succeeds completely with exactly 1 Decision + 1 KnowledgeUnit + 1 Event + discovery
    monkeypatch.setattr(processor_mod, "discover", real_discover)
    _make_due_now(cfg, job_id)
    status2, attempts2, err2, _ = _run_one_attempt(cfg, job_id)
    assert status2 == "completed"
    assert attempts2 == 2
    assert err2 is None

    counts_after_retry = _count_doc_artifacts(cfg, doc_id)
    assert counts_after_retry["knowledge_units"] == 1
    assert counts_after_retry["decisions"] == 1
    assert counts_after_retry["events"] == 1
    assert counts_after_retry["discovery_candidates"] >= 1


def test_fault_after_decision_event_in_anomaly_exhausts_max_attempts_cleanly(seeded_db, monkeypatch) -> None:
    """Inject failure inside _update_project_anomaly (after Decision/Event/Discovery writes).

    Verifies zero partial rows survive across retries and bounded max_attempts transitions both
    job and document to terminal `failed`.
    """
    cfg = seeded_db
    with session_scope(cfg) as db:
        set_tenant_context(db, DEMO_ORG_ID)
        anom_before = int(
            db.scalar(select(func.count(AnomalyEvent.id)).where(AnomalyEvent.organization_id == DEMO_ORG_ID)) or 0
        )

    job_id, doc_id = _enqueue_synthetic(
        cfg,
        title=f"Decision ADR-100: Anomaly Stage Crash {uuid4().hex[:6]}",
        content=(
            "Decision: Increase PostgreSQL SQLAlchemy pool_size to 30 for Atlas workers.\n"
            "Rationale: Testing terminal failure rollback after anomaly stage error."
        ),
        hinted_type="decision",
        max_attempts=2,
    )

    def _boom_anomaly(*args, **kwargs):
        raise RuntimeError("Simulated anomaly persistence error")

    monkeypatch.setattr(processor_mod, "_update_project_anomaly", _boom_anomaly)

    # Attempt 1 -> rolled back, re-queued
    st1, att1, _, _ = _run_one_attempt(cfg, job_id)
    assert st1 == "queued" and att1 == 1
    assert all(v == 0 for v in _count_doc_artifacts(cfg, doc_id).values())

    # Attempt 2 (reaches max_attempts=2) -> rolled back, terminal failed!
    _make_due_now(cfg, job_id)
    st2, att2, err2, _ = _run_one_attempt(cfg, job_id)
    assert st2 == "failed" and att2 == 2
    assert err2 and "Simulated anomaly persistence error" in err2
    assert all(v == 0 for v in _count_doc_artifacts(cfg, doc_id).values())

    with session_scope(cfg) as db:
        set_tenant_context(db, DEMO_ORG_ID)
        doc = db.scalar(select(SourceDocument).where(SourceDocument.id == doc_id))
        assert doc is not None and doc.processing_status == "failed"
        anom_after = int(
            db.scalar(select(func.count(AnomalyEvent.id)).where(AnomalyEvent.organization_id == DEMO_ORG_ID)) or 0
        )
        assert anom_after == anom_before


def test_worker_crash_during_processing_recovers_and_completes(seeded_db) -> None:
    """Simulate hard worker crash after durable claim commit, then recover & complete on restart."""
    cfg = seeded_db
    job_id, doc_id = _enqueue_synthetic(
        cfg,
        title=f"Atlas Crash Recovery Incident {uuid4().hex[:6]}",
        content="Project Atlas deployment hit PostgreSQL connection pool limit during rollout.",
        hinted_type="incident",
        max_attempts=3,
    )

    # Phase 1: worker claims job and commits (`status='processing'`, `attempts=1`), then crashes before process_job!
    with session_scope(cfg) as db:
        claimed = claim_next_job(db)
        assert claimed is not None and claimed.id == job_id
        assert claimed.status == "processing"
        assert claimed.attempts == 1

    # Verify zero partial outputs exist after crash
    assert all(v == 0 for v in _count_doc_artifacts(cfg, doc_id).values())

    # Phase 2: worker restarts -> recover_interrupted_jobs moves stranded job back to queued
    with session_scope(cfg) as db:
        recovered = recover_interrupted_jobs(db)
        assert recovered >= 1

    with session_scope(cfg) as db:
        set_tenant_context(db, DEMO_ORG_ID)
        requeued = db.scalar(select(IngestionJob).where(IngestionJob.id == job_id))
        assert requeued is not None
        assert requeued.status == "queued"
        assert requeued.attempts == 1

    # Phase 3: restarted worker drains queue and completes job cleanly
    with session_scope(cfg) as db:
        drain_pending_jobs(db, settings=cfg, limit=5)

    with session_scope(cfg) as db:
        set_tenant_context(db, DEMO_ORG_ID)
        done = db.scalar(select(IngestionJob).where(IngestionJob.id == job_id))
        assert done is not None
        assert done.status == "completed"
        assert done.attempts == 2

    counts = _count_doc_artifacts(cfg, doc_id)
    assert counts["knowledge_units"] == 1
    assert counts["events"] == 1
    assert counts["discovery_candidates"] >= 1
