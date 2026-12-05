"""Future S3-compatible object storage adapter interface (not provisioned for Free MVP)."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session

from backend.app.storage.base import StorageProvider, StoredObject


class S3StorageStub(StorageProvider):
    """Placeholder interface showing where an S3/R2/Backblaze adapter plugs in post-hackathon."""

    def put(self, db: Session, *, organization_id: UUID, document_id: UUID, filename: str, mime_type: str, data: bytes) -> StoredObject:
        raise NotImplementedError("S3 object storage is not configured; using postgres_bytea adapter.")

    def get(self, db: Session, *, organization_id: UUID, document_id: UUID) -> bytes | None:
        raise NotImplementedError("S3 object storage is not configured; using postgres_bytea adapter.")

    def delete(self, db: Session, *, organization_id: UUID, document_id: UUID) -> None:
        raise NotImplementedError("S3 object storage is not configured; using postgres_bytea adapter.")
