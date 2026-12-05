"""Scoped webhook authentication for connectors (Activepieces / Ag1-Ag4).

Connector webhooks NEVER reuse employee bearer tokens. Accepts either:
- `X-Echo-Signature: sha256=<hex HMAC-SHA256 of raw body using WEBHOOK_SECRET>`
- `X-Echo-Webhook-Secret: <WEBHOOK_SECRET>` (constant-time compared)
"""

from __future__ import annotations

import hashlib
import hmac

from backend.app.config import Settings
from backend.app.envelope import AppError


def verify_webhook_auth(
    *,
    raw_body: bytes,
    webhook_secret_header: str | None,
    signature_header: str | None,
    settings: Settings,
) -> None:
    expected = settings.webhook_secret
    if not expected:
        raise AppError(401, "UNAUTHENTICATED", "Webhook ingestion secret is not configured.")

    if signature_header:
        sig = signature_header.strip()
        if sig.startswith("sha256="):
            sig = sig[len("sha256=") :]
        mac = hmac.new(expected.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        if hmac.compare_digest(mac, sig):
            return
        raise AppError(401, "UNAUTHENTICATED", "Invalid webhook HMAC signature.")

    if webhook_secret_header and hmac.compare_digest(webhook_secret_header.strip(), expected):
        return

    raise AppError(401, "UNAUTHENTICATED", "Missing or invalid connector webhook credentials.")
