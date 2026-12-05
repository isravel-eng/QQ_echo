"""Safe, SHA-256 verified provisioning tool for Echo's supplied Isolation Forest artifact.

Keeps binary `.joblib` files out of Git while enabling deterministic local setup and
Render Free / container provisioning with strict checksum validation against `metadata.json`.

Usage:
  python scripts/provision_anomaly_model.py --verify-only
  python scripts/provision_anomaly_model.py --source /path/to/isolation_forest_pipeline.joblib
  python scripts/provision_anomaly_model.py --url https://artifacts.example.com/isolation_forest_pipeline.joblib
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL_DIR = ROOT / "ai_engine" / "models" / "anomaly"
DEFAULT_METADATA_PATH = DEFAULT_MODEL_DIR / "metadata.json"
DEFAULT_MODEL_PATH = DEFAULT_MODEL_DIR / "isolation_forest_pipeline.joblib"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_target_paths(target_arg: str | None) -> tuple[Path, Path]:
    raw = (target_arg or os.environ.get("ECHO_ANOMALY_MODEL_PATH") or "").strip()
    if not raw:
        return DEFAULT_MODEL_PATH, DEFAULT_METADATA_PATH
    p = Path(raw).expanduser().resolve()
    if p.is_dir() or p.suffix.lower() != ".joblib":
        return p / "isolation_forest_pipeline.joblib", p / "metadata.json"
    return p, p.parent / "metadata.json"


def load_expected_sha256(metadata_path: Path) -> tuple[str, str]:
    if not metadata_path.is_file():
        raise FileNotFoundError(f"Companion metadata.json not found at {metadata_path}")
    data = json.loads(metadata_path.read_text(encoding="utf-8"))
    expected = str(data.get("model_file_sha256") or "").strip().lower()
    version = str(data.get("model_version") or "unknown")
    if len(expected) != 64:
        raise ValueError(f"Invalid or missing model_file_sha256 in {metadata_path}")
    return expected, version


def provision_from_local(source: Path, target: Path, expected_sha256: str) -> str:
    if not source.is_file():
        raise FileNotFoundError(f"Source model artifact not found: {source}")
    actual = sha256_file(source)
    if actual != expected_sha256:
        raise ValueError(
            f"SHA-256 mismatch for {source}: expected {expected_sha256}, got {actual}. Refusing to install."
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False, suffix=".tmp") as tmp:
        tmp_path = Path(tmp.name)
    try:
        shutil.copy2(source, tmp_path)
        os.replace(tmp_path, target)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return actual


def provision_from_url(url: str, target: Path, expected_sha256: str, timeout: float = 60.0) -> str:
    if not url.lower().startswith("https://"):
        raise ValueError("Refusing non-HTTPS artifact URL; use HTTPS for remote provisioning.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False, suffix=".tmp") as tmp:
        tmp_path = Path(tmp.name)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Project-Echo-Model-Provisioner/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp, tmp_path.open("wb") as out:  # noqa: S310
            shutil.copyfileobj(resp, out)
        actual = sha256_file(tmp_path)
        if actual != expected_sha256:
            raise ValueError(
                f"SHA-256 mismatch for downloaded artifact: expected {expected_sha256}, got {actual}. "
                "Corrupt or unexpected artifact discarded."
            )
        os.replace(tmp_path, target)
        return actual
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Provision and verify Echo's Isolation Forest anomaly artifact.")
    parser.add_argument("--source", type=str, default=None, help="Local path to supplied .joblib file.")
    parser.add_argument(
        "--url",
        type=str,
        default=None,
        help="HTTPS URL to download the supplied .joblib artifact (falls back to ECHO_ANOMALY_MODEL_URL).",
    )
    parser.add_argument(
        "--target",
        type=str,
        default=None,
        help="Target .joblib path or directory (defaults to ECHO_ANOMALY_MODEL_PATH or ai_engine/models/anomaly/).",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Verify that the staged artifact exists and matches metadata.json SHA-256.",
    )
    args = parser.parse_args(argv)

    target_model, metadata_path = resolve_target_paths(args.target)
    if not metadata_path.is_file() and DEFAULT_METADATA_PATH.is_file():
        metadata_path = DEFAULT_METADATA_PATH

    try:
        expected_sha, version = load_expected_sha256(metadata_path)
        if args.verify_only:
            if not target_model.is_file():
                print(f"MISSING: Anomaly model artifact not found at {target_model}", file=sys.stderr)
                return 1
            actual = sha256_file(target_model)
            if actual != expected_sha:
                print(
                    f"CHECKSUM MISMATCH: {target_model} sha256={actual}, expected={expected_sha}",
                    file=sys.stderr,
                )
                return 1
            print(f"VERIFIED: {target_model} (version={version}, sha256={actual})")
            return 0

        if args.source:
            actual = provision_from_local(Path(args.source).expanduser().resolve(), target_model, expected_sha)
            print(f"PROVISIONED (local): {target_model} (version={version}, sha256={actual})")
            return 0

        url = (args.url or os.environ.get("ECHO_ANOMALY_MODEL_URL") or "").strip()
        if url:
            actual = provision_from_url(url, target_model, expected_sha)
            print(f"PROVISIONED (https): {target_model} (version={version}, sha256={actual})")
            return 0

        print(
            "No --source, --url, or ECHO_ANOMALY_MODEL_URL provided. Use --verify-only to check an existing file.",
            file=sys.stderr,
        )
        return 2
    except Exception as exc:
        print(f"PROVISIONING FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
