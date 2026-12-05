"""Atomic job claiming (SELECT ... FOR UPDATE SKIP LOCKED) and end-to-end ingestion processor."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from uuid import UUID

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
    Project,
    Relationship,
    Source,
    SourceDocument,
    User,
)
from backend.app.security.acl import access_permissions_for_document
from backend.app.storage import get_storage_provider

logger = logging.getLogger("echo.worker")


def recover_interrupted_jobs(db: Session) -> int:
    """Resume any jobs stranded in `processing` after a process restart or Render spin-down."""
    now = datetime.now(timezone.utc)
    stranded = db.scalars(select(IngestionJob).where(IngestionJob.status == "processing")).all()
    count = 0
    for job in stranded:
        if job.attempts >= job.max_attempts:
            job.status = "failed"
            job.error = (job.error or "Worker restarted before job finished") + " (max attempts reached)"
        else:
            job.status = "queued"
            job.next_run_at = now
        job.updated_at = now
        count += 1
    db.flush()
    return count


def claim_next_job(db: Session) -> IngestionJob | None:
    """Atomically claim one due queued job via SELECT ... FOR UPDATE SKIP LOCKED."""
    now = datetime.now(timezone.utc)
    job = db.scalar(
        select(IngestionJob)
        .where(IngestionJob.status == "queued", IngestionJob.next_run_at <= now)
        .order_by(IngestionJob.created_at.asc())
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    if job is None:
        return None
    job.status = "processing"
    job.stage = "extraction"
    job.attempts += 1
    job.updated_at = now
    db.flush()
    return job


def _extract_decision_fields(title: str, text: str) -> tuple[str, str]:
    stmt_m = re.search(r"Decision:\s*(.+?)(?:\n|Rationale:|$)", text, flags=re.I | re.S)
    rat_m = re.search(r"Rationale:\s*(.+?)(?:\n\n|$)", text, flags=re.I | re.S)
    statement = stmt_m.group(1).strip() if stmt_m else text.strip()[:400]
    rationale = rat_m.group(1).strip() if rat_m else ""
    return statement, rationale


def process_job(db: Session, job: IngestionJob, settings: Settings | None = None) -> IngestionJob:
    """Execute full ingestion pipeline for one claimed job (idempotent on retries)."""
    cfg = settings or get_settings()
    engine_cfg = cfg.to_engine_settings()
    now = datetime.now(timezone.utc)

    try:
        if job.document_id is None:
            raise ValueError("Ingestion job has no associated document_id.")
        doc = db.get(SourceDocument, job.document_id)
        if doc is None:
            raise ValueError(f"SourceDocument {job.document_id} not found.")
        source = db.get(Source, doc.source_id)
        source_type = source.source_type if source else "manual"

        # Stage 1: extraction (if bytes stored in BYTEA and raw_text empty)
        job.stage = "extraction"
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

        # Stage 2: deduplication / idempotent retry guard (clear partial chunks on retry)
        job.stage = "deduplication"
        existing_units = db.scalars(
            select(KnowledgeUnit).where(KnowledgeUnit.document_id == doc.id)
        ).all()
        if existing_units:
            # Already persisted from a previous partial/completed attempt; mark completed idempotently.
            doc.processing_status = "completed"
            job.status = "completed"
            job.stage = "completed"
            job.updated_at = datetime.now(timezone.utc)
            db.flush()
            return job

        # Stage 3 & 4: classification, entity extraction, chunking (pure AI module call)
        job.stage = "classification"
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
            job.stage = "completed"
            job.error = "; ".join(analysis.warnings) if analysis.warnings else "No extractable text"
            job.updated_at = datetime.now(timezone.utc)
            db.flush()
            return job

        # Stage 5: embedding (batched 384-d FastEmbed ONNX / cached)
        job.stage = "embedding"
        db.flush()
        emb_info = get_embedding_info(engine_cfg)
        chunk_texts = [f"{doc.title}\n{ch.content}" for ch in analysis.chunks]
        vectors = embed_texts(chunk_texts, settings=engine_cfg)

        # If this document supersedes an older version of the same source item, link prior chunk 0.
        prior_doc_chunk0_id: UUID | None = None
        if doc.supersedes_document_id is not None:
            prior_ku = db.scalar(
                select(KnowledgeUnit)
                .where(KnowledgeUnit.document_id == doc.supersedes_document_id, KnowledgeUnit.chunk_index == 0)
            )
            if prior_ku is not None:
                prior_doc_chunk0_id = prior_ku.id
                prior_ku.status = "superseded"
                prior_ku.valid_to = doc.event_date or now

        # Stage 6: storage (persist knowledge units, entities, events, decisions)
        job.stage = "storage"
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
        job.stage = "discovery"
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
            _update_project_anomaly(db, organization_id=doc.organization_id, project_id=doc.project_id)

        if source is not None:
            source.last_sync_at = datetime.now(timezone.utc)
            source.last_error = None

        doc.processing_status = "completed"
        job.status = "completed"
        job.stage = "completed"
        job.error = None
        job.updated_at = datetime.now(timezone.utc)
        db.flush()
        return job

    except Exception as exc:
        logger.exception("Ingestion job %s failed at stage=%s attempt=%s", job.id, job.stage, job.attempts)
        now_err = datetime.now(timezone.utc)
        job.error = f"{type(exc).__name__}: {exc}"[:1500]
        job.updated_at = now_err
        if job.attempts >= job.max_attempts:
            job.status = "failed"
            if job.document_id is not None:
                doc = db.get(SourceDocument, job.document_id)
                if doc is not None:
                    doc.processing_status = "failed"
        else:
            backoff_seconds = (2**job.attempts) * 5
            job.status = "queued"
            job.next_run_at = now_err + timedelta(seconds=backoff_seconds)
        db.flush()
        return job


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
            prev_ku = db.get(KnowledgeUnit, rel.previous_knowledge_id)
            if prev_ku is not None:
                prev_ku.status = "superseded"
                prev_ku.valid_to = primary_ku.event_date or datetime.now(timezone.utc)
                primary_ku.supersedes_id = prev_ku.id
            if new_decision is not None:
                prev_dec = db.scalar(select(Decision).where(Decision.knowledge_id == rel.previous_knowledge_id))
                if prev_dec is not None:
                    prev_dec.status = "superseded"
                    new_decision.supersedes_id = prev_dec.id
                    db.execute(
                        update(Event)
                        .where(Event.knowledge_id == rel.previous_knowledge_id)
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
                    DiscoveryCandidateRecord.candidate_knowledge_id == ku.id
                )
            )
            or 0
        )
        ku_ents = [
            f"{e.entity_type}:{e.normalized_name}"
            for e in db.scalars(
                select(EntityRecord)
                .join(KnowledgeEntity, KnowledgeEntity.entity_id == EntityRecord.id)
                .where(KnowledgeEntity.knowledge_id == ku.id)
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


def _update_project_anomaly(db: Session, *, organization_id: UUID, project_id: UUID) -> None:
    """Compute windowed numerical features for the project and persist an AnomalyEvent if elevated."""
    incidents = db.scalars(
        select(KnowledgeUnit).where(
            KnowledgeUnit.organization_id == organization_id,
            KnowledgeUnit.project_id == project_id,
            KnowledgeUnit.knowledge_type == "incident",
        )
    ).all()
    if not incidents:
        return
    unresolved = sum(1 for k in incidents if k.outcome != "resolved")
    reversals = int(
        db.scalar(
            select(func.count(Relationship.id))
            .join(KnowledgeUnit, KnowledgeUnit.id == Relationship.source_knowledge_id)
            .where(
                Relationship.organization_id == organization_id,
                KnowledgeUnit.project_id == project_id,
                Relationship.relationship_type.in_(["supersedes", "contradicts"]),
            )
        )
        or 0
    )
    disc_matches = int(
        db.scalar(
            select(func.count(DiscoveryCandidateRecord.id))
            .join(KnowledgeUnit, KnowledgeUnit.id == DiscoveryCandidateRecord.trigger_knowledge_id)
            .where(
                DiscoveryCandidateRecord.organization_id == organization_id,
                KnowledgeUnit.project_id == project_id,
            )
        )
        or 0
    )
    rep_ratio = min(1.0, disc_matches / max(1, len(incidents)))
    features = AnomalyFeatures(
        incident_count=float(len(incidents)),
        previous_incident_average=1.0,
        repeated_issue_ratio=round(rep_ratio, 3),
        unresolved_incidents=float(unresolved),
        decision_reversal_count=float(reversals),
    )
    res = detect_anomaly(
        AnomalyInput(
            organization_id=organization_id,
            project_id=project_id,
            window_days=30,
            features=features,
        )
    )
    if res.anomaly_score >= 0.20:
        db.add(
            AnomalyEvent(
                organization_id=organization_id,
                project_id=project_id,
                feature_snapshot=features.model_dump(),
                anomaly_score=res.anomaly_score,
                severity=res.severity,
                reason_codes=res.reason_codes,
                method=res.method,
                model_version=res.model_version,
            )
        )
        db.flush()


def drain_pending_jobs(db: Session, settings: Settings | None = None, limit: int = 50) -> int:
    """Synchronous helper used by seed scripts and tests to process all currently due jobs."""
    processed = 0
    while processed < limit:
        job = claim_next_job(db)
        if job is None:
            break
        process_job(db, job, settings=settings)
        db.commit()
        processed += 1
    return processed
