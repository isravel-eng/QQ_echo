"""Forgotten Knowledge Discovery feed, detail, and feedback routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.database.session import get_db
from backend.app.envelope import AppError, ok
from backend.app.schemas.api import DiscoveryFeedbackRequest
from backend.app.security import AuthContext, get_current_user
from backend.app.services.discovery import (
    get_discovery_detail,
    list_discoveries,
    submit_discovery_feedback,
)

router = APIRouter(prefix="/discoveries", tags=["discoveries"])


def _offset(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        return max(0, int(cursor))
    except ValueError as exc:
        raise AppError(400, "BAD_REQUEST", "Invalid cursor.") from exc


@router.get("")
def get_discoveries(
    status: str | None = Query(default=None),
    project_id: UUID | None = Query(default=None),
    sort: str = Query(default="relevance", pattern="^(relevance|overlooked|recent)$"),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    items, next_off = list_discoveries(
        db,
        auth=auth,
        status=status,
        project_id=project_id,
        sort=sort,
        limit=limit,
        offset=_offset(cursor),
    )
    return ok({"items": items, "next_cursor": str(next_off) if next_off is not None else None})


@router.get("/{discovery_id}")
def get_discovery(
    discovery_id: UUID,
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ok(get_discovery_detail(db, auth=auth, discovery_id=discovery_id))


@router.patch("/{discovery_id}/feedback")
def patch_discovery_feedback(
    discovery_id: UUID,
    payload: DiscoveryFeedbackRequest,
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ok(
        submit_discovery_feedback(
            db,
            auth=auth,
            discovery_id=discovery_id,
            new_status=payload.status,
            feedback=payload.feedback,
        )
    )
