"""Export the authoritative FastAPI OpenAPI schema to docs/contracts/openapi.yaml."""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "ai_engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "ai_engine"))

from backend.app.main import app  # noqa: E402


def main() -> None:
    out_path = ROOT / "docs" / "contracts" / "openapi.yaml"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    schema = app.openapi()
    out_path.write_text(yaml.safe_dump(schema, sort_keys=False, allow_unicode=True), encoding="utf-8")
    print(f"Exported OpenAPI schema ({len(schema.get('paths', {}))} paths) to {out_path}")


if __name__ == "__main__":
    main()
