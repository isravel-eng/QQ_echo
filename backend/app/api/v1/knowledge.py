"""Knowledge & Document Evidence Viewer routes (strict ACL on every read)."""

from __future__ import annotations

from uuid import UUID

from ai_engine.retrieval.hybrid import make_snippet
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.database.models import (
    EntityRecord,
    KnowledgeEntity,
    KnowledgeUnit,
    Project,
    Relationship,
    Source,
    SourceDocument,
)
from backend.app.database.session import get_db
from backend.app.envelope import AppError, fmt_dt, ok
from backend.app.security import AuthContext, authorized_document_clause, get_current_user

router = APIRouter(tags=["knowledge"])


@router.get("/knowledge/{knowledge_id}")
def get_knowledge(
    knowledge_id: UUID,
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.execute(
        select(KnowledgeUnit, SourceDocument, Source, Project)
        .join(SourceDocument, SourceDocument.id == KnowledgeUnit.document_id)
        .join(Source, Source.id == SourceDocument.source_id)
        .outerjoin(Project, Project.id == KnowledgeUnit.project_id)
        .where(
            KnowledgeUnit.id == knowledge_id,
            KnowledgeUnit.organization_id == auth.organization_id,
            authorized_document_clause(KnowledgeUnit.document_id, auth),
        )
    ).first()
    if row is None:
        raise AppError(404, "NOT_FOUND", "Knowledge record not found or access denied.")
    ku, doc, src, proj = row
    meta = ku.metadata_json or {}

    ents = db.scalars(
        select(EntityRecord)
        .join(KnowledgeEntity, KnowledgeEntity.entity_id == EntityRecord.id)
        .where(
            KnowledgeEntity.knowledge_id == ku.id,
            EntityRecord.organization_id == auth.organization_id,
        )
    ).all()

    superseded_by = db.scalar(
        select(KnowledgeUnit.id).where(
            KnowledgeUnit.supersedes_id == ku.id,
            KnowledgeUnit.organization_id == auth.organization_id,
        )
    )

    # Build version chain (previous + current + next)
    chain_ids: list[UUID] = []
    if ku.supersedes_id:
        chain_ids.append(ku.supersedes_id)
    chain_ids.append(ku.id)
    if superseded_by:
        chain_ids.append(superseded_by)
    chain_rows = db.scalars(
        select(KnowledgeUnit)
        .where(
            KnowledgeUnit.id.in_(chain_ids),
            KnowledgeUnit.organization_id == auth.organization_id,
            authorized_document_clause(KnowledgeUnit.document_id, auth),
        )
        .order_by(KnowledgeUnit.event_date.asc().nulls_last(), KnowledgeUnit.created_at.asc())
    ).all()

    return ok(
        {
            "knowledge_id": str(ku.id),
            "document_id": str(doc.id),
            "project_id": str(proj.id) if proj else None,
            "project": proj.name if proj else None,
            "knowledge_type": ku.knowledge_type,
            "content": ku.content,
            "chunk_index": ku.chunk_index,
            "event_date": fmt_dt(ku.event_date),
            "valid_from": fmt_dt(ku.valid_from),
            "valid_to": fmt_dt(ku.valid_to),
            "status": ku.status,
            "supersedes_id": str(ku.supersedes_id) if ku.supersedes_id else None,
            "superseded_by_id": str(superseded_by) if superseded_by else None,
            "source_reference": {
                "title": doc.title,
                "page": meta.get("page"),
                "section": meta.get("section"),
                "url": doc.source_url,
                "char_start": meta.get("char_start"),
                "char_end": meta.get("char_end"),
            },
            "entities": [{"name": e.name, "type": e.entity_type} for e in ents],
            "document": {
                "document_id": str(doc.id),
                "title": doc.title,
                "source_type": src.source_type,
                "author": doc.author,
                "source_url": doc.source_url,
            },
            "version_history": [
                {
                    "knowledge_id": str(v.id),
                    "status": v.status,
                    "event_date": fmt_dt(v.event_date),
                    "valid_from": fmt_dt(v.valid_from),
                    "valid_to": fmt_dt(v.valid_to),
                    "supersedes_id": str(v.supersedes_id) if v.supersedes_id else None,
                }
                for v in chain_rows
            ],
            "created_at": fmt_dt(ku.created_at),
        }
    )


@router.get("/knowledge/{knowledge_id}/related")
def get_related_knowledge(
    knowledge_id: UUID,
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ku = db.scalar(
        select(KnowledgeUnit).where(
            KnowledgeUnit.id == knowledge_id,
            KnowledgeUnit.organization_id == auth.organization_id,
            authorized_document_clause(KnowledgeUnit.document_id, auth),
        )
    )
    if ku is None:
        raise AppError(404, "NOT_FOUND", "Knowledge record not found or access denied.")

    rels = db.scalars(
        select(Relationship).where(
            Relationship.organization_id == auth.organization_id,
            (Relationship.source_knowledge_id == knowledge_id) | (Relationship.target_knowledge_id == knowledge_id),
        )
    ).all()

    items = []
    for r in rels:
        other_id = r.target_knowledge_id if r.source_knowledge_id == knowledge_id else r.source_knowledge_id
        other_row = db.execute(
            select(KnowledgeUnit, SourceDocument, Project)
            .join(SourceDocument, SourceDocument.id == KnowledgeUnit.document_id)
            .outerjoin(Project, Project.id == KnowledgeUnit.project_id)
            .where(
                KnowledgeUnit.id == other_id,
                KnowledgeUnit.organization_id == auth.organization_id,
                authorized_document_clause(KnowledgeUnit.document_id, auth),
            )
        ).first()
        if other_row is None:
            continue
        oku, odoc, oproj = other_row
        items.append(
            {
                "knowledge_id": str(oku.id),
                "document_id": str(odoc.id),
                "title": odoc.title,
                "project": oproj.name if oproj else None,
                "relationship_type": r.relationship_type,
                "confidence": round(float(r.confidence), 4),
                "requires_human_review": bool(r.requires_human_review),
                "snippet": make_snippet(oku.content, max_len=220),
                "event_date": fmt_dt(oku.event_date),
            }
        )
    return ok({"items": items})


@router.get("/documents/{document_id}")
def get_document(
    document_id: UUID,
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.execute(
        select(SourceDocument, Source, Project)
        .join(Source, Source.id == SourceDocument.source_id)
        .outerjoin(Project, Project.id == SourceDocument.project_id)
        .where(
            SourceDocument.id == document_id,
            SourceDocument.organization_id == auth.organization_id,
            authorized_document_clause(SourceDocument.id, auth),
        )
    ).first()
    if row is None:
        raise AppError(404, "NOT_FOUND", "Document not found or access denied.")
    doc, src, proj = row
    ku_count = int(
        db.scalar(
            select(func.count(KnowledgeUnit.id)).where(
                KnowledgeUnit.document_id == doc.id,
                KnowledgeUnit.organization_id == auth.organization_id,
            )
        )
        or 0
    )
    return ok(
        {
            "document_id": str(doc.id),
            "title": doc.title,
            "source_type": src.source_type,
            "source_name": src.name,
            "author": doc.author,
            "source_url": doc.source_url,
            "mime_type": doc.mime_type,
            "event_date": fmt_dt(doc.event_date),
            "project_id": str(proj.id) if proj else None,
            "project": proj.name if proj else None,
            "processing_status": doc.processing_status,
            "content_hash": doc.content_hash,
            "version": doc.version,
            "supersedes_document_id": str(doc.supersedes_document_id) if doc.supersedes_document_id else None,
            "knowledge_units_count": ku_count,
            "created_at": fmt_dt(doc.created_at),
        }
    )


@router.get("/documents/{document_id}/content")
def get_document_content(
    document_id: UUID,
    knowledge_id: UUID | None = Query(default=None),
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.scalar(
        select(SourceDocument).where(
            SourceDocument.id == document_id,
            SourceDocument.organization_id == auth.organization_id,
            authorized_document_clause(SourceDocument.id, auth),
        )
    )
    if doc is None:
        raise AppError(404, "NOT_FOUND", "Document not found or access denied.")

    pages_out = []
    cursor = 0
    raw_pages = doc.pages_json or [{"page": 1, "text": doc.raw_text}]
    for p in raw_pages:
        txt = str(p.get("text", ""))
        if not txt:
            continue
        if pages_out:
            cursor += 2
        pages_out.append({"page": int(p.get("page", 1)), "text": txt, "char_start": cursor, "char_end": cursor + len(txt)})
        cursor += len(txt)

    highlight = None
    if knowledge_id is not None:
        ku = db.scalar(
            select(KnowledgeUnit).where(
                KnowledgeUnit.id == knowledge_id,
                KnowledgeUnit.document_id == doc.id,
                KnowledgeUnit.organization_id == auth.organization_id,
            )
        )
        if ku is not None:
            meta = ku.metadata_json or {}
            highlight = {
                "page": meta.get("page"),
                "char_start": meta.get("char_start", 0),
                "char_end": meta.get("char_end", len(ku.content)),
            }

    filename = str((doc.metadata_json or {}).get("filename") or f"{doc.title}.txt")
    return ok(
        {
            "document_id": str(doc.id),
            "mime_type": doc.mime_type,
            "filename": filename,
            "text": doc.raw_text,
            "pages": pages_out,
            "highlight": highlight,
        }
    )
