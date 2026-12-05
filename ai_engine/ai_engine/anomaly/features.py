"""Numerical feature extraction for project anomaly detection (never raw text)."""

from __future__ import annotations

import math

import numpy as np

from ai_engine.schemas.contracts import AnomalyFeatures

FEATURE_NAMES = (
    "incident_count",
    "previous_incident_average",
    "spike_ratio",
    "repeated_issue_ratio",
    "unresolved_incidents",
    "decision_reversal_count",
)


def to_feature_vector(f: AnomalyFeatures) -> np.ndarray:
    """Convert structured numerical aggregates into a finite 6-d feature vector."""
    inc = max(0.0, float(f.incident_count))
    prev = max(0.0, float(f.previous_incident_average))
    spike = inc / max(prev, 1.0)
    rep = max(0.0, min(1.0, float(f.repeated_issue_ratio)))
    unres = max(0.0, float(f.unresolved_incidents))
    rev = max(0.0, float(f.decision_reversal_count))
    vec = np.array([inc, prev, spike, rep, unres, rev], dtype=np.float64)
    if not all(math.isfinite(x) for x in vec):
        raise ValueError("Anomaly features must be finite numbers.")
    return vec
