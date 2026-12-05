"""Deterministic rule-based classification, outcome detection and extractive summary.

An uncertain label is never forced: weak/ambiguous evidence returns ``unknown`` + needs_review.
"""

from __future__ import annotations

import re

from ai_engine.config import EngineSettings, get_settings
from ai_engine.schemas.contracts import Classification, OutcomeSignal, Summary

# (pattern, weight). Counts are capped at 3 per pattern to avoid long-text domination.
_RULES: dict[str, list[tuple[str, float]]] = {
    "incident": [
        (r"\bincident\b", 2.0), (r"\boutage\b", 2.0), (r"\broot cause\b", 2.0), (r"\bpost-?mortem\b", 2.5),
        (r"\b(?:exhaust\w*|saturat\w*)\b", 1.5), (r"\b(?:fail(?:ed|ure|ing|s)?|crash\w*|timeouts?|timed out)\b", 1.0),
        (r"\b(?:rollback|rolled back|downtime|degrad\w+|error rate|sev-?[1-3])\b", 1.2),
        (r"\b(?:mitigat\w+|resolution|resolved|remediation)\b", 0.8), (r"\bIR-?\d+\b|\bINC-?\d+\b", 2.0),
        (r"\b(?:connection pool|queuepool)\b", 1.0),
    ],
    "decision": [
        (r"\bdecision\b", 2.5), (r"\bdecided\b", 2.0), (r"\bwe will\b", 1.2), (r"\bapproved?\b", 1.2),
        (r"\bagreed\b", 1.2), (r"\brationale\b", 2.0), (r"\bsupersed\w+\b", 1.5), (r"\bgoing forward\b", 1.0),
        (r"\bpolicy\b", 1.0), (r"\bADR-?\d+\b|\bDEC-?\d+\b", 2.0),
    ],
    "meeting_note": [
        (r"\bmeeting\b", 1.5), (r"\battendees?\b", 2.5), (r"\bagenda\b", 2.0), (r"\baction items?\b", 2.5),
        (r"\bminutes\b", 2.0), (r"\btranscript\b", 2.0), (r"\bstand-?up\b|\bretro(?:spective)?\b", 1.5),
    ],
    "project_update": [
        (r"\bstatus update\b", 2.5), (r"\bweekly update\b", 2.5), (r"\bprogress\b", 1.2), (r"\bmilestones?\b", 1.5),
        (r"\bsprint\b", 1.2), (r"\bnext steps\b", 1.5), (r"\bblockers?\b", 1.2), (r"\broadmap\b", 1.2),
    ],
    "technical_discussion": [
        (r"\barchitecture\b", 1.5), (r"\bdesign\b", 0.8), (r"\bproposal\b", 1.2), (r"\btrade-?offs?\b", 2.0),
        (r"\blatency\b|\bthroughput\b", 1.2), (r"\bimplementation\b", 1.0), (r"\bRFC\b", 2.0),
        (r"\bschema\b|\bAPI\b", 0.8), (r"\bthread\b", 0.8),
    ],
    "report": [
        (r"\breport\b", 1.5), (r"\bexecutive summary\b", 2.5), (r"\bfindings\b", 1.5), (r"\banalysis\b", 1.0),
        (r"\bappendix\b", 1.5), (r"\bconclusions?\b", 1.0), (r"\bquarterly\b|\bannual\b", 1.2),
    ],
    "email": [
        (r"^(?:from|to|cc|subject|sent):", 2.5), (r"\b(?:dear|hi|hello) [A-Z]\w+", 1.0),
        (r"\b(?:regards|sincerely|thanks,|best,)\b", 1.5), (r"\bre:\s", 1.5),
    ],
}
_COMPILED = {
    k: [(re.compile(p, re.I | re.M), w) for p, w in rules] for k, rules in _RULES.items()
}
_TITLE_BOOST = 2.0
_MIN_SCORE = 3.0

_RESOLVED = re.compile(
    r"(?<!not )(?<!un)\b(?:resolved|resolution|was fixed|fix (?:was )?applied|fixed by|mitigated|"
    r"service (?:was )?restored|workaround (?:was )?applied|permanent fix|successfully resolved)\b",
    re.I,
)
_UNRESOLVED = re.compile(
    r"\b(?:unresolved|not (?:yet )?resolved|still (?:failing|occurring|happening)|ongoing|currently investigating|"
    r"under investigation|investigating|no fix (?:yet|available)|open issue|remains open)\b",
    re.I,
)


def classify_text(
    text: str,
    title: str | None = None,
    source_type: str | None = None,
    hinted_type: str | None = None,
    settings: EngineSettings | None = None,
) -> Classification:
    cfg = settings or get_settings()
    if not text.strip():
        return Classification(primary_type="unknown", confidence=0.0, method="rules_v1", signals=["empty_text"])

    scores: dict[str, float] = {k: 0.0 for k in _COMPILED}
    signals: list[str] = []
    for klass, rules in _COMPILED.items():
        for rx, weight in rules:
            hits = len(rx.findall(text))
            if hits:
                scores[klass] += weight * min(hits, 3)
            if title and rx.search(title):
                scores[klass] += weight * _TITLE_BOOST
    if source_type in {"email", "gmail", "outlook"}:
        scores["email"] += 3.0
        signals.append("source_type_email")
    if source_type in {"teams"}:
        scores["meeting_note"] += 2.0

    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    top, top_score = ranked[0]
    second_score = ranked[1][1]
    secondary = [k for k, v in ranked[1:] if v >= max(2.5, 0.45 * top_score)][:3]
    confidence = round(top_score / (top_score + second_score + 3.0), 4) if top_score > 0 else 0.0

    if hinted_type and hinted_type not in {"unknown"}:
        sec = [k for k in [top, *secondary] if k != hinted_type and scores.get(k, 0) >= 2.5][:3]
        return Classification(primary_type=hinted_type, secondary_types=sec, confidence=1.0, method="user_hint", signals=["user_supplied_type"])  # type: ignore[arg-type]

    signals.extend(f"{k}:{round(v, 1)}" for k, v in ranked[:3] if v > 0)
    if top_score < _MIN_SCORE or confidence < cfg.classification_min_confidence * 0.6:
        return Classification(primary_type="unknown", secondary_types=[], confidence=round(confidence, 4), method="rules_v1", signals=signals)  # type: ignore[arg-type]
    return Classification(primary_type=top, secondary_types=secondary, confidence=min(confidence, 1.0), method="rules_v1", signals=signals)  # type: ignore[arg-type]


def needs_review(c: Classification, settings: EngineSettings | None = None) -> bool:
    cfg = settings or get_settings()
    if c.method == "user_hint":
        return False
    return c.primary_type == "unknown" or c.confidence < cfg.classification_min_confidence


def detect_outcome(text: str) -> OutcomeSignal:
    """Resolved / unresolved signal with the evidence sentence (never invented)."""
    sentences = re.split(r"(?<=[.!?])\s+|\n+", text)
    resolved = next((s.strip() for s in sentences if _RESOLVED.search(s)), None)
    unresolved = next((s.strip() for s in sentences if _UNRESOLVED.search(s)), None)
    if resolved and not (unresolved and re.search(r"not (?:yet )?resolved|unresolved", unresolved, re.I)):
        return OutcomeSignal(outcome="resolved", evidence=resolved[:300])
    if unresolved:
        return OutcomeSignal(outcome="unresolved", evidence=unresolved[:300])
    return OutcomeSignal(outcome="unknown", evidence=None)


def extractive_summary(text: str, title: str | None = None, max_sentences: int = 2) -> Summary | None:
    """Rule-based extractive summary: first substantive sentences (method is labelled)."""
    body = re.sub(r"^#{1,6}\s+.*$", "", text, flags=re.M)
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n{2,}", body) if len(s.strip()) > 25]
    if not sentences:
        return None
    return Summary(text=" ".join(sentences[:max_sentences])[:500], method="extractive_rule")
