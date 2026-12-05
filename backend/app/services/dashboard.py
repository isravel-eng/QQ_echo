"""Real SQL-queried organizational dashboard metrics (never hardcoded)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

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
from backend.app.envelope import fmt_dt, utc_now_iso
from backend.app.security.acl import authorized_document_clause
from backend.app.security.auth import AuthContext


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
        .limit(5)
    )
    if project_id is not None:
        anom_stmt = anom_stmt.where(AnomalyEvent.project_id == project_id)
    anomalies = [
        {
            "project_id": str(a.project_id),
            "project": proj.name,
            "severity": a.severity,
            "anomaly_score": round(float(a.anomaly_score), 4),
            "reason_codes": list(a.reason_codes or []),
            "method": a.method,
            "model_version": a.model_version,
            "created_at": fmt_dt(a.created_at),
        }
        for a, proj in db.execute(anom_stmt).all()
    ]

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
