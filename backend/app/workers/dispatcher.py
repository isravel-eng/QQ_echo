"""JobDispatcher interface + PostgreSQL-backed durable queue (no paid Render worker required)."""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.database.models import IngestionJob, SourceDocument
from backend.app.security.acl import grant_document_acl


@dataclass(frozen=True)
class EnqueueResult:
    job: IngestionJob
    document: SourceDocument
    deduplicated: bool


class JobDispatcher(ABC):
    @abstractmethod
    def enqueue_document(
        self,
        db: Session,
        *,
        organization_id: UUID,
        source_id: UUID,
        idempotency_key: str,
        title: str,
        content: str,
        mime_type: str,
        external_id: str | None = None,
        author: str | None = None,
        source_url: str | None = None,
        storage_uri: str | None = None,
        event_date: datetime | None = None,
        project_id: UUID | None = None,
        pages: list[dict[str, Any]] | None = None,
        visibility: str = "organization",
        allowed_user_ids: list[UUID] | None = None,
        allowed_roles: list[str] | None = None,
        hinted_type: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
        max_attempts: int = 3,
    ) -> EnqueueResult:
        ...


class PostgresJobDispatcher(JobDispatcher):
    """Durable PostgreSQL job queue using `ingestion_jobs` as source of truth."""

    def enqueue_document(
        self,
        db: Session,
        *,
        organization_id: UUID,
        source_id: UUID,
        idempotency_key: str,
        title: str,
        content: str,
        mime_type: str,
        external_id: str | None = None,
        author: str | None = None,
        source_url: str | None = None,
        storage_uri: str | None = None,
        event_date: datetime | None = None,
        project_id: UUID | None = None,
        pages: list[dict[str, Any]] | None = None,
        visibility: str = "organization",
        allowed_user_ids: list[UUID] | None = None,
        allowed_roles: list[str] | None = None,
        hinted_type: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
        max_attempts: int = 3,
    ) -> EnqueueResult:
        # 1. Exact idempotency-key replay check
        existing_job = db.scalar(
            select(IngestionJob).where(
                IngestionJob.organization_id == organization_id,
                IngestionJob.idempotency_key == idempotency_key,
            )
        )
        if existing_job is not None and existing_job.document_id is not None:
            existing_doc = db.get(SourceDocument, existing_job.document_id)
            if existing_doc is not None:
                return EnqueueResult(job=existing_job, document=existing_doc, deduplicated=True)

        # Normalize content hash for version vs exact duplicate distinction
        raw_for_hash = content if content else "\f".join(p.get("text", "") for p in (pages or []))
        content_hash = hashlib.sha256(raw_for_hash.strip().encode("utf-8")).hexdigest()

        version = 1
        supersedes_doc_id: UUID | None = None
        if external_id:
            prev_doc = db.scalar(
                select(SourceDocument)
                .where(
                    SourceDocument.organization_id == organization_id,
                    SourceDocument.source_id == source_id,
                    SourceDocument.external_id == external_id,
                )
                .order_by(desc(SourceDocument.version), desc(SourceDocument.created_at))
            )
            if prev_doc is not None:
                if prev_doc.content_hash == content_hash:
                    # Exact duplicate content for the same external_id -> skip creating duplicate
                    prev_job = db.scalar(
                        select(IngestionJob)
                        .where(IngestionJob.document_id == prev_doc.id)
                        .order_by(desc(IngestionJob.created_at))
                    )
                    if prev_job is not None:
                        return EnqueueResult(job=prev_job, document=prev_doc, deduplicated=True)
                else:
                    # Same source item updated with NEW content hash -> create a new version!
                    version = prev_doc.version + 1
                    supersedes_doc_id = prev_doc.id

        doc = SourceDocument(
            organization_id=organization_id,
            source_id=source_id,
            project_id=project_id,
            external_id=external_id,
            title=title,
            author=author,
            source_url=source_url,
            storage_uri=storage_uri,
            mime_type=mime_type,
            content_hash=content_hash,
            raw_text=content,
            pages_json=pages or [],
            event_date=event_date,
            processing_status="queued",
            version=version,
            supersedes_document_id=supersedes_doc_id,
            metadata_json=extra_metadata or {},
        )
        db.add(doc)
        db.flush()

        grant_document_acl(
            db,
            organization_id=organization_id,
            document_id=doc.id,
            visibility=visibility,
            allowed_user_ids=allowed_user_ids,
            allowed_roles=allowed_roles,
        )

        job = IngestionJob(
            organization_id=organization_id,
            document_id=doc.id,
            idempotency_key=idempotency_key,
            status="queued",
            stage="validation",
            attempts=0,
            max_attempts=max_attempts,
            next_run_at=datetime.now(timezone.utc),
            payload_json={"hinted_type": hinted_type} if hinted_type else {},
        )
        db.add(job)
        db.flush()
        return EnqueueResult(job=job, document=doc, deduplicated=False)
