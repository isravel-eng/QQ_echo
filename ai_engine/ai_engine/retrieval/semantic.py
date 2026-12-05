"""Semantic similarity scoring over authorized knowledge candidates."""

from __future__ import annotations

from uuid import UUID

from ai_engine.config import EngineSettings, get_settings
from ai_engine.embeddings.encoder import cosine_similarity, embed_texts
from ai_engine.schemas.contracts import KnowledgeCandidate


def score_semantic(
    query_text: str,
    candidates: list[KnowledgeCandidate],
    query_embedding: list[float] | None = None,
    settings: EngineSettings | None = None,
) -> dict[UUID, float]:
    """Return semantic similarity in [0, 1] for each candidate.

    Uses candidate.semantic_similarity when precomputed by PostgreSQL pgvector; otherwise
    computes cosine similarity from embeddings (generating missing vectors in one batch).
    """
    cfg = settings or get_settings()
    scores: dict[UUID, float] = {}
    need_compute: list[KnowledgeCandidate] = []
    for c in candidates:
        if c.semantic_similarity is not None:
            scores[c.knowledge_id] = max(0.0, min(1.0, float(c.semantic_similarity)))
        else:
            need_compute.append(c)

    if not need_compute:
        return scores

    q_vec = query_embedding
    if q_vec is None:
        if not query_text.strip():
            for c in need_compute:
                scores[c.knowledge_id] = 0.0
            return scores
        q_vec = embed_texts([query_text], settings=cfg)[0]

    missing_texts: list[str] = []
    missing_idx: list[int] = []
    cand_vecs: list[list[float] | None] = []
    for idx, c in enumerate(need_compute):
        if c.embedding is not None and len(c.embedding) == cfg.embedding_dimension:
            cand_vecs.append(c.embedding)
        else:
            cand_vecs.append(None)
            missing_idx.append(idx)
            missing_texts.append((c.title + "\n" if c.title else "") + c.content)

    if missing_texts:
        computed = embed_texts(missing_texts, settings=cfg)
        for idx, vec in zip(missing_idx, computed, strict=True):
            cand_vecs[idx] = vec

    for c, vec in zip(need_compute, cand_vecs, strict=True):
        scores[c.knowledge_id] = round(cosine_similarity(q_vec, vec or []), 6)
    return scores
