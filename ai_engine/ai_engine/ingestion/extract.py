"""Local document extraction: PDF (PyMuPDF), DOCX (python-docx), TXT, Markdown.

No OCR is performed. Scanned/image-only PDFs return empty text with a clear warning code.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePath

from ai_engine.exceptions import ExtractionError, UnsupportedDocumentError
from ai_engine.schemas.contracts import PageText

SUPPORTED_EXTENSIONS = {".pdf": "application/pdf", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".txt": "text/plain", ".md": "text/markdown"}
SUPPORTED_MIME = set(SUPPORTED_EXTENSIONS.values()) | {"text/x-markdown"}


@dataclass
class ExtractedDocument:
    text: str
    pages: list[PageText]
    mime_type: str
    warnings: list[str] = field(default_factory=list)


def safe_filename(name: str | None) -> str:
    """Strip any path components / traversal; never use the client name as a path."""
    base = PurePath((name or "upload").replace("\\", "/")).name
    base = "".join(ch for ch in base if ch.isprintable() and ch not in '<>:"|?*\x00')
    return base[:120] or "upload"


def detect_kind(data: bytes, filename: str | None, mime_type: str | None) -> str:
    """Return 'pdf' | 'docx' | 'txt' | 'md' using extension *and* content signature."""
    ext = PurePath(safe_filename(filename)).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise UnsupportedDocumentError(f"Unsupported file extension '{ext or '(none)'}'. Allowed: pdf, docx, txt, md.")
    if mime_type and mime_type.split(";")[0].strip().lower() not in SUPPORTED_MIME | {"application/octet-stream"}:
        raise UnsupportedDocumentError(f"Unsupported MIME type '{mime_type}'.")
    head = data[:8]
    if ext == ".pdf":
        if not data.lstrip()[:5].startswith(b"%PDF-"):
            raise UnsupportedDocumentError("File content is not a PDF (signature mismatch).")
        return "pdf"
    if ext == ".docx":
        if not head.startswith(b"PK"):
            raise UnsupportedDocumentError("File content is not a DOCX (signature mismatch).")
        return "docx"
    if b"\x00" in data[:4096]:
        raise UnsupportedDocumentError("Binary content is not allowed for text/markdown uploads.")
    return "md" if ext == ".md" else "txt"


def extract_text(data: bytes, filename: str | None = None, mime_type: str | None = None) -> ExtractedDocument:
    kind = detect_kind(data, filename, mime_type)
    if kind == "pdf":
        return _extract_pdf(data)
    if kind == "docx":
        return _extract_docx(data)
    return _extract_plain(data, kind)


def _extract_plain(data: bytes, kind: str) -> ExtractedDocument:
    warnings: list[str] = []
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
        warnings.append("decoded_as_latin1")
    pages = [PageText(page=i + 1, text=t) for i, t in enumerate(text.split("\f")) if t.strip()] or []
    return ExtractedDocument(text=text, pages=pages, mime_type="text/markdown" if kind == "md" else "text/plain", warnings=warnings)


def _extract_pdf(data: bytes) -> ExtractedDocument:
    try:
        import pymupdf
    except ImportError:  # pragma: no cover
        import fitz as pymupdf  # type: ignore
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ExtractionError(f"PDF is corrupt or unreadable: {exc}") from exc
    try:
        if doc.needs_pass or doc.is_encrypted:
            raise ExtractionError("PDF is encrypted/password protected.")
        pages: list[PageText] = []
        for i, page in enumerate(doc):
            t = page.get_text("text") or ""
            if t.strip():
                pages.append(PageText(page=i + 1, text=t))
        warnings: list[str] = []
        if not pages:
            warnings.append("no_extractable_text: PDF appears to be scanned/image-only. OCR was NOT performed.")
        return ExtractedDocument(text="\f".join(p.text for p in pages), pages=pages, mime_type="application/pdf", warnings=warnings)
    finally:
        doc.close()


def _extract_docx(data: bytes) -> ExtractedDocument:
    try:
        import docx
    except ImportError as exc:  # pragma: no cover
        raise ExtractionError("python-docx is not installed") from exc
    if not zipfile.is_zipfile(io.BytesIO(data)):
        raise ExtractionError("DOCX is corrupt (not a valid zip container).")
    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise ExtractionError(f"DOCX is corrupt or unreadable: {exc}") from exc
    lines: list[str] = []
    for para in document.paragraphs:
        text = para.text.strip()
        if not text:
            lines.append("")
            continue
        style = (para.style.name or "").lower() if para.style is not None else ""
        if style.startswith("heading"):
            level = "".join(ch for ch in style if ch.isdigit()) or "1"
            lines.append("#" * min(int(level), 4) + " " + text)
        elif style.startswith("list"):
            lines.append("- " + text)
        else:
            lines.append(text)
    for table in document.tables:
        lines.append("")
        for row in table.rows:
            lines.append("| " + " | ".join(c.text.strip().replace("\n", " ") for c in row.cells) + " |")
    text = "\n".join(lines)
    warnings = [] if text.strip() else ["no_extractable_text"]
    return ExtractedDocument(text=text, pages=[PageText(page=1, text=text)] if text.strip() else [], mime_type=SUPPORTED_EXTENSIONS[".docx"], warnings=warnings)
