"""Pydantic contracts for every AI-engine input/output.

Field names match docs/contracts/shared-contracts.md. The engine never writes to the database;
Backend persists these typed results.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

KnowledgeType = Literal[
    "email",
    "meeting_note",
    "decision",
    "incident",
    "project_update",
    "technical_discussion",
    "report",
    "other",
    "unknown",
]
KNOWLEDGE_TYPES: tuple[str, ...] = (
    "email",
    "meeting_note",
    "decision",
    "incident",
    "project_update",
    "technical_discussion",
    "report",
    "other",
    "unknown",
)
SourceType = Literal["gmail", "outlook", "teams", "drive", "onedrive", "sharepoint", "upload", "manual", "webhook", "email", "document"]
Outcome = Literal["resolved", "unresolved", "superseded", "contradicted", "unknown"]
RelationshipType = Literal[
    "related_to", "supersedes", "contradicts", "caused_by", "resolved_by", "discussed_in", "owned_by"
]
DiscoveryStatus = Literal["candidate", "surfaced", "confirmed_useful", "dismissed", "resolved"]
Confidence = Literal["supported", "partial", "insufficient"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


# ---------------------------------------------------------------- shared small types
class SourceReference(_Model):
    title: str | None = None
    page: int | None = None
    section: str | None = None
    url: str | None = None
    char_start: int | None = None
    char_end: int | None = None
    document_id: UUID | None = None


class AccessPermissions(_Model):
    visibility: Literal["organization", "restricted", "private"] = "organization"
    allowed_user_ids: list[UUID] = Field(default_factory=list)


# ---------------------------------------------------------------- document intelligence
class PageText(_Model):
    page: int = Field(ge=1)
    text: str


class NormalizedDocument(_Model):
    """Normalized record supplied by Backend (connectors -> Backend -> engine)."""

    document_id: UUID
    organization_id: UUID
    source_type: str
    title: str
    content: str
    project_id: UUID | None = None
    event_date: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    pages: list[PageText] | None = None
    hinted_type: KnowledgeType | None = None


class Classification(_Model):
    primary_type: KnowledgeType
    secondary_types: list[KnowledgeType] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    method: str = "rules_v1"
    signals: list[str] = Field(default_factory=list)


class Entity(_Model):
    name: str
    type: str
    normalized_value: str | None = None
    confidence: float = Field(ge=0.0, le=1.0, default=0.8)


class Chunk(_Model):
    chunk_index: int
    content: str
    char_count: int
    token_count: int
    page: int | None = None
    section: str | None = None
    char_start: int
    char_end: int
    knowledge_type: KnowledgeType | None = None


class Summary(_Model):
    text: str
    method: Literal["extractive_rule", "llm", "none"] = "extractive_rule"


class OutcomeSignal(_Model):
    outcome: Outcome = "unknown"
    evidence: str | None = None


class DocumentAnalysis(_Model):
    document_id: UUID
    content_hash: str
    normalized_text: str
    classification: Classification
    entities: list[Entity] = Field(default_factory=list)
    summary: Summary | None = None
    outcome: OutcomeSignal = Field(default_factory=OutcomeSignal)
    needs_review: bool = False
    chunks: list[Chunk] = Field(default_factory=list)
    pages: list[PageText] | None = None
    warnings: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- embeddings
class EmbeddingInfo(_Model):
    model: str
    revision: str
    dimension: int


# ---------------------------------------------------------------- retrieval
class SearchFilters(_Model):
    project_id: UUID | None = None
    project_ids: list[UUID] = Field(default_factory=list)
    source_types: list[str] = Field(default_factory=list)
    knowledge_types: list[str] = Field(default_factory=list)
    date_from: datetime | None = None
    date_to: datetime | None = None
    date_before: datetime | None = None


class KnowledgeCandidate(_Model):
    """A knowledge chunk the *Backend already authorized* for the requesting user.

    Optional precomputed signals (from pgvector / PostgreSQL FTS) are used when present;
    otherwise the engine computes them in memory (tests, small sets).
    """

    knowledge_id: UUID
    document_id: UUID
    organization_id: UUID
    project_id: UUID | None = None
    project_name: str | None = None
    knowledge_type: str = "unknown"
    source_type: str | None = None
    title: str | None = None
    content: str
    chunk_index: int = 0
    event_date: datetime | None = None
    status: Literal["current", "superseded", "archived"] = "current"
    outcome: Outcome = "unknown"
    source_reference: SourceReference = Field(default_factory=SourceReference)
    access_permissions: AccessPermissions = Field(default_factory=AccessPermissions)
    entities: list[str] = Field(default_factory=list)  # normalized entity names
    embedding: list[float] | None = None
    semantic_similarity: float | None = None  # precomputed cosine similarity
    fts_score: float | None = None  # precomputed PostgreSQL ts_rank (any scale)
    related_knowledge_ids: list[UUID] = Field(default_factory=list)  # explicit relationships
    contradicted_by_ids: list[UUID] = Field(default_factory=list)
    times_surfaced: int = 0
    times_confirmed_useful: int = 0
    last_surfaced_at: datetime | None = None
    last_reused_at: datetime | None = None


class AuthorizedScope(_Model):
    organization_id: UUID
    user_id: UUID
    candidates: list[KnowledgeCandidate]


class SimilarityRequest(_Model):
    organization_id: UUID
    user_id: UUID | None = None
    query_knowledge_id: UUID | None = None
    query_text: str
    top_k: int = Field(default=20, ge=1, le=200)
    filters: SearchFilters = Field(default_factory=SearchFilters)


class ScoreComponents(_Model):
    semantic_similarity: float = 0.0
    keyword_score: float = 0.0
    entity_overlap: float = 0.0
    relationship_score: float = 0.0
    rrf_score: float | None = None


class SearchMatch(_Model):
    knowledge_id: UUID
    document_id: UUID
    project_id: UUID | None = None
    project_name: str | None = None
    knowledge_type: str = "unknown"
    title: str | None = None
    snippet: str
    semantic_similarity: float
    keyword_score: float
    entity_overlap: float
    relationship_score: float
    rrf_score: float
    similarity_score: float  # normalized fused score in [0,1] (C10)
    rank: int
    source_reference: SourceReference = Field(default_factory=SourceReference)
    event_date: datetime | None = None
    ranks_by_signal: dict[str, int] = Field(default_factory=dict)


class SearchMatches(_Model):
    matches: list[SearchMatch]
    fusion_method: str = "rrf_k60"
    warnings: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- discovery
class TriggerKnowledge(_Model):
    knowledge_id: UUID
    document_id: UUID
    organization_id: UUID
    project_id: UUID | None = None
    project_name: str | None = None
    title: str | None = None
    content: str
    knowledge_type: str = "unknown"
    event_date: datetime | None = None
    entities: list[str] = Field(default_factory=list)
    embedding: list[float] | None = None
    user_id: UUID | None = None


class DiscoveryCandidate(_Model):
    knowledge_id: UUID
    document_id: UUID
    historical_project: str | None = None
    historical_project_id: UUID | None = None
    relevance_score: float
    overlooked_score: float
    potentially_overlooked: bool
    score_components: ScoreComponents
    discovery_reason: list[str]
    reason_codes: list[str]
    historical_outcome: Outcome
    historical_date: datetime | None = None
    source_reference: SourceReference
    snippet: str
    requires_review: bool = False
    confidence_notes: list[str] = Field(default_factory=list)


class DiscoveryResult(_Model):
    discovery_run_id: UUID
    trigger_knowledge_id: UUID
    status: DiscoveryStatus = "candidate"
    candidates: list[DiscoveryCandidate]
    weights: dict[str, float]
    formula: str
    overlooked_formula: str
    considered: int = 0
    excluded_unauthorized: int = 0
    notes: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- anomaly
class AnomalyFeatures(_Model):
    incident_count: float = 0
    previous_incident_average: float | None = None
    prior_windows_observed: int = 0
    repeated_issue_ratio: float = 0
    unresolved_incidents: float = 0
    decision_reversal_count: float = 0


class AnomalyInput(_Model):
    organization_id: UUID
    project_id: UUID
    window_days: int = 30
    features: AnomalyFeatures
    history: list[AnomalyFeatures] = Field(default_factory=list)


class RulesBaselineSignal(_Model):
    """Independently evaluated transparent rules-baseline diagnostic signal (never blended with ML score)."""

    is_anomaly: bool
    score: float = Field(ge=0.0, le=1.0)
    severity: Literal["none", "low", "medium", "high"]
    reason_codes: list[str] = Field(default_factory=list)
    model_version: str
    baseline_status: Literal["sufficient_history", "insufficient_history"]


class AnomalyResult(_Model):
    project_id: UUID
    is_anomaly: bool
    anomaly_score: float = Field(ge=0.0, le=1.0)
    severity: Literal["none", "low", "medium", "high"]
    reason_codes: list[str]
    model_version: str
    feature_window: str
    method: Literal[
        "isolation_forest_primary",
        "rules_baseline",
        "rules_baseline_fallback",
        "isolation_forest_experimental",
    ] = "isolation_forest_primary"
    baseline_status: Literal["sufficient_history", "insufficient_history"] = "sufficient_history"
    primary_predictor: Literal["isolation_forest", "rules_baseline"] = "isolation_forest"
    raw_anomaly_score: float | None = None
    calibrated_percentile: float | None = None
    raw_threshold: float | None = None
    percentile_threshold: float | None = None
    input_features: dict[str, float | None] = Field(default_factory=dict)
    rules_baseline: RulesBaselineSignal | None = None
    model_status: Literal["loaded", "skipped_insufficient_history", "unavailable"] = "loaded"
    model_unavailable_reason: str | None = None
    requires_human_review: bool = False
    training_data_type: str | None = None
    experimental: dict[str, Any] | None = None
    note: str = (
        "Calibrated anomaly percentile against held-out normal reference scores; "
        "not a probability of failure."
    )


# ---------------------------------------------------------------- memory evolution
class KnowledgeStatement(_Model):
    knowledge_id: UUID
    content: str
    event_date: datetime | None = None
    project_id: UUID | None = None
    knowledge_type: str = "unknown"
    status: str = "current"
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    author: str | None = None
    source_reference: SourceReference = Field(default_factory=SourceReference)
    entities: list[str] = Field(default_factory=list)
    embedding: list[float] | None = None


class MemoryRelationship(_Model):
    relationship_type: RelationshipType
    conflict_detected: bool
    confidence: float = Field(ge=0.0, le=1.0)
    explanation: str
    previous_knowledge_id: UUID
    new_knowledge_id: UUID
    source_knowledge_id: UUID
    target_knowledge_id: UUID
    requires_human_review: bool
    signals: list[str] = Field(default_factory=list)


class MemoryEvolutionResult(_Model):
    new_knowledge_id: UUID
    relationships: list[MemoryRelationship]
    analyzed: int = 0


# ---------------------------------------------------------------- grounded answers
class ContextItem(_Model):
    knowledge_id: UUID
    document_id: UUID
    title: str | None = None
    content: str
    project_name: str | None = None
    event_date: datetime | None = None
    page: int | None = None
    section: str | None = None
    rank_score: float = 0.0


class ConversationTurn(_Model):
    role: Literal["user", "assistant"]
    content: str


class ConversationState(_Model):
    conversation_id: UUID | None = None
    turns: list[ConversationTurn] = Field(default_factory=list)


class Citation(_Model):
    knowledge_id: UUID
    document_id: UUID
    quote: str
    page: int | None = None
    section: str | None = None
    title: str | None = None


class ProviderInfo(_Model):
    name: str
    mode: Literal["mock", "live"]
    model: str | None = None
    target_type: Literal["stack", "hosted_model", "mock"] | None = None
    note: str | None = None
    fallback_used: bool = False
    fallback_reason: str | None = None
    usage: dict[str, int] | None = None


class GroundedAnswer(_Model):
    answer: str
    confidence: Confidence
    insufficient_evidence: bool
    citations: list[Citation]
    follow_up_suggestions: list[str] = Field(default_factory=list)
    provider: ProviderInfo
    warnings: list[str] = Field(default_factory=list)

    @field_validator("citations")
    @classmethod
    def _unique(cls, v: list[Citation]) -> list[Citation]:
        seen: set[tuple[UUID, str]] = set()
        out = []
        for c in v:
            key = (c.knowledge_id, c.quote)
            if key not in seen:
                seen.add(key)
                out.append(c)
        return out


class ActionProposal(_Model):
    """Read-only structured proposal. Echo never executes it (Sentinel approval boundary)."""

    title: str
    rationale: str
    evidence_knowledge_ids: list[UUID]
    executable: Literal[False] = False


class AnomalyExplanation(_Model):
    """Read-only, evidence-grounded LLM explanation of an authoritative Isolation Forest prediction.

    The LLM explains the existing prediction and supporting records; it never calculates or
    overrides `is_anomaly`, `anomaly_score`, `calibrated_percentile`, or `severity`.
    """

    summary: str
    confidence: Confidence
    insufficient_evidence: bool
    citations: list[Citation] = Field(default_factory=list)
    follow_up_suggestions: list[str] = Field(default_factory=list)
    provider: ProviderInfo
    warnings: list[str] = Field(default_factory=list)
    immutable_prediction_note: str = (
        "Explanation generated by read-only LLM reasoning; primary anomaly status, score, "
        "calibrated percentile, and severity remain strictly authoritative from Isolation Forest."
    )
