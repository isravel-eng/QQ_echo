"""process_document(): deterministic extract-free pipeline (normalize -> classify -> entities -> chunk)."""

from __future__ import annotations

from ai_engine.config import EngineSettings, get_settings
from ai_engine.ingestion.chunk import chunk_text
from ai_engine.ingestion.classify import classify_text, detect_outcome, extractive_summary, needs_review
from ai_engine.ingestion.entities import extract_entities
from ai_engine.ingestion.preprocess import build_normalized, sha256_hex
from ai_engine.schemas.contracts import Classification, DocumentAnalysis, NormalizedDocument, OutcomeSignal


def process_document(document: NormalizedDocument, settings: EngineSettings | None = None) -> DocumentAnalysis:
    """Deterministic: same input -> same output. Never raises for empty/odd text.

    Empty or unusable documents return ``unknown`` + ``needs_review`` with warnings, and keep the
    original ``document_id`` so Backend can attach the failure to the source document.
    """
    cfg = settings or get_settings()
    text, spans, pages = build_normalized(document)
    warnings: list[str] = []
    if not text:
        return DocumentAnalysis(
            document_id=document.document_id,
            content_hash=sha256_hex(""),
            normalized_text="",
            classification=Classification(primary_type="unknown", confidence=0.0, signals=["empty_text"]),
            needs_review=True,
            warnings=["empty_document: no extractable text"],
            outcome=OutcomeSignal(),
        )
    if document.event_date is None:
        warnings.append("missing_event_date: event_date not supplied; Backend should not invent one")
    if document.project_id is None:
        warnings.append("missing_project: document is not linked to a project")
    if len(text) < 40:
        warnings.append("very_short_document")

    classification = classify_text(
        text, title=document.title, source_type=document.source_type, hinted_type=document.hinted_type, settings=cfg
    )
    review = needs_review(classification, cfg)
    entities = extract_entities(text, document.title)
    outcome = detect_outcome(text) if classification.primary_type in {"incident", "technical_discussion", "report", "email", "project_update", "meeting_note", "unknown"} else OutcomeSignal()
    chunks = chunk_text(text, spans, classification.primary_type, cfg)
    return DocumentAnalysis(
        document_id=document.document_id,
        content_hash=sha256_hex(text),
        normalized_text=text,
        classification=classification,
        entities=entities,
        summary=extractive_summary(text, document.title),
        outcome=outcome,
        needs_review=review,
        chunks=chunks,
        pages=pages,
        warnings=warnings,
    )
