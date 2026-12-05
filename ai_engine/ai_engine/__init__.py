"""Project Echo Intelligence Engine — callable typed module (never writes to DB)."""

from ai_engine.anomaly.detector import detect_anomaly
from ai_engine.config import EngineSettings, get_settings
from ai_engine.discovery.forgotten import discover
from ai_engine.embeddings.encoder import (
    clear_embedding_cache,
    cosine_similarity,
    embed_texts,
    get_cache_stats,
    get_embedding_info,
)
from ai_engine.ingestion.extract import ExtractedDocument, extract_text, safe_filename
from ai_engine.ingestion.pipeline import process_document
from ai_engine.memory.evolution import analyze_memory_evolution
from ai_engine.reasoning.llm_provider import AdaptionProvider, LLMProvider, MockLLMProvider, resolve_provider
from ai_engine.reasoning.orchestrator import explain_anomaly, generate_answer
from ai_engine.retrieval.hybrid import search_historical

__all__ = [
    "AdaptionProvider",
    "EngineSettings",
    "ExtractedDocument",
    "LLMProvider",
    "MockLLMProvider",
    "analyze_memory_evolution",
    "clear_embedding_cache",
    "cosine_similarity",
    "detect_anomaly",
    "discover",
    "embed_texts",
    "explain_anomaly",
    "extract_text",
    "generate_answer",
    "get_cache_stats",
    "get_embedding_info",
    "get_settings",
    "process_document",
    "resolve_provider",
    "safe_filename",
    "search_historical",
]
