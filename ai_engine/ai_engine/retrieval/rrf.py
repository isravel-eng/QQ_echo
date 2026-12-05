"""Deterministic Reciprocal Rank Fusion (RRF) across heterogeneous retrieval signals."""

from __future__ import annotations

from uuid import UUID


def reciprocal_rank_fusion(
    rankings: dict[str, list[UUID]],
    k: int = 60,
    signal_weights: dict[str, float] | None = None,
) -> tuple[list[tuple[UUID, float, float]], dict[UUID, dict[str, int]]]:
    """Combine ranked lists via RRF: score(d) = sum_s w_s / (k + rank_s(d)).

    Returns:
      - sorted list of (item_id, rrf_score, normalized_score_in_0_1), deterministic tie-break on UUID str.
      - per-item rank lookup {item_id: {signal_name: 1-based rank}}.
    """
    weights = signal_weights or {name: 1.0 for name in rankings}
    totals: dict[UUID, float] = {}
    ranks_by_item: dict[UUID, dict[str, int]] = {}

    active_signals = [name for name, items in rankings.items() if items]
    max_possible = sum(weights.get(name, 1.0) / (k + 1.0) for name in active_signals)

    for name, items in rankings.items():
        w = weights.get(name, 1.0)
        for rank_idx, item_id in enumerate(items, start=1):
            totals[item_id] = totals.get(item_id, 0.0) + w / (k + rank_idx)
            ranks_by_item.setdefault(item_id, {})[name] = rank_idx

    ordered = sorted(totals.items(), key=lambda kv: (-round(kv[1], 12), str(kv[0])))
    result = [
        (
            item_id,
            round(score, 6),
            round(min(1.0, score / max_possible) if max_possible > 0 else 0.0, 6),
        )
        for item_id, score in ordered
    ]
    return result, ranks_by_item
