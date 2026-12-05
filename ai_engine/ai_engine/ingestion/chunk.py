"""Structure-aware chunking (target ~500-800 tokens) with page/section/offset provenance.

Rules:
- Headings, bullet/numbered lists and tables are kept intact where possible.
- Paragraphs split on sentence boundaries; a single sentence is only split when it alone
  exceeds the maximum.
- Chunks overlap by whole sentences (<= overlap tokens), never across a new section.
- `char_start`/`char_end` index into the normalized document text and `text[start:end] == content`.
- Token counts are an approximation (word/punctuation units), not model tokens.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ai_engine.config import EngineSettings, get_settings
from ai_engine.ingestion.preprocess import PageSpan, page_for_offset
from ai_engine.schemas.contracts import Chunk

_TOKEN = re.compile(r"\w+|[^\w\s]")
_SENT_SPLIT = re.compile(r"(?:(?<=[.!?])|(?<=[.!?][\"')\]]))\s+(?=[\"'(\[]*[A-Z0-9])")
_LIST_LINE = re.compile(r"^\s*(?:[-*\u2022]|\d{1,3}[.)])\s+")
_TABLE_LINE = re.compile(r"^\s*\|.*\|\s*$")
_MD_HEADING = re.compile(r"^#{1,6}\s+\S")
_NUM_HEADING = re.compile(r"^(?:\d{1,2}(?:\.\d{1,2})*[.)]?\s+)[A-Z][^.!?]{2,70}$")


def count_tokens(text: str) -> int:
    return len(_TOKEN.findall(text))


@dataclass
class _Unit:
    start: int
    end: int
    tokens: int
    kind: str  # heading | sentence | block
    section: str | None


def _is_heading(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 90:
        return False
    if _MD_HEADING.match(s):
        return True
    if _NUM_HEADING.match(s):
        return True
    if s.isupper() and len(s.split()) <= 8 and any(c.isalpha() for c in s):
        return True
    if s.endswith(":") and len(s.split()) <= 6 and "." not in s[:-1]:
        return True
    return False


def _heading_text(line: str) -> str:
    return re.sub(r"^#{1,6}\s+", "", line.strip()).rstrip(":").strip()


def _paragraphs(text: str):
    """Yield (start, end, block_text) for blank-line separated blocks."""
    for m in re.finditer(r"\S(?:.*?)(?=\n\s*\n|\Z)", text, flags=re.S):
        yield m.start(), m.end(), m.group(0)


def _split_long(start: int, text: str, max_tokens: int) -> list[tuple[int, int]]:
    """Last-resort split of an oversize unit on word boundaries."""
    out: list[tuple[int, int]] = []
    words = list(re.finditer(r"\S+", text))
    cur_start = None
    cur_tokens = 0
    cur_end = 0
    for w in words:
        t = count_tokens(w.group(0))
        if cur_start is None:
            cur_start = w.start()
        if cur_tokens + t > max_tokens and cur_tokens > 0:
            out.append((start + cur_start, start + cur_end))
            cur_start, cur_tokens = w.start(), 0
        cur_tokens += t
        cur_end = w.end()
    if cur_start is not None:
        out.append((start + cur_start, start + cur_end))
    return out


def _build_units(text: str, max_tokens: int) -> list[_Unit]:
    units: list[_Unit] = []
    section: str | None = None
    for p_start, _p_end, block in _paragraphs(text):
        lines = block.split("\n")
        # A block may start with a heading line followed by body lines.
        offset = 0
        body_lines: list[tuple[int, str]] = []
        for ln in lines:
            ln_start = p_start + offset
            offset += len(ln) + 1
            if _is_heading(ln) and not body_lines:
                section = _heading_text(ln)
                units.append(_Unit(ln_start, ln_start + len(ln.rstrip()), count_tokens(ln), "heading", section))
                continue
            body_lines.append((ln_start, ln))
        if not body_lines:
            continue
        b_start = body_lines[0][0]
        b_end = body_lines[-1][0] + len(body_lines[-1][1].rstrip())
        body = text[b_start:b_end]
        is_struct = all(_LIST_LINE.match(ln) or _TABLE_LINE.match(ln) or not ln.strip() for _, ln in body_lines) or any(
            _TABLE_LINE.match(ln) for _, ln in body_lines
        )
        if is_struct:
            tok = count_tokens(body)
            if tok <= max_tokens:
                units.append(_Unit(b_start, b_end, tok, "block", section))
            else:  # keep whole lines together, pack greedily
                cur_s, cur_e, cur_t = None, 0, 0
                for ln_start, ln in body_lines:
                    lt = count_tokens(ln)
                    if cur_s is not None and cur_t + lt > max_tokens:
                        units.append(_Unit(cur_s, cur_e, cur_t, "block", section))
                        cur_s, cur_t = None, 0
                    if cur_s is None:
                        cur_s = ln_start
                    cur_e = ln_start + len(ln.rstrip())
                    cur_t += lt
                if cur_s is not None:
                    units.append(_Unit(cur_s, cur_e, cur_t, "block", section))
            continue
        # prose: sentence units
        pos = 0
        for sm in _SENT_SPLIT.finditer(body):
            _append_sentence(units, b_start + pos, b_start + sm.start(), text, max_tokens, section)
            pos = sm.end()
        tail = text[b_start + pos : b_end]
        if tail.strip():
            _append_sentence(units, b_start + pos, b_start + pos + len(tail.rstrip()), text, max_tokens, section)
    return units


def _append_sentence(units: list[_Unit], start: int, end: int, text: str, max_tokens: int, section: str | None) -> None:
    seg = text[start:end]
    if not seg.strip():
        return
    tok = count_tokens(seg)
    if tok <= max_tokens:
        units.append(_Unit(start, end, tok, "sentence", section))
        return
    for s, e in _split_long(start, seg, max_tokens):
        units.append(_Unit(s, e, count_tokens(text[s:e]), "sentence", section))


def chunk_text(
    text: str,
    page_spans: list[PageSpan] | None = None,
    knowledge_type: str | None = None,
    settings: EngineSettings | None = None,
) -> list[Chunk]:
    cfg = settings or get_settings()
    if not text.strip():
        return []
    page_spans = page_spans or []
    max_tokens = cfg.chunk_max_tokens
    target = cfg.chunk_target_tokens
    overlap = cfg.chunk_overlap_tokens
    units = _build_units(text, max_tokens)

    chunks: list[list[_Unit]] = []
    cur: list[_Unit] = []
    cur_tokens = 0
    for u in units:
        new_section = u.kind == "heading" and cur and cur_tokens >= target * 0.6
        if cur and (cur_tokens + u.tokens > max_tokens or new_section):
            carry: list[_Unit] = []
            while cur and cur[-1].kind == "heading":  # never leave a heading dangling at chunk end
                carry.insert(0, cur.pop())
            if cur:
                chunks.append(cur)
                cur_tokens_overlap = 0
                overlap_units: list[_Unit] = []
                if not carry:  # sentence overlap only inside one section
                    for prev in reversed(cur):
                        if prev.kind != "sentence" or prev.section != u.section:
                            break
                        if cur_tokens_overlap + prev.tokens > overlap:
                            break
                        overlap_units.insert(0, prev)
                        cur_tokens_overlap += prev.tokens
                cur = overlap_units + carry
                cur_tokens = sum(x.tokens for x in cur)
            else:
                cur, cur_tokens = carry, sum(x.tokens for x in carry)
        cur.append(u)
        cur_tokens += u.tokens
    if cur:
        chunks.append(cur)

    result: list[Chunk] = []
    for idx, group in enumerate(chunks):
        start, end = group[0].start, group[-1].end
        content = text[start:end]
        section = next((x.section for x in group if x.section), None)
        result.append(
            Chunk(
                chunk_index=idx,
                content=content,
                char_count=len(content),
                token_count=count_tokens(content),
                page=page_for_offset(page_spans, start) if page_spans else None,
                section=section,
                char_start=start,
                char_end=end,
                knowledge_type=knowledge_type,  # type: ignore[arg-type]
            )
        )
    return result
