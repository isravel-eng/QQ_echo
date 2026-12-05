"""384-dimensional MiniLM embeddings via FastEmbed (ONNX CPU) with LRU hash/revision cache.

- Default provider (`fastembed`): lazy-loads `sentence-transformers/all-MiniLM-L6-v2` (384 dims)
  using ONNX Runtime (no PyTorch stack, Render Free friendly), batched (default batch size 8).
- Test provider (`hash`): deterministic offline 384-d feature-hash encoder for fast unit tests.
  Revisions are tracked separately so vectors from different providers/revisions are never mixed.
"""

from __future__ import annotations

import hashlib
import math
import re
import threading
from collections import OrderedDict
from typing import Any

import numpy as np

from ai_engine.config import (
    EMBEDDING_DIMENSION,
    EMBEDDING_MODEL_ID,
    EMBEDDING_MODEL_REVISION,
    HASH_ENCODER_REVISION,
    EngineSettings,
    get_settings,
)
from ai_engine.exceptions import EmbeddingInputError, EmbeddingModelError
from ai_engine.schemas.contracts import EmbeddingInfo

_WORD_RE = re.compile(r"[a-z0-9_]{2,}")


class _VectorCache:
    """Thread-safe bounded LRU cache keyed by (sha256_hex(text), model_revision)."""

    def __init__(self, maxsize: int = 4096) -> None:
        self._maxsize = max(16, maxsize)
        self._data: OrderedDict[tuple[str, str], list[float]] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key: tuple[str, str]) -> list[float] | None:
        with self._lock:
            val = self._data.get(key)
            if val is not None:
                self._data.move_to_end(key)
                self.hits += 1
                return list(val)
            self.misses += 1
            return None

    def put(self, key: tuple[str, str], vec: list[float]) -> None:
        with self._lock:
            self._data[key] = list(vec)
            self._data.move_to_end(key)
            while len(self._data) > self._maxsize:
                self._data.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
            self.hits = 0
            self.misses = 0


_CACHE = _VectorCache()
_MODEL_LOCK = threading.Lock()
_FASTEMBED_MODELS: dict[str, Any] = {}


def get_cache_stats() -> dict[str, int]:
    return {"hits": _CACHE.hits, "misses": _CACHE.misses, "size": len(_CACHE._data)}


def clear_embedding_cache() -> None:
    _CACHE.clear()


def get_embedding_info(settings: EngineSettings | None = None) -> EmbeddingInfo:
    cfg = settings or get_settings()
    if cfg.embedding_provider == "hash":
        return EmbeddingInfo(
            model="hash-test-encoder",
            revision=HASH_ENCODER_REVISION,
            dimension=cfg.embedding_dimension,
        )
    return EmbeddingInfo(
        model=cfg.embedding_model,
        revision=EMBEDDING_MODEL_REVISION,
        dimension=cfg.embedding_dimension,
    )


def _get_fastembed_model(model_name: str) -> Any:
    with _MODEL_LOCK:
        if model_name not in _FASTEMBED_MODELS:
            try:
                from fastembed import TextEmbedding

                _FASTEMBED_MODELS[model_name] = TextEmbedding(model_name=model_name)
            except Exception as exc:
                raise EmbeddingModelError(f"Failed to load FastEmbed model '{model_name}': {exc}") from exc
        return _FASTEMBED_MODELS[model_name]


def _validate_vector(vec: list[float], expected_dim: int) -> list[float]:
    if len(vec) != expected_dim:
        raise EmbeddingModelError(f"Expected {expected_dim}-d vector, got {len(vec)}.")
    out: list[float] = []
    for x in vec:
        fx = float(x)
        if not math.isfinite(fx):
            raise EmbeddingModelError("Embedding contains non-finite float (NaN or Inf).")
        out.append(fx)
    return out


def _l2_normalize(vec: np.ndarray) -> list[float]:
    norm = float(np.linalg.norm(vec))
    if norm > 0.0 and math.isfinite(norm):
        vec = vec / norm
    return [float(x) for x in vec.tolist()]


def _hash_embed(text: str, dim: int) -> list[float]:
    """Deterministic bag-of-tokens + character-trigram signed feature hashing (tests only)."""
    arr = np.zeros(dim, dtype=np.float64)
    tokens = _WORD_RE.findall(text.lower())
    features: list[tuple[str, float]] = [(t, 1.0) for t in tokens]
    for i in range(len(tokens) - 1):
        features.append((f"{tokens[i]}_{tokens[i+1]}", 1.25))
    for tok in tokens:
        if len(tok) >= 5:
            features.append((tok[:4], 0.4))
    if not features:
        features = [(text.strip().lower(), 1.0)]
    for feat, weight in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        arr[idx] += sign * weight
    return _l2_normalize(arr)


def embed_texts(texts: list[str], settings: EngineSettings | None = None) -> list[list[float]]:
    """Return one 384-d finite float vector per input text, preserving order."""
    cfg = settings or get_settings()
    if not isinstance(texts, list) or len(texts) == 0:
        raise EmbeddingInputError("texts must be a non-empty list of strings.")
    cleaned: list[str] = []
    for i, item in enumerate(texts):
        if not isinstance(item, str) or not item.strip():
            raise EmbeddingInputError(f"texts[{i}] must be a non-empty string.")
        cleaned.append(item.strip())

    info = get_embedding_info(cfg)
    dim = info.dimension
    results: list[list[float] | None] = [None] * len(cleaned)
    uncached_indices: list[int] = []
    uncached_keys: list[tuple[str, str]] = []
    uncached_texts: list[str] = []

    for i, txt in enumerate(cleaned):
        key = (hashlib.sha256(txt.encode("utf-8")).hexdigest(), info.revision)
        cached = _CACHE.get(key)
        if cached is not None and len(cached) == dim:
            results[i] = cached
        else:
            uncached_indices.append(i)
            uncached_keys.append(key)
            uncached_texts.append(txt)

    if uncached_texts:
        if cfg.embedding_provider == "hash":
            computed = [_validate_vector(_hash_embed(t, dim), dim) for t in uncached_texts]
        elif cfg.embedding_provider == "fastembed":
            model = _get_fastembed_model(cfg.embedding_model)
            try:
                raw_vecs = list(model.embed(uncached_texts, batch_size=max(1, cfg.embedding_batch_size)))
            except Exception as exc:
                raise EmbeddingModelError(f"FastEmbed inference failed: {exc}") from exc
            computed = [_validate_vector(_l2_normalize(np.asarray(v, dtype=np.float64)), dim) for v in raw_vecs]
        else:
            raise EmbeddingModelError(f"Unknown embedding_provider '{cfg.embedding_provider}'.")

        for idx, key, vec in zip(uncached_indices, uncached_keys, computed, strict=True):
            _CACHE.put(key, vec)
            results[idx] = vec

    return [v for v in results if v is not None]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Cosine similarity clamped to [0, 1] for relevance scoring."""
    if not a or not b or len(a) != len(b):
        return 0.0
    va = np.asarray(a, dtype=np.float64)
    vb = np.asarray(b, dtype=np.float64)
    na = float(np.linalg.norm(va))
    nb = float(np.linalg.norm(vb))
    if na == 0.0 or nb == 0.0:
        return 0.0
    raw = float(np.dot(va, vb) / (na * nb))
    if not math.isfinite(raw):
        return 0.0
    return max(0.0, min(1.0, raw))


__all__ = [
    "EMBEDDING_DIMENSION",
    "EMBEDDING_MODEL_ID",
    "EMBEDDING_MODEL_REVISION",
    "clear_embedding_cache",
    "cosine_similarity",
    "embed_texts",
    "get_cache_stats",
    "get_embedding_info",
]
