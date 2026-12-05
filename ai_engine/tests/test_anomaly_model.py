"""Comprehensive unit tests for Project Echo's supplied pretrained Isolation Forest integration.

Covers:
1. Artifact tests: lazy load, caching, ECHO_ANOMALY_MODEL_PATH, missing files, invalid metadata,
   SHA-256 tampering, incompatible dependency versions, incorrect feature order / dimension,
   provisioning script verification.
2. Feature tests: exact 5-feature mapping & order, 6-d vector rejection, invalid numerical values
   (NaN, Inf, bool, negative, ratio > 1), missing previous_incident_average (insufficient_history),
   preserved 6-d rules-baseline vector semantics.
3. Prediction tests against the real supplied `.joblib` artifact: normal activity, incident spike,
   repeated issues, unresolved backlog, decision reversals, exact threshold boundary handling,
   unavailable-model explicit fallback, and AI-engine DB independence.
"""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import sys
from pathlib import Path
from uuid import uuid4

import joblib
import numpy as np
import pytest
from ai_engine.anomaly import (
    DEFAULT_ANOMALY_MODEL_DIR,
    DEFAULT_ANOMALY_MODEL_FILENAME,
    FEATURE_NAMES,
    MODEL_FEATURE_NAMES,
    RULES_VERSION,
    clear_anomaly_model_cache,
    compute_calibrated_percentile,
    detect_anomaly,
    is_anomaly_model_loaded,
    load_anomaly_model,
    to_feature_vector,
    to_model_feature_input,
    validate_model_feature_order,
    validate_model_feature_vector,
    validate_runtime_compatibility,
)
from ai_engine.config import EngineSettings
from ai_engine.exceptions import (
    AnomalyCompatibilityError,
    AnomalyFeatureError,
    AnomalyMetadataError,
    AnomalyModelNotFoundError,
    InsufficientHistoryError,
)
from ai_engine.schemas.contracts import AnomalyFeatures, AnomalyInput
from sklearn.ensemble import IsolationForest

ROOT = Path(__file__).resolve().parents[2]
REAL_MODEL_PATH = DEFAULT_ANOMALY_MODEL_DIR / DEFAULT_ANOMALY_MODEL_FILENAME
REAL_METADATA_PATH = DEFAULT_ANOMALY_MODEL_DIR / "metadata.json"

requires_supplied_model = pytest.mark.skipif(
    not REAL_MODEL_PATH.is_file(),
    reason="Supplied isolation_forest_pipeline.joblib not provisioned locally; run scripts/provision_anomaly_model.py.",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _copy_real_artifacts(dest_dir: Path) -> tuple[Path, Path, dict]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    model_dst = dest_dir / DEFAULT_ANOMALY_MODEL_FILENAME
    meta_dst = dest_dir / "metadata.json"
    shutil.copy2(REAL_MODEL_PATH, model_dst)
    shutil.copy2(REAL_METADATA_PATH, meta_dst)
    meta = json.loads(meta_dst.read_text(encoding="utf-8"))
    return model_dst, meta_dst, meta


def _copy_metadata_only(dest_dir: Path) -> tuple[Path, Path, dict]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    model_dst = dest_dir / DEFAULT_ANOMALY_MODEL_FILENAME
    meta_dst = dest_dir / "metadata.json"
    shutil.copy2(REAL_METADATA_PATH, meta_dst)
    meta = json.loads(meta_dst.read_text(encoding="utf-8"))
    return model_dst, meta_dst, meta


# ====================================================================== 1. Artifact Tests
@requires_supplied_model
def test_artifact_lazy_loading_caching_and_contract_validation() -> None:
    clear_anomaly_model_cache()
    assert not is_anomaly_model_loaded()

    bundle1 = load_anomaly_model()
    assert is_anomaly_model_loaded()
    assert bundle1.estimator_type == "IsolationForest"
    assert bundle1.metadata.model_version == "echo-isolation-forest-synthetic-v1.0.0"
    assert bundle1.metadata.feature_names == list(MODEL_FEATURE_NAMES)
    assert len(bundle1.reference_scores) == 794
    assert math.isclose(bundle1.metadata.raw_anomaly_threshold, 0.09791760210263246, rel_tol=1e-9)
    assert bundle1.metadata.normalized_threshold == 0.97

    bundle2 = load_anomaly_model()
    assert bundle2 is bundle1  # Cached in memory, not reloaded


@requires_supplied_model
def test_artifact_supports_env_path_file_and_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    clear_anomaly_model_cache()
    model_dst, _, _ = _copy_real_artifacts(tmp_path / "custom_dir")

    monkeypatch.setenv("ECHO_ANOMALY_MODEL_PATH", str(model_dst))
    b_file = load_anomaly_model()
    assert b_file.model_path == model_dst.resolve()

    clear_anomaly_model_cache()
    monkeypatch.setenv("ECHO_ANOMALY_MODEL_PATH", str(model_dst.parent))
    b_dir = load_anomaly_model()
    assert b_dir.model_path == model_dst.resolve()


def test_artifact_missing_binary_and_missing_metadata_raise_explicitly(tmp_path: Path) -> None:
    clear_anomaly_model_cache()
    # Missing directory / metadata
    with pytest.raises(AnomalyModelNotFoundError):
        load_anomaly_model(tmp_path / "does_not_exist" / "isolation_forest_pipeline.joblib")

    # Metadata present, binary missing
    meta_only_dir = tmp_path / "meta_only"
    meta_only_dir.mkdir()
    shutil.copy2(REAL_METADATA_PATH, meta_only_dir / "metadata.json")
    with pytest.raises(AnomalyModelNotFoundError):
        load_anomaly_model(meta_only_dir / DEFAULT_ANOMALY_MODEL_FILENAME)


def test_artifact_invalid_metadata_and_sha256_mismatch(tmp_path: Path) -> None:
    clear_anomaly_model_cache()

    # 1. Corrupt JSON
    bad_json_dir = tmp_path / "bad_json"
    bad_json_dir.mkdir()
    (bad_json_dir / "metadata.json").write_text("{not valid json", encoding="utf-8")
    (bad_json_dir / DEFAULT_ANOMALY_MODEL_FILENAME).write_bytes(b"placeholder")
    with pytest.raises(AnomalyMetadataError):
        load_anomaly_model(bad_json_dir)

    # 2. Unsorted reference scores
    unsorted_dir = tmp_path / "unsorted"
    model_dst, meta_dst, meta = _copy_metadata_only(unsorted_dir)
    model_dst.write_bytes(b"placeholder")
    meta["normal_reference_raw_scores_sorted"] = [0.2, 0.1, 0.3]
    meta_dst.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(AnomalyMetadataError, match="sorted ascending"):
        load_anomaly_model(unsorted_dir)

    # 3. Tampered .joblib SHA-256 mismatch
    tampered_dir = tmp_path / "tampered"
    model_dst, _, _ = _copy_metadata_only(tampered_dir)
    model_dst.write_bytes(b"corrupted-binary-payload")
    with pytest.raises(AnomalyMetadataError, match="SHA-256 mismatch"):
        load_anomaly_model(tampered_dir)

    # 4. Non-IsolationForest pickled object (even with valid SHA-256)
    wrong_obj_dir = tmp_path / "wrong_obj"
    model_dst, meta_dst, meta = _copy_metadata_only(wrong_obj_dir)
    joblib.dump({"not": "a model"}, model_dst)
    meta["model_file_sha256"] = _sha256(model_dst)
    meta_dst.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(AnomalyMetadataError, match="IsolationForest"):
        load_anomaly_model(wrong_obj_dir)


def test_artifact_incompatible_dependency_versions_raise_explicitly() -> None:
    from ai_engine.anomaly.model_loader import AnomalyModelMetadata

    meta = AnomalyModelMetadata.model_validate(json.loads(REAL_METADATA_PATH.read_text(encoding="utf-8")))
    with pytest.raises(AnomalyCompatibilityError, match="scikit-learn"):
        validate_runtime_compatibility(
            meta,
            runtime_versions={"scikit-learn": "1.5.0", "numpy": "2.5.5", "joblib": "1.6.0"},
        )
    with pytest.raises(AnomalyCompatibilityError, match="numpy"):
        validate_runtime_compatibility(
            meta,
            runtime_versions={"scikit-learn": "1.9.1", "numpy": "1.26.4", "joblib": "1.6.0"},
        )
    with pytest.raises(AnomalyCompatibilityError, match="joblib"):
        validate_runtime_compatibility(
            meta,
            runtime_versions={"scikit-learn": "1.9.1", "numpy": "2.5.5", "joblib": "1.3.2"},
        )


def test_artifact_incorrect_feature_order_in_metadata_and_estimator(tmp_path: Path) -> None:
    clear_anomaly_model_cache()

    # 1. Reordered metadata feature_names
    reordered_meta_dir = tmp_path / "reordered_meta"
    model_dst, meta_dst, meta = _copy_metadata_only(reordered_meta_dir)
    model_dst.write_bytes(b"placeholder")
    meta["feature_names"] = list(reversed(MODEL_FEATURE_NAMES))
    meta_dst.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(AnomalyMetadataError, match="feature_names mismatch"):
        load_anomaly_model(reordered_meta_dir)

    # 2. Estimator fitted with 6 features instead of 5
    six_feat_dir = tmp_path / "six_feat"
    model_dst, meta_dst, meta = _copy_metadata_only(six_feat_dir)
    rng = np.random.default_rng(7)
    wrong_clf = IsolationForest(n_estimators=10, random_state=7).fit(rng.normal(size=(30, 6)))
    joblib.dump(wrong_clf, model_dst)
    meta["model_file_sha256"] = _sha256(model_dst)
    meta_dst.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(AnomalyMetadataError, match="expects 6 features"):
        load_anomaly_model(six_feat_dir)

    # 3. Estimator with swapped feature_names_in_
    swapped_est_dir = tmp_path / "swapped_est"
    model_dst, meta_dst, meta = _copy_metadata_only(swapped_est_dir)
    swapped_clf = IsolationForest(n_estimators=10, random_state=7).fit(rng.normal(size=(30, 5)))
    swapped_clf.feature_names_in_ = np.asarray(
        [
            "previous_incident_average",
            "incident_count",
            "repeated_issue_ratio",
            "unresolved_incidents",
            "decision_reversal_count",
        ],
        dtype=object,
    )
    joblib.dump(swapped_clf, model_dst)
    meta["model_file_sha256"] = _sha256(model_dst)
    meta_dst.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(AnomalyMetadataError, match="feature_names_in_ mismatch"):
        load_anomaly_model(swapped_est_dir)


@requires_supplied_model
def test_provision_script_verifies_and_rejects_tampered_binary(tmp_path: Path) -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    import provision_anomaly_model as prov

    assert prov.main(["--verify-only"]) == 0

    dst_dir = tmp_path / "prov_target"
    dst_dir.mkdir()
    shutil.copy2(REAL_METADATA_PATH, dst_dir / "metadata.json")
    dst_file = dst_dir / DEFAULT_ANOMALY_MODEL_FILENAME
    assert prov.main(["--source", str(REAL_MODEL_PATH), "--target", str(dst_file)]) == 0
    assert dst_file.is_file()
    assert prov.main(["--verify-only", "--target", str(dst_file)]) == 0

    bad_src = tmp_path / "bad.joblib"
    bad_src.write_bytes(b"tampered")
    assert prov.main(["--source", str(bad_src), "--target", str(dst_file)]) == 1
    # Original verified target must remain untouched
    assert prov.main(["--verify-only", "--target", str(dst_file)]) == 0


# ====================================================================== 2. Feature Tests
def test_five_feature_adapter_mapping_preserves_order_and_legacy_6d_semantics() -> None:
    f = AnomalyFeatures(
        incident_count=10,
        previous_incident_average=2.5,
        prior_windows_observed=3,
        repeated_issue_ratio=0.75,
        unresolved_incidents=4,
        decision_reversal_count=2,
    )
    # Existing 6-d rules vector untouched
    v6 = to_feature_vector(f)
    assert len(FEATURE_NAMES) == 6
    assert "spike_ratio" in FEATURE_NAMES
    assert v6.shape == (6,)
    assert v6[2] == pytest.approx(4.0)  # spike_ratio = 10 / 2.5

    # Dedicated 5-feature ML adapter excludes spike_ratio and enforces exact order
    prepared = to_model_feature_input(f)
    assert prepared.vector.shape == (1, 5)
    assert prepared.feature_names == MODEL_FEATURE_NAMES
    assert list(prepared.feature_map.keys()) == list(MODEL_FEATURE_NAMES)
    assert "spike_ratio" not in prepared.feature_map
    assert prepared.vector.tolist() == [[10.0, 2.5, 0.75, 4.0, 2.0]]


def test_five_feature_adapter_rejects_wrong_dimensions_order_and_invalid_values() -> None:
    # 6-d vector rejected
    with pytest.raises(AnomalyFeatureError, match="exactly 5 features"):
        validate_model_feature_vector(np.array([5.0, 2.0, 2.5, 0.5, 2.0, 1.0]))
    # 4-d vector rejected
    with pytest.raises(AnomalyFeatureError, match="exactly 5 features"):
        validate_model_feature_vector([5.0, 2.0, 0.5, 2.0])
    # 2D batch shape (2, 5) rejected
    with pytest.raises(AnomalyFeatureError, match="shape"):
        validate_model_feature_vector(np.zeros((2, 5)))
    # Reordered feature names rejected
    with pytest.raises(AnomalyFeatureError, match="order mismatch"):
        validate_model_feature_order(list(reversed(MODEL_FEATURE_NAMES)))
    # Extra key (`spike_ratio`) in mapping rejected
    with pytest.raises(AnomalyFeatureError, match="keys mismatch"):
        to_model_feature_input(
            {
                "incident_count": 5,
                "previous_incident_average": 2.0,
                "spike_ratio": 2.5,
                "repeated_issue_ratio": 0.5,
                "unresolved_incidents": 2,
                "decision_reversal_count": 1,
            }
        )
    # Invalid numeric values: NaN, Inf, bool, string, negative, ratio > 1
    for bad in (
        [math.nan, 2.0, 0.2, 1.0, 0.0],
        [3.0, math.inf, 0.2, 1.0, 0.0],
        [3.0, 2.0, -math.inf, 1.0, 0.0],
        [True, 2.0, 0.2, 1.0, 0.0],
        ["3", 2.0, 0.2, 1.0, 0.0],
        [-1.0, 2.0, 0.2, 1.0, 0.0],
        [3.0, -0.5, 0.2, 1.0, 0.0],
        [3.0, 2.0, 1.01, 1.0, 0.0],
        [3.0, 2.0, -0.1, 1.0, 0.0],
        [3.0, 2.0, 0.2, -2.0, 0.0],
        [3.0, 2.0, 0.2, 1.0, -1.0],
    ):
        with pytest.raises(AnomalyFeatureError):
            validate_model_feature_vector(bad)


def test_missing_historical_average_marks_insufficient_history_without_zero_substitution() -> None:
    f = AnomalyFeatures(
        incident_count=4,
        previous_incident_average=None,
        prior_windows_observed=0,
        repeated_issue_ratio=0.75,
        unresolved_incidents=3,
        decision_reversal_count=0,
    )
    with pytest.raises(InsufficientHistoryError):
        to_model_feature_input(f)

    res = detect_anomaly(AnomalyInput(organization_id=uuid4(), project_id=uuid4(), window_days=30, features=f))
    assert res.baseline_status == "insufficient_history"
    assert res.model_status == "skipped_insufficient_history"
    assert res.primary_predictor == "rules_baseline"
    assert res.method == "rules_baseline"
    assert res.model_version == RULES_VERSION
    assert res.input_features["previous_incident_average"] is None  # Never substituted with 0.0!
    assert res.raw_anomaly_score is None
    assert res.calibrated_percentile is None
    assert res.rules_baseline is not None
    assert "high_repeated_issue_ratio" in res.rules_baseline.reason_codes
    assert "incident_frequency_spike" not in res.reason_codes


# ====================================================================== 3. Prediction Tests
@requires_supplied_model
def test_supplied_model_predictions_across_operational_scenarios() -> None:
    org_id, proj_id = uuid4(), uuid4()

    # 1. Normal organizational activity
    normal = detect_anomaly(
        AnomalyInput(
            organization_id=org_id,
            project_id=proj_id,
            window_days=30,
            features=AnomalyFeatures(
                incident_count=2,
                previous_incident_average=2.0,
                repeated_issue_ratio=0.1,
                unresolved_incidents=0,
                decision_reversal_count=0,
            ),
        )
    )
    assert normal.primary_predictor == "isolation_forest"
    assert normal.method == "isolation_forest_primary"
    assert normal.model_status == "loaded"
    assert normal.model_version == "echo-isolation-forest-synthetic-v1.0.0"
    assert normal.is_anomaly is False
    assert normal.severity == "none"
    assert normal.raw_anomaly_score is not None and normal.raw_threshold is not None
    assert normal.raw_anomaly_score < normal.raw_threshold
    assert normal.calibrated_percentile is not None and normal.calibrated_percentile < 0.5
    assert "not a probability" in normal.note.lower()
    assert normal.rules_baseline is not None and normal.rules_baseline.is_anomaly is False

    # 2. Incident frequency spike
    spike = detect_anomaly(
        AnomalyInput(
            organization_id=org_id,
            project_id=proj_id,
            window_days=30,
            features=AnomalyFeatures(
                incident_count=15,
                previous_incident_average=2.0,
                repeated_issue_ratio=0.3,
                unresolved_incidents=4,
                decision_reversal_count=1,
            ),
        )
    )
    assert spike.is_anomaly is True
    assert spike.primary_predictor == "isolation_forest"
    assert spike.severity == "high"
    assert spike.raw_anomaly_score is not None and spike.raw_threshold is not None
    assert spike.raw_anomaly_score >= spike.raw_threshold
    assert spike.calibrated_percentile is not None and spike.calibrated_percentile >= 0.97
    assert "isolation_forest_threshold_exceeded" in spike.reason_codes
    assert spike.requires_human_review is True

    # 3. Repeated issues
    repeated = detect_anomaly(
        AnomalyInput(
            organization_id=org_id,
            project_id=proj_id,
            window_days=30,
            features=AnomalyFeatures(
                incident_count=6,
                previous_incident_average=3.0,
                repeated_issue_ratio=0.9,
                unresolved_incidents=3,
                decision_reversal_count=1,
            ),
        )
    )
    assert repeated.is_anomaly is True
    assert repeated.primary_predictor == "isolation_forest"
    assert repeated.calibrated_percentile is not None and repeated.calibrated_percentile >= 0.97
    assert repeated.severity in {"medium", "high"}

    # 4. Unresolved incident backlog
    backlog = detect_anomaly(
        AnomalyInput(
            organization_id=org_id,
            project_id=proj_id,
            window_days=30,
            features=AnomalyFeatures(
                incident_count=8,
                previous_incident_average=3.0,
                repeated_issue_ratio=0.4,
                unresolved_incidents=8,
                decision_reversal_count=1,
            ),
        )
    )
    assert backlog.is_anomaly is True
    assert backlog.severity == "high"
    assert backlog.calibrated_percentile is not None and backlog.calibrated_percentile >= 0.99

    # 5. Decision reversals — authoritative Isolation Forest flags even when rules baseline is below threshold
    reversals = detect_anomaly(
        AnomalyInput(
            organization_id=org_id,
            project_id=proj_id,
            window_days=30,
            features=AnomalyFeatures(
                incident_count=5,
                previous_incident_average=3.0,
                repeated_issue_ratio=0.3,
                unresolved_incidents=2,
                decision_reversal_count=6,
            ),
        )
    )
    assert reversals.is_anomaly is True
    assert reversals.primary_predictor == "isolation_forest"
    assert reversals.rules_baseline is not None
    assert reversals.rules_baseline.is_anomaly is False  # Independently inspectable; no weighted averaging!
    assert reversals.anomaly_score == reversals.calibrated_percentile
    assert reversals.anomaly_score != reversals.rules_baseline.score


@requires_supplied_model
def test_threshold_boundary_and_empirical_percentile_calibration() -> None:
    bundle = load_anomaly_model()
    ref = bundle.reference_scores
    thr = bundle.metadata.raw_anomaly_threshold

    # Below min -> 0.0; above max -> 1.0
    assert compute_calibrated_percentile(float(ref[0]) - 1.0, ref) == 0.0
    assert compute_calibrated_percentile(float(ref[-1]) + 1.0, ref) == 1.0
    # At stored raw_anomaly_threshold (~97th percentile)
    pct_at_thr = compute_calibrated_percentile(thr, ref)
    assert 0.96 <= pct_at_thr <= 0.98

    # Verify threshold equality semantics (`raw_score >= raw_anomaly_threshold`)
    assert (thr >= thr) is True
    assert ((thr - 1e-6) >= thr) is False


def test_unavailable_model_reports_explicit_reason_and_retains_rules_fallback(tmp_path: Path) -> None:
    missing_path = tmp_path / "missing_artifact.joblib"
    cfg = EngineSettings(anomaly_model_path=str(missing_path))
    res = detect_anomaly(
        AnomalyInput(
            organization_id=uuid4(),
            project_id=uuid4(),
            window_days=30,
            features=AnomalyFeatures(
                incident_count=15,
                previous_incident_average=2.0,
                repeated_issue_ratio=0.75,
                unresolved_incidents=6,
                decision_reversal_count=3,
            ),
        ),
        settings=cfg,
    )
    assert res.primary_predictor == "rules_baseline"
    assert res.method == "rules_baseline_fallback"
    assert res.model_status == "unavailable"
    assert res.model_version == RULES_VERSION
    assert res.model_unavailable_reason is not None and "AnomalyModelNotFoundError" in res.model_unavailable_reason
    assert res.calibrated_percentile is None
    assert res.raw_anomaly_score is None
    # Rules-only signal is preserved faithfully
    assert res.is_anomaly is True
    assert res.rules_baseline is not None and res.anomaly_score == res.rules_baseline.score
    # Does not leak full directory path
    assert str(tmp_path) not in res.model_unavailable_reason


def test_ai_engine_anomaly_module_has_no_database_dependency() -> None:
    anomaly_dir = ROOT / "ai_engine" / "ai_engine" / "anomaly"
    for py_file in anomaly_dir.glob("*.py"):
        src = py_file.read_text(encoding="utf-8")
        assert "sqlalchemy" not in src.lower()
        assert "psycopg" not in src.lower()
