"""Validate required Project Echo environment variables without printing secret values."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"

REQUIRED = (
    "DATABASE_URL",
    "JWT_SECRET_KEY",
    "CORS_ORIGINS",
    "EMBEDDING_MODEL",
    "EMBEDDING_DIMENSION",
    "LLM_PROVIDER",
)
SECRETS = {"JWT_SECRET_KEY", "WEBHOOK_SECRET", "GEMINI_API_KEY", "DATABASE_URL"}


def _load_dotenv(path: Path) -> dict[str, str]:
    vals: dict[str, str] = {}
    if not path.exists():
        return vals
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        vals[k.strip()] = v.strip()
    return vals


def main() -> int:
    merged = {**_load_dotenv(ENV_FILE), **os.environ}
    source = ".env + process env" if ENV_FILE.exists() else "process env (.env not found; using defaults)"
    print(f"Environment source: {source}")
    missing = [k for k in REQUIRED if not merged.get(k)]
    for k in REQUIRED:
        present = bool(merged.get(k))
        display = "<redacted>" if k in SECRETS else merged.get(k, "<unset>")
        print(f"  [{'OK' if present else 'WARN'}] {k} = {display}")
    dim = merged.get("EMBEDDING_DIMENSION", "384")
    if dim != "384":
        print(f"  [ERROR] EMBEDDING_DIMENSION must be 384, got {dim}")
        return 1
    llm_prov = merged.get("LLM_PROVIDER", "mock")
    if llm_prov == "gemini" and (not merged.get("GEMINI_API_KEY") or not merged.get("GEMINI_MODEL")):
        print("  [WARN] LLM_PROVIDER=gemini but GEMINI_API_KEY or GEMINI_MODEL is blank; runtime will fall back to mock.")
    if missing and ENV_FILE.exists():
        print(f"Missing keys in .env: {', '.join(missing)}")
        return 1
    print("Environment validation passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
