"""Unit tests for DB URL normalization, Render Blueprint policy validation, and optional Gemini SDK."""

from __future__ import annotations

import builtins

import pytest
from ai_engine.exceptions import LLMUnavailableError
from ai_engine.reasoning.llm_provider import GeminiDeveloperAPIProvider, MockLLMProvider, list_available_gemini_models
from ai_engine.schemas.contracts import ContextItem

from backend.app.config import Settings
from scripts.validate_render_blueprint import validate_render_blueprint


def test_database_url_normalization_render_and_neon() -> None:
    s1 = Settings(database_url="postgres://u:p@dpg-123.singapore-postgres.render.com/echo_db")
    assert s1.normalized_database_url == "postgresql+psycopg://u:p@dpg-123.singapore-postgres.render.com/echo_db"

    s2 = Settings(database_url="postgresql://u:p@ep-cool.ap-southeast-1.aws.neon.tech/echo_db?sslmode=require")
    assert (
        s2.normalized_database_url
        == "postgresql+psycopg://u:p@ep-cool.ap-southeast-1.aws.neon.tech/echo_db?sslmode=require"
    )

    s3 = Settings(database_url="postgresql+psycopg://echo:pw@127.0.0.1:5433/echo_db")
    assert s3.normalized_database_url == "postgresql+psycopg://echo:pw@127.0.0.1:5433/echo_db"


def test_render_blueprint_and_dockerfile_policy_valid() -> None:
    assert validate_render_blueprint() == []


def test_optional_gemini_import_error_handled_cleanly_while_mock_works(monkeypatch) -> None:
    real_import = builtins.__import__

    def _block_google(name, *args, **kwargs):
        if name == "google" or name.startswith("google."):
            raise ImportError("Simulated missing optional google-genai SDK")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _block_google)

    # MockLLMProvider works with zero google-genai dependency
    mock = MockLLMProvider()
    res = mock.synthesize("test", [])
    assert res.mode == "mock"
    assert res.insufficient_evidence is True

    # Gemini provider raises clean LLMUnavailableError with install hint
    with pytest.raises(LLMUnavailableError, match="requirements-gemini.txt"):
        list_available_gemini_models("dummy-key")

    prov = GeminiDeveloperAPIProvider(api_key="dummy-key", model="gemini-test")
    with pytest.raises(LLMUnavailableError, match="requirements-gemini.txt"):
        prov.synthesize("test", [ContextItem(knowledge_id="11111111-1111-4111-8111-111111111111", document_id="11111111-1111-4111-8111-111111111112", content="hello")])
