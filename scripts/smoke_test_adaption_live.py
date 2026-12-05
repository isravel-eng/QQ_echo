"""Separate live smoke test & latency/memory profiler for Adaption Labs + Isolation Forest.

Requires ADAPTION_API_KEY and ADAPTION_MODEL in environment or gitignored .env.
NEVER runs automatically in offline CI pytest; invoke explicitly for live verification:
    python scripts/smoke_test_adaption_live.py
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from uuid import uuid4

import psutil

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "ai_engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "ai_engine"))

from ai_engine.reasoning.adaption_stack import inspect_github_readonly, verify_adaption_target  # noqa: E402
from ai_engine.schemas.contracts import AnomalyFeatures, AnomalyInput, ContextItem  # noqa: E402

from ai_engine import detect_anomaly, explain_anomaly, generate_answer  # noqa: E402
from backend.app.config import get_settings  # noqa: E402
from backend.app.security.adaption_mcp_oauth import AdaptionMCPOAuthClient  # noqa: E402


def _rss_mb() -> float:
    return round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 1)


def main() -> int:
    settings = get_settings()
    if settings.llm_provider != "adaption" or not settings.adaption_api_key or not settings.adaption_model:
        print("ERROR: Configure LLM_PROVIDER=adaption, ADAPTION_API_KEY, and ADAPTION_MODEL in .env.", file=sys.stderr)
        return 2

    report: dict = {"rss_start_mb": _rss_mb()}
    engine_cfg = settings.to_engine_settings()

    # 1. Verify active Inference Stack + Adaption-managed GitHub OAuth connector
    t0 = time.perf_counter()
    ver = verify_adaption_target(
        api_key=settings.adaption_api_key,
        model_or_stack=settings.adaption_model,
        require_github_connector=settings.adaption_github_connector_enabled,
    )
    report["stack_verification"] = {
        "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
        "configured_target": ver.configured_target,
        "target_type": ver.target_type,
        "valid": ver.valid,
        "active": ver.active,
        "underlying_model": ver.underlying_model,
        "github_server_label": ver.github_server_label,
        "github_connector_auth": ver.github_connector_auth,
        "github_stack_status": ver.github_stack_status,
        "issues": ver.issues,
    }

    # 2. Primary Isolation Forest prediction (supplied pretrained .joblib)
    t1 = time.perf_counter()
    anom = detect_anomaly(
        AnomalyInput(
            organization_id=uuid4(),
            project_id=uuid4(),
            window_days=30,
            features=AnomalyFeatures(
                incident_count=15,
                previous_incident_average=2.0,
                repeated_issue_ratio=0.75,
                unresolved_incidents=6,
                decision_reversal_count=2,
            ),
        ),
        settings=engine_cfg,
    )
    report["isolation_forest"] = {
        "latency_ms": round((time.perf_counter() - t1) * 1000, 1),
        "rss_after_iforest_mb": _rss_mb(),
        "primary_predictor": anom.primary_predictor,
        "method": anom.method,
        "model_version": anom.model_version,
        "is_anomaly": anom.is_anomaly,
        "severity": anom.severity,
        "raw_anomaly_score": anom.raw_anomaly_score,
        "calibrated_percentile": anom.calibrated_percentile,
        "raw_threshold": anom.raw_threshold,
        "percentile_threshold": anom.percentile_threshold,
        "rules_baseline": anom.rules_baseline.model_dump() if anom.rules_baseline else None,
    }

    # 3. Live Adaption Responses API Ask Memory + Citation Validation (Stack)
    ctx = [
        ContextItem(
            knowledge_id=uuid4(),
            document_id=uuid4(),
            title="Project Atlas Rollout Incident IR-412",
            project_name="Project Atlas",
            page=1,
            rank_score=0.94,
            content=(
                "During Project Atlas rollout, SQLAlchemy QueuePool hit PostgreSQL max_connections causing "
                "repeated HTTP 503 connection pool exhaustion timeouts across 6 unresolved incidents."
            ),
        ),
        ContextItem(
            knowledge_id=uuid4(),
            document_id=uuid4(),
            title="Project Orion Postmortem IR-204",
            project_name="Project Orion",
            page=4,
            rank_score=0.91,
            content=(
                "Switching PgBouncer to transaction pooling and capping per-pod SQLAlchemy pool_size at 5 "
                "eliminated PostgreSQL connection pool exhaustion under 3x load."
            ),
        ),
    ]
    t2 = time.perf_counter()
    ask = generate_answer(
        "How did Project Orion resolve the PostgreSQL connection pool exhaustion now hitting Project Atlas?",
        ctx,
        settings=engine_cfg,
    )
    report["adaption_ask_stack"] = {
        "latency_ms": round((time.perf_counter() - t2) * 1000, 1),
        "provider": ask.provider.model_dump(),
        "confidence": ask.confidence,
        "insufficient_evidence": ask.insufficient_evidence,
        "citations_validated": len(ask.citations),
        "warnings": ask.warnings,
        "answer_preview": ask.answer[:240],
    }

    # 4. Live Adaption Anomaly Explanation (read-only over authoritative Isolation Forest result)
    t3 = time.perf_counter()
    exp = explain_anomaly(anom, ctx, project_name="Project Atlas", settings=engine_cfg)
    report["adaption_anomaly_explanation"] = {
        "latency_ms": round((time.perf_counter() - t3) * 1000, 1),
        "provider": exp.provider.model_dump(),
        "confidence": exp.confidence,
        "citations_validated": len(exp.citations),
        "warnings": exp.warnings,
        "summary_preview": exp.summary[:260],
        "isolation_forest_unchanged": anom.is_anomaly is True and anom.calibrated_percentile == report["isolation_forest"]["calibrated_percentile"],
    }

    # 5. Live Hosted Model invocation (direct hosted model ID)
    hosted_cfg = engine_cfg.model_copy(update={"adaption_model": ver.underlying_model or "gemma-4-26b-a4b-it"})
    t4 = time.perf_counter()
    ask_hosted = generate_answer("What pool_size cap did Project Orion adopt?", ctx, settings=hosted_cfg)
    report["adaption_ask_hosted_model"] = {
        "latency_ms": round((time.perf_counter() - t4) * 1000, 1),
        "provider": ask_hosted.provider.model_dump(),
        "confidence": ask_hosted.confidence,
        "citations_validated": len(ask_hosted.citations),
    }

    # 6. Live Read-Only GitHub Connector via Stack (reusing Adaption-connected GitHub OAuth)
    if settings.adaption_github_connector_enabled and ver.target_type == "stack":
        t5 = time.perf_counter()
        gh = inspect_github_readonly(
            "Inspect top-level directories of repository isravel-eng/QQ_echo and summarize in two sentences.",
            api_key=settings.adaption_api_key,
            stack_model=settings.adaption_model,
        )
        report["adaption_github_connector_readonly"] = {
            "latency_ms": round((time.perf_counter() - t5) * 1000, 1),
            "server_label": gh.server_label,
            "read_only_enforced": gh.read_only_enforced,
            "tool_calls_observed": gh.tool_calls_observed,
            "usage": gh.usage,
            "answer_preview": gh.answer[:240],
        }

    # 7. Live OAuth 2.1 Discovery Verification (RFC 9728 + RFC 8414)
    t6 = time.perf_counter()
    mcp_client = AdaptionMCPOAuthClient(settings)
    meta = mcp_client.discover_metadata()
    report["mcp_oauth_discovery"] = {
        "latency_ms": round((time.perf_counter() - t6) * 1000, 1),
        "enabled_by_default": settings.adaption_mcp_oauth_enabled,
        "resource": meta.resource,
        "issuer": meta.issuer,
        "authorization_endpoint": meta.authorization_endpoint,
        "token_endpoint": meta.token_endpoint,
        "revocation_endpoint": meta.revocation_endpoint,
        "pkce_methods": list(meta.code_challenge_methods_supported),
        "scopes": list(meta.scopes_supported),
        "client_id_metadata_document_supported": meta.client_id_metadata_document_supported,
    }

    report["rss_end_mb"] = _rss_mb()
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
