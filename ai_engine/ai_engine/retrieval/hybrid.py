"""Hybrid retrieval: ACL filter -> metadata filter -> semantic + keyword + entity + relationship -> RRF."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from ai_engine.config import EngineSettings, get_settings
from ai_engine.ingestion.entities import entity_key, entity_overlap, extract_entities
from ai_engine.retrieval.keyword import score_keyword
from ai_engine.retrieval.rrf import reciprocal_rank_fusion
from ai_engine.retrieval.semantic import score_semantic
from ai_engine.schemas.contracts import (
    AuthorizedScope,
    KnowledgeCandidate,
    SearchFilters,
    SearchMatch,
    SearchMatches,
    SimilarityRequest,
)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def is_authorized(candidate: KnowledgeCandidate, organization_id: UUID, user_id: UUID | None) -> bool:
    """Defense-in-depth ACL check (Backend enforces ACL in SQL first; engine also refuses leaks)."""
    if candidate.organization_id != organization_id:
        return False
    perms = candidate.access_permissions
    if perms.visibility == "organization":
        return True
    if user_id is None:
        return False
    return user_id in perms.allowed_user_ids


def _matches_filters(c: KnowledgeCandidate, filters: SearchFilters) -> bool:
    allowed_projects: set[UUID] = set(filters.project_ids)
    if filters.project_id is not None:
        allowed_projects.add(filters.project_id)
    if allowed_projects and c.project_id not in allowed_projects:
        return False
    if filters.source_types and (c.source_type or "") not in filters.source_types:
        return False
    if filters.knowledge_types and c.knowledge_type not in filters.knowledge_types:
        return False
    ev = _as_utc(c.event_date)
    if filters.date_from is not None:
        if ev is None or ev < _as_utc(filters.date_from):  # type: ignore[operator]
            return False
    if filters.date_to is not None:
        if ev is None or ev > _as_utc(filters.date_to):  # type: ignore[operator]
            return False
    if filters.date_before is not None:
        if ev is None or ev >= _as_utc(filters.date_before):  # type: ignore[operator]
            return False
    return True


def score_relationship(
    query_knowledge_id: UUID | None,
    query_project_id: UUID | None,
    query_entities: list[str],
    candidate: KnowledgeCandidate,
) -> float:
    """Relationship/context score in [0, 1] from explicit graph edges + shared technologies/systems."""
    score = 0.0
    if query_knowledge_id and query_knowledge_id in candidate.related_knowledge_ids:
        score += 0.65
    if candidate.related_knowledge_ids:
        score += min(0.20, 0.05 * len(candidate.related_knowledge_ids))
    # Shared technical component/concept context boosts relationship signal even across projects.
    cand_ents = candidate.entities or [entity_key(e) for e in extract_entities(candidate.content, candidate.title)]
    q_tech = {e for e in query_entities if e.startswith(("technology:", "concept:"))}
    c_tech = {e for e in cand_ents if e.startswith(("technology:", "concept:"))}
    if q_tech and c_tech:
        shared_ratio = len(q_tech & c_tech) / max(1, min(len(q_tech), len(c_tech)))
        score += 0.50 * shared_ratio
    if query_project_id and candidate.project_id == query_project_id:
        score += 0.15
    if candidate.outcome == "resolved":
        score += 0.10
    return round(min(1.0, score), 6)


def make_snippet(content: str, max_len: int = 240) -> str:
    clean = " ".join(content.split())
    if len(clean) <= max_len:
        return clean
    cut = clean[:max_len].rsplit(" ", 1)[0]
    return cut + "..."


def search_historical(
    request: SimilarityRequest,
    authorized_scope: AuthorizedScope,
    settings: EngineSettings | None = None,
    query_embedding: list[float] | None = None,
) -> SearchMatches:
    """Hybrid retrieval over authorized candidates using semantic + keyword + entity + relationship + RRF."""
    cfg = settings or get_settings()
    warnings: list[str] = []

    if request.organization_id != authorized_scope.organization_id:
        return SearchMatches(matches=[], warnings=["organization_scope_mismatch"])

    user_id = request.user_id or authorized_scope.user_id
    authorized = [c for c in authorized_scope.candidates if is_authorized(c, authorized_scope.organization_id, user_id)]
    if len(authorized) < len(authorized_scope.candidates):
        warnings.append(f"acl_excluded:{len(authorized_scope.candidates) - len(authorized)}")

    filtered = [
        c
        for c in authorized
        if c.knowledge_id != request.query_knowledge_id and _matches_filters(c, request.filters)
    ]
    if not filtered:
        return SearchMatches(matches=[], warnings=warnings)

    q_entities = [entity_key(e) for e in extract_entities(request.query_text)]
    sem_scores = score_semantic(request.query_text, filtered, query_embedding=query_embedding, settings=cfg)
    kw_scores = score_keyword(request.query_text, filtered)

    ent_scores: dict[UUID, float] = {}
    rel_scores: dict[UUID, float] = {}
    by_id: dict[UUID, KnowledgeCandidate] = {}
    for c in filtered:
        by_id[c.knowledge_id] = c
        c_ents = c.entities or [entity_key(e) for e in extract_entities(c.content, c.title)]
        e_score, _ = entity_overlap(q_entities, c_ents)
        ent_scores[c.knowledge_id] = round(e_score, 6)
        rel_scores[c.knowledge_id] = score_relationship(
            request.query_knowledge_id, request.filters.project_id, q_entities, c
        )

    def _ranked(score_map: dict[UUID, float], min_val: float = 0.0) -> list[UUID]:
        items = [(kid, sc) for kid, sc in score_map.items() if sc > min_val]
        items.sort(key=lambda kv: (-round(kv[1], 12), str(kv[0])))
        return [kid for kid, _ in items]

    rankings = {
        "semantic": _ranked(sem_scores, 0.0),
        "keyword": _ranked(kw_scores, 0.0),
        "entity": _ranked(ent_scores, 0.0),
        "relationship": _ranked(rel_scores, 0.0),
    }
    signal_weights = {
        "semantic": cfg.discovery_weights.semantic,
        "keyword": cfg.discovery_weights.keyword,
        "entity": cfg.discovery_weights.entity,
        "relationship": cfg.discovery_weights.relationship,
    }
    fused, ranks_by_item = reciprocal_rank_fusion(rankings, k=60, signal_weights=signal_weights)

    # Blend normalized RRF with weighted component score so weakly matching noise still has a low similarity_score
    # while rank ordering remains driven by RRF + strong component agreement.
    matches: list[SearchMatch] = []
    for rank_idx, (kid, rrf_score, rrf_norm) in enumerate(fused[: request.top_k], start=1):
        c = by_id[kid]
        s = sem_scores.get(kid, 0.0)
        k_sc = kw_scores.get(kid, 0.0)
        e_sc = ent_scores.get(kid, 0.0)
        g_sc = rel_scores.get(kid, 0.0)
        weighted = (
            cfg.discovery_weights.semantic * s
            + cfg.discovery_weights.keyword * k_sc
            + cfg.discovery_weights.entity * e_sc
            + cfg.discovery_weights.relationship * g_sc
        )
        # Keep similarity_score meaningful even for a 1-candidate result set (where rrf_norm=1.0).
        similarity_score = round(min(1.0, 0.45 * rrf_norm + 0.55 * weighted), 4)
        matches.append(
            SearchMatch(
                knowledge_id=c.knowledge_id,
                document_id=c.document_id,
                project_id=c.project_id,
                project_name=c.project_name,
                knowledge_type=c.knowledge_type,
                title=c.title or c.source_reference.title,
                snippet=make_snippet(c.content),
                semantic_similarity=round(s, 4),
                keyword_score=round(k_sc, 4),
                entity_overlap=round(e_sc, 4),
                relationship_score=round(g_sc, 4),
                rrf_score=rrf_score,
                similarity_score=similarity_score,
                rank=rank_idx,
                source_reference=c.source_reference,
                event_date=c.event_date,
                ranks_by_signal=ranks_by_item.get(kid, {}),
            )
        )
    return SearchMatches(matches=matches, fusion_method="rrf_k60", warnings=warnings)
