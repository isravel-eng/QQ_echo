"""Project anomaly detection: transparent rules baseline + experimental Isolation Forest.

- Always runs the interpretable rules baseline on numerical windowed aggregate features.
- Distinguishes `sufficient_history` from `insufficient_history` when no prior comparison
  window exists (`previous_incident_average is None`), never fabricating a baseline average.
- Only fits Scikit-learn IsolationForest when >= 8 historical feature windows are supplied,
  and labels that output explicitly as `experimental`.
- Scores are normalized into [0, 1] where higher = stronger deviation; they are assistive
  ranking signals, never probabilities of failure.
"""

from __future__ import annotations

import math
from typing import Any, Literal

import numpy as np
from sklearn.ensemble import IsolationForest

from ai_engine.anomaly.features import to_feature_vector
from ai_engine.schemas.contracts import AnomalyInput, AnomalyResult

RULES_VERSION = "rules-baseline-v1.1"
IFOREST_VERSION = "isolation-forest-experimental-v1.0"
MIN_HISTORY_FOR_IFOREST = 8


def _rules_score(
    payload: AnomalyInput,
) -> tuple[float, list[str], Literal["sufficient_history", "insufficient_history"]]:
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
    elif f.unresolved_incidents >= 2 and f.incident_count > 0 and (f.unresolved_incidents / f.incident_count) >= 0.6:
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


def _severity(score: float) -> str:
    if score >= 0.70:
        return "high"
    if score >= 0.45:
        return "medium"
    if score >= 0.25:
        return "low"
    return "none"


def _run_experimental_iforest(payload: AnomalyInput) -> dict[str, Any] | None:
    if len(payload.history) < MIN_HISTORY_FOR_IFOREST:
        return {
            "status": "skipped_insufficient_history",
            "required_windows": MIN_HISTORY_FOR_IFOREST,
            "available_windows": len(payload.history),
            "note": "Isolation Forest is not trained on sparse data; using transparent rules baseline.",
        }
    X_train = np.vstack([to_feature_vector(h) for h in payload.history])
    X_cur = to_feature_vector(payload.features).reshape(1, -1)
    clf = IsolationForest(
        n_estimators=100,
        contamination="auto",
        random_state=42,
    )
    clf.fit(X_train)
    # decision_function: positive = inlier, negative = outlier. Map monotonically via logistic(-4*d) to (0, 1).
    raw_df = float(clf.decision_function(X_cur)[0])
    norm_score = round(1.0 / (1.0 + math.exp(4.0 * raw_df)), 4)
    pred = int(clf.predict(X_cur)[0])
    return {
        "status": "experimental",
        "model_version": IFOREST_VERSION,
        "training_windows": len(payload.history),
        "raw_decision_function": round(raw_df, 4),
        "normalized_score": norm_score,
        "is_outlier": pred == -1,
        "note": "Experimental Isolation Forest score mapped via 1/(1+exp(4*decision_function)); not a failure probability.",
    }


def detect_anomaly(payload: AnomalyInput) -> AnomalyResult:
    """Detect organizational/project anomalies from numerical windowed features."""
    _ = to_feature_vector(payload.features)
    rules_sc, reasons, baseline_status = _rules_score(payload)
    sev = _severity(rules_sc)
    exp = _run_experimental_iforest(payload)

    is_anom = rules_sc >= 0.45
    method: Literal["rules_baseline", "isolation_forest_experimental"] = "rules_baseline"
    model_version = RULES_VERSION
    if exp and exp.get("status") == "experimental" and exp.get("is_outlier") and rules_sc >= 0.25:
        reasons = list(dict.fromkeys([*reasons, "isolation_forest_outlier_experimental"]))

    note = (
        "Insufficient prior comparison windows to compute an incident frequency baseline; "
        "only objective in-window signals were evaluated. Ranking score in [0, 1], not a probability of failure."
        if baseline_status == "insufficient_history"
        else "Anomaly score in [0, 1] from transparent numerical rules baseline "
        "(higher = stronger deviation from historical baseline). Not a probability of failure."
    )

    return AnomalyResult(
        project_id=payload.project_id,
        is_anomaly=is_anom,
        anomaly_score=rules_sc,
        severity=sev,  # type: ignore[arg-type]
        reason_codes=reasons,
        model_version=model_version,
        feature_window=f"{payload.window_days}d",
        method=method,
        baseline_status=baseline_status,
        experimental=exp,
        note=note,
    )
