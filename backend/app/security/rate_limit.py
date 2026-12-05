"""Lightweight in-memory sliding-window rate limiter for auth and ingestion endpoints."""

from __future__ import annotations

import threading
import time
from collections import deque

from fastapi import Request

from backend.app.envelope import AppError


class RateLimiter:
    def __init__(self, max_requests: int, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            q = self._hits.setdefault(key, deque())
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - q[0])))
                raise AppError(
                    429,
                    "RATE_LIMITED",
                    f"Rate limit exceeded. Retry after {retry_after}s.",
                    headers={"Retry-After": str(retry_after)},
                )
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


AUTH_RATE_LIMITER = RateLimiter(max_requests=30, window_seconds=60)
INGESTION_RATE_LIMITER = RateLimiter(max_requests=60, window_seconds=60)


def client_key(request: Request, bucket: str) -> str:
    host = request.client.host if request.client else "unknown"
    return f"{bucket}:{host}"
