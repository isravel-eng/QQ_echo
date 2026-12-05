"""Lazy, cached, strictly validated loader for Project Echo's supplied Isolation Forest artifact.

Requirements enforced:
1. Lazy loading — importing this module never touches disk or unpickles the model.
2. Thread-safe caching keyed by resolved artifact paths.
3. Explicit existence checks for both the `.joblib` binary and companion `metadata.json`.
4. Strict metadata schema, SHA-256 integrity, and exact five-feature order validation.
5. Runtime dependency version compatibility check (`scikit-learn`, `numpy`, `joblib`).
6. Explicit typed exceptions on every failure path (`AnomalyModelError` hierarchy).
7. Configurable location via `ECHO_ANOMALY_MODEL_PATH` (file or directory).
8. Never silently substitutes another model or algorithm.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import sklearn
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sklearn.ensemble import IsolationForest
from sklearn.pipeline import Pipeline

from ai_engine.exceptions import (
    AnomalyCompatibilityError,
    AnomalyMetadataError,
    AnomalyModelError,
    AnomalyModelNotFoundError,
)

MODEL_FEATURE_NAMES: tuple[str, ...] = (
    "incident_count",
    "previous_incident_average",
    "repeated_issue_ratio",
    "unresolved_incidents",
    "decision_reversal_count",
)

DEFAULT_ANOMALY_MODEL_DIR: Path = Path(__file__).resolve().parents[2] / "models" / "anomaly"
DEFAULT_ANOMALY_MODEL_FILENAME: str = "isolation_forest_pipeline.joblib"
METADATA_FILENAME: str = "metadata.json"

_CACHE_LOCK = threading.Lock()
_MODEL_CACHE: dict[tuple[Path, Path], LoadedAnomalyModel] = {}


class AnomalyModelMetadata(BaseModel):
    """Validated contract parsed from `ai_engine/models/anomaly/metadata.json`."""

    model_config = ConfigDict(extra="allow")

    model_name: str = Field(min_length=1)
    model_version: str = Field(min_length=1)
    model_file: str = Field(min_length=1)
    model_file_sha256: str = Field(min_length=64, max_length=64)
    feature_names: list[str]
    sklearn_version: str = Field(min_length=1)
    numpy_version: str = Field(min_length=1)
    joblib_version: str = Field(min_length=1)
    calibration_quantile: float
    raw_anomaly_threshold: float
    normalized_threshold: float
    normal_reference_raw_scores_sorted: list[float]

    # Optional descriptive / provenance metadata
    preprocessing: Any = None
    embedding_model: str | None = None
    training_data_type: str | None = None
    training_timestamp_utc: str | None = None
    training_method: str | None = None
    score_definition: str | None = None
    production_warning: str | None = None

    @field_validator("model_file_sha256")
    @classmethod
    def _validate_sha256(cls, value: str) -> str:
        norm = value.strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", norm):
            raise ValueError("model_file_sha256 must be a 64-character lowercase hexadecimal SHA-256 digest.")
        return norm

    @field_validator("feature_names")
    @classmethod
    def _validate_feature_names(cls, value: list[str]) -> list[str]:
        expected = list(MODEL_FEATURE_NAMES)
        if value != expected:
            raise ValueError(
                f"metadata.json feature_names mismatch: expected exact order {expected}, got {value}."
            )
        return value

    @field_validator("calibration_quantile", "normalized_threshold")
    @classmethod
    def _validate_unit_threshold(cls, value: float) -> float:
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(float(value)):
            raise ValueError("Threshold/quantile must be a finite number.")
        v = float(value)
        if not (0.0 < v <= 1.0):
            raise ValueError(f"Threshold/quantile must lie in (0, 1], got {v}.")
        return v

    @field_validator("raw_anomaly_threshold")
    @classmethod
    def _validate_raw_threshold(cls, value: float) -> float:
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(float(value)):
            raise ValueError("raw_anomaly_threshold must be a finite number.")
        return float(value)

    @field_validator("normal_reference_raw_scores_sorted")
    @classmethod
    def _validate_reference_scores(cls, value: list[float]) -> list[float]:
        if not value:
            raise ValueError("normal_reference_raw_scores_sorted must be a non-empty list.")
        parsed: list[float] = []
        for idx, item in enumerate(value):
            if isinstance(item, bool) or not isinstance(item, (int, float)) or not math.isfinite(float(item)):
                raise ValueError(f"Non-finite reference score at index {idx}: {item!r}")
            v = float(item)
            if parsed and v < parsed[-1]:
                raise ValueError(
                    f"normal_reference_raw_scores_sorted must be sorted ascending (index {idx}: {v} < {parsed[-1]})."
                )
            parsed.append(v)
        return parsed


@dataclass(frozen=True)
class LoadedAnomalyModel:
    """Validated, ready-to-score supplied Isolation Forest artifact."""

    model: IsolationForest | Pipeline
    estimator_type: str
    is_pipeline: bool
    metadata: AnomalyModelMetadata
    model_path: Path
    metadata_path: Path
    reference_scores: np.ndarray


def _parse_major_minor(version_str: str) -> tuple[int, int]:
    match = re.match(r"^\s*(\d+)\.(\d+)", str(version_str))
    if not match:
        raise AnomalyCompatibilityError(f"Could not parse semantic version '{version_str}'.")
    return int(match.group(1)), int(match.group(2))


def get_runtime_dependency_versions() -> dict[str, str]:
    """Return currently installed versions of the artifact's ML runtime dependencies."""
    return {
        "scikit-learn": str(getattr(sklearn, "__version__", "")),
        "numpy": str(getattr(np, "__version__", "")),
        "joblib": str(getattr(joblib, "__version__", "")),
    }


def validate_runtime_compatibility(
    metadata: AnomalyModelMetadata,
    runtime_versions: dict[str, str] | None = None,
) -> None:
    """Verify runtime `scikit-learn`, `numpy`, and `joblib` versions match artifact metadata (major.minor)."""
    actual = runtime_versions if runtime_versions is not None else get_runtime_dependency_versions()
    expected = {
        "scikit-learn": metadata.sklearn_version,
        "numpy": metadata.numpy_version,
        "joblib": metadata.joblib_version,
    }
    mismatches: list[str] = []
    for pkg, exp_ver in expected.items():
        act_ver = actual.get(pkg, "")
        if not act_ver:
            mismatches.append(f"{pkg}: expected {exp_ver}, installed unknown")
            continue
        if _parse_major_minor(exp_ver) != _parse_major_minor(act_ver):
            mismatches.append(f"{pkg}: artifact={exp_ver}, runtime={act_ver}")
    if mismatches:
        raise AnomalyCompatibilityError(
            "Incompatible Python ML runtime versions for supplied Isolation Forest artifact: "
            + "; ".join(mismatches)
        )


def resolve_anomaly_artifact_paths(model_path: str | Path | None = None) -> tuple[Path, Path, bool]:
    """Resolve `(model_path, metadata_path, is_explicit_file)` honoring `ECHO_ANOMALY_MODEL_PATH`.

    Accepts either:
    - explicit `.joblib` file path (companion `metadata.json` expected in the same directory)
    - directory path containing `metadata.json` and the model file
    - None / empty string -> defaults to `ai_engine/models/anomaly/isolation_forest_pipeline.joblib`
    """
    raw = str(model_path).strip() if model_path is not None else ""
    if not raw:
        raw = os.environ.get("ECHO_ANOMALY_MODEL_PATH", "").strip()

    if not raw:
        model_dir = DEFAULT_ANOMALY_MODEL_DIR.resolve()
        return model_dir / DEFAULT_ANOMALY_MODEL_FILENAME, model_dir / METADATA_FILENAME, False

    candidate = Path(raw).expanduser().resolve()
    if candidate.is_dir() or (not candidate.exists() and candidate.suffix.lower() != ".joblib"):
        return candidate / DEFAULT_ANOMALY_MODEL_FILENAME, candidate / METADATA_FILENAME, False
    return candidate, candidate.parent / METADATA_FILENAME, True


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_and_validate_metadata(metadata_path: Path) -> AnomalyModelMetadata:
    if not metadata_path.is_file():
        raise AnomalyModelNotFoundError(
            f"Anomaly model metadata file not found: '{metadata_path.name}' missing in artifact directory."
        )
    try:
        raw_text = metadata_path.read_text(encoding="utf-8")
        payload = json.loads(raw_text)
    except (OSError, json.JSONDecodeError) as exc:
        raise AnomalyMetadataError(f"Failed to read or parse anomaly metadata.json: {exc}") from exc

    if not isinstance(payload, dict):
        raise AnomalyMetadataError("Anomaly metadata.json root must be a JSON object.")

    try:
        return AnomalyModelMetadata.model_validate(payload)
    except ValidationError as exc:
        raise AnomalyMetadataError(f"Invalid anomaly metadata.json contract: {exc}") from exc


def _validate_loaded_estimator(loaded: Any, metadata: AnomalyModelMetadata) -> tuple[IsolationForest | Pipeline, str, bool]:
    """Validate that the deserialized object is an IsolationForest (bare or Pipeline) matching 5 features."""
    is_pipeline = isinstance(loaded, Pipeline)
    if is_pipeline:
        if not loaded.steps:
            raise AnomalyMetadataError("Deserialized scikit-learn Pipeline has no steps.")
        final_estimator = loaded.steps[-1][1]
        if not isinstance(final_estimator, IsolationForest):
            raise AnomalyMetadataError(
                f"Pipeline final estimator must be IsolationForest, got {type(final_estimator).__name__}."
            )
    elif isinstance(loaded, IsolationForest):
        final_estimator = loaded
    else:
        raise AnomalyMetadataError(
            f"Supplied anomaly artifact must be an IsolationForest or Pipeline ending in IsolationForest, "
            f"got {type(loaded).__name__}."
        )

    if not callable(getattr(loaded, "decision_function", None)) or not callable(getattr(loaded, "predict", None)):
        raise AnomalyMetadataError("Loaded anomaly estimator must expose decision_function() and predict().")

    n_features = getattr(loaded, "n_features_in_", None)
    if n_features is None:
        n_features = getattr(final_estimator, "n_features_in_", None)
    expected_dim = len(MODEL_FEATURE_NAMES)
    if n_features != expected_dim:
        raise AnomalyMetadataError(
            f"Loaded Isolation Forest expects {n_features} features, but exact contract requires {expected_dim}."
        )

    model_feature_names = getattr(loaded, "feature_names_in_", None)
    if model_feature_names is None:
        model_feature_names = getattr(final_estimator, "feature_names_in_", None)
    if model_feature_names is not None:
        actual_names = [str(name) for name in list(model_feature_names)]
        expected_names = list(MODEL_FEATURE_NAMES)
        if actual_names != expected_names:
            raise AnomalyMetadataError(
                f"Loaded Isolation Forest feature_names_in_ mismatch: expected {expected_names}, got {actual_names}."
            )
        if actual_names != metadata.feature_names:
            raise AnomalyMetadataError(
                f"Loaded Isolation Forest feature names {actual_names} do not match metadata.json {metadata.feature_names}."
            )

    estimator_type = (
        f"Pipeline({','.join(name for name, _ in loaded.steps)})"
        if is_pipeline
        else type(final_estimator).__name__
    )
    return loaded, estimator_type, is_pipeline


def load_anomaly_model(
    model_path: str | Path | None = None,
    *,
    runtime_versions: dict[str, str] | None = None,
    verify_sha256: bool = True,
) -> LoadedAnomalyModel:
    """Lazily load, validate, and cache the supplied pretrained Isolation Forest model.

    Raises explicit `AnomalyModelError` subclasses on missing files, bad metadata, checksum
    mismatches, dependency incompatibilities, or estimator contract violations. Never silently
    substitutes another model.
    """
    resolved_model_path, metadata_path, is_explicit_file = resolve_anomaly_artifact_paths(model_path)

    # Fast cache hit only when default runtime version validation applies and SHA check is enabled.
    use_cache = runtime_versions is None and verify_sha256
    if use_cache:
        with _CACHE_LOCK:
            cached = _MODEL_CACHE.get((resolved_model_path, metadata_path))
            if cached is not None:
                return cached

    metadata = _load_and_validate_metadata(metadata_path)

    # If a directory was provided, honor metadata.model_file inside that directory.
    if not is_explicit_file:
        resolved_model_path = (metadata_path.parent / metadata.model_file).resolve()
        if use_cache:
            with _CACHE_LOCK:
                cached = _MODEL_CACHE.get((resolved_model_path, metadata_path))
                if cached is not None:
                    return cached

    if not resolved_model_path.is_file():
        raise AnomalyModelNotFoundError(
            f"Supplied Isolation Forest artifact '{resolved_model_path.name}' not found. "
            "Provision the model artifact or configure ECHO_ANOMALY_MODEL_PATH."
        )

    validate_runtime_compatibility(metadata, runtime_versions=runtime_versions)

    if verify_sha256:
        actual_sha = _sha256_file(resolved_model_path)
        if actual_sha != metadata.model_file_sha256:
            raise AnomalyMetadataError(
                f"SHA-256 mismatch for anomaly artifact '{resolved_model_path.name}': "
                f"expected {metadata.model_file_sha256[:12]}..., got {actual_sha[:12]}...."
            )

    try:
        loaded_obj = joblib.load(resolved_model_path)
    except Exception as exc:
        raise AnomalyModelError(
            f"Failed to deserialize supplied Isolation Forest artifact '{resolved_model_path.name}': {exc}"
        ) from exc

    model, estimator_type, is_pipeline = _validate_loaded_estimator(loaded_obj, metadata)
    ref_scores = np.asarray(metadata.normal_reference_raw_scores_sorted, dtype=np.float64)

    bundle = LoadedAnomalyModel(
        model=model,
        estimator_type=estimator_type,
        is_pipeline=is_pipeline,
        metadata=metadata,
        model_path=resolved_model_path,
        metadata_path=metadata_path,
        reference_scores=ref_scores,
    )

    if use_cache:
        with _CACHE_LOCK:
            _MODEL_CACHE[(resolved_model_path, metadata_path)] = bundle
    return bundle


def clear_anomaly_model_cache() -> None:
    """Clear the cached Isolation Forest bundle (primarily for tests)."""
    with _CACHE_LOCK:
        _MODEL_CACHE.clear()


def is_anomaly_model_loaded(model_path: str | Path | None = None) -> bool:
    """Return True if the model for `model_path` (or any model if None) is currently cached in memory."""
    with _CACHE_LOCK:
        if model_path is None:
            return len(_MODEL_CACHE) > 0
        resolved_model_path, metadata_path, _ = resolve_anomaly_artifact_paths(model_path)
        return (resolved_model_path, metadata_path) in _MODEL_CACHE
