"""StorageProvider abstraction (PostgreSQL BYTEA prototype + S3-compatible interface)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session


@dataclass(frozen=True)
class StoredObject:
    storage_uri: str
    filename: str
    mime_type: str
    size_bytes: int
    sha256: str


class StorageProvider(ABC):
    @abstractmethod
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
        ...

    @abstractmethod
    def get(self, db: Session, *, organization_id: UUID, document_id: UUID) -> bytes | None:
        ...

    @abstractmethod
    def delete(self, db: Session, *, organization_id: UUID, document_id: UUID) -> None:
        ...
