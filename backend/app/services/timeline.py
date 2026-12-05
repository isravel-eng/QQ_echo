"""Timeline & Decisions ledger services with supersession and conflict provenance."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from ai_engine.retrieval.hybrid import make_snippet
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.database.models import (
    Decision,
    Event,
    KnowledgeUnit,
    Project,
    Relationship,
    SourceDocument,
    User,
)
from backend.app.envelope import AppError, fmt_dt
from backend.app.security.acl import authorized_document_clause
from backend.app.security.auth import AuthContext


def list_timeline(
    db: Session,
    *,
    auth: AuthContext,
    project_id: UUID | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    event_type: str | None = None,
    limit: int = 30,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int | None]:
    stmt = (
        select(Event, Project)
        .outerjoin(Project, Project.id == Event.project_id)
        .where(
            Event.organization_id == auth.organization_id,
            authorized_document_clause(Event.document_id, auth),
        )
    )
    if project_id is not None:
        stmt = stmt.where(Event.project_id == project_id)
    if date_from is not None:
        stmt = stmt.where(Event.event_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(Event.event_date <= date_to)
    if event_type:
        stmt = stmt.where(Event.event_type == event_type)

    rows = db.execute(
        stmt.order_by(desc(Event.event_date).nulls_last(), desc(Event.created_at)).offset(offset).limit(limit + 1)
    ).all()
    has_more = len(rows) > limit
    sliced = rows[:limit]

    kids = [ev.knowledge_id for ev, _ in sliced]
    rel_map: dict[UUID, dict[str, Any]] = {}
    if kids:
        rels = db.scalars(
            select(Relationship)
            .where(
                Relationship.organization_id == auth.organization_id,
                Relationship.source_knowledge_id.in_(kids),
                Relationship.relationship_type.in_(["supersedes", "contradicts", "resolved_by", "caused_by"]),
            )
            .order_by(desc(Relationship.confidence))
        ).all()
        for r in rels:
            rel_map.setdefault(
                r.source_knowledge_id,
                {
                    "relationship_type": r.relationship_type,
                    "related_knowledge_id": str(r.target_knowledge_id),
                    "rationale": r.explanation,
                    "requires_human_review": bool(r.requires_human_review),
                },
            )

    items = [
        {
            "event_id": str(ev.id),
            "title": ev.title,
            "event_type": ev.event_type,
            "project_id": str(ev.project_id) if ev.project_id else None,
            "project": proj.name if proj else None,
            "event_date": fmt_dt(ev.event_date),
            "created_at": fmt_dt(ev.created_at),
            "status": ev.status,
            "knowledge_id": str(ev.knowledge_id),
            "source_document_id": str(ev.document_id),  # C5: documented canonical timeline field
            "relationship": rel_map.get(ev.knowledge_id),
        }
        for ev, proj in sliced
    ]
    return items, (offset + limit if has_more else None)


def _serialize_decision(
    db: Session,
    dec: Decision,
    proj: Project | None,
    owner: User | None,
) -> dict[str, Any]:
    superseded_by = db.scalar(
        select(Decision.id).where(
            Decision.supersedes_id == dec.id,
            Decision.organization_id == dec.organization_id,
        )
    )
    return {
        "decision_id": str(dec.id),
        "title": dec.title,
        "statement": dec.statement,
        "rationale": dec.rationale,
        "decision_date": fmt_dt(dec.decision_date),
        "status": dec.status,
        "owner": {"id": str(owner.id), "name": owner.name} if owner else None,
        "project_id": str(dec.project_id) if dec.project_id else None,
        "project": proj.name if proj else None,
        "knowledge_id": str(dec.knowledge_id),
        "supersedes_id": str(dec.supersedes_id) if dec.supersedes_id else None,
        "superseded_by_id": str(superseded_by) if superseded_by else None,
    }


def list_decisions(
    db: Session,
    *,
    auth: AuthContext,
    status: str | None = None,
    project_id: UUID | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int | None]:
    stmt = (
        select(Decision, Project, User)
        .join(KnowledgeUnit, KnowledgeUnit.id == Decision.knowledge_id)
        .outerjoin(Project, Project.id == Decision.project_id)
        .outerjoin(User, User.id == Decision.owner_user_id)
        .where(
            Decision.organization_id == auth.organization_id,
            authorized_document_clause(KnowledgeUnit.document_id, auth),
        )
    )
    if status:
        stmt = stmt.where(Decision.status == status)
    if project_id is not None:
        stmt = stmt.where(Decision.project_id == project_id)

    rows = db.execute(
        stmt.order_by(desc(Decision.decision_date).nulls_last(), desc(Decision.created_at)).offset(offset).limit(limit + 1)
    ).all()
    has_more = len(rows) > limit
    items = [_serialize_decision(db, dec, proj, owner) for dec, proj, owner in rows[:limit]]
    return items, (offset + limit if has_more else None)


def get_decision_detail(db: Session, *, auth: AuthContext, decision_id: UUID) -> dict[str, Any]:
    row = db.execute(
        select(Decision, Project, User, KnowledgeUnit, SourceDocument)
        .join(KnowledgeUnit, KnowledgeUnit.id == Decision.knowledge_id)
        .join(SourceDocument, SourceDocument.id == KnowledgeUnit.document_id)
        .outerjoin(Project, Project.id == Decision.project_id)
        .outerjoin(User, User.id == Decision.owner_user_id)
        .where(
            Decision.id == decision_id,
            Decision.organization_id == auth.organization_id,
            authorized_document_clause(KnowledgeUnit.document_id, auth),
        )
    ).first()
    if row is None:
        raise AppError(404, "NOT_FOUND", "Decision not found.")
    dec, proj, owner, ku, doc = row
    data = _serialize_decision(db, dec, proj, owner)

    def _load_linked(did: UUID | None) -> dict[str, Any] | None:
        if did is None:
            return None
        r = db.execute(
            select(Decision, Project, User)
            .join(KnowledgeUnit, KnowledgeUnit.id == Decision.knowledge_id)
            .outerjoin(Project, Project.id == Decision.project_id)
            .outerjoin(User, User.id == Decision.owner_user_id)
            .where(
                Decision.id == did,
                Decision.organization_id == auth.organization_id,
                authorized_document_clause(KnowledgeUnit.document_id, auth),
            )
        ).first()
        return _serialize_decision(db, *r) if r else None

    sup_by = db.scalar(
        select(Decision.id).where(
            Decision.supersedes_id == dec.id,
            Decision.organization_id == auth.organization_id,
        )
    )
    data["previous_decision"] = _load_linked(dec.supersedes_id)
    data["superseding_decision"] = _load_linked(sup_by)
    data["evidence"] = [
        {
            "knowledge_id": str(ku.id),
            "document_id": str(doc.id),
            "title": doc.title,
            "snippet": make_snippet(ku.content, max_len=300),
        }
    ]

    # Conflicts involving this decision's knowledge unit
    conflict_rows = db.scalars(
        select(Relationship).where(
            Relationship.organization_id == auth.organization_id,
            Relationship.relationship_type == "contradicts",
            (Relationship.source_knowledge_id == ku.id) | (Relationship.target_knowledge_id == ku.id),
        )
    ).all()
    conflicts: list[dict[str, Any]] = []
    for rel in conflict_rows:
        other_kid = rel.target_knowledge_id if rel.source_knowledge_id == ku.id else rel.source_knowledge_id
        other_dec = db.scalar(
            select(Decision)
            .join(KnowledgeUnit, KnowledgeUnit.id == Decision.knowledge_id)
            .where(
                Decision.knowledge_id == other_kid,
                Decision.organization_id == auth.organization_id,
                authorized_document_clause(KnowledgeUnit.document_id, auth),
            )
        )
        if other_dec is not None:
            conflicts.append(
                {
                    "relationship_type": rel.relationship_type,
                    "other_decision_id": str(other_dec.id),
                    "other_title": other_dec.title,
                    "explanation": rel.explanation or "Opposing statements detected on overlapping topic.",
                    "requires_human_review": bool(rel.requires_human_review),
                }
            )
    data["conflicts"] = conflicts
    return data
