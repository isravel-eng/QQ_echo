"""Keyword/lexical scoring normalized to [0, 1] (compatible with PostgreSQL ts_rank)."""

from __future__ import annotations

import math
import re
from collections import Counter
from uuid import UUID

from ai_engine.schemas.contracts import KnowledgeCandidate

_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "been", "being", "by", "can", "could", "did", "do",
        "does", "for", "from", "had", "has", "have", "how", "if", "in", "into", "is", "it", "its", "may",
        "not", "of", "on", "or", "our", "out", "should", "so", "that", "the", "their", "them", "there",
        "these", "they", "this", "to", "was", "we", "were", "what", "when", "where", "which", "who",
        "why", "will", "with", "would", "you", "your",
    }
)
_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_-]{1,}")


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS]


def _normalize_fts(raw: float) -> float:
    """Monotonic saturation of PostgreSQL ts_rank (unbounded >= 0) into [0, 1]."""
    val = max(0.0, float(raw))
    return val / (val + 0.35) if val > 0.0 else 0.0


def score_keyword(query_text: str, candidates: list[KnowledgeCandidate]) -> dict[UUID, float]:
    """Return normalized keyword score in [0, 1] per candidate.

    Uses candidate.fts_score (PostgreSQL FTS) when provided, else computes a deterministic
    BM25-inspired IDF-weighted term + bigram match normalized to [0, 1].
    """
    if not candidates:
        return {}
    q_tokens = tokenize(query_text)
    q_set = set(q_tokens)
    q_bigrams = {(q_tokens[i], q_tokens[i + 1]) for i in range(len(q_tokens) - 1)}

    doc_tokens: dict[UUID, list[str]] = {}
    df: Counter[str] = Counter()
    for c in candidates:
        toks = tokenize(f"{c.title or ''} {c.content}")
        doc_tokens[c.knowledge_id] = toks
        df.update(set(toks))

    n_docs = len(candidates)
    avg_dl = sum(len(t) for t in doc_tokens.values()) / max(1, n_docs)

    scores: dict[UUID, float] = {}
    for c in candidates:
        if c.fts_score is not None:
            scores[c.knowledge_id] = round(_normalize_fts(c.fts_score), 6)
            continue
        if not q_set:
            scores[c.knowledge_id] = 0.0
            continue
        toks = doc_tokens[c.knowledge_id]
        if not toks:
            scores[c.knowledge_id] = 0.0
            continue
        tf = Counter(toks)
        dl = len(toks)
        k1, b = 1.2, 0.75
        raw = 0.0
        max_possible = 0.0
        for term in q_set:
            idf = math.log((n_docs + 1.0) / (df.get(term, 0) + 0.5)) + 1.0
            max_possible += idf * (k1 + 1.0)
            freq = tf.get(term, 0)
            if freq > 0:
                raw += idf * (freq * (k1 + 1.0)) / (freq + k1 * (1.0 - b + b * dl / max(1.0, avg_dl)))
        base = raw / max_possible if max_possible > 0 else 0.0
        # Small boost for exact adjacent query phrases (e.g., "connection pool").
        d_bigrams = {(toks[i], toks[i + 1]) for i in range(len(toks) - 1)}
        bigram_overlap = (len(q_bigrams & d_bigrams) / len(q_bigrams)) if q_bigrams else 0.0
        # Also include simple recall fraction so single-document candidate sets still score sensibly.
        recall = len(q_set & set(toks)) / len(q_set)
        combined = min(1.0, 0.50 * base + 0.35 * recall + 0.15 * bigram_overlap)
        scores[c.knowledge_id] = round(max(0.0, combined), 6)
    return scores
