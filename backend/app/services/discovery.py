"""Discovery feed, detail, and validated feedback lifecycle service."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from ai_engine.retrieval.hybrid import make_snippet
from sqlalchemy import desc, select
from sqlalchemy.orm import Session, aliased

from backend.app.database.models import (
    DiscoveryCandidateRecord,
    DiscoveryRun,
    KnowledgeUnit,
    Project,
    SourceDocument,
)
from backend.app.envelope import AppError, fmt_dt
from backend.app.security.acl import authorized_document_clause
from backend.app.security.auth import AuthContext
from backend.app.services.audit import record_audit

# Allowed discovery status transitions (C2 / Team 2 §7).
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "candidate": {"surfaced", "confirmed_useful", "dismissed", "resolved"},
    "surfaced": {"confirmed_useful", "dismissed", "resolved"},
    "confirmed_useful": {"resolved", "dismissed"},
    "dismissed": {"confirmed_useful", "surfaced"},
    "resolved": {"confirmed_useful"},
}


def _serialize_item(
    dc: DiscoveryCandidateRecord,
    trig_ku: KnowledgeUnit,
    trig_doc: SourceDocument,
    trig_proj: Project | None,
    cand_ku: KnowledgeUnit,
    cand_doc: SourceDocument,
    cand_proj: Project | None,
) -> dict[str, Any]:
    meta = cand_ku.metadata_json or {}
    return {
        "discovery_id": str(dc.id),
        "discovery_run_id": str(dc.discovery_run_id) if dc.discovery_run_id else None,
        "trigger_knowledge_id": str(trig_ku.id),
        "trigger": {
            "knowledge_id": str(trig_ku.id),
            "document_id": str(trig_doc.id),
            "title": trig_doc.title,
            "project": trig_proj.name if trig_proj else None,
            "project_id": str(trig_proj.id) if trig_proj else None,
            "event_date": fmt_dt(trig_ku.event_date),
            "snippet": make_snippet(trig_ku.content, max_len=240),
        },
        "knowledge_id": str(cand_ku.id),
        "document_id": str(cand_doc.id),
        "title": cand_doc.title,
        "historical_project": cand_proj.name if cand_proj else None,
        "historical_project_id": str(cand_proj.id) if cand_proj else None,
        "relevance_score": round(float(dc.relevance_score), 4),
        "overlooked_score": round(float(dc.overlooked_score), 4),
        "score_components": dc.score_components or {},
        "discovery_reason": list(dc.discovery_reason or []),
        "historical_outcome": dc.historical_outcome,
        "historical_date": fmt_dt(cand_ku.event_date),
        "source_reference": {
            "title": cand_doc.title,
            "page": meta.get("page"),
            "section": meta.get("section"),
            "url": cand_doc.source_url,
            "char_start": meta.get("char_start"),
            "char_end": meta.get("char_end"),
        },
        "snippet": make_snippet(cand_ku.content, max_len=280),
        "status": dc.status,
        "requires_review": bool(dc.requires_review),
        "feedback": dc.feedback,
        "reviewer_id": str(dc.reviewer_id) if dc.reviewer_id else None,
        "feedback_at": fmt_dt(dc.feedback_at),
        "created_at": fmt_dt(dc.created_at),
    }


def _base_discovery_query(auth: AuthContext):
    TrigKU = aliased(KnowledgeUnit)
    TrigDoc = aliased(SourceDocument)
    TrigProj = aliased(Project)
    CandKU = aliased(KnowledgeUnit)
    CandDoc = aliased(SourceDocument)
    CandProj = aliased(Project)

    stmt = (
        select(DiscoveryCandidateRecord, TrigKU, TrigDoc, TrigProj, CandKU, CandDoc, CandProj)
        .join(TrigKU, TrigKU.id == DiscoveryCandidateRecord.trigger_knowledge_id)
        .join(TrigDoc, TrigDoc.id == TrigKU.document_id)
        .outerjoin(TrigProj, TrigProj.id == TrigKU.project_id)
        .join(CandKU, CandKU.id == DiscoveryCandidateRecord.candidate_knowledge_id)
        .join(CandDoc, CandDoc.id == CandKU.document_id)
        .outerjoin(CandProj, CandProj.id == CandKU.project_id)
        .where(
            DiscoveryCandidateRecord.organization_id == auth.organization_id,
            authorized_document_clause(TrigKU.document_id, auth),
            authorized_document_clause(CandKU.document_id, auth),
        )
    )
    return stmt, TrigKU, CandKU


def list_discoveries(
    db: Session,
    *,
    auth: AuthContext,
    status: str | None = None,
    project_id: UUID | None = None,
    sort: str = "relevance",
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int | None]:
    stmt, TrigKU, CandKU = _base_discovery_query(auth)
    if status:
        stmt = stmt.where(DiscoveryCandidateRecord.status == status)
    if project_id is not None:
        stmt = stmt.where((TrigKU.project_id == project_id) | (CandKU.project_id == project_id))

    if sort == "overlooked":
        stmt = stmt.order_by(desc(DiscoveryCandidateRecord.overlooked_score), desc(DiscoveryCandidateRecord.relevance_score))
    elif sort == "recent":
        stmt = stmt.order_by(desc(DiscoveryCandidateRecord.created_at))
    else:
        stmt = stmt.order_by(desc(DiscoveryCandidateRecord.relevance_score), desc(DiscoveryCandidateRecord.overlooked_score))

    rows = db.execute(stmt.offset(offset).limit(limit + 1)).all()
    has_more = len(rows) > limit
    items = [_serialize_item(*r) for r in rows[:limit]]
    return items, (offset + limit if has_more else None)


def get_discovery_detail(db: Session, *, auth: AuthContext, discovery_id: UUID) -> dict[str, Any]:
    stmt, _, _ = _base_discovery_query(auth)
    row = db.execute(stmt.where(DiscoveryCandidateRecord.id == discovery_id)).first()
    if row is None:
        raise AppError(404, "NOT_FOUND", "Discovery candidate not found.")
    dc, trig_ku, trig_doc, trig_proj, cand_ku, cand_doc, cand_proj = row
    data = _serialize_item(dc, trig_ku, trig_doc, trig_proj, cand_ku, cand_doc, cand_proj)
    run = db.get(DiscoveryRun, dc.discovery_run_id) if dc.discovery_run_id else None
    reasons = data["discovery_reason"]
    data.update(
        {
            "trigger_content": trig_ku.content,
            "historical_content": cand_ku.content,
            "explanation": (
                f"Matched historical record from {data['historical_project'] or 'organizational memory'} "
                f"based on: {', '.join(reasons)}."
                if reasons
                else "Matched based on semantic and contextual similarity."
            ),
            "scoring": {
                "weights": run.weights_json if run else {"semantic_similarity": 0.45, "keyword_score": 0.25, "entity_overlap": 0.15, "relationship_score": 0.15},
                "formula": run.formula if run else "0.45*S + 0.25*K + 0.15*E + 0.15*G",
                "overlooked_formula": run.overlooked_formula if run else "relevance * (0.12 + 0.76*factor + resolved_boost)",
                "note": "Relevance and overlooked scores are ranking scores in [0, 1], not probabilities.",
            },
        }
    )
    return data


def submit_discovery_feedback(
    db: Session,
    *,
    auth: AuthContext,
    discovery_id: UUID,
    new_status: str,
    feedback: str | None,
) -> dict[str, Any]:
    stmt, _, _ = _base_discovery_query(auth)
    row = db.execute(stmt.where(DiscoveryCandidateRecord.id == discovery_id)).first()
    if row is None:
        raise AppError(404, "NOT_FOUND", "Discovery candidate not found.")
    dc = row[0]

    if new_status != dc.status and new_status not in ALLOWED_TRANSITIONS.get(dc.status, set()):
        raise AppError(
            409,
            "CONFLICT",
            f"Invalid discovery status transition from '{dc.status}' to '{new_status}'.",
        )

    prev_status = dc.status
    dc.status = new_status
    if feedback is not None:
        dc.feedback = feedback
    dc.reviewer_id = auth.user_id
    dc.feedback_at = datetime.now(timezone.utc)
    record_audit(
        db,
        organization_id=auth.organization_id,
        actor_id=auth.user_id,
        action="discovery_feedback",
        resource_type="discovery_candidate",
        resource_id=dc.id,
        metadata={"from_status": prev_status, "to_status": new_status},
    )
    db.commit()
    return _serialize_item(*row)
