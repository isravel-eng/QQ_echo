"""Numerical feature extraction & deterministic repeated-issue fingerprinting for anomaly detection.

Never feeds raw text directly into Isolation Forest. Repeat ratios are computed from
normalized entity fingerprints (concept/technology) with deterministic lexical fallback.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ai_engine.retrieval.keyword import tokenize
from ai_engine.schemas.contracts import AnomalyFeatures

FEATURE_NAMES = (
    "incident_count",
    "previous_incident_average",
    "spike_ratio",
    "repeated_issue_ratio",
    "unresolved_incidents",
    "decision_reversal_count",
)


@dataclass(frozen=True)
class IncidentSignature:
    """Lightweight deterministic fingerprint of one incident document."""

    concepts: frozenset[str]
    technologies: frozenset[str]
    tokens: frozenset[str]


def build_incident_signature(entities: list[str], text: str = "") -> IncidentSignature:
    concepts = frozenset(e for e in entities if e.startswith("concept:"))
    technologies = frozenset(e for e in entities if e.startswith("technology:"))
    tokens = frozenset(tokenize(text))
    return IncidentSignature(concepts=concepts, technologies=technologies, tokens=tokens)


def signatures_match(a: IncidentSignature, b: IncidentSignature) -> bool:
    """Two incidents represent a repeated issue if they share a core concept, >=2 technologies, or high token Jaccard."""
    if a.concepts and b.concepts and (a.concepts & b.concepts):
        return True
    if len(a.technologies & b.technologies) >= 2:
        return True
    if not a.concepts and not b.concepts and a.tokens and b.tokens:
        union = a.tokens | b.tokens
        if union and (len(a.tokens & b.tokens) / len(union)) >= 0.45:
            return True
    return False


def compute_repeated_issue_ratio(signatures: list[IncidentSignature]) -> float:
    """Fraction of current-window incidents that share a deterministic signature with another incident in the window.

    Returns 0.0 for 0 or 1 incident (a single incident cannot repeat itself).
    """
    n = len(signatures)
    if n < 2:
        return 0.0
    repeated = 0
    for i in range(n):
        if any(signatures_match(signatures[i], signatures[j]) for j in range(n) if i != j):
            repeated += 1
    return round(repeated / n, 4)


def to_feature_vector(f: AnomalyFeatures) -> np.ndarray:
    """Convert structured numerical aggregates into a finite 6-d feature vector."""
    inc = max(0.0, float(f.incident_count))
    prev = max(0.0, float(f.previous_incident_average)) if f.previous_incident_average is not None else 0.0
    spike = (inc / max(prev, 1.0)) if f.previous_incident_average is not None else 1.0
    rep = max(0.0, min(1.0, float(f.repeated_issue_ratio)))
    unres = max(0.0, float(f.unresolved_incidents))
    rev = max(0.0, float(f.decision_reversal_count))
    vec = np.array([inc, prev, spike, rep, unres, rev], dtype=np.float64)
    if not all(math.isfinite(x) for x in vec):
        raise ValueError("Anomaly features must be finite numbers.")
    return vec
