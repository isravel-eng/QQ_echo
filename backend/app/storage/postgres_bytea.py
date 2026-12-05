"""PostgreSQL BYTEA storage adapter for ephemeral Render Free filesystem.

Prototype choice (strict 5 MB upload cap): keeps uploaded originals durable across Render
restarts/spin-downs without requiring a paid disk or paid cloud object bucket.
"""

from __future__ import annotations

import hashlib
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.database.models import DocumentBlob
from backend.app.storage.base import StorageProvider, StoredObject


class PostgresByteaStorage(StorageProvider):
    def put(
        self,
        db: Session,
        *,
        organization_id: UUID,
        document_id: UUID,
        filename: str,
        mime_type: str,
        data: bytes,
    ) -> StoredObject:
        digest = hashlib.sha256(data).hexdigest()
        existing = db.scalar(
            select(DocumentBlob).where(
                DocumentBlob.document_id == document_id,
                DocumentBlob.organization_id == organization_id,
            )
        )
        if existing is not None:
            existing.filename = filename
            existing.mime_type = mime_type
            existing.size_bytes = len(data)
            existing.sha256 = digest
            existing.data = data
        else:
            db.add(
                DocumentBlob(
                    organization_id=organization_id,
                    document_id=document_id,
                    filename=filename,
                    mime_type=mime_type,
                    size_bytes=len(data),
                    sha256=digest,
                    data=data,
                )
            )
        db.flush()
        return StoredObject(
            storage_uri=f"pgbytea://{document_id}",
            filename=filename,
            mime_type=mime_type,
            size_bytes=len(data),
            sha256=digest,
        )

    def get(self, db: Session, *, organization_id: UUID, document_id: UUID) -> bytes | None:
        blob = db.scalar(
            select(DocumentBlob).where(
                DocumentBlob.organization_id == organization_id,
                DocumentBlob.document_id == document_id,
            )
        )
        return bytes(blob.data) if blob is not None else None

    def delete(self, db: Session, *, organization_id: UUID, document_id: UUID) -> None:
        db.execute(
            delete(DocumentBlob).where(
                DocumentBlob.organization_id == organization_id,
                DocumentBlob.document_id == document_id,
            )
        )
