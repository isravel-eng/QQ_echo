"""Memory evolution analysis: proposes relationships without ever overwriting historical records."""

from __future__ import annotations

from datetime import timezone

from ai_engine.ingestion.entities import entity_key, entity_overlap, extract_entities
from ai_engine.memory.conflicts import (
    detect_opposing_directives,
    has_cause_cue,
    has_resolution_cue,
    has_supersession_cue,
)
from ai_engine.retrieval.keyword import tokenize
from ai_engine.schemas.contracts import (
    KnowledgeStatement,
    MemoryEvolutionResult,
    MemoryRelationship,
)


def _utc(dt):
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _lexical_overlap(a: str, b: str) -> float:
    sa, sb = set(tokenize(a)), set(tokenize(b))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / min(len(sa), len(sb))


def analyze_memory_evolution(
    new_record: KnowledgeStatement,
    prior_records: list[KnowledgeStatement],
) -> MemoryEvolutionResult:
    """Compare a new knowledge record against prior records and propose typed relationships.

    Key rule: a newer record does NOT automatically prove an older record false. Explicit
    supersession marks `supersedes` (historically valid prior state), whereas opposing directives
    without explicit supersession flag `contradicts` + `requires_human_review=True`.
    """
    new_ents = new_record.entities or [entity_key(e) for e in extract_entities(new_record.content)]
    relationships: list[MemoryRelationship] = []

    for prior in prior_records:
        if prior.knowledge_id == new_record.knowledge_id:
            continue
        prior_ents = prior.entities or [entity_key(e) for e in extract_entities(prior.content)]
        e_ov, shared = entity_overlap(new_ents, prior_ents)
        lex_ov = _lexical_overlap(new_record.content, prior.content)
        topic_overlap = max(e_ov, lex_ov)

        if topic_overlap < 0.22:
            continue

        new_dt, prior_dt = _utc(new_record.event_date), _utc(prior.event_date)
        is_newer = (new_dt is not None and prior_dt is not None and new_dt > prior_dt) or (
            new_dt is None or prior_dt is None
        )
        explicit_supersede = has_supersession_cue(new_record.content)
        opposing = detect_opposing_directives(new_record, prior)
        signals: list[str] = [f"topic_overlap:{round(topic_overlap, 2)}"]
        if shared:
            signals.append("shared:" + ",".join(shared[:3]))

        if explicit_supersede and is_newer:
            signals.append("explicit_supersession_cue")
            if opposing:
                signals.extend(opposing)
            conf = round(min(0.95, 0.55 + 0.35 * topic_overlap), 4)
            relationships.append(
                MemoryRelationship(
                    relationship_type="supersedes",
                    conflict_detected=False,
                    confidence=conf,
                    explanation=(
                        "Newer record explicitly supersedes the prior record on the same topic. "
                        "Prior record remains preserved as historically valid for its period."
                    ),
                    previous_knowledge_id=prior.knowledge_id,
                    new_knowledge_id=new_record.knowledge_id,
                    source_knowledge_id=new_record.knowledge_id,
                    target_knowledge_id=prior.knowledge_id,
                    requires_human_review=conf < 0.75,
                    signals=signals,
                )
            )
        elif opposing:
            signals.extend(opposing)
            conf = round(min(0.90, 0.50 + 0.35 * topic_overlap), 4)
            relationships.append(
                MemoryRelationship(
                    relationship_type="contradicts",
                    conflict_detected=True,
                    confidence=conf,
                    explanation=(
                        "Statements contain opposing directives or parameter values on an overlapping "
                        "topic without an explicit supersession statement. Human review is required "
                        "to confirm whether this is a contradiction or an unrecorded policy update."
                    ),
                    previous_knowledge_id=prior.knowledge_id,
                    new_knowledge_id=new_record.knowledge_id,
                    source_knowledge_id=new_record.knowledge_id,
                    target_knowledge_id=prior.knowledge_id,
                    requires_human_review=True,
                    signals=signals,
                )
            )
        elif has_resolution_cue(new_record.content) and prior.knowledge_type == "incident":
            signals.append("resolution_cue")
            relationships.append(
                MemoryRelationship(
                    relationship_type="resolved_by",
                    conflict_detected=False,
                    confidence=round(min(0.88, 0.45 + 0.40 * topic_overlap), 4),
                    explanation="New record documents a resolution applicable to the prior incident.",
                    previous_knowledge_id=prior.knowledge_id,
                    new_knowledge_id=new_record.knowledge_id,
                    source_knowledge_id=prior.knowledge_id,
                    target_knowledge_id=new_record.knowledge_id,
                    requires_human_review=False,
                    signals=signals,
                )
            )
        elif has_cause_cue(new_record.content) and topic_overlap >= 0.35:
            signals.append("causal_cue")
            relationships.append(
                MemoryRelationship(
                    relationship_type="caused_by",
                    conflict_detected=False,
                    confidence=round(min(0.80, 0.40 + 0.35 * topic_overlap), 4),
                    explanation="New record references a causal link to an overlapping historical record.",
                    previous_knowledge_id=prior.knowledge_id,
                    new_knowledge_id=new_record.knowledge_id,
                    source_knowledge_id=new_record.knowledge_id,
                    target_knowledge_id=prior.knowledge_id,
                    requires_human_review=True,
                    signals=signals,
                )
            )
        elif topic_overlap >= 0.32:
            relationships.append(
                MemoryRelationship(
                    relationship_type="related_to",
                    conflict_detected=False,
                    confidence=round(min(0.85, 0.30 + 0.50 * topic_overlap), 4),
                    explanation="Records share technical concepts or entities across organizational history.",
                    previous_knowledge_id=prior.knowledge_id,
                    new_knowledge_id=new_record.knowledge_id,
                    source_knowledge_id=new_record.knowledge_id,
                    target_knowledge_id=prior.knowledge_id,
                    requires_human_review=False,
                    signals=signals,
                )
            )

    relationships.sort(key=lambda r: (-r.confidence, str(r.previous_knowledge_id)))
    return MemoryEvolutionResult(
        new_knowledge_id=new_record.knowledge_id,
        relationships=relationships,
        analyzed=len(prior_records),
    )
