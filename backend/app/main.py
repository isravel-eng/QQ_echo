"""Project Echo FastAPI application (single Render Web Service + in-process durable job worker)."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.v1 import api_router
from backend.app.api.v1 import health as health_routes
from backend.app.config import Settings, get_settings
from backend.app.envelope import REQUEST_ID_CTX, register_exception_handlers
from backend.app.workers import BackgroundJobWorker


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    logging.basicConfig(
        level=getattr(logging, cfg.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        worker = BackgroundJobWorker(cfg)
        app.state.job_worker = worker
        worker.start()
        try:
            yield
        finally:
            await worker.stop()

    app = FastAPI(
        title="Project Echo — Organizational Memory API",
        version="1.0.0",
        description=(
            "Centralized, ACL-enforced AI Organizational Memory & Forgotten Knowledge Discovery API. "
            "Read-only intelligence — never executes production changes."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
    )

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        rid = request.headers.get("X-Request-ID") or str(uuid4())
        token = REQUEST_ID_CTX.set(rid)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = rid
            return response
        finally:
            REQUEST_ID_CTX.reset(token)

    register_exception_handlers(app)
    app.include_router(api_router, prefix=cfg.api_prefix)
    # Also expose /health and /ready at root for Render health-check probes
    app.include_router(health_routes.router)
    return app


app = create_app()
