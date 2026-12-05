"""Typed exceptions raised by the Echo AI engine. Backend maps these to API errors."""


class EngineError(Exception):
    """Base class for all AI engine errors."""


class ExtractionError(EngineError):
    """Document could not be read (corrupt, encrypted, unsupported)."""


class UnsupportedDocumentError(ExtractionError):
    """File type is not supported."""


class EmbeddingInputError(EngineError, ValueError):
    """Empty / non-string / oversized input passed to the encoder."""


class EmbeddingModelError(EngineError):
    """Embedding model could not be loaded or returned an invalid vector."""


class LLMError(EngineError):
    """Base class for LLM provider failures. Callers fall back to extractive answers."""


class LLMConfigurationError(LLMError):
    """Mandatory LLM provider configuration is missing or invalid (must not silently fall back to Mock)."""


class LLMTimeoutError(LLMError):
    pass


class LLMQuotaError(LLMError):
    pass


class LLMUnavailableError(LLMError):
    pass


class LLMMalformedResponseError(LLMError):
    pass


class AnomalyModelError(EngineError):
    """Base class for supplied anomaly model loading and validation errors."""


class AnomalyModelNotFoundError(AnomalyModelError):
    """Anomaly model binary or companion metadata.json could not be located."""


class AnomalyMetadataError(AnomalyModelError):
    """Anomaly metadata.json or estimator contract failed validation (schema, hash, feature order)."""


class AnomalyCompatibilityError(AnomalyModelError):
    """Runtime ML dependency versions do not match the supplied anomaly artifact."""


class AnomalyFeatureError(EngineError, ValueError):
    """Invalid input features passed to the anomaly five-feature adapter."""


class InsufficientHistoryError(AnomalyFeatureError):
    """Required historical baseline (previous_incident_average) is unavailable."""
