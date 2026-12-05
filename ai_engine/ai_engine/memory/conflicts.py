"""Distinguish explicit supersession from genuine contradiction without overwriting history."""

from __future__ import annotations

import re

from ai_engine.schemas.contracts import KnowledgeStatement

_SUPERSEDE_CUES = re.compile(
    r"\b(?:supersed(?:es|ed|ing)|replac(?:es|ed|ing) (?:the )?(?:previous|prior|earlier|old)|"
    r"revis(?:es|ed) (?:decision|policy)|updated policy|going forward we will instead|"
    r"deprecated in favou?r of|retir(?:es|ing) the previous)\b",
    re.I,
)
_RESOLVE_CUES = re.compile(
    r"\b(?:resolved by|fixed by|mitigated by|remediation for|resolution for|root cause fixed)\b",
    re.I,
)
_CAUSE_CUES = re.compile(
    r"\b(?:caused by|triggered by|introduced by|regression from|due to)\b",
    re.I,
)

# Pairs of opposing operational/architectural directives.
_OPPOSING_PAIRS: list[tuple[str, re.Pattern[str], re.Pattern[str]]] = [
    (
        "enable_vs_disable",
        re.compile(r"\b(?:enable|keep enabled|must use|require|turn on|enforce|allow)\b", re.I),
        re.compile(r"\b(?:disable|do not use|must not|prohibit|forbid|turn off|ban|block|remove)\b", re.I),
    ),
    (
        "increase_vs_decrease",
        re.compile(r"\b(?:increase|raise|expand|scale up|set minimum|at least)\b", re.I),
        re.compile(r"\b(?:decrease|reduce|cap|limit to|lower|shrink|at most|never exceed)\b", re.I),
    ),
    (
        "centralize_vs_bypass",
        re.compile(r"\b(?:route all|must go through|mandate|use pgbouncer|centralize)\b", re.I),
        re.compile(r"\b(?:direct connections?|bypass pgbouncer|without pgbouncer|skip pooling)\b", re.I),
    ),
]

_NUM_SETTING = re.compile(
    r"\b(pool[_ ]?size|max[_ ]?connections|timeout|retries|retention|limit)\s*(?:of|to|at|=|:|is)?\s*(\d+)",
    re.I,
)


def has_supersession_cue(text: str) -> bool:
    return bool(_SUPERSEDE_CUES.search(text))


def has_resolution_cue(text: str) -> bool:
    return bool(_RESOLVE_CUES.search(text))


def has_cause_cue(text: str) -> bool:
    return bool(_CAUSE_CUES.search(text))


def detect_opposing_directives(new_rec: KnowledgeStatement, prior_rec: KnowledgeStatement) -> list[str]:
    """Return list of opposing-directive signal codes between two overlapping statements."""
    signals: list[str] = []
    for label, pos_rx, neg_rx in _OPPOSING_PAIRS:
        if (pos_rx.search(new_rec.content) and neg_rx.search(prior_rec.content)) or (
            neg_rx.search(new_rec.content) and pos_rx.search(prior_rec.content)
        ):
            signals.append(f"opposing_directive:{label}")

    # Numeric parameter contradiction on the same named setting (e.g. max_connections 20 vs 200).
    new_nums = {m.group(1).lower().replace(" ", "_"): int(m.group(2)) for m in _NUM_SETTING.finditer(new_rec.content)}
    old_nums = {m.group(1).lower().replace(" ", "_"): int(m.group(2)) for m in _NUM_SETTING.finditer(prior_rec.content)}
    for param in set(new_nums) & set(old_nums):
        if new_nums[param] != old_nums[param]:
            signals.append(f"conflicting_parameter:{param}({old_nums[param]}_vs_{new_nums[param]})")
    return signals
