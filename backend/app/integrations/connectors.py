"""Source connector adapter interfaces (Ag1-Ag4) and honest platform catalog.

Connectors are normalization pipelines, NOT independent LLM agents. External OAuth connectors
(Gmail, Outlook, Teams, Drive, OneDrive, SharePoint) report `not_configured` until the human
supplies real OAuth app credentials and grants explicit consent.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.database.models import Source, SourceDocument


@dataclass(frozen=True)
class ConnectorDescriptor:
    source_type: str
    name: str
    category: str
    default_status: str
    note: str


DEFAULT_CONNECTORS: tuple[ConnectorDescriptor, ...] = (
    ConnectorDescriptor(
        source_type="gmail",
        name="Gmail (Ag1)",
        category="email",
        default_status="not_configured",
        note="Requires Google OAuth app credentials and explicit user consent (read-only scope).",
    ),
    ConnectorDescriptor(
        source_type="outlook",
        name="Microsoft Outlook (Ag1)",
        category="email",
        default_status="not_configured",
        note="Requires Microsoft Graph app registration and admin consent (Mail.Read).",
    ),
    ConnectorDescriptor(
        source_type="teams",
        name="Microsoft Teams & Meetings (Ag2)",
        category="meetings",
        default_status="not_configured",
        note="Requires Microsoft Graph OnlineMeetings / Transcripts read permissions.",
    ),
    ConnectorDescriptor(
        source_type="drive",
        name="Google Drive (Ag3)",
        category="documents",
        default_status="not_configured",
        note="Requires Google Drive read-only OAuth credentials.",
    ),
    ConnectorDescriptor(
        source_type="onedrive",
        name="OneDrive (Ag3)",
        category="documents",
        default_status="not_configured",
        note="Requires Microsoft Graph Files.Read credentials.",
    ),
    ConnectorDescriptor(
        source_type="sharepoint",
        name="SharePoint (Ag3)",
        category="documents",
        default_status="not_configured",
        note="Requires Microsoft Graph Sites.Read.All credentials.",
    ),
    ConnectorDescriptor(
        source_type="upload",
        name="Manual Document Upload (Ag4)",
        category="documents",
        default_status="connected",
        note="Active: accepts PDF, DOCX, TXT, and Markdown uploads up to 5 MB via /api/v1/documents/upload.",
    ),
    ConnectorDescriptor(
        source_type="manual",
        name="Manual Records & Decisions (Ag4)",
        category="documents",
        default_status="connected",
        note="Active: seeded synthetic organizational records and manual knowledge entries.",
    ),
    ConnectorDescriptor(
        source_type="webhook",
        name="Activepieces / Connector Webhook (Ag4)",
        category="automation",
        default_status="connected",
        note="Active: accepts signed normalized events at POST /api/v1/ingestion/events with Idempotency-Key.",
    ),
)


class ConnectorAdapter(ABC):
    source_type: str

    @abstractmethod
    def normalize_event(self, raw_payload: dict[str, Any]) -> dict[str, Any]:
        """Normalize provider-specific event payload into Echo's canonical ingestion shape."""


class ActivepiecesWebhookAdapter(ConnectorAdapter):
    source_type = "webhook"

    def normalize_event(self, raw_payload: dict[str, Any]) -> dict[str, Any]:
        return dict(raw_payload)


def ensure_default_sources(db: Session, organization_id: UUID) -> dict[str, Source]:
    """Ensure every catalog platform exists for the organization without altering configured rows."""
    existing = {
        s.source_type: s
        for s in db.scalars(select(Source).where(Source.organization_id == organization_id)).all()
    }
    for desc in DEFAULT_CONNECTORS:
        if desc.source_type not in existing:
            src = Source(
                organization_id=organization_id,
                source_type=desc.source_type,
                name=desc.name,
                status=desc.default_status,
                metadata_json={"category": desc.category, "note": desc.note},
            )
            db.add(src)
            db.flush()
            existing[desc.source_type] = src
    return existing


def source_doc_counts(db: Session, organization_id: UUID) -> dict[UUID, int]:
    rows = db.execute(
        select(SourceDocument.source_id, func.count(SourceDocument.id))
        .where(SourceDocument.organization_id == organization_id)
        .group_by(SourceDocument.source_id)
    ).all()
    return {sid: int(cnt) for sid, cnt in rows}
