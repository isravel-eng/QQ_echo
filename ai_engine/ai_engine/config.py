"""Engine configuration. Every weight and threshold is configurable (env or constructor).

The initial values are *proposals* calibrated on the synthetic Orion/Atlas/Nova corpus
(see docs/evaluation-report.md). They are not empirically proven on real data.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import AliasChoices, BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

EMBEDDING_MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_DIMENSION = 384
# Revision label stored next to every vector; bump when the model/runtime changes so vectors
# of different revisions are never mixed in one search space.
EMBEDDING_MODEL_REVISION = "fastembed-onnx-minilm-l6-v2@1"
HASH_ENCODER_REVISION = "hash-test-encoder@1"


class DiscoveryWeights(BaseModel):
    """relevance_score = w_s*S + w_k*K + w_e*E + w_g*G"""

    semantic: float = 0.45
    keyword: float = 0.25
    entity: float = 0.15
    relationship: float = 0.15


class OverlookedWeights(BaseModel):
    """overlooked_score = relevance * (cross_project*a + low_exposure*b + reuse_gap*c + age_gap*d)

    Age is deliberately the smallest term and is multiplied by relevance, so an old but
    irrelevant record can never be flagged and age alone never makes a record 'forgotten'.
    """

    cross_project: float = 0.35
    low_exposure: float = 0.30
    reuse_gap: float = 0.20
    age_gap: float = 0.15
    age_saturation_days: int = 180
    reuse_saturation_days: int = 120


class EngineSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore", populate_by_name=True)

    embedding_provider: str = "fastembed"  # fastembed | hash (tests only)
    embedding_model: str = EMBEDDING_MODEL_ID
    embedding_dimension: int = EMBEDDING_DIMENSION
    embedding_batch_size: int = 8
    embedding_cache_size: int = 4096

    llm_provider: str = "mock"  # adaption | mock | gemini
    adaption_api_key: str = ""
    adaption_model: str = ""
    adaption_github_connector_enabled: bool = True
    adaption_mcp_oauth_enabled: bool = False
    adaption_mcp_server_url: str = "https://api.prod.adaptionlabs.ai/api/v1/mcp"
    gemini_api_key: str = ""
    gemini_model: str = ""
    llm_timeout_seconds: float = 20.0
    llm_max_output_tokens: int = 1000
    llm_max_retries: int = 1

    discovery_min_relevance: float = 0.35
    discovery_top_k: int = 5
    overlooked_flag_threshold: float = 0.45
    discovery_weights: DiscoveryWeights = Field(default_factory=DiscoveryWeights)
    overlooked_weights: OverlookedWeights = Field(default_factory=OverlookedWeights)

    chunk_target_tokens: int = 650
    chunk_max_tokens: int = 800
    chunk_overlap_tokens: int = 60
    classification_min_confidence: float = 0.45

    answer_min_coverage: float = 0.34

    anomaly_model_path: str = Field(
        default="",
        validation_alias=AliasChoices("ECHO_ANOMALY_MODEL_PATH", "ANOMALY_MODEL_PATH", "anomaly_model_path"),
    )


@lru_cache(maxsize=1)
def get_settings() -> EngineSettings:
    return EngineSettings()
