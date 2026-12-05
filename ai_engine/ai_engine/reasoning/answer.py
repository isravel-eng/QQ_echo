"""Strict citation verification against supplied evidence chunks."""

from __future__ import annotations

import re
from typing import Any
from uuid import UUID

from ai_engine.reasoning.prompts import contains_prompt_injection
from ai_engine.schemas.contracts import Citation, ContextItem


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _find_exact_substring(quote: str, content: str) -> str | None:
    """Verify `quote` exists inside `content` (exact or whitespace-normalized) and return exact source slice."""
    q = quote.strip()
    if len(q) < 8:
        return None
    if q in content:
        return q
    # Case-insensitive or whitespace-normalized match -> snap back to exact substring from content.
    pattern = r"\s+".join(re.escape(part) for part in _norm_ws(q).split(" "))
    m = re.search(pattern, content, flags=re.I)
    if m:
        return content[m.start() : m.end()]
    return None


def validate_citations(
    raw_citations: list[dict[str, Any]],
    context: list[ContextItem],
) -> tuple[list[Citation], list[str]]:
    """Keep ONLY citations whose knowledge_id, document_id, quote, and page match supplied context."""
    by_kid: dict[UUID, ContextItem] = {item.knowledge_id: item for item in context}
    valid: list[Citation] = []
    warnings: list[str] = []

    for idx, rc in enumerate(raw_citations):
        if not isinstance(rc, dict):
            warnings.append(f"citation[{idx}]_dropped:not_object")
            continue
        try:
            kid = UUID(str(rc.get("knowledge_id", "")))
        except Exception:
            warnings.append(f"citation[{idx}]_dropped:invalid_knowledge_id")
            continue
        item = by_kid.get(kid)
        if item is None:
            warnings.append(f"citation[{idx}]_dropped:unknown_knowledge_id")
            continue
        doc_raw = rc.get("document_id")
        if doc_raw is not None:
            try:
                if UUID(str(doc_raw)) != item.document_id:
                    warnings.append(f"citation[{idx}]_dropped:document_id_mismatch")
                    continue
            except Exception:
                warnings.append(f"citation[{idx}]_dropped:invalid_document_id")
                continue
        quote_raw = str(rc.get("quote", "")).strip()
        if not quote_raw or contains_prompt_injection(quote_raw):
            warnings.append(f"citation[{idx}]_dropped:empty_or_injection_quote")
            continue
        exact_quote = _find_exact_substring(quote_raw, item.content)
        if exact_quote is None:
            warnings.append(f"citation[{idx}]_dropped:quote_not_in_source")
            continue
        page_raw = rc.get("page")
        if page_raw is not None and item.page is not None:
            try:
                if int(page_raw) != item.page:
                    warnings.append(f"citation[{idx}]_page_corrected_to_source")
            except Exception:
                pass
        valid.append(
            Citation(
                knowledge_id=item.knowledge_id,
                document_id=item.document_id,
                quote=exact_quote,
                page=item.page,
                section=item.section,
                title=item.title,
            )
        )
    return valid, warnings
