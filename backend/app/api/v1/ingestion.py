"""Ingestion routes: connector webhook events, manual file upload (BYTEA), and job status."""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any
from uuid import UUID

from ai_engine.exceptions import ExtractionError, UnsupportedDocumentError
from ai_engine.ingestion.extract import extract_text, safe_filename
from fastapi import APIRouter, Depends, File, Form, Header, Query, Request, UploadFile
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.database.models import IngestionJob, KnowledgeUnit, Organization, Project, Source, SourceDocument
from backend.app.database.session import get_db, set_tenant_context
from backend.app.envelope import AppError, fmt_dt, ok
from backend.app.integrations.connectors import ensure_default_sources
from backend.app.schemas.api import IngestionEventRequest
from backend.app.security import (
    INGESTION_RATE_LIMITER,
    AuthContext,
    client_key,
    get_current_user,
    require_permission,
    verify_webhook_auth,
)
from backend.app.services.audit import record_audit
from backend.app.storage import get_storage_provider
from backend.app.workers import PostgresJobDispatcher

router = APIRouter(tags=["ingestion"])
_DISPATCHER = PostgresJobDispatcher()


def _parse_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        val = int(cursor)
        return max(0, val)
    except ValueError as exc:
        raise AppError(400, "BAD_REQUEST", "Invalid pagination cursor.") from exc


def _serialize_job(db: Session, job: IngestionJob) -> dict[str, Any]:
    doc = db.get(SourceDocument, job.document_id) if job.document_id else None
    ku_count = (
        int(
            db.scalar(
                select(func.count(KnowledgeUnit.id)).where(
                    KnowledgeUnit.document_id == job.document_id,
                    KnowledgeUnit.organization_id == job.organization_id,
                )
            )
            or 0
        )
        if job.document_id
        else 0
    )
    return {
        "job_id": str(job.id),
        "document_id": str(job.document_id) if job.document_id else None,
        "document_title": doc.title if doc else None,
        "status": job.status,
        "stage": job.stage,
        "progress": None,  # never fabricated
        "attempts": job.attempts,
        "error": job.error,
        "knowledge_units_count": ku_count,  # C8
        "created_at": fmt_dt(job.created_at),
        "updated_at": fmt_dt(job.updated_at),
    }


@router.post("/ingestion/events", status_code=202)
async def ingest_connector_event(
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    webhook_secret: str | None = Header(default=None, alias="X-Echo-Webhook-Secret"),
    signature: str | None = Header(default=None, alias="X-Echo-Signature"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    INGESTION_RATE_LIMITER.check(client_key(request, "webhook"))
    raw_body = await request.body()
    verify_webhook_auth(
        raw_body=raw_body,
        webhook_secret_header=webhook_secret,
        signature_header=signature,
        settings=settings,
    )
    try:
        payload = IngestionEventRequest.model_validate_json(raw_body)
    except Exception as exc:
        raise AppError(422, "VALIDATION_ERROR", f"Invalid connector event payload: {exc}") from exc

    # Resolve organization
    org = (
        db.get(Organization, payload.organization_id)
        if payload.organization_id
        else db.scalar(select(Organization).order_by(Organization.created_at.asc()))
    )
    if org is None:
        raise AppError(400, "BAD_REQUEST", "Target organization not found.")
    set_tenant_context(db, org.id)

    # Resolve source
    sources_map = ensure_default_sources(db, org.id)
    source = db.get(Source, payload.source_id) if payload.source_id else sources_map.get(payload.source_type)
    if source is None or source.organization_id != org.id:
        raise AppError(400, "BAD_REQUEST", "Source not found for organization.")

    if payload.document.project_id is not None:
        proj = db.get(Project, payload.document.project_id)
        if proj is None or proj.organization_id != org.id:
            raise AppError(400, "BAD_REQUEST", "Invalid project_id for organization.")

    # Never trust arbitrary user-supplied storage_uri from webhooks
    if payload.document.storage_uri:
        raise AppError(400, "BAD_REQUEST", "Arbitrary client-supplied storage_uri is not permitted.")

    idem = (idempotency_key or "").strip() or (payload.event_id or "").strip()
    if not idem:
        idem = hashlib.sha256(
            f"{source.id}:{payload.document.external_id or ''}:{payload.document.content}".encode("utf-8")
        ).hexdigest()

    res = _DISPATCHER.enqueue_document(
        db,
        organization_id=org.id,
        source_id=source.id,
        idempotency_key=idem[:255],
        title=payload.document.title,
        content=payload.document.content,
        mime_type=payload.document.mime_type,
        external_id=payload.document.external_id,
        author=payload.document.author,
        source_url=payload.document.source_url,
        event_date=payload.document.event_date,
        project_id=payload.document.project_id,
        visibility=payload.access.visibility,
        allowed_user_ids=payload.access.allowed_user_ids,
        max_attempts=settings.max_job_attempts,
    )
    record_audit(
        db,
        organization_id=org.id,
        actor_id=None,
        action="ingestion_event_received",
        resource_type="source_document",
        resource_id=res.document.id,
        metadata={"source_type": payload.source_type, "deduplicated": res.deduplicated},
    )
    db.commit()
    return ok(
        {
            "job_id": str(res.job.id),
            "document_id": str(res.document.id),
            "status": res.job.status,
            "deduplicated": res.deduplicated,
        },
        status_code=202,
    )


@router.post("/documents/upload", status_code=202)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    project_id: UUID | None = Form(default=None),
    knowledge_type: str | None = Form(default=None),
    event_date: str | None = Form(default=None),
    visibility: str = Form(default="organization"),
    auth: AuthContext = Depends(require_permission("documents:upload")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    INGESTION_RATE_LIMITER.check(client_key(request, f"upload:{auth.user_id}"))

    if visibility not in {"organization", "restricted"}:
        raise AppError(422, "VALIDATION_ERROR", "visibility must be 'organization' or 'restricted'.")
    if visibility == "restricted" and "documents:restrict" not in auth.permissions:
        raise AppError(403, "FORBIDDEN", "Insufficient permission to upload restricted documents.")

    parsed_date: datetime | None = None
    if event_date:
        try:
            parsed_date = datetime.fromisoformat(event_date.replace("Z", "+00:00"))
        except ValueError as exc:
            raise AppError(422, "VALIDATION_ERROR", "event_date must be a valid ISO-8601 timestamp.") from exc

    if project_id is not None:
        proj = db.get(Project, project_id)
        if proj is None or proj.organization_id != auth.organization_id:
            raise AppError(404, "NOT_FOUND", "Selected project not found.")

    raw_bytes = await file.read()
    if not raw_bytes:
        raise AppError(422, "VALIDATION_ERROR", "Uploaded file is empty.")
    if len(raw_bytes) > settings.max_upload_bytes:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            f"File exceeds the maximum allowed upload size of {settings.max_upload_size_mb} MB.",
        )

    clean_name = safe_filename(file.filename)
    try:
        extracted = extract_text(raw_bytes, filename=clean_name, mime_type=file.content_type)
    except UnsupportedDocumentError as exc:
        raise AppError(422, "VALIDATION_ERROR", str(exc)) from exc
    except ExtractionError as exc:
        raise AppError(422, "VALIDATION_ERROR", str(exc)) from exc

    sources_map = ensure_default_sources(db, auth.organization_id)
    upload_source = sources_map["upload"]
    sha = hashlib.sha256(raw_bytes).hexdigest()
    idem = f"upload:{auth.user_id}:{sha}"

    res = _DISPATCHER.enqueue_document(
        db,
        organization_id=auth.organization_id,
        source_id=upload_source.id,
        idempotency_key=idem,
        title=clean_name.rsplit(".", 1)[0].replace("_", " ").replace("-", " ").strip() or clean_name,
        content=extracted.text,
        mime_type=extracted.mime_type,
        external_id=f"upload-{sha[:24]}",
        author=auth.email,
        event_date=parsed_date,
        project_id=project_id,
        pages=[{"page": p.page, "text": p.text} for p in extracted.pages],
        visibility=visibility,
        allowed_user_ids=[auth.user_id] if visibility == "restricted" else None,
        allowed_roles=["admin"] if visibility == "restricted" else None,
        hinted_type=knowledge_type if knowledge_type and knowledge_type != "auto" else None,
        extra_metadata={"filename": clean_name, "extraction_warnings": extracted.warnings},
        max_attempts=settings.max_job_attempts,
    )

    if not res.deduplicated:
        stored = get_storage_provider(settings).put(
            db,
            organization_id=auth.organization_id,
            document_id=res.document.id,
            filename=clean_name,
            mime_type=extracted.mime_type,
            data=raw_bytes,
        )
        res.document.storage_uri = stored.storage_uri
        db.flush()

    record_audit(
        db,
        organization_id=auth.organization_id,
        actor_id=auth.user_id,
        action="document_upload",
        resource_type="source_document",
        resource_id=res.document.id,
        metadata={"filename": clean_name, "size_bytes": len(raw_bytes), "deduplicated": res.deduplicated},
    )
    db.commit()
    return ok(
        {
            "job_id": str(res.job.id),
            "document_id": str(res.document.id),
            "status": res.job.status,
            "deduplicated": res.deduplicated,
        },
        status_code=202,
    )


@router.get("/ingestion/jobs")
def list_ingestion_jobs(
    status: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    offset = _parse_cursor(cursor)
    stmt = select(IngestionJob).where(IngestionJob.organization_id == auth.organization_id)
    if status:
        stmt = stmt.where(IngestionJob.status == status)
    rows = db.scalars(stmt.order_by(desc(IngestionJob.created_at)).offset(offset).limit(limit + 1)).all()
    has_more = len(rows) > limit
    items = [_serialize_job(db, j) for j in rows[:limit]]
    return ok({"items": items, "next_cursor": str(offset + limit) if has_more else None})


@router.get("/ingestion/jobs/{job_id}")
def get_ingestion_job(
    job_id: UUID,
    auth: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = db.scalar(
        select(IngestionJob).where(
            IngestionJob.id == job_id,
            IngestionJob.organization_id == auth.organization_id,
        )
    )
    if job is None:
        raise AppError(404, "NOT_FOUND", "Ingestion job not found.")
    return ok(_serialize_job(db, job))
