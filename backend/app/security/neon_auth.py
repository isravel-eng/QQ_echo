"""Neon Managed Better Auth EdDSA (Ed25519) JWT verification via remote JWKS.

Security invariants:
- Strictly allows only EdDSA signatures backed by Ed25519 (OKP) public keys from Neon JWKS.
- Validates `iss` and `aud` against the origin of `NEON_AUTH_BASE_URL` (never the path suffix).
- Validates `exp`, requires non-empty `sub` and `email`, and strictly requires boolean `emailVerified=true`.
- Caches JWKS with TTL and refreshes once on unknown `kid` (with cooldown) to support key rotation.
- Always fails closed on missing config, network failure, unknown key, or invalid claim.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Any

import httpx
import jwt
from jwt import PyJWK, PyJWKSet

from backend.app.config import Settings
from backend.app.envelope import AppError

logger = logging.getLogger("echo.auth.neon")

_ROTATION_REFRESH_COOLDOWN_SECONDS = 10.0


@dataclass(frozen=True)
class NeonIdentity:
    subject: str
    email: str
    email_verified: bool
    name: str | None


class _JWKSCacheEntry:
    def __init__(self, keys_by_kid: dict[str, PyJWK], all_keys: list[PyJWK], fetched_at: float) -> None:
        self.keys_by_kid = keys_by_kid
        self.all_keys = all_keys
        self.fetched_at = fetched_at


class NeonJWKSClient:
    """Thread-safe remote JWKS cache supporting TTL expiry and key rotation refresh."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cache: dict[str, _JWKSCacheEntry] = {}
        self._last_forced_refresh: dict[str, float] = {}

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()
            self._last_forced_refresh.clear()

    def _fetch_jwks(self, jwks_url: str, timeout_seconds: float) -> _JWKSCacheEntry:
        try:
            with httpx.Client(timeout=timeout_seconds, follow_redirects=False) as client:
                resp = client.get(jwks_url, headers={"Accept": "application/json"})
                resp.raise_for_status()
                payload = resp.json()
        except Exception as exc:
            logger.warning("Failed to fetch Neon JWKS from %s: %s", jwks_url, type(exc).__name__)
            raise AppError(
                401,
                "UNAUTHENTICATED",
                "Unable to verify authentication token against identity provider.",
            ) from exc

        if not isinstance(payload, dict) or not isinstance(payload.get("keys"), list):
            logger.warning("Malformed JWKS payload from %s", jwks_url)
            raise AppError(
                401,
                "UNAUTHENTICATED",
                "Unable to verify authentication token against identity provider.",
            )

        try:
            jwk_set = PyJWKSet.from_dict(payload)
        except Exception as exc:
            logger.warning("Invalid JWK entry in Neon JWKS payload: %s", type(exc).__name__)
            raise AppError(
                401,
                "UNAUTHENTICATED",
                "Unable to verify authentication token against identity provider.",
            ) from exc

        keys_by_kid: dict[str, PyJWK] = {}
        ed_keys: list[PyJWK] = []
        for jwk_obj in jwk_set.keys:
            raw_dict = getattr(jwk_obj, "_jwk_data", {}) or {}
            kty = str(raw_dict.get("kty") or "").upper()
            crv = str(raw_dict.get("crv") or "")
            alg = str(raw_dict.get("alg") or "")
            # Only trust OKP/Ed25519 keys for Neon Better Auth EdDSA verification
            if kty != "OKP" or (crv and crv != "Ed25519") or (alg and alg != "EdDSA"):
                continue
            ed_keys.append(jwk_obj)
            if jwk_obj.key_id:
                keys_by_kid[jwk_obj.key_id] = jwk_obj

        if not ed_keys:
            logger.warning("Neon JWKS from %s contained no valid Ed25519 signing keys", jwks_url)
            raise AppError(
                401,
                "UNAUTHENTICATED",
                "Unable to verify authentication token against identity provider.",
            )

        return _JWKSCacheEntry(keys_by_kid=keys_by_kid, all_keys=ed_keys, fetched_at=time.monotonic())

    def get_signing_key(
        self,
        *,
        jwks_url: str,
        kid: str | None,
        ttl_seconds: int,
        timeout_seconds: float,
    ) -> PyJWK:
        now = time.monotonic()
        with self._lock:
            entry = self._cache.get(jwks_url)
            if entry is not None and (now - entry.fetched_at) < max(1, ttl_seconds):
                matched = self._match_key(entry, kid)
                if matched is not None:
                    return matched
                # Unknown kid: allow a rate-limited forced refresh for seamless key rotation
                last_force = self._last_forced_refresh.get(jwks_url, 0.0)
                if (now - last_force) < _ROTATION_REFRESH_COOLDOWN_SECONDS:
                    raise AppError(401, "UNAUTHENTICATED", "Signing key for access token is unknown.")
                self._last_forced_refresh[jwks_url] = now

        # Perform network I/O outside lock
        fresh_entry = self._fetch_jwks(jwks_url, timeout_seconds)
        with self._lock:
            self._cache[jwks_url] = fresh_entry

        matched = self._match_key(fresh_entry, kid)
        if matched is None:
            raise AppError(401, "UNAUTHENTICATED", "Signing key for access token is unknown.")
        return matched

    @staticmethod
    def _match_key(entry: _JWKSCacheEntry, kid: str | None) -> PyJWK | None:
        if kid:
            return entry.keys_by_kid.get(kid)
        if len(entry.all_keys) == 1:
            return entry.all_keys[0]
        return None


NEON_JWKS_CLIENT = NeonJWKSClient()


def verify_neon_jwt(
    token: str,
    settings: Settings,
    *,
    jwks_client: NeonJWKSClient | None = None,
) -> NeonIdentity:
    """Validate a Neon Managed Better Auth EdDSA JWT and return verified identity claims."""
    if not token or token.count(".") != 2:
        raise AppError(401, "UNAUTHENTICATED", "Malformed access token.")

    origin = settings.neon_auth_origin
    jwks_url = settings.effective_neon_jwks_url
    if not origin or not jwks_url:
        logger.error("AUTH_MODE=neon requires NEON_AUTH_BASE_URL (and optionally NEON_AUTH_JWKS_URL).")
        raise AppError(401, "UNAUTHENTICATED", "Authentication provider is not configured.")

    try:
        header = jwt.get_unverified_header(token)
    except jwt.InvalidTokenError as exc:
        raise AppError(401, "UNAUTHENTICATED", "Invalid access token header.") from exc

    alg = header.get("alg")
    if alg != "EdDSA":
        raise AppError(401, "UNAUTHENTICATED", "Unsupported access token signature algorithm.")

    kid = header.get("kid")
    if kid is not None and not isinstance(kid, str):
        raise AppError(401, "UNAUTHENTICATED", "Invalid access token key identifier.")

    client = jwks_client or NEON_JWKS_CLIENT
    signing_key = client.get_signing_key(
        jwks_url=jwks_url,
        kid=kid,
        ttl_seconds=settings.neon_auth_jwks_cache_ttl_seconds,
        timeout_seconds=settings.neon_auth_jwks_timeout_seconds,
    )

    try:
        claims: dict[str, Any] = jwt.decode(
            token,
            signing_key.key,
            algorithms=["EdDSA"],
            issuer=origin,
            audience=origin,
            options={
                "require": ["sub", "exp", "iss", "aud"],
                "verify_signature": True,
                "verify_exp": True,
                "verify_iss": True,
                "verify_aud": True,
            },
            leeway=30,
        )
    except jwt.ExpiredSignatureError as exc:
        raise AppError(401, "UNAUTHENTICATED", "Access token has expired.") from exc
    except jwt.InvalidIssuerError as exc:
        raise AppError(401, "UNAUTHENTICATED", "Access token issuer is invalid.") from exc
    except jwt.InvalidAudienceError as exc:
        raise AppError(401, "UNAUTHENTICATED", "Access token audience is invalid.") from exc
    except jwt.InvalidTokenError as exc:
        raise AppError(401, "UNAUTHENTICATED", "Invalid access token.") from exc

    raw_sub = claims.get("sub")
    sub = raw_sub.strip() if isinstance(raw_sub, str) else ""
    if not sub:
        raise AppError(401, "UNAUTHENTICATED", "Access token is missing a valid subject.")

    raw_email = claims.get("email")
    email = raw_email.strip().lower() if isinstance(raw_email, str) else ""
    if not email or "@" not in email:
        raise AppError(401, "UNAUTHENTICATED", "Access token is missing a valid email address.")

    # Require explicit boolean true for email verification (Better Auth emits `emailVerified: true`)
    email_verified = (claims.get("emailVerified") is True) or (claims.get("email_verified") is True)
    if not email_verified:
        raise AppError(
            403,
            "EMAIL_NOT_VERIFIED",
            "Email verification is required before accessing Project Echo.",
        )

    raw_name = claims.get("name")
    name = raw_name.strip() if isinstance(raw_name, str) and raw_name.strip() else None

    return NeonIdentity(
        subject=sub,
        email=email,
        email_verified=True,
        name=name,
    )
