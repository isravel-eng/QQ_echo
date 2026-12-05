"""Ingestion: extract -> preprocess -> chunk -> classify -> entities."""

from ai_engine.ingestion.pipeline import process_document

__all__ = ["process_document"]
