"""Candidate matching and ACL filtering for Forgotten Knowledge Discovery."""

from __future__ import annotations

from dataclasses import dataclass

from ai_engine.config import EngineSettings, get_settings
from ai_engine.ingestion.entities import entity_key, entity_overlap, extract_entities
from ai_engine.retrieval.hybrid import is_authorized, score_relationship
from ai_engine.retrieval.keyword import score_keyword
from ai_engine.retrieval.semantic import score_semantic
from ai_engine.schemas.contracts import KnowledgeCandidate, ScoreComponents, TriggerKnowledge


@dataclass
class MatchedCandidate:
    candidate: KnowledgeCandidate
    components: ScoreComponents
    shared_entities: list[str]
    is_cross_project: bool


def match_candidates(
    trigger: TriggerKnowledge,
    authorized_candidates: list[KnowledgeCandidate],
    settings: EngineSettings | None = None,
) -> tuple[list[MatchedCandidate], int]:
    """Filter candidates by ACL/tenant + self-exclusion and compute all 4 relevance signals.

    Returns (matched_candidates, excluded_unauthorized_count).
    """
    cfg = settings or get_settings()
    allowed: list[KnowledgeCandidate] = []
    excluded_acl = 0
    for c in authorized_candidates:
        if c.knowledge_id == trigger.knowledge_id or c.document_id == trigger.document_id:
            continue
        if not is_authorized(c, trigger.organization_id, trigger.user_id):
            excluded_acl += 1
            continue
        allowed.append(c)

    if not allowed:
        return [], excluded_acl

    query_text = f"{trigger.title or ''}\n{trigger.content}".strip()
    t_entities = trigger.entities or [entity_key(e) for e in extract_entities(trigger.content, trigger.title)]

    sem_map = score_semantic(query_text, allowed, query_embedding=trigger.embedding, settings=cfg)
    kw_map = score_keyword(query_text, allowed)

    matched: list[MatchedCandidate] = []
    for c in allowed:
        c_entities = c.entities or [entity_key(e) for e in extract_entities(c.content, c.title)]
        e_score, shared = entity_overlap(t_entities, c_entities)
        g_score = score_relationship(trigger.knowledge_id, trigger.project_id, t_entities, c)
        is_cross = (
            trigger.project_id is not None
            and c.project_id is not None
            and trigger.project_id != c.project_id
        ) or (
            trigger.project_name is not None
            and c.project_name is not None
            and trigger.project_name.lower() != c.project_name.lower()
        )
        matched.append(
            MatchedCandidate(
                candidate=c,
                components=ScoreComponents(
                    semantic_similarity=round(sem_map.get(c.knowledge_id, 0.0), 4),
                    keyword_score=round(kw_map.get(c.knowledge_id, 0.0), 4),
                    entity_overlap=round(e_score, 4),
                    relationship_score=round(g_score, 4),
                ),
                shared_entities=shared,
                is_cross_project=is_cross,
            )
        )
    return matched, excluded_acl
