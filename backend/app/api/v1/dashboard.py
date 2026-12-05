"""Dashboard summary, sources, projects, and admin-gated audit logs."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.database.models import AuditLog, Project, Source, User
from backend.app.database.session import get_db
from backend.app.envelope import AppError, fmt_dt, ok
from backend.app.integrations.connectors import ensure_default_sources, source_doc_counts
from backend.app.security import AuthContext, get_current_user, require_permission
from backend.app.services.dashboard import explain_project_anomaly, get_dashboard_summary

router = APIRouter(tags=["dashboard"])


def _parse_dt(val: str | None) -> datetime | None:
    if not val:
        return None
    try:
        if len(val) == 10:
            return datetime.fromisoformat(val + "T00:00:00+00:00")
        return datetime.fromisoformat(val.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AppError(422, "VALIDATION_ERROR", f"Invalid date parameter '{val}'.") from exc


@router.get("/dashboard/summary")
def dashboard_summary(
    project_id: UUID | None = Query(default=None),
    source_type: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ok(
        get_dashboard_summary(
            db,
            auth=auth,
            project_id=project_id,
            source_type=source_type,
            date_from=_parse_dt(date_from),
            date_to=_parse_dt(date_to),
        )
    )


@router.post("/dashboard/anomalies/{anomaly_id}/explain")
def explain_anomaly_endpoint(
    anomaly_id: UUID,
    auth: AuthContext = Depends(require_permission("dashboard:read")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    return ok(
        explain_project_anomaly(
            db,
            auth=auth,
            anomaly_id=anomaly_id,
            settings=settings,
        )
    )


@router.get("/sources")
def list_sources(
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_default_sources(db, auth.organization_id)
    db.commit()
    rows = db.scalars(
        select(Source)
        .where(Source.organization_id == auth.organization_id)
        .order_by(Source.status.asc(), Source.name.asc())
    ).all()
    counts = source_doc_counts(db, auth.organization_id)
    return ok(
        {
            "items": [
                {
                    "id": str(s.id),
                    "source_type": s.source_type,
                    "name": s.name,
                    "status": s.status,
                    "last_sync_at": fmt_dt(s.last_sync_at),
                    "last_error": s.last_error,
                    "documents_processed": counts.get(s.id, 0),
                    "account": s.account,
                    "note": (s.metadata_json or {}).get("note"),
                }
                for s in rows
            ]
        }
    )


@router.get("/projects")
def list_projects(
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(Project)
        .where(Project.organization_id == auth.organization_id)
        .order_by(Project.name.asc())
    ).all()
    return ok(
        {
            "items": [
                {
                    "id": str(p.id),
                    "name": p.name,
                    "status": p.status,
                    "created_at": fmt_dt(p.created_at),
                }
                for p in rows
            ]
        }
    )


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = Query(default=30, ge=1, le=100),
    cursor: str | None = Query(default=None),
    auth: AuthContext = Depends(require_permission("audit:read")),
    db: Session = Depends(get_db),
):
    offset = 0
    if cursor:
        try:
            offset = max(0, int(cursor))
        except ValueError as exc:
            raise AppError(400, "BAD_REQUEST", "Invalid cursor.") from exc
    rows = db.execute(
        select(AuditLog, User)
        .outerjoin(User, User.id == AuditLog.actor_id)
        .where(AuditLog.organization_id == auth.organization_id)
        .order_by(desc(AuditLog.created_at))
        .offset(offset)
        .limit(limit + 1)
    ).all()
    has_more = len(rows) > limit
    return ok(
        {
            "items": [
                {
                    "id": str(log.id),
                    "actor_id": str(log.actor_id) if log.actor_id else None,
                    "actor_email": user.email if user else None,
                    "action": log.action,
                    "resource_type": log.resource_type,
                    "resource_id": log.resource_id,
                    "outcome": log.outcome,
                    "created_at": fmt_dt(log.created_at),
                    "metadata": log.metadata_json or {},
                }
                for log, user in rows[:limit]
            ],
            "next_cursor": str(offset + limit) if has_more else None,
        }
    )
