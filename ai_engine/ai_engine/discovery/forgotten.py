"""Forgotten Knowledge Discovery entry point: discover(trigger, authorized_candidates)."""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from ai_engine.config import EngineSettings, get_settings
from ai_engine.discovery.matcher import match_candidates
from ai_engine.discovery.ranking import rank_discovery_candidates
from ai_engine.schemas.contracts import DiscoveryResult, KnowledgeCandidate, TriggerKnowledge


def discover(
    trigger_knowledge: TriggerKnowledge,
    authorized_historical_candidates: list[KnowledgeCandidate],
    settings: EngineSettings | None = None,
    now: datetime | None = None,
) -> DiscoveryResult:
    """Find and explain potentially overlooked historical knowledge across projects."""
    cfg = settings or get_settings()
    matched, excluded_acl = match_candidates(trigger_knowledge, authorized_historical_candidates, settings=cfg)
    ranked = rank_discovery_candidates(trigger_knowledge, matched, settings=cfg, now=now)

    w = cfg.discovery_weights
    ow = cfg.overlooked_weights
    notes = [
        "relevance_score and overlooked_score are ranking scores in [0, 1], not probabilities.",
        "Initial weights are configurable proposals calibrated on the synthetic demo corpus.",
    ]
    if excluded_acl:
        notes.append(f"Excluded {excluded_acl} candidate(s) outside organization/user ACL scope.")
    if not ranked:
        notes.append("No historical candidates exceeded the configured relevance threshold.")

    return DiscoveryResult(
        discovery_run_id=uuid4(),
        trigger_knowledge_id=trigger_knowledge.knowledge_id,
        status="candidate",
        candidates=ranked,
        weights={
            "semantic_similarity": w.semantic,
            "keyword_score": w.keyword,
            "entity_overlap": w.entity,
            "relationship_score": w.relationship,
        },
        formula=f"{w.semantic}*S + {w.keyword}*K + {w.entity}*E + {w.relationship}*G",
        overlooked_formula=(
            f"relevance * ({ow.cross_project}*cross_project + {ow.low_exposure}*low_exposure "
            f"+ {ow.reuse_gap}*reuse_gap + {ow.age_gap}*age_gap)"
        ),
        considered=len(matched),
        excluded_unauthorized=excluded_acl,
        notes=notes,
    )
