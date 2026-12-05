"""Timeline and Decisions ledger routes."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.database.session import get_db
from backend.app.envelope import AppError, ok
from backend.app.security import AuthContext, get_current_user
from backend.app.services.timeline import get_decision_detail, list_decisions, list_timeline

router = APIRouter(tags=["timeline"])


def _parse_dt(val: str | None) -> datetime | None:
    if not val:
        return None
    try:
        if len(val) == 10:
            return datetime.fromisoformat(val + "T00:00:00+00:00")
        return datetime.fromisoformat(val.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AppError(422, "VALIDATION_ERROR", f"Invalid date parameter '{val}'.") from exc


def _offset(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        return max(0, int(cursor))
    except ValueError as exc:
        raise AppError(400, "BAD_REQUEST", "Invalid cursor.") from exc


@router.get("/timeline")
def get_timeline(
    project_id: UUID | None = Query(default=None),
    date_from: str | None = Query(default=None, alias="from"),
    date_to: str | None = Query(default=None, alias="to"),
    event_type: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    cursor: str | None = Query(default=None),
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    items, next_off = list_timeline(
        db,
        auth=auth,
        project_id=project_id,
        date_from=_parse_dt(date_from),
        date_to=_parse_dt(date_to),
        event_type=event_type,
        limit=limit,
        offset=_offset(cursor),
    )
    return ok({"items": items, "next_cursor": str(next_off) if next_off is not None else None})


@router.get("/decisions")
def get_decisions(
    status: str | None = Query(default=None),
    project_id: UUID | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    items, next_off = list_decisions(
        db,
        auth=auth,
        status=status,
        project_id=project_id,
        limit=limit,
        offset=_offset(cursor),
    )
    return ok({"items": items, "next_cursor": str(next_off) if next_off is not None else None})


@router.get("/decisions/{decision_id}")
def get_decision(
    decision_id: UUID,
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ok(get_decision_detail(db, auth=auth, decision_id=decision_id))
