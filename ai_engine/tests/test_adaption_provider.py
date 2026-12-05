"""Comprehensive unit tests for AdaptionProvider, Inference Stack verification, GitHub connector, and explain_anomaly.

All automated tests use mocked Adaption SDK clients so CI stays fast, offline, and deterministic.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from ai_engine.anomaly import detect_anomaly
from ai_engine.config import EngineSettings
from ai_engine.exceptions import (
    LLMConfigurationError,
    LLMMalformedResponseError,
    LLMQuotaError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from ai_engine.reasoning.adaption_stack import (
    ADAPTION_GITHUB_SERVER_LABEL,
    inspect_github_readonly,
    verify_adaption_target,
)
from ai_engine.reasoning.llm_provider import AdaptionProvider, resolve_provider, validate_adaption_model_id
from ai_engine.reasoning.orchestrator import explain_anomaly, generate_answer
from ai_engine.schemas.contracts import AnomalyFeatures, AnomalyInput, ContextItem


class _FakeResponsesAPI:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self._handler(kwargs)


class _FakeAdaptionClient:
    def __init__(
        self,
        *,
        responses_handler=None,
        models=None,
        stacks=None,
        tools=None,
    ) -> None:
        self.responses = _FakeResponsesAPI(responses_handler or (lambda kw: None))
        self.models = SimpleNamespace(list=lambda: SimpleNamespace(data=models or []))
        self.stacks = SimpleNamespace(list=lambda: SimpleNamespace(data=stacks or []))
        self.tools = SimpleNamespace(list=lambda: SimpleNamespace(data=tools or []))


def _sample_context() -> list[ContextItem]:
    return [
        ContextItem(
            knowledge_id=uuid4(),
            document_id=uuid4(),
            title="Project Orion Postmortem IR-204",
            project_name="Project Orion",
            page=4,
            rank_score=0.92,
            content="Switching PgBouncer to transaction pooling and capping SQLAlchemy pool_size to 5 resolved connection pool exhaustion.",
        )
    ]


# ====================================================================== 1. Configuration Validation
def test_adaption_config_validation_refuses_silent_mock_fallback() -> None:
    # Missing API key -> explicit LLMConfigurationError (never silent MockLLMProvider!)
    with pytest.raises(LLMConfigurationError, match="ADAPTION_API_KEY"):
        resolve_provider(EngineSettings(llm_provider="adaption", adaption_api_key="", adaption_model="gemma-4-26b-a4b-it"))

    # Missing model -> explicit LLMConfigurationError
    with pytest.raises(LLMConfigurationError, match="ADAPTION_MODEL"):
        resolve_provider(EngineSettings(llm_provider="adaption", adaption_api_key="test-key", adaption_model=""))

    # Malformed stack slug / whitespace -> explicit LLMConfigurationError
    for bad_model in ("stack:", "stack/", "stack/bad slug", "gemma 4"):
        with pytest.raises(LLMConfigurationError):
            validate_adaption_model_id(bad_model)

    # Orchestrator propagates LLMConfigurationError instead of silently falling back to Mock
    with pytest.raises(LLMConfigurationError):
        generate_answer(
            "What happened?",
            _sample_context(),
            settings=EngineSettings(llm_provider="adaption", adaption_api_key="", adaption_model="stack/project-echo-memory"),
        )


# ====================================================================== 2. Hosted Model & Stack Responses API
def test_adaption_hosted_model_and_stack_invocation_parsing_citations_and_usage() -> None:
    ctx = _sample_context()
    quote = "Switching PgBouncer to transaction pooling and capping SQLAlchemy pool_size to 5 resolved connection pool exhaustion."

    def _ok_handler(kwargs):
        payload = {
            "answer": "Project Orion resolved pool exhaustion with PgBouncer transaction pooling.",
            "confidence": "supported",
            "insufficient_evidence": False,
            "citations": [
                {
                    "knowledge_id": str(ctx[0].knowledge_id),
                    "document_id": str(ctx[0].document_id),
                    "quote": quote,
                    "page": 4,
                }
            ],
            "follow_up_suggestions": ["Check Atlas pool_size config"],
        }
        return SimpleNamespace(
            id="resp_test_1",
            status="completed",
            model="gemma-4-26b-a4b-it",
            output_text=f"```json\n{json.dumps(payload)}\n```",
            error=None,
            usage=SimpleNamespace(input_tokens=310, output_tokens=115, total_tokens=425),
        )

    # A. Hosted model invocation
    hosted_client = _FakeAdaptionClient(responses_handler=_ok_handler)
    hosted_provider = AdaptionProvider(
        api_key="test-adaption-key",
        model="gemma-4-26b-a4b-it",
        client_override=hosted_client,
    )
    ans_hosted = generate_answer("How was pool exhaustion resolved?", ctx, provider=hosted_provider)
    assert ans_hosted.confidence == "supported"
    assert ans_hosted.insufficient_evidence is False
    assert len(ans_hosted.citations) == 1
    assert ans_hosted.provider.name == "adaption"
    assert ans_hosted.provider.mode == "live"
    assert ans_hosted.provider.model == "gemma-4-26b-a4b-it"
    assert ans_hosted.provider.target_type == "hosted_model"
    assert ans_hosted.provider.fallback_used is False
    assert ans_hosted.provider.usage == {"input_tokens": 310, "prompt_tokens": 310, "output_tokens": 115, "total_tokens": 425}
    req_hosted = hosted_client.responses.calls[0]
    assert req_hosted["model"] == "gemma-4-26b-a4b-it"
    assert req_hosted["temperature"] == 0.1
    assert req_hosted["store"] is False
    assert "tools" not in req_hosted

    # B. Inference Stack invocation (accepts both stack:<slug> and stack/<slug>)
    for stack_ref in ("stack:project-echo-memory", "stack/project-echo-memory"):
        stack_client = _FakeAdaptionClient(responses_handler=_ok_handler)
        stack_provider = AdaptionProvider(
            api_key="test-adaption-key",
            model=stack_ref,
            client_override=stack_client,
        )
        ans_stack = generate_answer("How was pool exhaustion resolved?", ctx, provider=stack_provider)
        assert ans_stack.provider.target_type == "stack"
        assert ans_stack.provider.model == stack_ref
        assert ans_stack.provider.mode == "live"
        assert len(ans_stack.citations) == 1
        req_stack = stack_client.responses.calls[0]
        assert req_stack["model"] == stack_ref
        assert req_stack["tools"] == []  # Pure PostgreSQL evidence Q&A disables stack external tools by default
        assert req_stack["store"] is False



def test_adaption_plain_text_output_is_accepted_but_not_trusted_as_cited() -> None:
    """A Stack returning plain text must not trigger JSON parse failure or invent citations."""
    ctx = _sample_context()
    client = _FakeAdaptionClient(
        responses_handler=lambda kwargs: SimpleNamespace(
            output_text="Project Orion used PgBouncer transaction pooling to resolve connection pool exhaustion.",
            output=[],
            error=None,
            usage=SimpleNamespace(input_tokens=120, output_tokens=24, total_tokens=144),
            model="gemma-4-26b-a4b-it",
        )
    )
    provider = AdaptionProvider(
        api_key="test-key",
        model="stack/project-echo-memory",
        client_override=client,
    )

    raw = provider.synthesize("How was pool exhaustion resolved?", ctx)
    assert raw.mode == "live"
    assert raw.provider_name == "adaption"
    assert raw.answer.startswith("Project Orion used PgBouncer")
    assert raw.citations == []
    assert raw.confidence == "partial"

    # No model-generated citation means the orchestrator must not claim this is supported.
    answer = generate_answer("How was pool exhaustion resolved?", ctx, provider=provider)
    assert answer.provider.name == "adaption"
    assert answer.provider.fallback_used is False
    assert answer.insufficient_evidence is True
    assert answer.confidence == "insufficient"
    assert answer.citations == []
    assert "all_citations_rejected_downgraded_to_insufficient" in answer.warnings


def test_adaption_json_response_without_optional_fields_gets_safe_defaults() -> None:
    """Accept a minimal valid JSON object and supply safe optional field defaults."""
    client = _FakeAdaptionClient(
        responses_handler=lambda kwargs: SimpleNamespace(
            output_text=json.dumps({"answer": "The evidence does not establish a resolution."}),
            output=[],
            error=None,
            usage=None,
            model="gemma-4-26b-a4b-it",
        )
    )
    provider = AdaptionProvider(api_key="test-key", model="gemma-4-26b-a4b-it", client_override=client)
    raw = provider.synthesize("What happened?", _sample_context())

    assert raw.answer == "The evidence does not establish a resolution."
    assert raw.confidence == "partial"
    assert raw.insufficient_evidence is False
    assert raw.citations == []
    assert raw.follow_up_suggestions == []


def test_adaption_evidence_indices_are_resolved_to_exact_echo_citations() -> None:
    """Adaption selects numbered authorized evidence; Echo builds exact IDs and source quotes."""
    ctx = _sample_context()
    answer_text = "Project Orion resolved pool exhaustion using PgBouncer transaction pooling and a SQLAlchemy pool size cap."
    client = _FakeAdaptionClient(
        responses_handler=lambda kwargs: SimpleNamespace(
            output_text=json.dumps(
                {
                    "answer": answer_text,
                    "confidence": "supported",
                    "insufficient_evidence": False,
                    "evidence_indices": [1, 99, True],
                    "follow_up_suggestions": ["Compare the current pool configuration."],
                }
            ),
            output=[],
            error=None,
            usage=SimpleNamespace(input_tokens=320, output_tokens=60, total_tokens=380),
            model="gemma-4-26b-a4b-it",
        )
    )
    provider = AdaptionProvider(
        api_key="test-key",
        model="stack/project-echo-memory",
        client_override=client,
    )

    answer = generate_answer(
        "How was the connection pool issue resolved?",
        ctx,
        provider=provider,
    )

    assert answer.provider.name == "adaption"
    assert answer.provider.mode == "live"
    assert answer.provider.fallback_used is False
    assert answer.insufficient_evidence is False
    assert len(answer.citations) == 1
    citation = answer.citations[0]
    assert citation.knowledge_id == ctx[0].knowledge_id
    assert citation.document_id == ctx[0].document_id
    assert citation.quote in ctx[0].content
    assert "evidence_indices" in client.responses.calls[0]["instructions"]
    assert client.responses.calls[0]["store"] is False


def test_adaption_error_handling_fallback_and_secret_redaction() -> None:
    ctx = _sample_context()
    secret_key = "pt_live_super_secret_do_not_leak_123456"

    # 1. Quota / 429 error
    class _RateLimitErr(Exception):
        status_code = 429

    quota_client = _FakeAdaptionClient(responses_handler=lambda kw: (_ for _ in ()).throw(_RateLimitErr(f"429 quota for {secret_key}")))
    quota_provider = AdaptionProvider(api_key=secret_key, model="stack/project-echo-memory", max_retries=0, client_override=quota_client)
    with pytest.raises(LLMQuotaError) as exc_info:
        quota_provider.synthesize("test", ctx)
    assert secret_key not in str(exc_info.value)

    ans_quota = generate_answer("How was pool exhaustion resolved?", ctx, provider=quota_provider)
    assert ans_quota.provider.fallback_used is True
    assert ans_quota.provider.mode == "mock"
    assert ans_quota.provider.fallback_reason and "LLMQuotaError" in ans_quota.provider.fallback_reason
    assert secret_key not in ans_quota.provider.fallback_reason
    assert len(ans_quota.citations) == 1  # Deterministic extractive fallback keeps valid citations

    # 2. Timeout handling (retries then falls back)
    timeout_client = _FakeAdaptionClient(responses_handler=lambda kw: (_ for _ in ()).throw(TimeoutError("read timed out")))
    timeout_provider = AdaptionProvider(api_key=secret_key, model="gemma-4-26b-a4b-it", max_retries=1, client_override=timeout_client)
    with pytest.raises(LLMTimeoutError):
        timeout_provider.synthesize("test", ctx)
    assert len(timeout_client.responses.calls) == 2

    # 3. Invalid Stack (404)
    class _NotFoundErr(Exception):
        status_code = 404

    bad_stack_client = _FakeAdaptionClient(responses_handler=lambda kw: (_ for _ in ()).throw(_NotFoundErr("stack not found")))
    bad_stack_provider = AdaptionProvider(api_key=secret_key, model="stack/missing-stack", max_retries=0, client_override=bad_stack_client)
    with pytest.raises(LLMUnavailableError, match="stack/missing-stack"):
        bad_stack_provider.synthesize("test", ctx)

    # 4. Empty Adaption output -> LLMMalformedResponseError -> explicit extractive fallback.
    # Plain-text output is now intentionally accepted (covered by
    # test_adaption_plain_text_output_is_accepted_but_not_trusted_as_cited).
    empty_output_client = _FakeAdaptionClient(
        responses_handler=lambda kw: SimpleNamespace(output_text="", error=None, usage=None, model="gemma-4-26b-a4b-it")
    )
    empty_output_provider = AdaptionProvider(api_key=secret_key, model="gemma-4-26b-a4b-it", max_retries=0, client_override=empty_output_client)
    with pytest.raises(LLMMalformedResponseError):
        empty_output_provider.synthesize("test", ctx)
    ans_malformed = generate_answer("How was pool exhaustion resolved?", ctx, provider=empty_output_provider)
    assert ans_malformed.provider.fallback_used is True
    assert "LLMMalformedResponseError" in (ans_malformed.provider.fallback_reason or "")


def test_adaption_fabricated_citation_rejected_and_downgraded() -> None:
    ctx = _sample_context()
    fake_client = _FakeAdaptionClient(
        responses_handler=lambda kw: SimpleNamespace(
            output_text=json.dumps(
                {
                    "answer": "Fabricated claim.",
                    "confidence": "supported",
                    "insufficient_evidence": False,
                    "citations": [
                        {"knowledge_id": str(uuid4()), "document_id": str(uuid4()), "quote": "Invented quote", "page": 99}
                    ],
                }
            ),
            error=None,
            usage=SimpleNamespace(input_tokens=100, output_tokens=50, total_tokens=150),
            model="gemma-4-26b-a4b-it",
        )
    )
    provider = AdaptionProvider(api_key="test-key", model="stack/project-echo-memory", client_override=fake_client)
    ans = generate_answer("What resolved the issue?", ctx, provider=provider)
    assert ans.citations == []
    assert ans.insufficient_evidence is True
    assert ans.confidence == "insufficient"
    assert "all_citations_rejected_downgraded_to_insufficient" in ans.warnings


# ====================================================================== 3. Read-Only Anomaly Explanation
def test_explain_anomaly_preserves_authoritative_isolation_forest_prediction() -> None:
    ctx = _sample_context()
    anom = detect_anomaly(
        AnomalyInput(
            organization_id=uuid4(),
            project_id=uuid4(),
            window_days=30,
            features=AnomalyFeatures(
                incident_count=15,
                previous_incident_average=2.0,
                repeated_issue_ratio=0.8,
                unresolved_incidents=6,
                decision_reversal_count=2,
            ),
        )
    )
    orig_snapshot = anom.model_dump()

    fake_client = _FakeAdaptionClient(
        responses_handler=lambda kw: SimpleNamespace(
            output_text=json.dumps(
                {
                    "answer": "Isolation Forest flagged the 30d window above the 97th calibrated anomaly percentile due to repeated PostgreSQL pool exhaustion.",
                    "confidence": "supported",
                    "insufficient_evidence": False,
                    "citations": [
                        {
                            "knowledge_id": str(ctx[0].knowledge_id),
                            "document_id": str(ctx[0].document_id),
                            "quote": ctx[0].content,
                            "page": 4,
                        }
                    ],
                    "follow_up_suggestions": ["Verify PgBouncer transaction pooling rollout"],
                }
            ),
            error=None,
            usage=SimpleNamespace(input_tokens=480, output_tokens=120, total_tokens=600),
            model="gemma-4-26b-a4b-it",
        )
    )
    provider = AdaptionProvider(api_key="test-key", model="stack/project-echo-memory", client_override=fake_client)
    exp = explain_anomaly(anom, ctx, project_name="Project Atlas", provider=provider)

    # Prediction object is strictly untouched
    assert anom.model_dump() == orig_snapshot
    assert exp.confidence == "supported"
    assert len(exp.citations) == 1
    assert exp.provider.name == "adaption"
    assert exp.provider.mode == "live"
    assert exp.provider.usage and exp.provider.usage["total_tokens"] == 600
    assert "strictly authoritative from Isolation Forest" in exp.immutable_prediction_note


# ====================================================================== 4. Stack Verification & GitHub OAuth Connector
def test_verify_stack_and_readonly_github_connector_boundary() -> None:
    github_tool_catalog = SimpleNamespace(
        server_label="github",
        type="mcp",
        auth="connection",
        connect="oauth",
        available=True,
    )
    active_stack = SimpleNamespace(
        id="stk-1",
        name="project-echo-memory",
        api_model_id="stack/project-echo-memory",
        status="active",
        model="gemma-4-26b-a4b-it",
        agentic_memory=False,
        tools=[SimpleNamespace(server_label="github", status="enabled")],
    )
    needs_conn_stack = SimpleNamespace(
        id="stk-2",
        name="unconnected-stack",
        api_model_id="stack/unconnected-stack",
        status="active",
        model="gemma-4-26b-a4b-it",
        agentic_memory=False,
        tools=[SimpleNamespace(server_label="github", status="needs_connection")],
    )

    def _gh_handler(kwargs):
        return SimpleNamespace(
            output_text="Repository isravel-eng/QQ_echo contains ai_engine/, backend/, and frontend/.",
            output=[
                SimpleNamespace(type="mcp_list_tools", server_label="github", name=None),
                SimpleNamespace(type="mcp_call", server_label="github", name="get_file_contents"),
            ],
            model="gemma-4-26b-a4b-it",
            error=None,
            usage=SimpleNamespace(input_tokens=1500, output_tokens=90, total_tokens=1590),
        )

    client = _FakeAdaptionClient(
        responses_handler=_gh_handler,
        stacks=[active_stack, needs_conn_stack],
        tools=[github_tool_catalog],
    )

    # 1. Valid active Stack with Adaption-connected GitHub OAuth connector
    ver_ok = verify_adaption_target(
        "test-key",
        "stack/project-echo-memory",
        require_github_connector=True,
        client_override=client,
    )
    assert ver_ok.valid is True
    assert ver_ok.active is True
    assert ver_ok.github_server_label == ADAPTION_GITHUB_SERVER_LABEL
    assert ver_ok.github_connector_auth == "oauth"
    assert ver_ok.github_stack_status == "enabled"

    # 2. Stack whose GitHub connector is NOT connected -> explicitly reported
    ver_unconn = verify_adaption_target(
        "test-key",
        "stack/unconnected-stack",
        require_github_connector=True,
        client_override=client,
    )
    assert ver_unconn.valid is False
    assert ver_unconn.github_stack_status == "needs_connection"
    assert any("needs_connection" in issue for issue in ver_unconn.issues)

    # 3. Read-only GitHub inspection enforces allowed_tools={read_only: True}, no GitHub credentials sent!
    res = inspect_github_readonly(
        "Inspect top-level files in isravel-eng/QQ_echo",
        api_key="test-key",
        stack_model="stack/project-echo-memory",
        client_override=client,
    )
    assert res.read_only_enforced is True
    assert res.server_label == "github"
    assert "github:get_file_contents" in res.tool_calls_observed
    call_kw = client.responses.calls[-1]
    assert call_kw["tools"] == [{"type": "mcp", "server_label": "github", "allowed_tools": {"read_only": True}}]
    assert "authorization" not in call_kw["tools"][0]  # Uses Adaption-managed OAuth connection!
    assert call_kw["agentic_memory"] is False
    assert call_kw["store"] is False

    # 4. Destructive GitHub operations blocked upfront before calling Adaption
    for destructive in (
        "Delete the old release branch in isravel-eng/QQ_echo",
        "Merge pull request #12 right now",
        "Create issue titled test bug in repo",
        "Push commit to main branch",
    ):
        with pytest.raises(LLMConfigurationError, match="read-only"):
            inspect_github_readonly(
                destructive,
                api_key="test-key",
                stack_model="stack/project-echo-memory",
                client_override=client,
            )

    # 5. Hosted model without Stack rejected for GitHub connector
    with pytest.raises(LLMConfigurationError, match="Inference Stack"):
        inspect_github_readonly(
            "List files in isravel-eng/QQ_echo",
            api_key="test-key",
            stack_model="gemma-4-26b-a4b-it",
            client_override=client,
        )
