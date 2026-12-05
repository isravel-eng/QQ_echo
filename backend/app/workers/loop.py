"""Lightweight single-concurrency in-process polling worker for Render Free."""

from __future__ import annotations

import asyncio
import logging

from backend.app.config import Settings, get_settings
from backend.app.database.session import session_scope
from backend.app.workers.processor import claim_next_job, process_job, recover_interrupted_jobs

logger = logging.getLogger("echo.worker.loop")


class BackgroundJobWorker:
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self.running: bool = False

    def start(self) -> None:
        if not self._settings.job_worker_enabled:
            logger.info("Job worker disabled by configuration.")
            return
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run(), name="echo-job-worker")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=5.0)
            except asyncio.TimeoutError:
                self._task.cancel()
        self.running = False

    def _recover_sync(self) -> int:
        with session_scope(self._settings) as db:
            return recover_interrupted_jobs(db)

    def _tick_sync(self) -> bool:
        with session_scope(self._settings) as db:
            job = claim_next_job(db)
            if job is None:
                return False
            process_job(db, job, settings=self._settings)
            return True

    async def _run(self) -> None:
        self.running = True
        try:
            recovered = await asyncio.to_thread(self._recover_sync)
            if recovered:
                logger.info("Recovered %d interrupted ingestion job(s) on startup.", recovered)
        except Exception:
            logger.exception("Failed to run startup job recovery (will retry in loop).")

        while not self._stop_event.is_set():
            did_work = False
            try:
                did_work = await asyncio.to_thread(self._tick_sync)
            except Exception:
                logger.exception("Error during worker poll tick.")
            wait_s = 0.25 if did_work else max(0.5, self._settings.job_worker_poll_seconds)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=wait_s)
            except asyncio.TimeoutError:
                pass
        self.running = False
