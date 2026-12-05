"""Numerical feature extraction, deterministic fingerprinting, and five-feature ML adapter.

- Never feeds raw text directly into Isolation Forest.
- Preserves the existing 6-d `FEATURE_NAMES` / `to_feature_vector()` rules-baseline semantics unchanged.
- Adds a dedicated, strictly validated 5-feature adapter (`to_model_feature_input`) matching the
  supplied pretrained Isolation Forest contract:
    1. incident_count
    2. previous_incident_average
    3. repeated_issue_ratio
    4. unresolved_incidents
    5. decision_reversal_count
- Never substitutes zero for missing `previous_incident_average`; raises `InsufficientHistoryError`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from ai_engine.anomaly.model_loader import MODEL_FEATURE_NAMES
from ai_engine.exceptions import AnomalyFeatureError, InsufficientHistoryError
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


@dataclass(frozen=True)
class PreparedModelInput:
    """Validated 5-feature numerical input strictly ordered for the supplied Isolation Forest."""

    vector: np.ndarray  # shape (1, 5), dtype float64
    feature_map: dict[str, float]
    feature_names: tuple[str, ...] = MODEL_FEATURE_NAMES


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
    """Convert structured numerical aggregates into a finite 6-d feature vector (existing rules-baseline helper)."""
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


def _validate_numeric_feature(
    name: str,
    value: Any,
    *,
    min_value: float = 0.0,
    max_value: float | None = None,
) -> float:
    if value is None:
        raise AnomalyFeatureError(f"Feature '{name}' must not be None.")
    if isinstance(value, bool) or not isinstance(value, (int, float, np.integer, np.floating)):
        raise AnomalyFeatureError(
            f"Feature '{name}' must be a real numeric value (not {type(value).__name__})."
        )
    fval = float(value)
    if not math.isfinite(fval):
        raise AnomalyFeatureError(f"Feature '{name}' must be finite, got {value!r}.")
    if fval < min_value:
        raise AnomalyFeatureError(f"Feature '{name}' must be >= {min_value}, got {fval}.")
    if max_value is not None and fval > max_value:
        raise AnomalyFeatureError(f"Feature '{name}' must be <= {max_value}, got {fval}.")
    return fval


def validate_model_feature_order(feature_names: Sequence[str]) -> None:
    """Ensure a sequence of feature names matches the exact 5-feature Isolation Forest order."""
    actual = list(feature_names)
    expected = list(MODEL_FEATURE_NAMES)
    if actual != expected:
        raise AnomalyFeatureError(
            f"Model feature order mismatch: expected exact order {expected}, got {actual}."
        )


def validate_model_feature_vector(values: Sequence[Any] | np.ndarray) -> np.ndarray:
    """Validate an already-ordered 5-feature sequence or 1D/2D array and return shape `(1, 5)` float64."""
    if isinstance(values, np.ndarray):
        if values.ndim == 1:
            raw_list = values.tolist()
        elif values.ndim == 2 and values.shape[0] == 1:
            raw_list = values[0].tolist()
        else:
            raise AnomalyFeatureError(
                f"Expected 1D length-5 or 2D shape (1, 5) feature vector, got shape {values.shape}."
            )
    else:
        raw_list = list(values)

    if len(raw_list) != len(MODEL_FEATURE_NAMES):
        raise AnomalyFeatureError(
            f"Supplied Isolation Forest requires exactly {len(MODEL_FEATURE_NAMES)} features "
            f"{list(MODEL_FEATURE_NAMES)}, got {len(raw_list)}."
        )

    bounds: tuple[tuple[str, float, float | None], ...] = (
        ("incident_count", 0.0, None),
        ("previous_incident_average", 0.0, None),
        ("repeated_issue_ratio", 0.0, 1.0),
        ("unresolved_incidents", 0.0, None),
        ("decision_reversal_count", 0.0, None),
    )
    validated = [
        _validate_numeric_feature(name, val, min_value=lo, max_value=hi)
        for (name, lo, hi), val in zip(bounds, raw_list, strict=True)
    ]
    return np.asarray([validated], dtype=np.float64)


def extract_model_feature_snapshot(f: AnomalyFeatures) -> dict[str, float | None]:
    """Return the exact 5 model feature names mapped to raw values (preserving None for missing history)."""
    return {
        "incident_count": float(f.incident_count),
        "previous_incident_average": (
            float(f.previous_incident_average) if f.previous_incident_average is not None else None
        ),
        "repeated_issue_ratio": float(f.repeated_issue_ratio),
        "unresolved_incidents": float(f.unresolved_incidents),
        "decision_reversal_count": float(f.decision_reversal_count),
    }


def to_model_feature_input(
    features: AnomalyFeatures | Mapping[str, Any],
    *,
    expected_feature_names: Sequence[str] = MODEL_FEATURE_NAMES,
) -> PreparedModelInput:
    """Adapt Echo `AnomalyFeatures` (or an exact 5-key mapping) into the strict 5-feature ML vector.

    - Never passes the legacy 6-d vector containing `spike_ratio`.
    - Raises `InsufficientHistoryError` when `previous_incident_average` is None (never substitutes 0).
    - Validates exact feature order, dimensions, numeric types, finiteness, and permitted ranges.
    """
    validate_model_feature_order(expected_feature_names)

    if isinstance(features, AnomalyFeatures):
        if features.previous_incident_average is None:
            raise InsufficientHistoryError(
                "previous_incident_average is None (insufficient_history); skipping Isolation Forest inference."
            )
        raw_values: list[Any] = [
            features.incident_count,
            features.previous_incident_average,
            features.repeated_issue_ratio,
            features.unresolved_incidents,
            features.decision_reversal_count,
        ]
    elif isinstance(features, Mapping):
        keys = list(features.keys())
        if set(keys) != set(MODEL_FEATURE_NAMES):
            missing = [k for k in MODEL_FEATURE_NAMES if k not in features]
            extra = [k for k in keys if k not in MODEL_FEATURE_NAMES]
            raise AnomalyFeatureError(
                f"Feature mapping keys mismatch: missing={missing}, unexpected={extra}. "
                f"Exact expected keys: {list(MODEL_FEATURE_NAMES)}."
            )
        if features["previous_incident_average"] is None:
            raise InsufficientHistoryError(
                "previous_incident_average is None (insufficient_history); skipping Isolation Forest inference."
            )
        raw_values = [features[name] for name in MODEL_FEATURE_NAMES]
    else:
        raise AnomalyFeatureError(
            f"Unsupported feature input type {type(features).__name__}; pass AnomalyFeatures or a 5-key mapping."
        )

    vec = validate_model_feature_vector(raw_values)
    feature_map = {name: float(vec[0, idx]) for idx, name in enumerate(MODEL_FEATURE_NAMES)}
    return PreparedModelInput(vector=vec, feature_map=feature_map, feature_names=MODEL_FEATURE_NAMES)
