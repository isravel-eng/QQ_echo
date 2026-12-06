"""Backend configuration loaded from environment / .env (never hardcoded secrets)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from ai_engine.config import EngineSettings
from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_ROOT_ENV) if _ROOT_ENV.exists() else None,
        env_file_encoding="utf-8-sig",
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "project-echo"
    api_prefix: str = "/api/v1"
    port: int = 10000

    auth_mode: str = "demo"  # demo | neon
    demo_mode: bool = True
    jwt_secret_key: str = "CHANGE_ME_LOCAL_ONLY_MIN_32_BYTES_KEY"
    jwt_expire_minutes: int = 60
    webhook_secret: str = "CHANGE_ME_LOCAL_ONLY_MIN_32_BYTES_KEY"

    # Neon Managed Better Auth (required when AUTH_MODE=neon)
    neon_auth_base_url: str = ""
    neon_auth_jwks_url: str = ""
    neon_auth_jwks_cache_ttl_seconds: int = 300
    neon_auth_jwks_timeout_seconds: float = 5.0

    database_url: str = "postgresql+psycopg://echo:echo_dev_password@127.0.0.1:5433/echo_db"
    database_ssl_mode: str = "prefer"
    db_pool_size: int = 3
    db_max_overflow: int = 2

    cors_origins: str = "http://localhost:5173"
    max_upload_size_mb: int = 5
    upload_storage_backend: str = "postgres_bytea"

    embedding_provider: str = "fastembed"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dimension: int = 384
    embedding_batch_size: int = 8

    llm_provider: str = "mock"
    adaption_api_key: str = ""
    adaption_model: str = ""
    adaption_github_connector_enabled: bool = True
    adaption_mcp_oauth_enabled: bool = False
    adaption_mcp_server_url: str = "https://api.prod.adaptionlabs.ai/api/v1/mcp"
    adaption_mcp_client_id: str = ""
    adaption_mcp_client_secret: str = ""
    adaption_mcp_redirect_uri: str = "http://localhost:8000/api/v1/integrations/adaption-mcp/callback"
    adaption_mcp_token_encryption_key: str = ""
    gemini_api_key: str = ""
    gemini_model: str = ""
    llm_timeout_seconds: float = 20.0
    llm_max_output_tokens: int = 1000

    job_worker_enabled: bool = True
    job_worker_poll_seconds: float = 2.0
    job_worker_concurrency: int = 1
    max_job_attempts: int = 3

    discovery_min_relevance: float = 0.35
    discovery_top_k: int = 5

    echo_anomaly_model_path: str = ""

    log_level: str = "INFO"

    @property
    def normalized_auth_mode(self) -> str:
        return (self.auth_mode or "demo").strip().lower()

    @property
    def effective_neon_jwks_url(self) -> str:
        explicit = (self.neon_auth_jwks_url or "").strip()
        if explicit:
            return explicit
        base = (self.neon_auth_base_url or "").strip().rstrip("/")
        if not base:
            return ""
        return f"{base}/.well-known/jwks.json"

    @property
    def neon_auth_origin(self) -> str:
        """Origin (scheme://host[:port]) of NEON_AUTH_BASE_URL for strict JWT iss/aud validation."""
        raw = (self.neon_auth_base_url or "").strip()
        if not raw:
            return ""
        parts = urlsplit(raw)
        if not parts.scheme or not parts.netloc:
            return ""
        return f"{parts.scheme.lower()}://{parts.netloc}"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def normalized_database_url(self) -> str:
        url = self.database_url.strip()
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://") :]
        elif url.startswith("postgresql://") and "+psycopg" not in url:
            url = "postgresql+psycopg://" + url[len("postgresql://") :]
        return url

    def to_engine_settings(self) -> EngineSettings:
        return EngineSettings(
            embedding_provider=self.embedding_provider,
            embedding_model=self.embedding_model,
            embedding_dimension=self.embedding_dimension,
            embedding_batch_size=self.embedding_batch_size,
            llm_provider=self.llm_provider,
            adaption_api_key=self.adaption_api_key,
            adaption_model=self.adaption_model,
            adaption_github_connector_enabled=self.adaption_github_connector_enabled,
            adaption_mcp_oauth_enabled=self.adaption_mcp_oauth_enabled,
            adaption_mcp_server_url=self.adaption_mcp_server_url,
            gemini_api_key=self.gemini_api_key,
            gemini_model=self.gemini_model,
            llm_timeout_seconds=self.llm_timeout_seconds,
            llm_max_output_tokens=self.llm_max_output_tokens,
            discovery_min_relevance=self.discovery_min_relevance,
            discovery_top_k=self.discovery_top_k,
            anomaly_model_path=self.echo_anomaly_model_path,
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
