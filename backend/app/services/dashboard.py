"""Real SQL-queried organizational dashboard metrics (never hardcoded)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from ai_engine.exceptions import LLMConfigurationError
from ai_engine.reasoning.llm_provider import LLMProvider
from ai_engine.schemas.contracts import AnomalyResult, ContextItem, RulesBaselineSignal
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from ai_engine import explain_anomaly
from backend.app.config import Settings, get_settings
from backend.app.database.models import (
    AnomalyEvent,
    DiscoveryCandidateRecord,
    Event,
    IngestionJob,
    KnowledgeUnit,
    Project,
    Source,
    SourceDocument,
)
from backend.app.envelope import AppError, fmt_dt, utc_now_iso
from backend.app.security.acl import access_permissions_for_document, authorized_document_clause
from backend.app.security.auth import AuthContext
from backend.app.services.audit import record_audit


def get_dashboard_summary(
    db: Session,
    *,
    auth: AuthContext,
    project_id: UUID | None = None,
    source_type: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> dict[str, Any]:
    doc_stmt = (
        select(func.count(SourceDocument.id))
        .join(Source, Source.id == SourceDocument.source_id)
        .where(
            SourceDocument.organization_id == auth.organization_id,
            SourceDocument.processing_status == "completed",
            authorized_document_clause(SourceDocument.id, auth),
        )
    )
    ku_stmt = (
        select(func.count(KnowledgeUnit.id))
        .join(SourceDocument, SourceDocument.id == KnowledgeUnit.document_id)
        .join(Source, Source.id == SourceDocument.source_id)
        .where(
            KnowledgeUnit.organization_id == auth.organization_id,
            authorized_document_clause(KnowledgeUnit.document_id, auth),
        )
    )
    if project_id is not None:
        doc_stmt = doc_stmt.where(SourceDocument.project_id == project_id)
        ku_stmt = ku_stmt.where(KnowledgeUnit.project_id == project_id)
    if source_type:
        doc_stmt = doc_stmt.where(Source.source_type == source_type)
        ku_stmt = ku_stmt.where(Source.source_type == source_type)
    if date_from is not None:
        doc_stmt = doc_stmt.where(SourceDocument.event_date >= date_from)
        ku_stmt = ku_stmt.where(KnowledgeUnit.event_date >= date_from)
    if date_to is not None:
        doc_stmt = doc_stmt.where(SourceDocument.event_date <= date_to)
        ku_stmt = ku_stmt.where(KnowledgeUnit.event_date <= date_to)

    documents_processed = int(db.scalar(doc_stmt) or 0)
    knowledge_units = int(db.scalar(ku_stmt) or 0)

    disc_stmt = (
        select(func.count(DiscoveryCandidateRecord.id))
        .join(KnowledgeUnit, KnowledgeUnit.id == DiscoveryCandidateRecord.trigger_knowledge_id)
        .where(
            DiscoveryCandidateRecord.organization_id == auth.organization_id,
            DiscoveryCandidateRecord.status.in_(["candidate", "surfaced"]),
            authorized_document_clause(KnowledgeUnit.document_id, auth),
        )
    )
    if project_id is not None:
        disc_stmt = disc_stmt.where(KnowledgeUnit.project_id == project_id)
    discoveries_pending = int(db.scalar(disc_stmt) or 0)

    active_sources = int(
        db.scalar(
            select(func.count(Source.id)).where(
                Source.organization_id == auth.organization_id,
                Source.status.in_(["connected", "syncing"]),
            )
        )
        or 0
    )

    job_rows = db.execute(
        select(IngestionJob.status, func.count(IngestionJob.id))
        .where(IngestionJob.organization_id == auth.organization_id)
        .group_by(IngestionJob.status)
    ).all()
    ingestion_status = {"queued": 0, "processing": 0, "completed": 0, "failed": 0, "skipped": 0}
    for st, cnt in job_rows:
        if st in ingestion_status:
            ingestion_status[st] = int(cnt)

    ev_stmt = (
        select(Event)
        .where(
            Event.organization_id == auth.organization_id,
            authorized_document_clause(Event.document_id, auth),
        )
        .order_by(desc(Event.created_at))
        .limit(8)
    )
    if project_id is not None:
        ev_stmt = ev_stmt.where(Event.project_id == project_id)
    recent_events = db.scalars(ev_stmt).all()
    recent_activity = [
        {
            "type": ev.event_type,
            "title": ev.title,
            "at": fmt_dt(ev.event_date or ev.created_at),
            "resource_type": "knowledge",
            "resource_id": str(ev.knowledge_id),
        }
        for ev in recent_events
    ]

    anom_stmt = (
        select(AnomalyEvent, Project)
        .join(Project, Project.id == AnomalyEvent.project_id)
        .where(AnomalyEvent.organization_id == auth.organization_id)
        .order_by(desc(AnomalyEvent.created_at))
        .limit(10)
    )
    if project_id is not None:
        anom_stmt = anom_stmt.where(AnomalyEvent.project_id == project_id)
    anom_rows = db.execute(anom_stmt).all()

    # Batch-fetch ACL-authorized source evidence documents referenced by persisted anomaly snapshots.
    requested_doc_ids: set[UUID] = set()
    parsed_doc_ids_by_anomaly: dict[UUID, list[UUID]] = {}
    for a, _ in anom_rows:
        snap = a.feature_snapshot or {}
        doc_uuids: list[UUID] = []
        for raw_id in snap.get("related_document_ids") or []:
            try:
                uid = UUID(str(raw_id))
            except (TypeError, ValueError):
                continue
            if uid not in doc_uuids:
                doc_uuids.append(uid)
                requested_doc_ids.add(uid)
        parsed_doc_ids_by_anomaly[a.id] = doc_uuids

    authorized_docs_by_id: dict[UUID, dict[str, Any]] = {}
    if requested_doc_ids:
        doc_rows = db.execute(
            select(SourceDocument, KnowledgeUnit.id, KnowledgeUnit.knowledge_type)
            .outerjoin(
                KnowledgeUnit,
                (KnowledgeUnit.document_id == SourceDocument.id)
                & (KnowledgeUnit.organization_id == auth.organization_id)
                & (KnowledgeUnit.chunk_index == 0),
            )
            .where(
                SourceDocument.organization_id == auth.organization_id,
                SourceDocument.id.in_(requested_doc_ids),
                authorized_document_clause(SourceDocument.id, auth),
            )
        ).all()
        for sdoc, primary_ku_id, ku_type in doc_rows:
            authorized_docs_by_id[sdoc.id] = {
                "document_id": str(sdoc.id),
                "knowledge_id": str(primary_ku_id) if primary_ku_id is not None else None,
                "title": sdoc.title,
                "knowledge_type": ku_type or "unknown",
                "event_date": fmt_dt(sdoc.event_date),
            }

    anomalies: list[dict[str, Any]] = []
    for a, proj in anom_rows:
        snap = a.feature_snapshot or {}
        is_iforest = a.method == "isolation_forest_primary"
        is_anom = bool(snap.get("is_anomaly", a.severity in {"medium", "high"}))
        requires_review = bool(snap.get("requires_human_review", is_anom))
        review_status = str(
            snap.get("review_status")
            or ("pending_review" if requires_review else "no_review_required")
        )
        related_docs = [
            authorized_docs_by_id[did]
            for did in parsed_doc_ids_by_anomaly.get(a.id, [])
            if did in authorized_docs_by_id
        ]
        cached_explanation = snap.get("llm_explanation")
        safe_explanation: dict[str, Any] | None = None
        if isinstance(cached_explanation, dict):
            # Only expose a persisted explanation if EVERY cited document passes SQL ACL for this user.
            cite_doc_ids = [
                UUID(str(c["document_id"]))
                for c in (cached_explanation.get("citations") or [])
                if isinstance(c, dict) and c.get("document_id")
            ]
            if not cite_doc_ids or all(did in authorized_docs_by_id for did in cite_doc_ids):
                safe_explanation = cached_explanation

        anomalies.append(
            {
                "anomaly_id": str(a.id),
                "project_id": str(a.project_id),
                "project": proj.name,
                "is_anomaly": is_anom,
                "severity": a.severity,
                "anomaly_score": round(float(a.anomaly_score), 4),
                "primary_predictor": str(
                    snap.get("primary_predictor")
                    or ("isolation_forest" if is_iforest else "rules_baseline")
                ),
                "calibrated_percentile": snap.get("calibrated_percentile"),
                "raw_anomaly_score": snap.get("raw_anomaly_score"),
                "raw_threshold": snap.get("raw_threshold"),
                "percentile_threshold": snap.get("percentile_threshold"),
                "feature_window": str(snap.get("feature_window") or "30d"),
                "window_start": snap.get("window_start"),
                "window_end": snap.get("window_end"),
                "baseline_status": str(snap.get("baseline_status") or "sufficient_history"),
                "model_status": str(
                    snap.get("model_status")
                    or ("loaded" if is_iforest else "skipped_insufficient_history")
                ),
                "model_unavailable_reason": snap.get("model_unavailable_reason"),
                "training_data_type": snap.get("training_data_type"),
                "input_features": snap.get("input_features"),
                "rules_baseline": snap.get("rules_baseline"),
                "reason_codes": list(a.reason_codes or []),
                "method": a.method,
                "model_version": a.model_version,
                "requires_human_review": requires_review,
                "review_status": review_status,
                "score_note": str(
                    snap.get("score_note")
                    or "Calibrated anomaly percentile against held-out normal calibration scores; not a probability of failure."
                ),
                "related_documents": related_docs,
                "llm_explanation": safe_explanation,
                "created_at": fmt_dt(a.created_at),
            }
        )

    return {
        "documents_processed": documents_processed,
        "knowledge_units": knowledge_units,
        "discoveries_pending": discoveries_pending,
        "active_sources": active_sources,
        "ingestion_status": ingestion_status,
        "recent_activity": recent_activity,
        "anomalies": anomalies,
        "generated_at": utc_now_iso(),
    }


def explain_project_anomaly(
    db: Session,
    *,
    auth: AuthContext,
    anomaly_id: UUID,
    settings: Settings | None = None,
    provider_override: LLMProvider | None = None,
) -> dict[str, Any]:
    """Generate an ACL-enforced, citation-validated LLM explanation for a persisted AnomalyEvent.

    NEVER modifies or overrides the authoritative Isolation Forest prediction fields
    (`is_anomaly`, `anomaly_score`, `severity`, `raw_anomaly_score`, `calibrated_percentile`).
    """
    cfg = settings or get_settings()
    row = db.execute(
        select(AnomalyEvent, Project)
        .join(Project, Project.id == AnomalyEvent.project_id)
        .where(
            AnomalyEvent.id == anomaly_id,
            AnomalyEvent.organization_id == auth.organization_id,
        )
    ).first()
    if row is None:
        raise AppError(404, "NOT_FOUND", "Anomaly record not found.")

    anom, proj = row
    snap = dict(anom.feature_snapshot or {})

    # Reconstruct immutable AnomalyResult from persisted snapshot.
    rb_raw = snap.get("rules_baseline")
    rules_signal = RulesBaselineSignal.model_validate(rb_raw) if isinstance(rb_raw, dict) else None
    is_iforest = anom.method == "isolation_forest_primary"
    anomaly_result = AnomalyResult(
        project_id=anom.project_id,
        is_anomaly=bool(snap.get("is_anomaly", anom.severity in {"medium", "high"})),
        anomaly_score=round(float(anom.anomaly_score), 4),
        severity=anom.severity if anom.severity in {"none", "low", "medium", "high"} else "none",  # type: ignore[arg-type]
        reason_codes=list(anom.reason_codes or []),
        model_version=anom.model_version,
        feature_window=str(snap.get("feature_window") or "30d"),
        method=anom.method if anom.method in {"isolation_forest_primary", "rules_baseline", "rules_baseline_fallback", "isolation_forest_experimental"} else "rules_baseline",  # type: ignore[arg-type]
        baseline_status=snap.get("baseline_status") if snap.get("baseline_status") in {"sufficient_history", "insufficient_history"} else "sufficient_history",
        primary_predictor="isolation_forest" if (snap.get("primary_predictor") == "isolation_forest" or is_iforest) else "rules_baseline",
        raw_anomaly_score=snap.get("raw_anomaly_score"),
        calibrated_percentile=snap.get("calibrated_percentile"),
        raw_threshold=snap.get("raw_threshold"),
        percentile_threshold=snap.get("percentile_threshold"),
        input_features=snap.get("input_features") if isinstance(snap.get("input_features"), dict) else {},
        rules_baseline=rules_signal,
        model_status=snap.get("model_status") if snap.get("model_status") in {"loaded", "skipped_insufficient_history", "unavailable"} else ("loaded" if is_iforest else "skipped_insufficient_history"),
        model_unavailable_reason=snap.get("model_unavailable_reason"),
        requires_human_review=bool(snap.get("requires_human_review", anom.severity in {"medium", "high"})),
        training_data_type=snap.get("training_data_type"),
    )

    # Fetch ONLY SQL-ACL-authorized historical passages associated with this anomaly window.
    rel_doc_uuids: list[UUID] = []
    for raw_id in snap.get("related_document_ids") or []:
        try:
            rel_doc_uuids.append(UUID(str(raw_id)))
        except (TypeError, ValueError):
            continue

    ku_stmt = (
        select(KnowledgeUnit, SourceDocument)
        .join(SourceDocument, SourceDocument.id == KnowledgeUnit.document_id)
        .where(
            KnowledgeUnit.organization_id == auth.organization_id,
            KnowledgeUnit.chunk_index == 0,
            authorized_document_clause(SourceDocument.id, auth),
        )
    )
    if rel_doc_uuids:
        ku_stmt = ku_stmt.where(SourceDocument.id.in_(rel_doc_uuids))
    else:
        ku_stmt = ku_stmt.where(KnowledgeUnit.project_id == anom.project_id)
    ku_rows = db.execute(ku_stmt.order_by(desc(KnowledgeUnit.event_date)).limit(6)).all()

    evidence_items: list[ContextItem] = []
    for ku, sdoc in ku_rows:
        meta = ku.metadata_json or {}
        evidence_items.append(
            ContextItem(
                knowledge_id=ku.id,
                document_id=sdoc.id,
                title=sdoc.title,
                content=ku.content,
                project_name=proj.name,
                event_date=ku.event_date,
                page=meta.get("page"),
                section=meta.get("section"),
                rank_score=0.85,
            )
        )

    try:
        explanation = explain_anomaly(
            anomaly_result,
            evidence_items,
            project_name=proj.name,
            settings=cfg.to_engine_settings(),
            provider=provider_override,
        )
    except LLMConfigurationError as exc:
        raise AppError(503, "LLM_CONFIGURATION_ERROR", str(exc)) from exc

    # Authoritative backend citation validation against PostgreSQL + SQL ACL
    validated_citations: list[dict[str, Any]] = []
    cited_org_visible_only = True
    for cite in explanation.citations:
        c_row = db.execute(
            select(KnowledgeUnit, SourceDocument)
            .join(SourceDocument, SourceDocument.id == KnowledgeUnit.document_id)
            .where(
                KnowledgeUnit.id == cite.knowledge_id,
                KnowledgeUnit.document_id == cite.document_id,
                KnowledgeUnit.organization_id == auth.organization_id,
                authorized_document_clause(KnowledgeUnit.document_id, auth),
            )
        ).first()
        if c_row is None:
            continue
        ku, sdoc = c_row
        if cite.quote not in ku.content:
            continue
        perms = access_permissions_for_document(db, sdoc.id, auth.organization_id)
        if perms.visibility != "organization":
            cited_org_visible_only = False
        meta = ku.metadata_json or {}
        validated_citations.append(
            {
                "knowledge_id": str(ku.id),
                "document_id": str(sdoc.id),
                "title": sdoc.title,
                "page": meta.get("page"),
                "section": meta.get("section"),
                "snippet": cite.quote,
                "project": proj.name,
                "event_date": fmt_dt(ku.event_date),
            }
        )

    explanation_payload: dict[str, Any] = {
        "anomaly_id": str(anom.id),
        "project_id": str(anom.project_id),
        "summary": explanation.summary,
        "confidence": explanation.confidence,
        "insufficient_evidence": explanation.insufficient_evidence,
        "citations": validated_citations,
        "follow_up_suggestions": explanation.follow_up_suggestions,
        "provider": {
            "name": explanation.provider.name,
            "mode": explanation.provider.mode,
            "model": explanation.provider.model,
            "target_type": explanation.provider.target_type,
            "note": explanation.provider.note,
            "fallback_used": explanation.provider.fallback_used,
            "fallback_reason": explanation.provider.fallback_reason,
            "usage": explanation.provider.usage,
        },
        "warnings": explanation.warnings,
        "immutable_prediction_note": explanation.immutable_prediction_note,
        "generated_at": utc_now_iso(),
    }

    # Cache inside feature_snapshot ONLY when citations are org-wide (never leak restricted quotes).
    # Authoritative Isolation Forest fields remain strictly untouched!
    if cited_org_visible_only:
        snap["llm_explanation"] = explanation_payload
        anom.feature_snapshot = snap

    record_audit(
        db,
        organization_id=auth.organization_id,
        actor_id=auth.user_id,
        action="anomaly_explain",
        resource_type="anomaly",
        resource_id=anom.id,
        metadata={
            "provider": explanation.provider.name,
            "mode": explanation.provider.mode,
            "model": explanation.provider.model,
            "citations_count": len(validated_citations),
            "fallback_used": explanation.provider.fallback_used,
        },
    )
    db.commit()
    return explanation_payload
