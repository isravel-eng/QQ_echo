"""Text normalization that preserves structure (headings, bullets, paragraphs, page breaks)."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass

from ai_engine.schemas.contracts import NormalizedDocument, PageText

_ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"), None)
_CTRL = re.compile(r"[\x00-\x08\x0b\x0e-\x1f\x7f]")


def normalize_text(text: str) -> str:
    """NFC-normalize, strip control/zero-width chars, unify newlines, collapse whitespace.

    Newlines/paragraph breaks are preserved because chunking is structure-aware.
    """
    if not text:
        return ""
    text = unicodedata.normalize("NFC", text)
    text = text.translate(_ZERO_WIDTH)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u2028", "\n").replace("\u2029", "\n\n")
    text = _CTRL.sub("", text)
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class PageSpan:
    page: int
    start: int
    end: int


def build_normalized(document: NormalizedDocument) -> tuple[str, list[PageSpan], list[PageText]]:
    """Return (normalized_text, page_spans, normalized_pages).

    Pages come from `document.pages`, else from form-feed (\\f) separators in `content`,
    else the document is a single page (page spans are still reported for page 1).
    """
    raw_pages: list[PageText]
    if document.pages:
        raw_pages = document.pages
    elif "\f" in document.content:
        raw_pages = [PageText(page=i + 1, text=t) for i, t in enumerate(document.content.split("\f"))]
    else:
        raw_pages = [PageText(page=1, text=document.content)]

    parts: list[str] = []
    spans: list[PageSpan] = []
    norm_pages: list[PageText] = []
    cursor = 0
    for p in raw_pages:
        t = normalize_text(p.text)
        if not t:
            continue
        if parts:
            cursor += 2  # "\n\n" separator
        spans.append(PageSpan(page=p.page, start=cursor, end=cursor + len(t)))
        norm_pages.append(PageText(page=p.page, text=t))
        parts.append(t)
        cursor += len(t)
    return "\n\n".join(parts), spans, norm_pages


def page_for_offset(spans: list[PageSpan], offset: int) -> int | None:
    for s in spans:
        if s.start <= offset <= s.end:
            return s.page
    return spans[-1].page if spans else None
