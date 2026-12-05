"""Admin helper to inspect, ensure, or verify Project Echo's Adaption Inference Stack & GitHub connector.

Reads ADAPTION_API_KEY and ADAPTION_MODEL strictly from environment / .env (never hardcoded).
Reuses Adaption's existing GitHub OAuth connection (Adaption -> Settings -> Connectors -> GitHub).

Usage:
  python scripts/configure_adaption_stack.py --verify-only
  python scripts/configure_adaption_stack.py --ensure --name project-echo-memory --model gemma-4-26b-a4b-it --enable-github
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "ai_engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "ai_engine"))

from ai_engine.reasoning.adaption_stack import ADAPTION_GITHUB_SERVER_LABEL, verify_adaption_target  # noqa: E402

from backend.app.config import get_settings  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify or ensure Project Echo's Adaption Inference Stack.")
    parser.add_argument("--verify-only", action="store_true", help="Verify configured ADAPTION_MODEL and GitHub connector.")
    parser.add_argument("--ensure", action="store_true", help="Idempotently create an active Inference Stack.")
    parser.add_argument("--name", type=str, default="project-echo-memory", help="Inference Stack display name.")
    parser.add_argument("--model", type=str, default="", help="Hosted model ID from Adaption GET /models.")
    parser.add_argument("--enable-github", action="store_true", help="Enable Adaption's connected GitHub connector on the Stack.")
    args = parser.parse_args(argv)

    settings = get_settings()
    api_key = (os.environ.get("ADAPTION_API_KEY") or settings.adaption_api_key or "").strip()
    configured_model = (os.environ.get("ADAPTION_MODEL") or settings.adaption_model or "").strip()

    if not api_key:
        print("ERROR: ADAPTION_API_KEY is not configured in environment or .env.", file=sys.stderr)
        return 1

    if args.ensure:
        if not args.model:
            print("ERROR: --model <hosted-model-id> is required with --ensure (never invents model IDs).", file=sys.stderr)
            return 2
        from adaption import Adaption

        client = Adaption(api_key=api_key, timeout=20.0)
        tools = [ADAPTION_GITHUB_SERVER_LABEL] if args.enable_github else []
        stack = client.stacks.create(
            name=args.name,
            model=args.model,
            tools=tools,
            agentic_memory=False,
            self_improvement=False,
            status="active",
            idempotency_key=f"{args.name}-v1",
        )
        print(
            json.dumps(
                {
                    "id": stack.id,
                    "name": stack.name,
                    "model_id": stack.api_model_id,
                    "status": stack.status,
                    "model": stack.model,
                    "agentic_memory": stack.agentic_memory,
                    "tools": [{"server_label": t.server_label, "status": t.status} for t in stack.tools],
                },
                indent=2,
            )
        )
        return 0

    target = configured_model or args.model
    if not target:
        print("ERROR: ADAPTION_MODEL is not set. Pass --model or set ADAPTION_MODEL in .env.", file=sys.stderr)
        return 2

    res = verify_adaption_target(
        api_key=api_key,
        model_or_stack=target,
        require_github_connector=settings.adaption_github_connector_enabled and (target.startswith("stack:") or target.startswith("stack/")),
    )
    print(
        json.dumps(
            {
                "configured_target": res.configured_target,
                "target_type": res.target_type,
                "valid": res.valid,
                "active": res.active,
                "underlying_model": res.underlying_model,
                "stack_id": res.stack_id,
                "stack_name": res.stack_name,
                "agentic_memory": res.agentic_memory,
                "github_catalog_available": res.github_catalog_available,
                "github_server_label": res.github_server_label,
                "github_connector_auth": res.github_connector_auth,
                "github_stack_status": res.github_stack_status,
                "issues": res.issues,
            },
            indent=2,
        )
    )
    return 0 if res.valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
