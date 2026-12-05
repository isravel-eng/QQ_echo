"""Grounded Ask Memory service: ACL retrieval -> AI synthesis -> Backend DB citation validation -> persistence."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from ai_engine.exceptions import LLMConfigurationError
from ai_engine.reasoning.llm_provider import LLMProvider
from ai_engine.schemas.contracts import ContextItem, ConversationState, ConversationTurn
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine import generate_answer
from backend.app.config import Settings, get_settings
from backend.app.database.models import Conversation, KnowledgeUnit, Message, Project, SourceDocument
from backend.app.envelope import AppError, fmt_dt
from backend.app.security.acl import authorized_document_clause
from backend.app.security.auth import AuthContext
from backend.app.services.audit import record_audit
from backend.app.services.retrieval import run_hybrid_search


def ask_memory(
    db: Session,
    *,
    auth: AuthContext,
    question: str,
    conversation_id: UUID | None = None,
    project_ids: list[UUID] | None = None,
    source_types: list[str] | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    settings: Settings | None = None,
    provider_override: LLMProvider | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()

    # 1. Load or create user/org-scoped conversation
    if conversation_id is not None:
        conv = db.scalar(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.organization_id == auth.organization_id,
                Conversation.user_id == auth.user_id,
            )
        )
        if conv is None:
            raise AppError(404, "NOT_FOUND", "Conversation not found.")
    else:
        conv = Conversation(organization_id=auth.organization_id, user_id=auth.user_id)
        db.add(conv)
        db.flush()

    prev_msgs = db.scalars(
        select(Message).where(Message.conversation_id == conv.id).order_by(Message.created_at.asc()).limit(10)
    ).all()
    conv_state = ConversationState(
        conversation_id=conv.id,
        turns=[ConversationTurn(role=m.role, content=m.content) for m in prev_msgs if m.role in {"user", "assistant"}],  # type: ignore[arg-type]
    )

    # 2. Retrieve ONLY authorized context via hybrid search
    search_res = run_hybrid_search(
        db,
        auth=auth,
        query=question,
        project_ids=project_ids,
        source_types=source_types,
        date_from=date_from,
        date_to=date_to,
        limit=6,
        settings=cfg,
    )

    context_items: list[ContextItem] = []
    if search_res.matches:
        kids = [m.knowledge_id for m in search_res.matches]
        rows = db.execute(
            select(KnowledgeUnit, SourceDocument, Project)
            .join(SourceDocument, SourceDocument.id == KnowledgeUnit.document_id)
            .outerjoin(Project, Project.id == KnowledgeUnit.project_id)
            .where(
                KnowledgeUnit.id.in_(kids),
                KnowledgeUnit.organization_id == auth.organization_id,
                authorized_document_clause(KnowledgeUnit.document_id, auth),
            )
        ).all()
        row_map = {ku.id: (ku, doc, proj) for ku, doc, proj in rows}
        for m in search_res.matches:
            if m.knowledge_id not in row_map:
                continue
            ku, doc, proj = row_map[m.knowledge_id]
            meta = ku.metadata_json or {}
            context_items.append(
                ContextItem(
                    knowledge_id=ku.id,
                    document_id=doc.id,
                    title=doc.title,
                    content=ku.content,
                    project_name=proj.name if proj else None,
                    event_date=ku.event_date,
                    page=meta.get("page"),
                    section=meta.get("section"),
                    rank_score=m.similarity_score,
                )
            )

    # 3. Call AI orchestrator (surface configuration errors explicitly — never silently pretend Mock ran)
    try:
        grounded = generate_answer(
            question,
            context_items,
            conversation_state=conv_state,
            settings=cfg.to_engine_settings(),
            provider=provider_override,
        )
    except LLMConfigurationError as exc:
        raise AppError(503, "LLM_CONFIGURATION_ERROR", str(exc)) from exc

    # 4. Backend authoritative citation validation against PostgreSQL (ACL + stored passage + C9 quote->snippet)
    validated_citations: list[dict[str, Any]] = []
    for cite in grounded.citations:
        row = db.execute(
            select(KnowledgeUnit, SourceDocument, Project)
            .join(SourceDocument, SourceDocument.id == KnowledgeUnit.document_id)
            .outerjoin(Project, Project.id == KnowledgeUnit.project_id)
            .where(
                KnowledgeUnit.id == cite.knowledge_id,
                KnowledgeUnit.document_id == cite.document_id,
                KnowledgeUnit.organization_id == auth.organization_id,
                authorized_document_clause(KnowledgeUnit.document_id, auth),
            )
        ).first()
        if row is None:
            continue
        ku, doc, proj = row
        # Exact quote verification against stored chunk text
        if cite.quote not in ku.content:
            continue
        meta = ku.metadata_json or {}
        validated_citations.append(
            {
                "knowledge_id": str(ku.id),
                "document_id": str(doc.id),
                "title": doc.title,
                "page": meta.get("page"),
                "section": meta.get("section"),
                "snippet": cite.quote,  # C9: map validated AI quote -> public snippet
                "project": proj.name if proj else None,
                "event_date": fmt_dt(ku.event_date),
            }
        )

    insufficient = grounded.insufficient_evidence
    confidence = grounded.confidence
    answer_text = grounded.answer
    if not insufficient and not validated_citations:
        insufficient = True
        confidence = "insufficient"
        answer_text = (
            "Insufficient verifiable evidence in authorized organizational memory. "
            "No citations passed backend source verification."
        )

    # 5. Persist conversation messages
    db.add(Message(conversation_id=conv.id, role="user", content=question, citations=[]))
    assistant_msg = Message(
        conversation_id=conv.id,
        role="assistant",
        content=answer_text,
        citations=validated_citations,
        metadata_json={"confidence": confidence, "insufficient_evidence": insufficient, "provider": grounded.provider.model_dump()},
    )
    db.add(assistant_msg)
    record_audit(
        db,
        organization_id=auth.organization_id,
        actor_id=auth.user_id,
        action="ask_memory",
        resource_type="conversation",
        resource_id=conv.id,
        metadata={"confidence": confidence, "citations_count": len(validated_citations)},
    )
    db.commit()

    return {
        "conversation_id": str(conv.id),
        "message_id": str(assistant_msg.id),
        "answer": answer_text,
        "confidence": confidence,
        "insufficient_evidence": insufficient,
        "citations": validated_citations,
        "follow_up_suggestions": grounded.follow_up_suggestions,
        "provider": {
            "name": grounded.provider.name,
            "mode": grounded.provider.mode,
            "model": grounded.provider.model,
            "target_type": grounded.provider.target_type,
            "note": grounded.provider.note,
            "fallback_used": grounded.provider.fallback_used,
            "fallback_reason": grounded.provider.fallback_reason,
            "usage": grounded.provider.usage,
        },
    }
