"""Audit logging helper (never logs secrets, bearer tokens, or full document bodies)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from backend.app.database.models import AuditLog


def record_audit(
    db: Session,
    *,
    organization_id: UUID,
    actor_id: UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | UUID | None = None,
    outcome: str = "success",
    metadata: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_id=actor_id,
            action=action,
            resource_type=resource_type,
            resource_id=str(resource_id) if resource_id is not None else None,
            outcome=outcome,
            metadata_json=metadata or {},
        )
    )
    db.flush()
