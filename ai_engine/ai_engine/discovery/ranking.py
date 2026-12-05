"""Ranking and explanation logic for Forgotten Knowledge Discovery.

Relevance score and overlooked score are computed separately:
- relevance_score = w_s*S + w_k*K + w_e*E + w_g*G  (initial weights 0.45 / 0.25 / 0.15 / 0.15)
- overlooked_score = relevance_score * (0.35*cross_project + 0.30*low_exposure + 0.20*reuse_gap + 0.15*age_gap)

Age alone can NEVER classify a record as overlooked because (a) age is the smallest weight (0.15)
and (b) the entire overlooked factor is gated by relevance_score. Both are ranking scores in [0, 1],
not probabilities.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone

from ai_engine.config import EngineSettings, get_settings
from ai_engine.discovery.matcher import MatchedCandidate
from ai_engine.retrieval.hybrid import make_snippet
from ai_engine.schemas.contracts import DiscoveryCandidate, TriggerKnowledge


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def compute_relevance_score(mc: MatchedCandidate, settings: EngineSettings) -> float:
    w = settings.discovery_weights
    c = mc.components
    raw = (
        w.semantic * c.semantic_similarity
        + w.keyword * c.keyword_score
        + w.entity * c.entity_overlap
        + w.relationship * c.relationship_score
    )
    return round(max(0.0, min(1.0, raw)), 4)


def compute_overlooked_score(
    trigger: TriggerKnowledge,
    mc: MatchedCandidate,
    relevance: float,
    settings: EngineSettings,
    now: datetime | None = None,
) -> tuple[float, list[str]]:
    """Compute distinct overlooked_score in [0, 1] + machine reason codes."""
    ow = settings.overlooked_weights
    cand = mc.candidate
    ref_time = _as_utc(trigger.event_date) or _as_utc(now) or datetime.now(timezone.utc)
    cand_time = _as_utc(cand.event_date)

    cross_signal = 1.0 if mc.is_cross_project else 0.25
    # Fewer past surfacings -> higher overlooked signal (decays smoothly as times_surfaced grows).
    low_exposure = math.exp(-0.65 * max(0, cand.times_surfaced))
    if cand.last_surfaced_at is not None:
        days_since_surfaced = max(0.0, (ref_time - _as_utc(cand.last_surfaced_at)).total_seconds() / 86400.0)  # type: ignore[operator]
        if days_since_surfaced < 14:
            low_exposure *= 0.35

    if cand.last_reused_at is not None:
        days_since_reuse = max(0.0, (ref_time - _as_utc(cand.last_reused_at)).total_seconds() / 86400.0)  # type: ignore[operator]
        reuse_gap = min(1.0, days_since_reuse / max(1, ow.reuse_saturation_days))
    else:
        reuse_gap = 1.0 if cand.times_confirmed_useful == 0 else 0.4

    age_gap = 0.0
    if cand_time is not None:
        age_days = max(0.0, (ref_time - cand_time).total_seconds() / 86400.0)
        age_gap = min(1.0, age_days / max(1, ow.age_saturation_days))

    factor = (
        ow.cross_project * cross_signal
        + ow.low_exposure * low_exposure
        + ow.reuse_gap * reuse_gap
        + ow.age_gap * age_gap
    )
    # Keep overlooked_score distinct from raw relevance (bounded inside [0, 0.94 * relevance]
    # unless explicitly boosted by a resolved outcome that has never been surfaced).
    resolved_boost = 0.08 if (cand.outcome == "resolved" and cand.times_surfaced == 0) else 0.0
    score = round(max(0.0, min(1.0, relevance * (0.12 + 0.76 * factor + resolved_boost))), 4)

    codes: list[str] = []
    if mc.is_cross_project:
        codes.append("cross_project")
    if cand.times_surfaced == 0:
        codes.append("never_surfaced")
    elif low_exposure >= 0.5:
        codes.append("low_recent_exposure")
    if cand.outcome == "resolved":
        codes.append("previously_resolved")
    if cand.status == "superseded":
        codes.append("historical_superseded")
    if cand.contradicted_by_ids:
        codes.append("has_contradiction")
    return score, codes


def build_reasons(trigger: TriggerKnowledge, mc: MatchedCandidate, overlooked_codes: list[str]) -> tuple[list[str], list[str]]:
    """Return (human_readable_reasons, machine_reason_codes)."""
    reasons: list[str] = []
    codes: list[str] = list(overlooked_codes)
    c = mc.components
    cand = mc.candidate

    if c.semantic_similarity >= 0.55 and cand.knowledge_type == "incident":
        reasons.append("Similar technical failure")
        codes.append("similar_technical_failure")
    elif c.semantic_similarity >= 0.50:
        reasons.append("High conceptual similarity")
        codes.append("high_semantic_similarity")

    if c.keyword_score >= 0.35:
        reasons.append("Matching technical terminology")
        codes.append("keyword_match")

    concepts = [e.split(":", 1)[1] for e in mc.shared_entities if e.startswith("concept:")]
    techs = [e.split(":", 1)[1] for e in mc.shared_entities if e.startswith("technology:")]
    if concepts:
        reasons.append(f"Shared issue concept: {concepts[0]}")
        codes.append("shared_concept")
    if techs:
        reasons.append(f"Shared component: {', '.join(techs[:2])}")
        codes.append("shared_component")

    if cand.outcome == "resolved":
        reasons.append("Previously resolved")
    if mc.is_cross_project:
        reasons.append("Different project")
    if cand.times_surfaced == 0:
        reasons.append("Not previously surfaced")
    if cand.status == "superseded":
        reasons.append("Superseded historical record — verify current applicability")
    if cand.contradicted_by_ids:
        reasons.append("Conflicting later record exists — human review advised")
    if not reasons:
        reasons.append("Partial contextual overlap")
        codes.append("partial_overlap")

    # Deduplicate preserving order
    return list(dict.fromkeys(reasons)), list(dict.fromkeys(codes))


def rank_discovery_candidates(
    trigger: TriggerKnowledge,
    matched: list[MatchedCandidate],
    settings: EngineSettings | None = None,
    now: datetime | None = None,
) -> list[DiscoveryCandidate]:
    cfg = settings or get_settings()
    scored: list[DiscoveryCandidate] = []
    for mc in matched:
        rel = compute_relevance_score(mc, cfg)
        if rel < cfg.discovery_min_relevance:
            continue
        overlooked, o_codes = compute_overlooked_score(trigger, mc, rel, cfg, now=now)
        reasons, codes = build_reasons(trigger, mc, o_codes)
        cand = mc.candidate
        notes: list[str] = []
        requires_review = False
        if cand.status == "superseded" or bool(cand.contradicted_by_ids):
            requires_review = True
            notes.append("Record is superseded or has a recorded contradiction.")
        if cand.event_date is None:
            notes.append("Historical event_date is missing; age factor set to 0.")
        if rel < 0.55:
            requires_review = True
            notes.append("Moderate relevance score; verify applicability before relying on it.")

        scored.append(
            DiscoveryCandidate(
                knowledge_id=cand.knowledge_id,
                document_id=cand.document_id,
                historical_project=cand.project_name,
                historical_project_id=cand.project_id,
                relevance_score=rel,
                overlooked_score=overlooked,
                potentially_overlooked=overlooked >= cfg.overlooked_flag_threshold,
                score_components=mc.components,
                discovery_reason=reasons,
                reason_codes=codes,
                historical_outcome=cand.outcome,
                historical_date=cand.event_date,
                source_reference=cand.source_reference,
                snippet=make_snippet(cand.content, max_len=280),
                requires_review=requires_review,
                confidence_notes=notes,
            )
        )

    scored.sort(key=lambda d: (-d.relevance_score, -d.overlooked_score, str(d.knowledge_id)))
    return scored[: cfg.discovery_top_k]
