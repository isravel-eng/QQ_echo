"""Liveness (/health) and dependency readiness (/ready) — NEVER calls the LLM."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.database.session import get_db

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    return {"status": "healthy", "service": "echo-api", "version": "1.0.0"}


@router.get("/ready")
def ready(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    db_ok = False
    pgvector_ok = False
    migrations_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
        ext = db.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")).scalar()
        pgvector_ok = bool(ext)
        mig = db.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar()
        migrations_ok = bool(mig)
    except Exception:
        pass

    worker = getattr(request.app.state, "job_worker", None)
    is_ready = db_ok and pgvector_ok and migrations_ok
    return JSONResponse(
        status_code=200 if is_ready else 503,
        content={
            "status": "ready" if is_ready else "not_ready",
            "database": db_ok,
            "pgvector": pgvector_ok,
            "migrations": migrations_ok,
            "worker": {
                "enabled": settings.job_worker_enabled,
                "running": bool(worker and worker.running),
            },
        },
    )
