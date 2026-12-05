"""Project anomaly detection: supplied pretrained Isolation Forest (primary) + rules diagnostic.

- Uses Project Echo's supplied pretrained Scikit-learn Isolation Forest artifact as the
  authoritative primary ML anomaly predictor whenever valid five-feature inputs and
  sufficient historical baseline (`previous_incident_average is not None`) exist.
- Raw anomaly score is `-model.decision_function(X)[0]` (higher = more anomalous) and is
  compared directly against the stored `raw_anomaly_threshold` from `metadata.json`.
- Calibrated anomaly percentile is the empirical percentile of the raw anomaly score against
  `normal_reference_raw_scores_sorted` in `metadata.json`. It is strictly an anomaly
  percentile, NEVER a probability of failure.
- Always evaluates the existing transparent rules baseline independently as an inspectable
  diagnostic signal (never blended via arbitrary weighted averaging).
- When `previous_incident_average` is unavailable (`insufficient_history`), skips ML inference
  without substituting zero and preserves independently valid rules signals.
- When the supplied model artifact is unavailable or fails validation, explicitly reports the
  reason and falls back transparently to `rules_baseline_fallback` without substituting
  another ML model.
"""

from __future__ import annotations

import logging
import math
import warnings
from pathlib import Path
from typing import Literal

import numpy as np

from ai_engine.anomaly.features import (
    extract_model_feature_snapshot,
    to_feature_vector,
    to_model_feature_input,
)
from ai_engine.anomaly.model_loader import LoadedAnomalyModel, load_anomaly_model
from ai_engine.config import EngineSettings
from ai_engine.exceptions import AnomalyModelError, InsufficientHistoryError
from ai_engine.schemas.contracts import AnomalyInput, AnomalyResult, RulesBaselineSignal

logger = logging.getLogger("echo.ai_engine.anomaly")

RULES_VERSION = "rules-baseline-v1.1"


def _rules_score(
    payload: AnomalyInput,
) -> tuple[float, list[str], Literal["sufficient_history", "insufficient_history"]]:
    """Existing transparent rules baseline (feature semantics preserved unchanged)."""
    f = payload.features
    has_baseline = f.previous_incident_average is not None
    baseline_status: Literal["sufficient_history", "insufficient_history"] = (
        "sufficient_history" if has_baseline else "insufficient_history"
    )
    reasons: list[str] = []
    score = 0.0

    # 1. Incident frequency spike — ONLY evaluated when an actual prior comparison baseline exists!
    if has_baseline:
        prev_avg = max(0.0, float(f.previous_incident_average or 0.0))
        spike_ratio = f.incident_count / max(prev_avg, 1.0)
        if f.incident_count >= 5 and spike_ratio >= 2.0:
            reasons.append("incident_frequency_spike")
            score += min(0.40, 0.20 + 0.08 * (spike_ratio - 2.0))
        elif f.incident_count >= 3 and spike_ratio >= 1.5:
            reasons.append("elevated_incident_frequency")
            score += 0.15

    # 2. High repeated issue ratio (requires >= 2 incidents in window)
    if f.repeated_issue_ratio >= 0.50 and f.incident_count >= 2:
        reasons.append("high_repeated_issue_ratio")
        score += min(0.28, 0.14 + 0.28 * (f.repeated_issue_ratio - 0.50))

    # 3. Unresolved incident backlog
    if f.unresolved_incidents >= 4:
        reasons.append("high_unresolved_incident_backlog")
        score += min(0.20, 0.10 + 0.025 * (f.unresolved_incidents - 4))
    elif (
        f.unresolved_incidents >= 2
        and f.incident_count > 0
        and (f.unresolved_incidents / f.incident_count) >= 0.6
    ):
        reasons.append("elevated_unresolved_ratio")
        score += 0.10

    # 4. Decision reversals
    if f.decision_reversal_count >= 3:
        reasons.append("frequent_decision_reversals")
        score += min(0.20, 0.10 + 0.03 * (f.decision_reversal_count - 3))
    elif f.decision_reversal_count >= 2:
        reasons.append("repeated_decision_reversals")
        score += 0.08

    return round(max(0.0, min(1.0, score)), 4), reasons, baseline_status


def _rules_severity(score: float) -> Literal["none", "low", "medium", "high"]:
    if score >= 0.70:
        return "high"
    if score >= 0.45:
        return "medium"
    if score >= 0.25:
        return "low"
    return "none"


def _iforest_severity(
    *,
    is_anomaly: bool,
    raw_score: float,
    raw_threshold: float,
    calibrated_percentile: float,
) -> Literal["none", "low", "medium", "high"]:
    """Map Isolation Forest calibrated score & threshold to severity (no blending with rules)."""
    if is_anomaly:
        if calibrated_percentile >= 0.99 or (raw_threshold > 0 and raw_score >= raw_threshold * 1.5):
            return "high"
        return "medium"
    if calibrated_percentile >= 0.85:
        return "low"
    return "none"


def compute_calibrated_percentile(raw_score: float, reference_scores: np.ndarray) -> float:
    """Empirical percentile of `raw_score` against sorted held-out normal calibration scores.

    Strictly an empirical percentile in [0.0, 1.0], NEVER a probability of failure.
    """
    if reference_scores.size == 0:
        raise ValueError("reference_scores must be non-empty.")
    rank = int(np.searchsorted(reference_scores, raw_score, side="right"))
    pct = rank / float(reference_scores.size)
    return round(max(0.0, min(1.0, pct)), 4)


def score_with_loaded_model(
    bundle: LoadedAnomalyModel,
    feature_vector: np.ndarray,
) -> tuple[float, float, bool]:
    """Compute `(raw_anomaly_score, calibrated_percentile, is_anomaly)` from the supplied model."""
    # Feature names and exact 5-feature order are validated strictly by model_loader & features.py;
    # suppress sklearn's pandas-only feature-name UserWarning without adding pandas as a dependency.
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message="X does not have valid feature names",
            category=UserWarning,
        )
        decision_val = float(bundle.model.decision_function(feature_vector)[0])

    if not math.isfinite(decision_val):
        raise AnomalyModelError(f"Supplied Isolation Forest returned non-finite decision_function: {decision_val!r}")

    raw_score = -decision_val
    percentile = compute_calibrated_percentile(raw_score, bundle.reference_scores)
    is_anomaly = raw_score >= bundle.metadata.raw_anomaly_threshold
    return round(raw_score, 6), percentile, is_anomaly


def detect_anomaly(
    payload: AnomalyInput,
    settings: EngineSettings | None = None,
    *,
    model_path: str | Path | None = None,
) -> AnomalyResult:
    """Detect project anomalies using the supplied pretrained Isolation Forest as primary predictor."""
    # Preserve existing rules-baseline 6-d vector validation & independent rules diagnostic.
    _ = to_feature_vector(payload.features)
    rules_sc, rules_reasons, baseline_status = _rules_score(payload)
    rules_sev = _rules_severity(rules_sc)
    rules_is_anomaly = rules_sc >= 0.45
    rules_signal = RulesBaselineSignal(
        is_anomaly=rules_is_anomaly,
        score=rules_sc,
        severity=rules_sev,
        reason_codes=list(rules_reasons),
        model_version=RULES_VERSION,
        baseline_status=baseline_status,
    )
    input_snapshot = extract_model_feature_snapshot(payload.features)
    feature_window = f"{payload.window_days}d"

    # 1. Strict 5-feature adaptation — skip ML inference when historical baseline is unavailable.
    try:
        prepared = to_model_feature_input(payload.features)
    except InsufficientHistoryError as exc:
        return AnomalyResult(
            project_id=payload.project_id,
            is_anomaly=rules_is_anomaly,
            anomaly_score=rules_sc,
            severity=rules_sev,
            reason_codes=list(rules_reasons),
            model_version=RULES_VERSION,
            feature_window=feature_window,
            method="rules_baseline",
            baseline_status="insufficient_history",
            primary_predictor="rules_baseline",
            raw_anomaly_score=None,
            calibrated_percentile=None,
            raw_threshold=None,
            percentile_threshold=None,
            input_features=input_snapshot,
            rules_baseline=rules_signal,
            model_status="skipped_insufficient_history",
            model_unavailable_reason=str(exc),
            requires_human_review=rules_is_anomaly,
            training_data_type=None,
            experimental=None,
            note=(
                "Insufficient prior comparison windows to compute previous_incident_average; "
                "Isolation Forest inference was skipped without substituting zero. "
                "Rules-baseline diagnostic score in [0, 1] is not a probability of failure."
            ),
        )

    # 2. Load the supplied pretrained Isolation Forest lazily (honoring explicit path / settings / env).
    effective_path: str | Path | None = model_path
    if effective_path is None and settings is not None and settings.anomaly_model_path:
        effective_path = settings.anomaly_model_path

    try:
        bundle = load_anomaly_model(effective_path)
        raw_score, calibrated_pct, ml_is_anomaly = score_with_loaded_model(bundle, prepared.vector)
    except AnomalyModelError as exc:
        reason = f"{type(exc).__name__}: {exc}"
        logger.warning("Supplied Isolation Forest unavailable (%s); retaining rules-only fallback.", reason)
        return AnomalyResult(
            project_id=payload.project_id,
            is_anomaly=rules_is_anomaly,
            anomaly_score=rules_sc,
            severity=rules_sev,
            reason_codes=list(rules_reasons),
            model_version=RULES_VERSION,
            feature_window=feature_window,
            method="rules_baseline_fallback",
            baseline_status=baseline_status,
            primary_predictor="rules_baseline",
            raw_anomaly_score=None,
            calibrated_percentile=None,
            raw_threshold=None,
            percentile_threshold=None,
            input_features=prepared.feature_map,
            rules_baseline=rules_signal,
            model_status="unavailable",
            model_unavailable_reason=reason,
            requires_human_review=rules_is_anomaly,
            training_data_type=None,
            experimental=None,
            note=(
                "Supplied Isolation Forest artifact was unavailable; retained transparent rules-baseline "
                "fallback without substituting another ML model. Score is not a probability of failure."
            ),
        )

    # 3. Supplied Isolation Forest is the authoritative primary prediction.
    meta = bundle.metadata
    ml_sev = _iforest_severity(
        is_anomaly=ml_is_anomaly,
        raw_score=raw_score,
        raw_threshold=meta.raw_anomaly_threshold,
        calibrated_percentile=calibrated_pct,
    )
    reason_codes = (
        list(dict.fromkeys(["isolation_forest_threshold_exceeded", *rules_reasons]))
        if ml_is_anomaly
        else list(rules_reasons)
    )
    score_def = (
        meta.score_definition
        or "Calibrated anomaly percentile against held-out normal calibration scores; not a probability of failure."
    )
    note = f"{score_def}." if not score_def.endswith(".") else score_def

    return AnomalyResult(
        project_id=payload.project_id,
        is_anomaly=ml_is_anomaly,
        anomaly_score=calibrated_pct,
        severity=ml_sev,
        reason_codes=reason_codes,
        model_version=meta.model_version,
        feature_window=feature_window,
        method="isolation_forest_primary",
        baseline_status=baseline_status,
        primary_predictor="isolation_forest",
        raw_anomaly_score=raw_score,
        calibrated_percentile=calibrated_pct,
        raw_threshold=round(meta.raw_anomaly_threshold, 6),
        percentile_threshold=round(meta.normalized_threshold, 4),
        input_features=prepared.feature_map,
        rules_baseline=rules_signal,
        model_status="loaded",
        model_unavailable_reason=None,
        requires_human_review=bool(ml_is_anomaly or rules_is_anomaly),
        training_data_type=meta.training_data_type,
        experimental=None,
        note=note,
    )
