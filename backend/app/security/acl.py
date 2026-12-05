"""SQL-level organization & document ACL enforcement (always applied BEFORE retrieval)."""

from __future__ import annotations

from uuid import UUID

from ai_engine.schemas.contracts import AccessPermissions
from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql import ColumnElement

from backend.app.database.models import DocumentACL, SourceDocument
from backend.app.security.auth import AuthContext


def authorized_document_clause(doc_id_col, auth: AuthContext) -> ColumnElement[bool]:
    """SQL predicate: document belongs to user's org AND user has read ACL via org, role, or user_id."""
    return exists(
        select(DocumentACL.id).where(
            DocumentACL.document_id == doc_id_col,
            DocumentACL.organization_id == auth.organization_id,
            DocumentACL.permission == "read",
            or_(
                DocumentACL.subject_type == "organization",
                (DocumentACL.subject_type == "user") & (DocumentACL.subject_id == str(auth.user_id)),
                (DocumentACL.subject_type == "role") & (DocumentACL.subject_id == auth.role),
            ),
        )
    )


def can_read_document(db: Session, document_id: UUID, auth: AuthContext) -> bool:
    doc = db.scalar(
        select(SourceDocument.id).where(
            SourceDocument.id == document_id,
            SourceDocument.organization_id == auth.organization_id,
            authorized_document_clause(SourceDocument.id, auth),
        )
    )
    return doc is not None


def grant_document_acl(
    db: Session,
    *,
    organization_id: UUID,
    document_id: UUID,
    visibility: str = "organization",
    allowed_user_ids: list[UUID] | None = None,
    allowed_roles: list[str] | None = None,
) -> None:
    """Persist ACL entries for a document; defaults to organization-wide read if visibility='organization'."""
    if visibility == "organization":
        db.add(
            DocumentACL(
                organization_id=organization_id,
                document_id=document_id,
                subject_type="organization",
                subject_id=str(organization_id),
                permission="read",
            )
        )
    else:
        for uid in allowed_user_ids or []:
            db.add(
                DocumentACL(
                    organization_id=organization_id,
                    document_id=document_id,
                    subject_type="user",
                    subject_id=str(uid),
                    permission="read",
                )
            )
        for role in allowed_roles or []:
            db.add(
                DocumentACL(
                    organization_id=organization_id,
                    document_id=document_id,
                    subject_type="role",
                    subject_id=role,
                    permission="read",
                )
            )
    db.flush()


def access_permissions_for_document(db: Session, document_id: UUID, auth_org_id: UUID) -> AccessPermissions:
    rows = db.scalars(
        select(DocumentACL).where(
            DocumentACL.document_id == document_id,
            DocumentACL.organization_id == auth_org_id,
        )
    ).all()
    if any(r.subject_type == "organization" for r in rows):
        return AccessPermissions(visibility="organization", allowed_user_ids=[])
    uids: list[UUID] = []
    for r in rows:
        if r.subject_type == "user":
            try:
                uids.append(UUID(r.subject_id))
            except ValueError:
                pass
    return AccessPermissions(visibility="restricted", allowed_user_ids=uids)
