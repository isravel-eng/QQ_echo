"""ACL-enforced hybrid retrieval combining pgvector cosine distance, PostgreSQL FTS, and ai_engine RRF."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from ai_engine.schemas.contracts import (
    AccessPermissions,
    AuthorizedScope,
    KnowledgeCandidate,
    SearchFilters,
    SearchMatches,
    SimilarityRequest,
    SourceReference,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai_engine import embed_texts, search_historical
from backend.app.config import Settings, get_settings
from backend.app.database.models import (
    EntityRecord,
    KnowledgeEntity,
    KnowledgeUnit,
    Project,
    Relationship,
    Source,
    SourceDocument,
)
from backend.app.security.acl import authorized_document_clause
from backend.app.security.auth import AuthContext


def run_hybrid_search(
    db: Session,
    *,
    auth: AuthContext,
    query: str,
    project_ids: list[UUID] | None = None,
    source_types: list[str] | None = None,
    knowledge_types: list[str] | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = 10,
    settings: Settings | None = None,
) -> SearchMatches:
    """Execute SQL-level ACL + pgvector cosine + PostgreSQL FTS, then fuse via ai_engine RRF."""
    cfg = settings or get_settings()
    engine_cfg = cfg.to_engine_settings()

    q_vec = embed_texts([query], settings=engine_cfg)[0]

    # SQL expressions for pgvector cosine similarity (1 - cosine_distance) and PostgreSQL FTS rank.
    cos_sim_expr = (1.0 - KnowledgeUnit.embedding.cosine_distance(q_vec)).label("cos_sim")
    ts_query = func.websearch_to_tsquery("english", query)
    ts_vec = func.to_tsvector("english", func.coalesce(KnowledgeUnit.content, ""))
    fts_expr = func.ts_rank_cd(ts_vec, ts_query).label("fts_rank")

    # CRITICAL SECURITY BOUNDARY: organization_id + authorized_document_clause enforced INSIDE SQL!
    stmt = (
        select(KnowledgeUnit, SourceDocument, Source, Project, cos_sim_expr, fts_expr)
        .join(SourceDocument, SourceDocument.id == KnowledgeUnit.document_id)
        .join(Source, Source.id == SourceDocument.source_id)
        .outerjoin(Project, Project.id == KnowledgeUnit.project_id)
        .where(
            KnowledgeUnit.organization_id == auth.organization_id,
            authorized_document_clause(KnowledgeUnit.document_id, auth),
        )
    )

    if project_ids:
        stmt = stmt.where(KnowledgeUnit.project_id.in_(project_ids))
    if source_types:
        stmt = stmt.where(Source.source_type.in_(source_types))
    if knowledge_types:
        stmt = stmt.where(KnowledgeUnit.knowledge_type.in_(knowledge_types))
    if date_from is not None:
        stmt = stmt.where(KnowledgeUnit.event_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(KnowledgeUnit.event_date <= date_to)

    # Pull top authorized candidate pool by combined pgvector + FTS order for RRF fusion.
    pool_limit = max(40, limit * 4)
    rows = db.execute(
        stmt.order_by((func.coalesce(cos_sim_expr, 0.0) + func.coalesce(fts_expr, 0.0)).desc()).limit(pool_limit)
    ).all()

    if not rows:
        return SearchMatches(matches=[], fusion_method="rrf_k60")

    ku_ids = [ku.id for ku, *_ in rows]

    # Load entities and relationships for the authorized candidate pool in 2 batched queries.
    ent_rows = db.execute(
        select(KnowledgeEntity.knowledge_id, EntityRecord.entity_type, EntityRecord.normalized_name)
        .join(EntityRecord, EntityRecord.id == KnowledgeEntity.entity_id)
        .where(KnowledgeEntity.knowledge_id.in_(ku_ids))
    ).all()
    ents_by_ku: dict[UUID, list[str]] = {}
    for kid, etype, norm in ent_rows:
        ents_by_ku.setdefault(kid, []).append(f"{etype}:{norm}")

    rel_rows = db.execute(
        select(Relationship.source_knowledge_id, Relationship.target_knowledge_id, Relationship.relationship_type)
        .where(
            Relationship.organization_id == auth.organization_id,
            (Relationship.source_knowledge_id.in_(ku_ids)) | (Relationship.target_knowledge_id.in_(ku_ids)),
        )
    ).all()
    rels_by_ku: dict[UUID, list[UUID]] = {}
    for src_id, tgt_id, _rtype in rel_rows:
        rels_by_ku.setdefault(src_id, []).append(tgt_id)
        rels_by_ku.setdefault(tgt_id, []).append(src_id)

    candidates: list[KnowledgeCandidate] = []
    for ku, doc, src, proj, cos_sim, fts_rank in rows:
        meta = ku.metadata_json or {}
        candidates.append(
            KnowledgeCandidate(
                knowledge_id=ku.id,
                document_id=doc.id,
                organization_id=ku.organization_id,
                project_id=ku.project_id,
                project_name=proj.name if proj else None,
                knowledge_type=ku.knowledge_type,
                source_type=src.source_type,
                title=doc.title,
                content=ku.content,
                chunk_index=ku.chunk_index,
                event_date=ku.event_date,
                status=ku.status if ku.status in {"current", "superseded", "archived"} else "current",  # type: ignore[arg-type]
                outcome=ku.outcome if ku.outcome in {"resolved", "unresolved", "superseded", "contradicted", "unknown"} else "unknown",  # type: ignore[arg-type]
                source_reference=SourceReference(
                    title=doc.title,
                    page=meta.get("page"),
                    section=meta.get("section"),
                    url=doc.source_url,
                    char_start=meta.get("char_start"),
                    char_end=meta.get("char_end"),
                    document_id=doc.id,
                ),
                access_permissions=AccessPermissions(visibility="organization"),  # already SQL-ACL verified for auth
                entities=ents_by_ku.get(ku.id, []),
                semantic_similarity=max(0.0, min(1.0, float(cos_sim))) if cos_sim is not None else None,
                fts_score=float(fts_rank) if fts_rank is not None and float(fts_rank) > 0 else None,
                related_knowledge_ids=rels_by_ku.get(ku.id, []),
            )
        )

    return search_historical(
        SimilarityRequest(
            organization_id=auth.organization_id,
            user_id=auth.user_id,
            query_text=query,
            top_k=limit,
            filters=SearchFilters(
                project_ids=project_ids or [],
                source_types=source_types or [],
                knowledge_types=knowledge_types or [],
                date_from=date_from,
                date_to=date_to,
            ),
        ),
        AuthorizedScope(
            organization_id=auth.organization_id,
            user_id=auth.user_id,
            candidates=candidates,
        ),
        settings=engine_cfg,
        query_embedding=q_vec,
    )
