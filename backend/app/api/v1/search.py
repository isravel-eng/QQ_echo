"""Search, Ask Memory, and conversation history routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.database.models import Conversation, Message
from backend.app.database.session import get_db
from backend.app.envelope import AppError, fmt_dt, ok
from backend.app.schemas.api import AskRequest, SearchRequest
from backend.app.security import AuthContext, get_current_user
from backend.app.services.ask import ask_memory
from backend.app.services.retrieval import run_hybrid_search

router = APIRouter(tags=["search"])


@router.post("/search")
def search(
    payload: SearchRequest,
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    res = run_hybrid_search(
        db,
        auth=auth,
        query=payload.query,
        project_ids=payload.filters.project_ids,
        source_types=payload.filters.source_types,
        knowledge_types=payload.filters.knowledge_types,
        date_from=payload.filters.date_from,
        date_to=payload.filters.date_to,
        limit=payload.limit,
        settings=settings,
    )
    return ok(
        {
            "results": [
                {
                    "knowledge_id": str(m.knowledge_id),
                    "document_id": str(m.document_id),
                    "title": m.title or "Untitled",
                    "project": m.project_name,
                    "content_snippet": m.snippet,
                    "similarity_score": m.similarity_score,
                    "score_components": {
                        "semantic_similarity": m.semantic_similarity,
                        "keyword_score": m.keyword_score,
                        "entity_overlap": m.entity_overlap,
                        "relationship_score": m.relationship_score,
                        "rrf_score": m.rrf_score,
                    },
                    "source": {
                        "document_id": str(m.document_id),
                        "document_title": m.source_reference.title or m.title or "Untitled",
                        "page": m.source_reference.page,
                        "section": m.source_reference.section,
                    },
                    "event_date": fmt_dt(m.event_date),
                    "knowledge_type": m.knowledge_type,
                }
                for m in res.matches
            ],
            "next_cursor": None,
        }
    )


@router.post("/ask")
def ask(
    payload: AskRequest,
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    data = ask_memory(
        db,
        auth=auth,
        question=payload.question,
        conversation_id=payload.conversation_id,
        project_ids=payload.filters.project_ids,
        source_types=payload.filters.source_types,
        date_from=payload.filters.date_from,
        date_to=payload.filters.date_to,
        settings=settings,
    )
    return ok(data)


@router.get("/conversations/{conversation_id}")
def get_conversation(
    conversation_id: UUID,
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == auth.organization_id,
            Conversation.user_id == auth.user_id,
        )
    )
    if conv is None:
        raise AppError(404, "NOT_FOUND", "Conversation not found.")
    msgs = db.scalars(
        select(Message).where(Message.conversation_id == conv.id).order_by(Message.created_at.asc())
    ).all()
    return ok(
        {
            "conversation_id": str(conv.id),
            "messages": [
                {
                    "id": str(m.id),
                    "role": m.role,
                    "content": m.content,
                    "citations": m.citations or [],
                    "created_at": fmt_dt(m.created_at),
                }
                for m in msgs
            ],
        }
    )
