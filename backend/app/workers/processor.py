"""Atomic job claiming (SELECT ... FOR UPDATE SKIP LOCKED) and end-to-end ingestion processor."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from uuid import UUID

from ai_engine.anomaly.features import build_incident_signature, compute_repeated_issue_ratio
from ai_engine.ingestion.entities import entity_key
from ai_engine.schemas.contracts import (
    AccessPermissions,
    AnomalyFeatures,
    AnomalyInput,
    KnowledgeCandidate,
    KnowledgeStatement,
    NormalizedDocument,
    PageText,
    SourceReference,
    TriggerKnowledge,
)
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ai_engine import (
    analyze_memory_evolution,
    detect_anomaly,
    discover,
    embed_texts,
    get_embedding_info,
    process_document,
)
from backend.app.config import Settings, get_settings
from backend.app.database.models import (
    AnomalyEvent,
    Decision,
    DiscoveryCandidateRecord,
    DiscoveryRun,
    EntityRecord,
    Event,
    IngestionJob,
    KnowledgeEntity,
    KnowledgeUnit,
    Organization,
    Project,
    Relationship,
    Source,
    SourceDocument,
    User,
)
from backend.app.database.session import set_tenant_context
from backend.app.security.acl import access_permissions_for_document
from backend.app.storage import get_storage_provider

logger = logging.getLogger("echo.worker")


def recover_interrupted_jobs(db: Session) -> int:
    """Resume any jobs stranded in `processing` after a process restart or Render spin-down.

    Iterates per organization and sets transaction-local tenant context so recovery remains
    compatible with fail-closed PostgreSQL Row-Level Security.
    """
    now = datetime.now(timezone.utc)
    org_ids = db.scalars(select(Organization.id).order_by(Organization.created_at.asc())).all()
    count = 0
    for org_id in org_ids:
        set_tenant_context(db, org_id)
        stranded = db.scalars(
            select(IngestionJob).where(
                IngestionJob.organization_id == org_id,
                IngestionJob.status == "processing",
            )
        ).all()
        for job in stranded:
            doc = (
                db.scalar(
                    select(SourceDocument).where(
                        SourceDocument.id == job.document_id,
                        SourceDocument.organization_id == org_id,
                    )
                )
                if job.document_id
                else None
            )
            if job.attempts >= job.max_attempts:
                job.status = "failed"
                job.error = (job.error or "Worker restarted before job finished") + " (max attempts reached)"
                if doc is not None:
                    doc.processing_status = "failed"
            else:
                job.status = "queued"
                job.next_run_at = now
                if doc is not None:
                    doc.processing_status = "queued"
            job.updated_at = now
            count += 1
    db.flush()
    return count


def claim_next_job(db: Session) -> IngestionJob | None:
    """Atomically claim one due queued job via SELECT ... FOR UPDATE SKIP LOCKED.

    Callers should commit immediately after claiming so `status='processing'` and `attempts += 1`
    are durably persisted before processing begins (enabling startup crash recovery).
    """
    now = datetime.now(timezone.utc)
    org_ids = db.scalars(select(Organization.id).order_by(Organization.created_at.asc())).all()
    for org_id in org_ids:
        set_tenant_context(db, org_id)
        job = db.scalar(
            select(IngestionJob)
            .where(
                IngestionJob.organization_id == org_id,
                IngestionJob.status == "queued",
                IngestionJob.next_run_at <= now,
            )
            .order_by(IngestionJob.created_at.asc())
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if job is not None:
            job.status = "processing"
            job.stage = "extraction"
            job.attempts += 1
            job.updated_at = now
            db.flush()
            return job
    return None


def _extract_decision_fields(title: str, text: str) -> tuple[str, str]:
    stmt_m = re.search(r"Decision:\s*(.+?)(?:\n|Rationale:|$)", text, flags=re.I | re.S)
    rat_m = re.search(r"Rationale:\s*(.+?)(?:\n\n|$)", text, flags=re.I | re.S)
    statement = stmt_m.group(1).strip() if stmt_m else text.strip()[:400]
    rationale = rat_m.group(1).strip() if rat_m else ""
    return statement, rationale


def _persist_document_pipeline(
    db: Session,
    *,
    job: IngestionJob,
    cfg: Settings,
    stage_tracker: list[str],
) -> None:
    """Execute all per-attempt writes inside a SAVEPOINT so any failure rolls back completely."""
    engine_cfg = cfg.to_engine_settings()
    now = datetime.now(timezone.utc)

    def _set_stage(stage: str) -> None:
        stage_tracker[0] = stage
        job.stage = stage

    if job.document_id is None:
        raise ValueError("Ingestion job has no associated document_id.")
    doc = db.scalar(
        select(SourceDocument).where(
            SourceDocument.id == job.document_id,
            SourceDocument.organization_id == job.organization_id,
        )
    )
    if doc is None:
        raise ValueError(f"SourceDocument {job.document_id} not found.")
    source = db.scalar(
        select(Source).where(
            Source.id == doc.source_id,
            Source.organization_id == doc.organization_id,
        )
    )
    source_type = source.source_type if source else "manual"

    # Stage 1: idempotency guard — ONLY short-circuit if the document genuinely completed a full
    # prior atomic transaction (checked BEFORE mutating doc.processing_status).
    _set_stage("deduplication")
    if doc.processing_status == "completed":
        existing_ku = db.scalar(
            select(KnowledgeUnit.id).where(
                KnowledgeUnit.document_id == doc.id,
                KnowledgeUnit.organization_id == doc.organization_id,
            )
        )
        existing_ev = db.scalar(
            select(Event.id).where(
                Event.document_id == doc.id,
                Event.organization_id == doc.organization_id,
            )
        )
        if existing_ku is not None and existing_ev is not None:
            job.status = "completed"
            _set_stage("completed")
            job.error = None
            job.updated_at = datetime.now(timezone.utc)
            db.flush()
            return

    # Stage 2: extraction (if bytes stored in BYTEA and raw_text empty)
    _set_stage("extraction")
    doc.processing_status = "processing"
    db.flush()

    raw_text = doc.raw_text or ""
    pages_list = [PageText(**p) for p in (doc.pages_json or []) if isinstance(p, dict) and "text" in p]
    if not raw_text and not pages_list and doc.storage_uri:
        from ai_engine.ingestion.extract import extract_text

        blob_bytes = get_storage_provider(cfg).get(db, organization_id=doc.organization_id, document_id=doc.id)
        if blob_bytes is not None:
            fname = str(doc.metadata_json.get("filename") or doc.title)
            extracted = extract_text(blob_bytes, filename=fname, mime_type=doc.mime_type)
            raw_text = extracted.text
            pages_list = extracted.pages
            doc.raw_text = raw_text
            doc.pages_json = [{"page": p.page, "text": p.text} for p in pages_list]

    # Stage 3 & 4: classification, entity extraction, chunking (pure AI module call)
    _set_stage("classification")
    hinted = (job.payload_json or {}).get("hinted_type")
    nd = NormalizedDocument(
        document_id=doc.id,
        organization_id=doc.organization_id,
        source_type=source_type,
        title=doc.title,
        content=raw_text,
        project_id=doc.project_id,
        event_date=doc.event_date,
        metadata={"author": doc.author, "source_url": doc.source_url, "mime_type": doc.mime_type},
        pages=pages_list or None,
        hinted_type=hinted,
    )
    analysis = process_document(nd, settings=engine_cfg)
    doc.raw_text = analysis.normalized_text or doc.raw_text
    if analysis.pages:
        doc.pages_json = [{"page": p.page, "text": p.text} for p in analysis.pages]
    doc.content_hash = analysis.content_hash
    doc.metadata_json = {
        **(doc.metadata_json or {}),
        "classification": analysis.classification.model_dump(),
        "needs_review": analysis.needs_review,
        "warnings": analysis.warnings,
        "summary": analysis.summary.model_dump() if analysis.summary else None,
    }

    if not analysis.chunks:
        doc.processing_status = "completed"
        job.status = "skipped"
        _set_stage("completed")
        job.error = "; ".join(analysis.warnings) if analysis.warnings else "No extractable text"
        job.updated_at = datetime.now(timezone.utc)
        db.flush()
        return

    # Stage 5: embedding (batched 384-d FastEmbed ONNX / cached)
    _set_stage("embedding")
    db.flush()
    emb_info = get_embedding_info(engine_cfg)
    chunk_texts = [f"{doc.title}\n{ch.content}" for ch in analysis.chunks]
    vectors = embed_texts(chunk_texts, settings=engine_cfg)

    # If this document supersedes an older version of the same source item, link prior chunk 0.
    prior_doc_chunk0_id: UUID | None = None
    if doc.supersedes_document_id is not None:
        prior_ku = db.scalar(
            select(KnowledgeUnit).where(
                KnowledgeUnit.organization_id == doc.organization_id,
                KnowledgeUnit.document_id == doc.supersedes_document_id,
                KnowledgeUnit.chunk_index == 0,
            )
        )
        if prior_ku is not None:
            prior_doc_chunk0_id = prior_ku.id
            prior_ku.status = "superseded"
            prior_ku.valid_to = doc.event_date or now

    # Stage 6: storage (persist knowledge units, entities, events, decisions)
    _set_stage("storage")
    entity_records: list[EntityRecord] = []
    entity_keys: list[str] = []
    for ent in analysis.entities:
        norm = (ent.normalized_value or ent.name).lower()[:250]
        entity_keys.append(entity_key(ent))
        rec = db.scalar(
            select(EntityRecord).where(
                EntityRecord.organization_id == doc.organization_id,
                EntityRecord.entity_type == ent.type,
                EntityRecord.normalized_name == norm,
            )
        )
        if rec is None:
            rec = EntityRecord(
                organization_id=doc.organization_id,
                name=ent.name[:250],
                normalized_name=norm,
                entity_type=ent.type,
            )
            db.add(rec)
            db.flush()
        entity_records.append(rec)

    created_units: list[KnowledgeUnit] = []
    for ch, vec in zip(analysis.chunks, vectors, strict=True):
        ku = KnowledgeUnit(
            organization_id=doc.organization_id,
            document_id=doc.id,
            project_id=doc.project_id,
            knowledge_type=ch.knowledge_type or analysis.classification.primary_type,
            content=ch.content,
            chunk_index=ch.chunk_index,
            embedding=vec,
            embedding_model=emb_info.model,
            embedding_revision=emb_info.revision,
            content_hash=analysis.content_hash,
            event_date=doc.event_date,
            valid_from=doc.event_date or now,
            status="current",
            outcome=analysis.outcome.outcome,
            supersedes_id=prior_doc_chunk0_id if ch.chunk_index == 0 else None,
            metadata_json={
                "title": doc.title,
                "page": ch.page,
                "section": ch.section,
                "char_start": ch.char_start,
                "char_end": ch.char_end,
                "url": doc.source_url,
                "token_count": ch.token_count,
                "needs_review": analysis.needs_review,
            },
        )
        db.add(ku)
        db.flush()
        created_units.append(ku)

        for er in entity_records:
            db.add(KnowledgeEntity(knowledge_id=ku.id, entity_id=er.id, extraction_confidence=0.85))
    db.flush()

    primary_ku = created_units[0]
    if prior_doc_chunk0_id is not None:
        db.add(
            Relationship(
                organization_id=doc.organization_id,
                source_knowledge_id=primary_ku.id,
                target_knowledge_id=prior_doc_chunk0_id,
                relationship_type="supersedes",
                confidence=1.0,
                explanation="Updated version of the same source document (new content hash).",
                requires_human_review=False,
            )
        )

    # Timeline event
    db.add(
        Event(
            organization_id=doc.organization_id,
            knowledge_id=primary_ku.id,
            document_id=doc.id,
            project_id=doc.project_id,
            event_type=primary_ku.knowledge_type,
            title=doc.title,
            event_date=doc.event_date,
            status="current",
        )
    )

    # Decision record (if classified as decision)
    new_decision: Decision | None = None
    if primary_ku.knowledge_type == "decision":
        stmt, rationale = _extract_decision_fields(doc.title, analysis.normalized_text)
        owner_id = None
        if doc.author:
            owner = db.scalar(select(User).where(User.email == doc.author))
            if owner is not None:
                owner_id = owner.id
        new_decision = Decision(
            organization_id=doc.organization_id,
            project_id=doc.project_id,
            knowledge_id=primary_ku.id,
            owner_user_id=owner_id,
            title=doc.title,
            statement=stmt,
            rationale=rationale,
            decision_date=doc.event_date,
            status="current",
        )
        db.add(new_decision)
        db.flush()

    # Stage 7: Memory evolution & Forgotten Knowledge Discovery
    _set_stage("discovery")
    db.flush()
    _run_evolution_and_discovery(
        db,
        doc=doc,
        primary_ku=primary_ku,
        primary_vec=vectors[0],
        entity_keys=entity_keys,
        new_decision=new_decision,
        settings=cfg,
    )

    # Anomaly check for project if incident or decision
    if doc.project_id is not None and primary_ku.knowledge_type in {"incident", "decision"}:
        _update_project_anomaly(
            db,
            organization_id=doc.organization_id,
            project_id=doc.project_id,
            settings=cfg,
        )

    if source is not None:
        source.last_sync_at = datetime.now(timezone.utc)
        source.last_error = None

    doc.processing_status = "completed"
    job.status = "completed"
    _set_stage("completed")
    job.error = None
    job.updated_at = datetime.now(timezone.utc)
    db.flush()


def process_job(db: Session, job: IngestionJob, settings: Settings | None = None) -> IngestionJob:
    """Execute full ingestion pipeline atomically for one claimed job.

    Transaction semantics:
    - All processing side effects (KnowledgeUnit, EntityRecord, KnowledgeEntity, Relationship,
      Event, Decision, DiscoveryRun, DiscoveryCandidateRecord, AnomalyEvent, SourceDocument updates)
      run inside a PostgreSQL SAVEPOINT (`db.begin_nested()`).
    - On ANY error inside the pipeline, the SAVEPOINT rolls back completely so zero partial
      processing rows survive.
    - The outer transaction then records ONLY the durable retry/failure state on `ingestion_jobs`
      (and terminal `failed` status on `source_documents` once `attempts >= max_attempts`),
      preserving `attempts` and exponential backoff.
    """
    cfg = settings or get_settings()
    job_id = job.id
    org_id = job.organization_id
    doc_id = job.document_id
    set_tenant_context(db, org_id)
    stage_tracker = [job.stage or "extraction"]

    try:
        with db.begin_nested():
            _persist_document_pipeline(db, job=job, cfg=cfg, stage_tracker=stage_tracker)
        return job
    except Exception as exc:
        logger.exception("Ingestion job %s failed at stage=%s attempt=%s", job_id, stage_tracker[0], job.attempts)
        # SAVEPOINT has already rolled back all partial processing writes.
        # Refresh ORM objects in the clean outer transaction and persist retry/failure state.
        db.expire_all()
        set_tenant_context(db, org_id)
        fresh_job = db.scalar(
            select(IngestionJob).where(
                IngestionJob.id == job_id,
                IngestionJob.organization_id == org_id,
            )
        )
        if fresh_job is None:
            raise
        now_err = datetime.now(timezone.utc)
        fresh_job.stage = stage_tracker[0]
        fresh_job.error = f"{type(exc).__name__}: {exc}"[:1500]
        fresh_job.updated_at = now_err

        fresh_doc = (
            db.scalar(
                select(SourceDocument).where(
                    SourceDocument.id == doc_id,
                    SourceDocument.organization_id == org_id,
                )
            )
            if doc_id is not None
            else None
        )
        if fresh_job.attempts >= fresh_job.max_attempts:
            fresh_job.status = "failed"
            if fresh_doc is not None:
                fresh_doc.processing_status = "failed"
        else:
            backoff_seconds = (2**fresh_job.attempts) * 5
            fresh_job.status = "queued"
            fresh_job.next_run_at = now_err + timedelta(seconds=backoff_seconds)
            if fresh_doc is not None:
                fresh_doc.processing_status = "queued"
        db.flush()
        return fresh_job


def _run_evolution_and_discovery(
    db: Session,
    *,
    doc: SourceDocument,
    primary_ku: KnowledgeUnit,
    primary_vec: list[float],
    entity_keys: list[str],
    new_decision: Decision | None,
    settings: Settings,
) -> None:
    """Run memory evolution + Forgotten Knowledge Discovery against prior org knowledge."""
    engine_cfg = settings.to_engine_settings()
    # Fetch prior chunks in the same organization (excluding current document)
    prior_rows = db.execute(
        select(KnowledgeUnit, SourceDocument, Project)
        .join(SourceDocument, SourceDocument.id == KnowledgeUnit.document_id)
        .outerjoin(Project, Project.id == KnowledgeUnit.project_id)
        .where(
            KnowledgeUnit.organization_id == doc.organization_id,
            KnowledgeUnit.document_id != doc.id,
        )
        .order_by(KnowledgeUnit.created_at.desc())
        .limit(100)
    ).all()

    if not prior_rows:
        return

    # 1. Memory evolution (supersedes / contradicts / related_to)
    prior_stmts = [
        KnowledgeStatement(
            knowledge_id=ku.id,
            content=ku.content,
            event_date=ku.event_date,
            project_id=ku.project_id,
            knowledge_type=ku.knowledge_type,
            status=ku.status,
        )
        for ku, _, _ in prior_rows
    ]
    evo = analyze_memory_evolution(
        KnowledgeStatement(
            knowledge_id=primary_ku.id,
            content=primary_ku.content,
            event_date=primary_ku.event_date,
            project_id=primary_ku.project_id,
            knowledge_type=primary_ku.knowledge_type,
            status=primary_ku.status,
        ),
        prior_stmts,
    )
    for rel in evo.relationships:
        exists_rel = db.scalar(
            select(Relationship.id).where(
                Relationship.organization_id == doc.organization_id,
                Relationship.source_knowledge_id == rel.source_knowledge_id,
                Relationship.target_knowledge_id == rel.target_knowledge_id,
                Relationship.relationship_type == rel.relationship_type,
            )
        )
        if exists_rel is None:
            db.add(
                Relationship(
                    organization_id=doc.organization_id,
                    source_knowledge_id=rel.source_knowledge_id,
                    target_knowledge_id=rel.target_knowledge_id,
                    relationship_type=rel.relationship_type,
                    confidence=rel.confidence,
                    explanation=rel.explanation,
                    requires_human_review=rel.requires_human_review,
                )
            )
        if rel.relationship_type == "supersedes":
            prev_ku = db.scalar(
                select(KnowledgeUnit).where(
                    KnowledgeUnit.id == rel.previous_knowledge_id,
                    KnowledgeUnit.organization_id == doc.organization_id,
                )
            )
            if prev_ku is not None:
                prev_ku.status = "superseded"
                prev_ku.valid_to = primary_ku.event_date or datetime.now(timezone.utc)
                primary_ku.supersedes_id = prev_ku.id
            if new_decision is not None:
                prev_dec = db.scalar(
                    select(Decision).where(
                        Decision.knowledge_id == rel.previous_knowledge_id,
                        Decision.organization_id == doc.organization_id,
                    )
                )
                if prev_dec is not None:
                    prev_dec.status = "superseded"
                    new_decision.supersedes_id = prev_dec.id
                    db.execute(
                        update(Event)
                        .where(
                            Event.knowledge_id == rel.previous_knowledge_id,
                            Event.organization_id == doc.organization_id,
                        )
                        .values(status="superseded")
                    )
    db.flush()

    # 2. Forgotten Knowledge Discovery (only for substantive types: incident, technical_discussion, project_update, decision, email, report)
    if primary_ku.knowledge_type not in {"incident", "technical_discussion", "project_update", "decision", "email", "report"}:
        return

    trigger_project = db.get(Project, doc.project_id) if doc.project_id else None
    # Build historical candidates (ACL is preserved on each candidate and re-checked on read per requesting user!)
    # Only include historical records that are NOT strictly newer than the trigger (when dates exist).
    candidates: list[KnowledgeCandidate] = []
    for ku, sdoc, proj in prior_rows:
        if primary_ku.event_date and ku.event_date and ku.event_date > primary_ku.event_date:
            continue
        perms = access_permissions_for_document(db, sdoc.id, doc.organization_id)
        # During background ingestion, only link organization-visible historical candidates OR candidates
        # sharing explicit ACL; read-time API ALSO enforces SQL ACL on BOTH trigger and candidate documents!
        if perms.visibility != "organization":
            continue
        surfacing_cnt = int(
            db.scalar(
                select(func.count(DiscoveryCandidateRecord.id)).where(
                    DiscoveryCandidateRecord.organization_id == doc.organization_id,
                    DiscoveryCandidateRecord.candidate_knowledge_id == ku.id,
                )
            )
            or 0
        )
        ku_ents = [
            f"{e.entity_type}:{e.normalized_name}"
            for e in db.scalars(
                select(EntityRecord)
                .join(KnowledgeEntity, KnowledgeEntity.entity_id == EntityRecord.id)
                .where(
                    KnowledgeEntity.knowledge_id == ku.id,
                    EntityRecord.organization_id == doc.organization_id,
                )
            ).all()
        ]
        meta = ku.metadata_json or {}
        candidates.append(
            KnowledgeCandidate(
                knowledge_id=ku.id,
                document_id=sdoc.id,
                organization_id=doc.organization_id,
                project_id=ku.project_id,
                project_name=proj.name if proj else None,
                knowledge_type=ku.knowledge_type,
                title=sdoc.title,
                content=ku.content,
                chunk_index=ku.chunk_index,
                event_date=ku.event_date,
                status=ku.status if ku.status in {"current", "superseded", "archived"} else "current",  # type: ignore[arg-type]
                outcome=ku.outcome if ku.outcome in {"resolved", "unresolved", "superseded", "contradicted", "unknown"} else "unknown",  # type: ignore[arg-type]
                source_reference=SourceReference(
                    title=sdoc.title,
                    page=meta.get("page"),
                    section=meta.get("section"),
                    url=sdoc.source_url,
                    char_start=meta.get("char_start"),
                    char_end=meta.get("char_end"),
                    document_id=sdoc.id,
                ),
                access_permissions=AccessPermissions(visibility="organization"),
                entities=ku_ents,
                embedding=list(ku.embedding) if ku.embedding is not None else None,
                times_surfaced=surfacing_cnt,
            )
        )

    if not candidates:
        return

    trigger = TriggerKnowledge(
        knowledge_id=primary_ku.id,
        document_id=doc.id,
        organization_id=doc.organization_id,
        project_id=doc.project_id,
        project_name=trigger_project.name if trigger_project else None,
        title=doc.title,
        content=primary_ku.content,
        knowledge_type=primary_ku.knowledge_type,
        event_date=primary_ku.event_date,
        entities=entity_keys,
        embedding=primary_vec,
    )
    disc_res = discover(trigger, candidates, settings=engine_cfg)
    if not disc_res.candidates:
        return

    run = DiscoveryRun(
        id=disc_res.discovery_run_id,
        organization_id=doc.organization_id,
        trigger_knowledge_id=primary_ku.id,
        weights_json=disc_res.weights,
        formula=disc_res.formula,
        overlooked_formula=disc_res.overlooked_formula,
    )
    db.add(run)
    db.flush()

    for cand in disc_res.candidates:
        exists_cand = db.scalar(
            select(DiscoveryCandidateRecord.id).where(
                DiscoveryCandidateRecord.organization_id == doc.organization_id,
                DiscoveryCandidateRecord.trigger_knowledge_id == primary_ku.id,
                DiscoveryCandidateRecord.candidate_knowledge_id == cand.knowledge_id,
            )
        )
        if exists_cand is None:
            db.add(
                DiscoveryCandidateRecord(
                    organization_id=doc.organization_id,
                    discovery_run_id=run.id,
                    trigger_knowledge_id=primary_ku.id,
                    candidate_knowledge_id=cand.knowledge_id,
                    relevance_score=cand.relevance_score,
                    overlooked_score=cand.overlooked_score,
                    potentially_overlooked=cand.potentially_overlooked,
                    score_components=cand.score_components.model_dump(),
                    reason_codes=cand.reason_codes,
                    discovery_reason=cand.discovery_reason,
                    historical_outcome=cand.historical_outcome,
                    requires_review=cand.requires_review,
                    status="candidate",
                )
            )
    db.flush()


def derive_project_anomaly_features(
    db: Session,
    *,
    organization_id: UUID,
    project_id: UUID,
    window_days: int = 30,
    reference_date: datetime | None = None,
    max_prior_windows: int = 3,
) -> tuple[AnomalyFeatures, dict[str, object]]:
    """Derive bounded windowed numerical anomaly features from real stored evidence.

    - Anchors the current window `(ref_date - window_days, ref_date]` on `event_date`.
    - Deduplicates multi-chunk incident reports by `document_id` so one document = one incident.
    - Computes `previous_incident_average` ONLY from observed prior `window_days`-day windows
      that overlap the project's earliest dated record; returns `None` (`insufficient_history`)
      when no prior window exists (never invents `1.0`).
    - Computes `repeated_issue_ratio` deterministically from normalized incident entity/token
      signatures in the current window (never from discovery candidate counts).
    """
    dated_units = db.scalars(
        select(KnowledgeUnit).where(
            KnowledgeUnit.organization_id == organization_id,
            KnowledgeUnit.project_id == project_id,
            KnowledgeUnit.event_date.is_not(None),
        )
    ).all()

    if not dated_units:
        return (
            AnomalyFeatures(
                incident_count=0.0,
                previous_incident_average=None,
                prior_windows_observed=0,
                repeated_issue_ratio=0.0,
                unresolved_incidents=0.0,
                decision_reversal_count=0.0,
            ),
            {"window_start": None, "window_end": None, "baseline_status": "insufficient_history"},
        )

    def _utc(dt: datetime) -> datetime:
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)

    earliest_date = min(_utc(u.event_date) for u in dated_units if u.event_date is not None)
    latest_date = max(_utc(u.event_date) for u in dated_units if u.event_date is not None)
    ref = _utc(reference_date) if reference_date is not None else latest_date
    win_delta = timedelta(days=window_days)
    win_start = ref - win_delta

    # Group incident chunks by document_id so a multi-chunk incident report counts as ONE incident.
    incident_docs: dict[UUID, list[KnowledgeUnit]] = {}
    for ku in dated_units:
        if ku.knowledge_type == "incident" and ku.event_date is not None:
            incident_docs.setdefault(ku.document_id, []).append(ku)

    current_doc_ids: list[UUID] = []
    current_unresolved = 0
    prior_doc_dates: list[datetime] = []

    for doc_id, chunks in incident_docs.items():
        doc_date = max(_utc(c.event_date) for c in chunks if c.event_date is not None)
        if win_start < doc_date <= ref:
            current_doc_ids.append(doc_id)
            if not any(c.outcome == "resolved" for c in chunks):
                current_unresolved += 1
        elif doc_date <= win_start:
            prior_doc_dates.append(doc_date)

    # Previous comparison windows: only count windows covered by the project's actual history!
    prior_window_counts: list[int] = []
    for k in range(1, max_prior_windows + 1):
        p_end = ref - (win_delta * k)
        p_start = ref - (win_delta * (k + 1))
        if earliest_date <= p_end:
            cnt = sum(1 for d in prior_doc_dates if p_start < d <= p_end)
            prior_window_counts.append(cnt)

    prev_avg: float | None = (
        round(sum(prior_window_counts) / len(prior_window_counts), 4) if prior_window_counts else None
    )

    # Deterministic repeated-issue ratio on current-window incidents (entity + token fingerprints).
    signatures = []
    if current_doc_ids:
        cur_ku_ids = [ku.id for did in current_doc_ids for ku in incident_docs[did]]
        ent_rows = db.execute(
            select(KnowledgeEntity.knowledge_id, EntityRecord.entity_type, EntityRecord.normalized_name)
            .join(EntityRecord, EntityRecord.id == KnowledgeEntity.entity_id)
            .where(
                KnowledgeEntity.knowledge_id.in_(cur_ku_ids),
                EntityRecord.organization_id == organization_id,
            )
        ).all()
        ents_by_ku: dict[UUID, list[str]] = {}
        for kid, etype, norm in ent_rows:
            ents_by_ku.setdefault(kid, []).append(f"{etype}:{norm}")

        for did in current_doc_ids:
            chunks = incident_docs[did]
            doc_ents: list[str] = []
            for ch in chunks:
                doc_ents.extend(ents_by_ku.get(ch.id, []))
            combined_text = " ".join(ch.content for ch in chunks)
            signatures.append(build_incident_signature(doc_ents, combined_text))

    rep_ratio = compute_repeated_issue_ratio(signatures)

    # Windowed decision reversals: supersedes/contradicts edges involving project decision units in current window.
    cur_decision_units = [
        ku
        for ku in dated_units
        if ku.knowledge_type == "decision" and ku.event_date is not None and win_start < _utc(ku.event_date) <= ref
    ]
    cur_decision_ku_ids = [ku.id for ku in cur_decision_units]
    decision_doc_by_ku = {ku.id: ku.document_id for ku in cur_decision_units}
    reversals = 0
    reversal_doc_ids: list[UUID] = []
    if cur_decision_ku_ids:
        rev_source_ids = db.scalars(
            select(Relationship.source_knowledge_id).where(
                Relationship.organization_id == organization_id,
                Relationship.source_knowledge_id.in_(cur_decision_ku_ids),
                Relationship.relationship_type.in_(["supersedes", "contradicts"]),
            )
        ).all()
        reversals = len(rev_source_ids)
        for src_kid in rev_source_ids:
            did = decision_doc_by_ku.get(src_kid)
            if did is not None and did not in reversal_doc_ids:
                reversal_doc_ids.append(did)

    related_doc_ids = [str(did) for did in dict.fromkeys([*current_doc_ids, *reversal_doc_ids])]

    features = AnomalyFeatures(
        incident_count=float(len(current_doc_ids)),
        previous_incident_average=prev_avg,
        prior_windows_observed=len(prior_window_counts),
        repeated_issue_ratio=rep_ratio,
        unresolved_incidents=float(current_unresolved),
        decision_reversal_count=float(reversals),
    )
    meta: dict[str, object] = {
        "feature_window": f"{window_days}d",
        "window_start": win_start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "window_end": ref.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "prior_window_counts": prior_window_counts,
        "baseline_status": "sufficient_history" if prev_avg is not None else "insufficient_history",
        "related_document_ids": related_doc_ids,
    }
    return features, meta


def _update_project_anomaly(
    db: Session,
    *,
    organization_id: UUID,
    project_id: UUID,
    settings: Settings | None = None,
) -> AnomalyEvent | None:
    """Compute bounded windowed numerical features, run primary Isolation Forest, and upsert AnomalyEvent."""
    cfg = settings or get_settings()
    features, meta = derive_project_anomaly_features(
        db,
        organization_id=organization_id,
        project_id=project_id,
        window_days=30,
    )
    if features.incident_count == 0 and features.decision_reversal_count == 0:
        return None
    res = detect_anomaly(
        AnomalyInput(
            organization_id=organization_id,
            project_id=project_id,
            window_days=30,
            features=features,
        ),
        settings=cfg.to_engine_settings(),
    )

    should_persist = (
        res.model_status == "loaded"
        or res.model_status == "unavailable"
        or res.is_anomaly
        or res.anomaly_score >= 0.20
    )
    if not should_persist:
        return None

    review_status = "pending_review" if res.requires_human_review else "no_review_required"
    snapshot: dict[str, object] = {
        **features.model_dump(),
        **meta,
        "input_features": res.input_features,
        "feature_window": res.feature_window,
        "is_anomaly": res.is_anomaly,
        "primary_predictor": res.primary_predictor,
        "raw_anomaly_score": res.raw_anomaly_score,
        "calibrated_percentile": res.calibrated_percentile,
        "raw_threshold": res.raw_threshold,
        "percentile_threshold": res.percentile_threshold,
        "model_status": res.model_status,
        "model_unavailable_reason": res.model_unavailable_reason,
        "training_data_type": res.training_data_type,
        "rules_baseline": res.rules_baseline.model_dump() if res.rules_baseline else None,
        "requires_human_review": res.requires_human_review,
        "review_status": review_status,
        "score_note": res.note,
    }

    # Safe duplicate event window handling: update existing record for the same org/project/window in place.
    win_start = meta.get("window_start")
    win_end = meta.get("window_end")
    existing: AnomalyEvent | None = None
    if win_start is not None and win_end is not None:
        existing = db.scalar(
            select(AnomalyEvent)
            .where(
                AnomalyEvent.organization_id == organization_id,
                AnomalyEvent.project_id == project_id,
                AnomalyEvent.feature_snapshot["window_start"].astext == str(win_start),
                AnomalyEvent.feature_snapshot["window_end"].astext == str(win_end),
            )
            .order_by(AnomalyEvent.created_at.desc())
            .limit(1)
        )

    now = datetime.now(timezone.utc)
    if existing is not None:
        existing.feature_snapshot = snapshot
        existing.anomaly_score = res.anomaly_score
        existing.severity = res.severity
        existing.reason_codes = list(res.reason_codes)
        existing.method = res.method
        existing.model_version = res.model_version
        existing.created_at = now
        db.flush()
        return existing

    record = AnomalyEvent(
        organization_id=organization_id,
        project_id=project_id,
        feature_snapshot=snapshot,
        anomaly_score=res.anomaly_score,
        severity=res.severity,
        reason_codes=list(res.reason_codes),
        method=res.method,
        model_version=res.model_version,
        created_at=now,
    )
    db.add(record)
    db.flush()
    return record


def drain_pending_jobs(db: Session, settings: Settings | None = None, limit: int = 50) -> int:
    """Synchronous helper used by seed scripts and tests to process all currently due jobs.

    Uses two distinct committed transactions per job (claim commit -> atomic attempt commit),
    mirroring the production BackgroundJobWorker loop.
    """
    processed = 0
    while processed < limit:
        job = claim_next_job(db)
        if job is None:
            break
        job_id = job.id
        org_id = job.organization_id
        # Commit Transaction 1 (durable claim + attempts increment) before processing starts.
        db.commit()

        # Transaction 2 (atomic processing attempt inside SAVEPOINT).
        set_tenant_context(db, org_id)
        claimed = db.scalar(
            select(IngestionJob).where(
                IngestionJob.id == job_id,
                IngestionJob.organization_id == org_id,
            )
        )
        if claimed is not None:
            process_job(db, claimed, settings=settings)
        db.commit()
        processed += 1
    return processed
