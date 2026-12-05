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


class LLMTimeoutError(LLMError):
    pass


class LLMQuotaError(LLMError):
    pass


class LLMUnavailableError(LLMError):
    pass


class LLMMalformedResponseError(LLMError):
    pass
